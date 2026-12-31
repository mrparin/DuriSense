"""Charts and reports must show the same numbers as going through every single reading."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import random
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.domains.identity.models import User
from app.domains.reports import service as reports
from app.domains.reports.models import ExportDatasetType, ExportFileFormat, ExportJob
from app.domains.telemetry import service as telemetry
from app.domains.telemetry.derived import DERIVED_METRICS
from app.domains.telemetry.models import (
    NORMAL_QUALITIES, UNTRUSTED_QUALITIES, DeviceHealthHistory, ReadingSummary, SensorReading,
)
from tests.test_auth import login, register_and_activate
from tests.test_registry import mutation_headers

WEATHER = {"air_temperature": (31.0, "degC"), "air_relative_humidity": (72.0, "%RH"), "gust_speed": (3.0, "m/s"),
           "illuminance": (900.0, "lux")}
SOIL = {"soil_moisture": (55.0, "%"), "soil_ph": (6.1, "pH")}
# Not on a five-minute mark, so both ends of a period stick out of the stored summaries.
NOW = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(seconds=17)


@pytest_asyncio.fixture
async def orchard(client):
    """Two stations and two soil sensors; the first sensor is heard by both stations."""
    await register_and_activate(client)
    signed_in = (await login(client)).json()
    headers = mutation_headers(signed_in["csrf_token"])
    farm_id = (await client.get("/api/v1/farms")).json()[0]["id"]

    async def create(path: str, **body) -> UUID:
        response = await client.post(f"/api/v1/{path}", json=body, headers=headers)
        assert response.status_code == 201, response.text
        return UUID(response.json()["id"])

    plots = [await create(f"farms/{farm_id}/plots", name=name, area_rai=5) for name in ("แปลงเหนือ", "แปลงใต้")]
    stations = [
        await create("weather-stations", farm_id=farm_id, plot_id=str(plot), device_code=f"WS-SUM-{n}",
                     display_name=f"สถานี {n}", model="WS")
        for n, plot in enumerate(plots)
    ]
    sensors = [
        await create("soil-sensors", farm_id=farm_id, plot_id=str(plot), device_code=f"SOIL-SUM-{n}",
                     display_name=f"ดิน {n}", sensor_type="SOIL_7_IN_1", modbus_address=n + 1)
        for n, plot in enumerate(plots)
    ]

    dice = random.Random(7)
    rows: list[SensorReading] = []

    def measure(station: UUID, sensor: UUID | None, plot: UUID | None, metrics: dict, at: datetime) -> None:
        for metric, (level, unit) in metrics.items():
            raw = level + dice.uniform(-4, 4)
            quality = dice.choices(("valid", "calculated", "degraded", "suspect", "missing"), (60, 25, 5, 7, 3))[0]
            if quality == "missing":
                raw = None
            rows.append(SensorReading(
                id=uuid4(), tenant_id=UUID(signed_in["user"]["tenants"][0]["id"]), farm_id=UUID(farm_id), plot_id=plot,
                station_id=station, sensor_id=sensor, metric_key=metric, unit=unit, quality=quality, raw_value=raw,
                normalized_value=raw * 1.07 if raw is not None and quality == "calculated" else None,
                publisher_type="SOIL_SENSOR" if sensor else "WEATHER_STATION", observed_at=at, received_at=at,
            ))

    # Sparse for days, then so dense that many readings share one summary and the ends of a period hold some too.
    seconds_ago = [*range(9 * 86400, 2400, -6000), *range(2400, 0, -45)]
    for ago in seconds_ago:
        at = NOW - timedelta(seconds=ago + dice.randint(0, min(ago - 1, 3000) if ago > 2400 else 0))
        moment = at + timedelta(microseconds=dice.randint(1, 999_999))
        measure(stations[0], None, plots[0], WEATHER, moment)
        if not timedelta(days=2) < NOW - at < timedelta(days=3):  # one day without the second station
            measure(stations[1], None, None if dice.random() < 0.2 else plots[1], WEATHER, moment + timedelta(milliseconds=1))
            measure(stations[1], sensors[0], plots[0], SOIL, moment + timedelta(milliseconds=2))
            measure(stations[1], sensors[1], plots[1], SOIL, moment + timedelta(milliseconds=3))
        measure(stations[0], sensors[0], plots[0], SOIL, moment + timedelta(milliseconds=4))

    # Readings may arrive late and out of order.
    shuffled = rows[:]
    dice.shuffle(shuffled)
    async with SessionLocal() as db:
        for start in range(0, len(shuffled), 400):
            db.add_all(shuffled[start:start + 400])
            await db.commit()
        user = await db.get(User, UUID(signed_in["user"]["id"]))
    return {
        "farm": UUID(farm_id), "plots": plots, "stations": stations, "sensors": sensors, "rows": rows, "user": user,
        "headers": headers,
    }


def value_of(row: SensorReading) -> float | None:
    return row.normalized_value if row.normalized_value is not None else row.raw_value


def used_of(row: SensorReading) -> float | None:
    return None if row.quality in UNTRUSTED_QUALITIES else value_of(row)


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def close(actual: float | None, expected: float | None, decimals: int = 2) -> bool:
    """Equal after rounding; adding up in another order may tip a value that lies exactly in between."""
    if expected is None or actual is None:
        return actual is expected
    return abs(actual - expected) <= 0.5 * 10 ** -decimals + 1e-9


def of_bucket(row: SensorReading, seconds: int) -> int:
    """Hours and days are those of the clock in the orchard, seven hours ahead of UTC."""
    second = int(row.observed_at.timestamp())
    return second - (second + 7 * 3600) % seconds


def calculated_values(rows) -> dict[str, list[tuple[int, float]]]:
    """One value per station and five minutes, with the time at which these five minutes begin."""
    together = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if used_of(r) is not None:
            together[(of_bucket(r, 300), r.station_id)][r.metric_key].append(used_of(r))
    found = defaultdict(list)
    for (begin, _), measured in together.items():
        for metric in DERIVED_METRICS.values():
            if all(key in measured for key in metric.inputs):
                found[metric.key].append((begin, metric.calculate(*(mean(measured[key]) for key in metric.inputs))))
    return found


async def test_every_reading_is_in_exactly_one_summary(orchard):
    rows = orchard["rows"]
    async with SessionLocal() as db:
        stored = (await db.execute(select(
            func.sum(ReadingSummary.readings), func.sum(ReadingSummary.normal_count), func.sum(ReadingSummary.value_count),
            func.sum(ReadingSummary.used_count), func.min(ReadingSummary.first_at), func.max(ReadingSummary.last_at),
        ))).one()
        most = await db.scalar(select(func.max(ReadingSummary.readings)))
    assert most > 3  # several readings were added to the same summary
    assert tuple(stored[:4]) == (
        len(rows),
        sum(r.quality in NORMAL_QUALITIES for r in rows),
        sum(value_of(r) is not None for r in rows),
        sum(used_of(r) is not None for r in rows),
    )
    assert telemetry.as_utc(stored[4]) == min(r.observed_at for r in rows)
    assert telemetry.as_utc(stored[5]) == max(r.observed_at for r in rows)


async def test_charts_match_the_single_readings(orchard):
    for span in (timedelta(minutes=3), timedelta(minutes=33), timedelta(hours=24), timedelta(days=7)):
        await check_charts(orchard, NOW - span)


async def check_charts(orchard, start: datetime) -> None:
    choices = [
        ("air_temperature", None), ("air_temperature", orchard["stations"][1]),
        ("soil_moisture", None), ("soil_moisture", orchard["sensors"][0]), ("soil_moisture", orchard["stations"][0]),
        ("no_such_metric", None),
    ]
    async with SessionLocal() as db:
        for metric, device in choices:
            rows = [
                r for r in orchard["rows"]
                if r.metric_key == metric and start <= r.observed_at <= NOW and device in (None, r.station_id, r.sensor_id)
            ]
            for interval, seconds in telemetry.SERIES_INTERVAL_SECONDS.items():
                chart = await telemetry.get_time_series(
                    db, orchard["farm"], metric, device, start, NOW, interval, orchard["user"]
                )
                expected = defaultdict(list)
                for r in rows:
                    if value_of(r) is not None:
                        expected[of_bucket(r, seconds)].append(value_of(r))
                assert [int(p.timestamp.timestamp()) for p in chart.points] == sorted(expected)
                for point in chart.points:
                    values = expected[int(point.timestamp.timestamp())]
                    assert point.count == len(values)
                    assert close(point.value, mean(values))
                    assert close(point.min_value, min(values)) and close(point.max_value, max(values))
                assert chart.unit == (rows[0].unit if rows else "")

            single = await telemetry.get_time_series(db, orchard["farm"], metric, device, start, NOW, "raw", orchard["user"])
            assert [(p.timestamp.replace(tzinfo=timezone.utc), p.value, p.quality) for p in single.points] == [
                (r.observed_at, value_of(r), r.quality) for r in sorted(rows, key=lambda r: r.observed_at)
            ]


async def test_charts_of_calculated_values_match_the_single_readings(orchard):
    async with SessionLocal() as db:
        for span in (timedelta(minutes=33), timedelta(days=7)):
            for station in (None, orchard["stations"][1]):
                rows = [r for r in orchard["rows"] if NOW - span <= r.observed_at <= NOW and station in (None, r.station_id)]
                calculated = calculated_values(rows)
                for metric in DERIVED_METRICS.values():
                    # There is nothing shorter than five minutes, so that is what "raw" shows.
                    for interval, seconds in {**telemetry.SERIES_INTERVAL_SECONDS, "raw": 300}.items():
                        chart = await telemetry.get_time_series(
                            db, orchard["farm"], metric.key, station, NOW - span, NOW, interval, orchard["user"]
                        )
                        expected = defaultdict(list)
                        for at, value in calculated[metric.key]:
                            expected[at - (at + 7 * 3600) % seconds].append(value)
                        assert [int(p.timestamp.timestamp()) for p in chart.points] == sorted(expected)
                        for point in chart.points:
                            values = expected[int(point.timestamp.timestamp())]
                            assert (point.count, point.min_value) == (len(values), pytest.approx(min(values), abs=0.0051))
                            assert close(point.value, mean(values))
                        assert (chart.unit, chart.formula) == (metric.unit, metric.description)
                        assert chart.interval == ("5m" if interval == "raw" else interval)


async def test_current_calculated_values_need_trusted_readings_taken_together(orchard, client):
    farm, station = orchard["farm"], orchard["stations"][0]
    template = orchard["rows"][0]

    async def measure(minutes: int, **values) -> dict:
        at = NOW + timedelta(minutes=minutes)
        async with SessionLocal() as db:
            for metric, (value, quality) in values.items():
                db.add(SensorReading(
                    tenant_id=template.tenant_id, farm_id=farm, station_id=station, publisher_type="WEATHER_STATION",
                    metric_key=metric, unit="", quality=quality, raw_value=value, observed_at=at, received_at=at,
                ))
            await db.commit()
        shown = (await client.get(f"/api/v1/farms/{farm}/telemetry/latest")).json()["stations"]
        found = next(s for s in shown if s["station_id"] == str(station))["calculated"]
        return {key: (value["value"], value["unit"]) for key, value in found.items()}

    both = {"air_temperature": (30.0, "valid"), "air_relative_humidity": (80.0, "calculated")}
    light = {"illuminance": (18590.0, "suspect")}
    assert await measure(1, **both, **light) == {"vpd_kpa": (0.849, "kPa"), "dew_point": (26.17, "°C")}
    assert await measure(4, air_temperature=(31.0, "valid")) != {}  # three minutes apart
    assert await measure(9, air_temperature=(31.0, "valid")) == {}  # eight minutes apart
    assert await measure(10, air_temperature=(30.0, "valid"), air_relative_humidity=(80.0, "suspect")) == {}
    # Light is enough for the solar radiation, whatever the air sensor does.
    assert await measure(11, illuminance=(18590.0, "valid")) == {"solar_radiation_est": (154.9, "W/m²")}


async def test_the_report_matches_the_single_readings(orchard):
    for span in (timedelta(minutes=4), timedelta(hours=24), timedelta(days=7)):
        for plot_number in (None, 0, 1):
            await check_report(orchard, span, plot_number)


async def check_report(orchard, span: timedelta, plot_number: int | None) -> None:
    start = NOW - span
    plot = None if plot_number is None else orchard["plots"][plot_number]
    rows = sorted(
        (r for r in orchard["rows"] if start <= r.observed_at <= NOW and plot in (None, r.plot_id)),
        key=lambda r: r.observed_at,
    )
    async with SessionLocal() as db:
        report = await reports.get_farm_summary_report(
            db, orchard["farm"], orchard["user"], "custom", start, NOW, plot_id=plot
        )

    assert report.total_readings == len(rows)
    normal = sum(r.quality in NORMAL_QUALITIES for r in rows)
    assert close(report.valid_readings_pct, normal / len(rows) * 100 if rows else 100.0)

    used = defaultdict(list)
    for r in rows:
        used[r.metric_key] += [] if used_of(r) is None else [used_of(r)]
    calculated = calculated_values(rows)
    for metric, values in calculated.items():
        used[metric] = [value for _, value in values]
    summary = {m.metric_key: m for m in report.metrics_summary}
    assert summary.keys() == used.keys()
    for metric, values in used.items():
        shown = summary[metric]
        assert shown.sample_count == len(values)
        assert shown.missing_or_suspect_count == sum(r.metric_key == metric and used_of(r) is None for r in rows)
        assert close(shown.avg_value, mean(values))
        # Two stations may both have a calculated value for the newest five minutes; neither is later than the other.
        newest = [v for at, v in calculated[metric] if at == calculated[metric][-1][0]] if metric in calculated else values[-1:]
        assert any(close(shown.latest_value, value) for value in newest or [None])
        assert close(shown.min_value, min(values, default=None)) and close(shown.max_value, max(values, default=None))

    def average(metric: str, chosen) -> float | None:
        return mean([used_of(r) for r in chosen if r.metric_key == metric and used_of(r) is not None])

    for shown in report.plots_summary:
        chosen = [r for r in rows if r.plot_id == shown.plot_id]
        assert shown.reading_count == len(chosen)
        assert close(shown.avg_air_temp, average("air_temperature", chosen))
        assert close(shown.avg_air_humidity, average("air_relative_humidity", chosen))
        assert close(shown.avg_soil_moisture, average("soil_moisture", chosen))
        assert close(shown.avg_soil_ph, average("soil_ph", chosen))

    seconds = 3600 if span <= timedelta(hours=48) else 86400
    assert [int(b.bucket_start.timestamp()) for b in report.period_buckets] == sorted({of_bucket(r, seconds) for r in rows})
    if seconds == 86400:
        assert [b.bucket_label for b in report.period_buckets] == [
            str((b.bucket_start.astimezone(timezone.utc) + timedelta(hours=7)).date()) for b in report.period_buckets
        ]
    for bucket in report.period_buckets:
        chosen = [r for r in rows if of_bucket(r, seconds) == int(bucket.bucket_start.timestamp())]
        assert bucket.reading_count == len(chosen)
        assert close(bucket.avg_air_temp, average("air_temperature", chosen))
        assert close(bucket.avg_soil_moisture, average("soil_moisture", chosen))
        begin = int(bucket.bucket_start.timestamp())
        assert close(bucket.avg_vpd_kpa, mean([v for at, v in calculated["vpd_kpa"] if begin <= at < begin + seconds]))

    stations = orchard["stations"] if plot_number is None else [orchard["stations"][plot_number]]
    gaps, scores = 0, []
    for station in stations:
        times = [start, *(r.observed_at for r in rows if r.station_id == station), NOW]
        silences = [(b - a).total_seconds() for a, b in zip(times, times[1:]) if (b - a).total_seconds() >= 1800]
        if len(times) == 2:
            silences = [span.total_seconds()]
        gaps += len(silences)
        scores.append(max(0.0, 100 - sum(silences) / span.total_seconds() * 100))
    assert report.total_data_gaps == gaps
    assert close(report.data_completeness_pct, mean(scores))


async def test_work_done_just_after_midnight_counts_for_the_new_day(orchard, client):
    """Seven hours ahead of UTC, 00:30 is still the day before there."""
    bangkok = timezone(timedelta(hours=7))
    half_past_midnight = (NOW - timedelta(days=3)).astimezone(bangkok).replace(hour=0, minute=30, second=0)
    added = await client.post(f"/api/v1/farms/{orchard['farm']}/activities", headers=orchard["headers"], json={
        "activity_type": "IRRIGATION", "title": "ให้น้ำ", "performed_at": half_past_midnight.isoformat(),
    })
    assert added.status_code == 201, added.text
    report = (await client.get(f"/api/v1/farms/{orchard['farm']}/reports/summary", params={"period": "weekly"})).json()
    days = {b["bucket_label"]: b["activities_count"] for b in report["period_buckets"]}
    assert days.pop(half_past_midnight.strftime("%Y-%m-%d")) == 1
    assert not any(days.values())


async def test_the_averaged_file_matches_the_single_readings(orchard):
    for device in (None, orchard["stations"][1], orchard["sensors"][0]):
        await check_averaged_file(orchard, device, "15m", 900)
    for row in await check_averaged_file(orchard, None, "1d", 86400):
        assert row[0].endswith(" 00:00:00 +0700")


async def check_averaged_file(orchard, device: UUID | None, interval: str, seconds: int) -> list[list]:
    start = NOW - timedelta(hours=30)
    expected = defaultdict(list)
    for r in orchard["rows"]:
        if start <= r.observed_at <= NOW and device in (None, r.station_id, r.sensor_id) and used_of(r) is not None:
            expected[(of_bucket(r, seconds), r.metric_key, r.station_id, r.sensor_id, r.plot_id)].append(used_of(r))

    async with SessionLocal() as db:
        farm = await db.get(reports.Farm, orchard["farm"])
        headers, rows, _, count = await reports._build_telemetry_export_data(
            db, farm, start, NOW, None, device, None, interval, 10_000
        )
    assert count == len(rows) == len(expected)
    assert [row[1] for row in rows] == sorted(row[1] for row in rows)
    codes = {None: ""} | {id_: f"WS-SUM-{n}" for n, id_ in enumerate(orchard["stations"])}
    codes |= {id_: f"SOIL-SUM-{n}" for n, id_ in enumerate(orchard["sensors"])}
    names = {None: "-"} | dict(zip(orchard["plots"], ("แปลงเหนือ", "แปลงใต้")))
    by_key = {
        (reports.format_utc_dt(datetime.fromtimestamp(b, tz=timezone.utc)), metric, codes[st], codes[sn], names[plot]): values
        for (b, metric, st, sn, plot), values in expected.items()
    }
    for row in rows:
        values = by_key.pop((row[1], row[8], row[6], row[7], row[5]))
        assert close(row[10], mean(values), 3) and close(row[11], min(values), 3) and close(row[12], max(values), 3)
        assert row[13] == len(values)
    assert not by_key
    return rows


async def test_latest_values_are_the_newest_of_each_device(orchard, client):
    farm, stations, sensors = orchard["farm"], orchard["stations"], orchard["sensors"]
    template = orchard["rows"][0]
    old = NOW - timedelta(days=8)
    async with SessionLocal() as db:
        # Measured too long ago to be shown as the current value.
        db.add(SensorReading(
            tenant_id=template.tenant_id, farm_id=farm, station_id=stations[0], publisher_type="WEATHER_STATION",
            metric_key="illuminance", unit="lux", quality="valid", raw_value=900.0, observed_at=old, received_at=old,
        ))
        await db.commit()

    shown = (await client.get(f"/api/v1/farms/{farm}/telemetry/latest")).json()
    assert {s["station_id"] for s in shown["stations"]} == {str(s) for s in stations}
    assert {s["sensor_id"] for s in shown["sensors"]} == {str(s) for s in sensors}
    for group, key, metrics in (("stations", "station_id", WEATHER), ("sensors", "sensor_id", SOIL)):
        for device in shown[group]:
            own = [
                r for r in orchard["rows"]
                if str(getattr(r, key)) == device[key] and (group == "sensors" or r.sensor_id is None)
            ]
            assert list(device["metrics"]) == sorted(metrics)
            for metric, value in device["metrics"].items():
                newest = max((r for r in own if r.metric_key == metric), key=lambda r: r.observed_at)
                assert (value["value"], value["raw_value"], value["quality"]) == (value_of(newest), newest.raw_value, newest.quality)
            newest_at = max(r.observed_at for r in own)
            assert datetime.fromisoformat(device["last_seen"]).replace(tzinfo=timezone.utc) == newest_at


async def add_station_that_never_reported(orchard, client) -> str:
    response = await client.post("/api/v1/weather-stations", headers=orchard["headers"], json={
        "farm_id": str(orchard["farm"]), "plot_id": str(orchard["plots"][0]), "device_code": "WS-SUM-NEW",
        "display_name": "สถานีใหม่", "model": "WS",
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_a_new_station_is_not_shown_as_one_that_went_silent(orchard, client):
    farm, headers = orchard["farm"], orchard["headers"]
    never = await add_station_that_never_reported(orchard, client)
    silent, only_health = [
        (await client.post("/api/v1/weather-stations", headers=headers, json={
            "farm_id": str(farm), "plot_id": str(orchard["plots"][0]), "device_code": code, "display_name": code, "model": "WS",
        })).json()["id"] for code in ("WS-SUM-OLD", "WS-SUM-HEALTH")
    ]
    tenant, long_ago = orchard["rows"][0].tenant_id, NOW - timedelta(days=14)  # further back than the page reads values
    async with SessionLocal() as db:
        db.add(SensorReading(
            tenant_id=tenant, farm_id=farm, station_id=UUID(silent), publisher_type="WEATHER_STATION",
            metric_key="air_temperature", unit="degC", quality="valid", raw_value=30.0, observed_at=long_ago, received_at=long_ago,
        ))
        db.add(DeviceHealthHistory(tenant_id=tenant, station_id=UUID(only_health), battery_pct=80.0, recorded_at=NOW))
        await db.commit()

    latest = (await client.get(f"/api/v1/farms/{farm}/telemetry/latest")).json()["stations"]
    summary = (await client.get(f"/api/v1/farms/{farm}/health/summary")).json()["stations"]
    expected = {never: "NEVER_SEEN", silent: "OFFLINE", only_health: "ONLINE"}
    for page in (latest, summary):
        assert {s["station_id"]: s["status"] for s in page if s["station_id"] in expected} == expected
    seen = {s["station_id"]: s["last_seen"] for s in latest}
    assert datetime.fromisoformat(seen[silent]) == long_ago
    assert seen[never] is seen[only_health] is None  # neither has measured anything


async def test_the_device_page_shows_when_each_device_last_reported(orchard, client):
    farm, (first, second), sensors = orchard["farm"], orchard["stations"], orchard["sensors"]
    unused = await add_station_that_never_reported(orchard, client)
    # A sensor that nobody has heard for two weeks.
    silent = (await client.post("/api/v1/soil-sensors", headers=orchard["headers"], json={
        "farm_id": str(farm), "plot_id": str(orchard["plots"][0]), "device_code": "SOIL-SUM-OLD",
        "display_name": "ดินเก่า", "sensor_type": "SOIL_7_IN_1", "modbus_address": 9,
    })).json()["id"]
    tenant, long_ago = orchard["rows"][0].tenant_id, NOW - timedelta(days=14)
    async with SessionLocal() as db:
        db.add(SensorReading(
            tenant_id=tenant, farm_id=farm, station_id=second, sensor_id=UUID(silent), publisher_type="SOIL_SENSOR",
            metric_key="soil_ph", unit="pH", quality="valid", raw_value=6.0, observed_at=long_ago, received_at=long_ago,
        ))
        for minutes, battery in ((30, 61.0), (5, 60.0), (90, 62.0)):
            db.add(DeviceHealthHistory(
                tenant_id=tenant, station_id=first, battery_pct=battery, recorded_at=NOW - timedelta(minutes=minutes),
            ))
        await db.commit()

    newest = {
        **{str(s): max(r.observed_at for r in orchard["rows"] if r.station_id == s) for s in (first, second)},
        **{str(s): max(r.observed_at for r in orchard["rows"] if r.sensor_id == s) for s in sensors},
        silent: long_ago, unused: None,
    }
    page = (await client.get(f"/api/v1/farms/{farm}/health/summary")).json()
    assert (page["total_stations"], page["online_stations"], page["offline_stations"], page["never_seen_stations"]) == (3, 2, 0, 1)
    shown = {item.get("station_id") or item["sensor_id"]: item for item in (*page["stations"], *page["sensors"])}
    assert shown.keys() == newest.keys()
    for device_id, at in newest.items():
        seen = shown[device_id]["last_seen"]
        assert (seen and datetime.fromisoformat(seen)) == at
        assert shown[device_id]["status"] == ("NEVER_SEEN" if at is None else "ONLINE" if at > NOW - timedelta(days=1) else "OFFLINE")
        detail = (await client.get(f"/api/v1/devices/{device_id}/health/detail")).json()
        assert detail["last_seen"] == seen
    assert (shown[str(first)]["battery_pct"], shown[str(second)]["battery_pct"]) == (60.0, None)


async def test_data_gaps_match_the_single_readings(orchard, client):
    unused = await add_station_that_never_reported(orchard, client)
    start, end = NOW - timedelta(days=4, minutes=7), NOW - timedelta(minutes=13)
    for minutes in (5, 30, 240):
        report = (await client.get(f"/api/v1/farms/{orchard['farm']}/health/data-gaps", params={
            "start_date": start.isoformat(), "end_date": end.isoformat(), "threshold_minutes": minutes,
        })).json()
        total = 0
        for station in (*orchard["stations"], UUID(unused)):
            times = sorted({
                r.observed_at for r in orchard["rows"] if r.station_id == station and start <= r.observed_at <= end
            })
            limits = [start, *times, end]
            expected = [pair for pair in zip(limits, limits[1:]) if pair[1] - pair[0] >= timedelta(minutes=minutes)]
            shown = sorted(
                (datetime.fromisoformat(gap["gap_start"]), datetime.fromisoformat(gap["gap_end"]))
                for gap in report["gaps"] if gap["station_id"] == str(station)
            )
            assert shown == expected
            total += len(expected)
        assert report["total_gaps_count"] == total == len({gap["id"] for gap in report["gaps"]}) > 1


async def test_too_many_single_readings_are_refused_with_a_reason(orchard, client, monkeypatch):
    farm = orchard["farm"]
    chart = f"/api/v1/farms/{farm}/telemetry/series"
    period = {"from_time": (NOW - timedelta(hours=20)).isoformat(), "to_time": NOW.isoformat()}
    monkeypatch.setattr(telemetry, "MAX_RAW_POINTS", 10)
    refused = await client.get(chart, params={"metric_key": "soil_moisture", "interval": "raw", **period})
    assert (refused.status_code, refused.json()["code"]) == (422, "SERIES_TOO_LARGE")
    assert (await client.get(chart, params={"metric_key": "soil_moisture", "interval": "5m", **period})).status_code == 200

    monkeypatch.setitem(reports.MAX_TELEMETRY_ROWS, ExportFileFormat.CSV, 10)
    order = {
        "dataset_type": ExportDatasetType.TELEMETRY.value, "file_format": "CSV", "interval_bucket": "raw",
        "period_type": "custom", "start_date": period["from_time"], "end_date": period["to_time"],
    }
    refused = await client.post(f"/api/v1/farms/{farm}/exports", json=order, headers=orchard["headers"])
    assert (refused.status_code, refused.json()["code"]) == (422, "EXPORT_TOO_LARGE")
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count(ExportJob.id))) == 0
