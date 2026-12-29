"""Rain is what the running total of a gauge has grown by. The messages go through the real ingestor."""
import csv
from datetime import datetime, timedelta, timezone
import io
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domains.identity.models import User
from app.domains.reports import service as reports
from app.domains.reports.models import ExportDatasetType, ExportFileFormat
from app.domains.telemetry import service as telemetry
from app.domains.telemetry.models import SensorReading

from .test_auth import REGISTRATION
from .test_ingestor import add_station, ingestor, publish, set_up_farm  # noqa: F401  (ingestor is a fixture)
from .test_simulator import simulator  # noqa: F401  (fixture)

THAI = timezone(timedelta(hours=7))
NOON = datetime(2026, 6, 10, 12, tzinfo=THAI)
MINUTE = timedelta(minutes=1)


async def report_rain(ingestor, site, *totals, message_id=None, **item):  # noqa: F811
    """Each total as (time, mm since the gauge was new)."""
    for at, total in totals:
        await publish(ingestor, f"{site['topic']}/weather", {
            "schema_version": "2.0", "message_id": message_id or uuid4().hex,
            "station_id": site["station"]["device_code"], "observed_at": at.isoformat(),
            "readings": {"rain_accumulation": {"value": total, "unit": "mm", **item}},
        })


@pytest.fixture
def at_noon(monkeypatch):
    monkeypatch.setattr(telemetry, "now_utc", lambda: NOON.astimezone(timezone.utc))


async def rain_series(client, farm, interval="1h", start=NOON - timedelta(hours=6), end=NOON, **params):
    response = await client.get(f"/api/v1/farms/{farm['id']}/telemetry/series", params={
        "metric_key": "rainfall_mm", "interval": interval, "from_time": start.isoformat(), "to_time": end.isoformat(),
        **params,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["unit"] == "mm"
    return {
        datetime.fromisoformat(point["timestamp"]).astimezone(THAI).strftime("%d %H:%M"): (point["value"], point["quality"])
        for point in body["points"]
    }


async def station_rain(client, farm, site) -> dict:
    stations = (await client.get(f"/api/v1/farms/{farm['id']}/telemetry/latest")).json()["stations"]
    return next(station["rain"] for station in stations if station["station_id"] == site["station"]["id"])


async def report_of(client, farm, start, end, **params):
    response = await client.get(f"/api/v1/farms/{farm['id']}/reports/summary", params={
        "period": "custom", "start_date": start.isoformat(), "end_date": end.isoformat(), **params,
    })
    assert response.status_code == 200, response.text
    return response.json()


async def test_rain_per_hour_follows_from_the_growing_total(client, ingestor):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "เหนือ", "A")
    six = NOON - timedelta(hours=6)
    # 640 mm is more than the 500 mm that used to be the limit. The value before six is what six is compared with.
    readings = [
        (six - 10 * MINUTE, 640.0), (six + 10 * MINUTE, 640.4), (six + 50 * MINUTE, 641.0), (six + 70 * MINUTE, 641.0),
        (six + 110 * MINUTE, 641.0), (six + 130 * MINUTE, 648.2), (six + 150 * MINUTE, 649.0),
    ]
    late = readings.pop(4)
    await report_rain(ingestor, site, *readings)
    expected = {"10 06:00": (1.0, "rain_late"), "10 07:00": (0.0, "valid"), "10 08:00": (8.0, "rain_late")}
    assert await rain_series(client, farm) == expected

    # The missing message arrives after the others, and one arrives twice.
    await report_rain(ingestor, site, late)
    for _ in range(2):
        await report_rain(ingestor, site, (six + 30 * MINUTE, 640.8), message_id="same-message-twice")
    assert await rain_series(client, farm) == {
        "10 06:00": (1.0, "valid"), "10 07:00": (0.0, "valid"), "10 08:00": (8.0, "valid"),
    }
    # The first day is shown whole although the chart begins at six.
    assert await rain_series(client, farm, "1d") == {"10 00:00": (9.0, "valid")}
    assert list((await rain_series(client, farm, "raw")).values())[0] == (0.4, "valid")

    async with SessionLocal() as db:
        assert {r.quality for r in await db.scalars(select(SensorReading))} == {"valid"}


async def test_rain_of_today_yesterday_and_the_week(client, ingestor, at_noon):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "เหนือ", "A")
    dry = await add_station(client, headers, farm, "ใต้", "B")
    midnight = NOON.replace(hour=0)
    # A shower over midnight: 3 mm before and 2 mm after it.
    await report_rain(
        ingestor, site,
        *((midnight - timedelta(days=8) + 10 * n * MINUTE, 100.0 + n) for n in range(2)),  # before this week
        *((midnight - timedelta(days=3) + 10 * n * MINUTE, 101.0) for n in range(2)),
        (midnight - 20 * MINUTE, 101.0), (midnight - 10 * MINUTE, 104.0), (midnight, 104.0),
        (midnight + 10 * MINUTE, 106.0),
        *((midnight + 10 * n * MINUTE, 106.0) for n in range(2, 72)), (NOON - 5 * MINUTE, 106.6),
    )
    assert await station_rain(client, farm, site) == {
        "last_hour_mm": 0.6, "today_mm": 2.6, "yesterday_mm": 3.0, "week_mm": 5.6, "today_quality": "valid",
    }
    assert await station_rain(client, farm, dry) is None  # has no gauge


async def test_a_silent_station_says_nothing_about_todays_rain(client, ingestor, at_noon):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "เหนือ", "A")
    evening = NOON - timedelta(hours=18)
    await report_rain(ingestor, site, (evening, 5.0), (evening + 10 * MINUTE, 6.0))
    rain = await station_rain(client, farm, site)
    assert (rain["last_hour_mm"], rain["today_mm"], rain["yesterday_mm"], rain["week_mm"]) == (None, None, 1.0, 1.0)

    # Back again: how much fell is known, when is not.
    await report_rain(ingestor, site, (NOON - 10 * MINUTE, 18.4))
    rain = await station_rain(client, farm, site)
    assert (rain["today_mm"], rain["today_quality"]) == (12.4, "rain_late")


@pytest.mark.parametrize("totals, rain, quality", [
    ((200.0, 200.4, 0.0, 0.6), 1.0, "rain_incomplete"),  # started anew, for example after its battery was changed
    ((200.0, 200.4, 30.0, 30.6), 1.0, "rain_incomplete"),  # another gauge with a lower total
    ((30.0, 30.4, 900.0, 900.6), 1.0, "rain_incomplete"),  # another gauge with a higher total
    ((200.0, 0.0, 200.0, 200.4), 0.4, "rain_incomplete"),  # one wrong value in between
    ((200.0, 200.0, 220.0, 240.0), 40.0, "valid"),  # a cloudburst
])
async def test_a_changed_gauge_is_not_rain(client, ingestor, totals, rain, quality):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "เหนือ", "A")
    nine = NOON - timedelta(hours=3)
    await report_rain(ingestor, site, *((nine + 10 * n * MINUTE, total) for n, total in enumerate(totals)))
    assert await rain_series(client, farm) == {"10 09:00": (rain, quality)}


async def test_unusable_totals_are_left_out(client, ingestor):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "เหนือ", "A")
    nine = NOON - timedelta(hours=3)
    await report_rain(ingestor, site, (nine, 10.0), (nine + 20 * MINUTE, 10.2))
    await report_rain(ingestor, site, (nine + 5 * MINUTE, 40.0), quality="suspect")
    await report_rain(ingestor, site, (nine + 10 * MINUTE, -3.0))  # out of range
    await report_rain(ingestor, site, (nine + 15 * MINUTE, None), quality="missing")
    assert await rain_series(client, farm) == {"10 09:00": (0.2, "valid")}


async def test_two_gauges_measure_the_same_rain(client, ingestor):  # noqa: F811
    farm, headers = await set_up_farm(client)
    north = await add_station(client, headers, farm, "เหนือ", "A")
    south = await add_station(client, headers, farm, "ใต้", "B")
    eight = NOON - timedelta(hours=4)
    ticks = [eight + 10 * n * MINUTE for n in range(18)]  # three hours
    await report_rain(ingestor, north, *((at, 50.0 + min(n, 6)) for n, at in enumerate(ticks)))
    # The south gauge also sees 6 mm, but is silent from 08:10 until 10:00 and then reports it all at once.
    await report_rain(ingestor, south, (ticks[0], 300.0), (ticks[1], 301.0), *((at, 306.0) for at in ticks[12:]))

    assert await rain_series(client, farm) == {
        "10 08:00": (3.0, "valid"),  # north 5 mm, south 1 mm
        "10 09:00": (1.0, "valid"),  # only north
        "10 10:00": (0.0, "valid"),  # what south caught up with was counted already
    }
    assert await rain_series(client, farm, device_id=south["station"]["id"]) == {
        "10 08:00": (1.0, "valid"), "10 10:00": (5.0, "rain_late"),
    }

    report = await report_of(client, farm, eight, eight + timedelta(hours=3))
    assert report["total_rainfall_mm"] == 4.0
    assert (report["late_rainfall_mm"], report["rain_gauge_restarted"]) == (0.0, False)
    assert [bucket["rainfall_mm"] for bucket in report["period_buckets"]] == [3.0, 1.0, 0.0]
    assert {plot["plot_name"]: plot["rainfall_mm"] for plot in report["plots_summary"]} == {
        "เหนือ": 6.0, "ใต้": 6.0,
    } | {plot["plot_name"]: None for plot in report["plots_summary"] if plot["plot_name"] not in ("เหนือ", "ใต้")}

    of_south = await report_of(client, farm, eight, eight + timedelta(hours=3), plot_id=south["plot"]["id"])
    assert (of_south["total_rainfall_mm"], of_south["late_rainfall_mm"]) == (6.0, 5.0)


async def test_the_report_and_its_files_add_rain_up(client, ingestor):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "เหนือ", "A")
    start = NOON - timedelta(hours=3)
    await report_rain(ingestor, site, *((start + 10 * n * MINUTE, 700.0 + 0.2 * n) for n in range(18)))
    end = start + timedelta(hours=3)

    report = await report_of(client, farm, start, end)
    [rain] = [metric for metric in report["metrics_summary"] if metric["category"] == "WEATHER"]
    assert (rain["metric_key"], rain["total_value"], rain["sample_count"]) == ("rainfall_mm", 3.4, 18)
    assert rain["avg_value"] is rain["min_value"] is rain["max_value"] is rain["latest_value"] is None

    async def rows_of(interval, metric_keys=None, dataset=ExportDatasetType.TELEMETRY, device_id=None):
        async with SessionLocal() as db:
            payload, *_ = await reports.build_export_artifact(
                db, await db.get(reports.Farm, UUID(farm["id"])), await db.scalar(select(User)), dataset,
                ExportFileFormat.CSV, start, end, interval_bucket=interval, metric_keys=metric_keys, device_id=device_id,
            )
        return list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))

    for metric_keys in (None, ["rainfall_mm"], ["rain_accumulation", "air_temperature"]):
        rows = await rows_of("1h", metric_keys)
        assert [row["ปริมาณรวม (เฉพาะน้ำฝน)"] for row in rows] == ["1.0", "1.2", "1.2"]
        assert {(row["รหัสตัวแปร (Metric Key)"], row["ค่าเฉลี่ย (Avg)"], row["หน่วย"]) for row in rows} == {("rainfall_mm", "", "mm")}
    assert await rows_of("1h", ["air_temperature"]) == []
    assert await rows_of("1h", device_id=UUID(site["sensor"]["id"])) == []
    assert len(await rows_of("1h", device_id=UUID(site["station"]["id"]))) == 3
    # Single readings are given as the station sent them.
    raw = await rows_of("raw", ["rainfall_mm"])
    assert len(raw) == 18 and {row["รหัสตัวแปร (Metric Key)"] for row in raw} == {"rain_accumulation"}
    [summary] = [row for row in await rows_of("raw", dataset=ExportDatasetType.SUMMARY) if row["หมวดหมู่"] == "WEATHER"]
    assert summary["ปริมาณรวม (เฉพาะน้ำฝน)"] == "3.4"


async def test_rain_of_another_farm_stays_hidden(client, ingestor):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "เหนือ", "A")
    await report_rain(ingestor, site, (NOON - 20 * MINUTE, 1.0), (NOON - 10 * MINUTE, 3.0))
    other, _ = await set_up_farm(client, {**REGISTRATION, "email": "neighbour@example.com"})
    refused = await client.get(f"/api/v1/farms/{farm['id']}/telemetry/series", params={"metric_key": "rainfall_mm"})
    assert refused.status_code == 404
    assert await rain_series(client, other) == {}
    assert await rain_series(client, other, device_id=site["station"]["id"]) == {}


def test_the_simulated_gauge_only_counts_up(simulator):  # noqa: F811
    start = datetime(2026, 12, 20, tzinfo=timezone.utc)
    totals = [simulator.simulated_rain_total(start + n * 10 * MINUTE) for n in range(6 * 24 * 6)]
    steps = [round(after - before, 1) for before, after in zip(totals, totals[1:])]
    assert totals[0] > 500 and min(steps) == 0 and 0 < max(steps) < 5
    assert round(totals[-1] - totals[0], 1) == 36.0  # three showers in six days
    readings = simulator.generate_weather_readings(6.0)
    assert readings["wind_gust"]["value"] >= readings["wind_speed_avg_5m"]["value"]
