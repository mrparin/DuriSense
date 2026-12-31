"""Finding what a device sent last must work whatever its age, also when TimescaleDB has compressed it."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text

from app.db.session import SessionLocal, engine
from app.domains.identity.models import User
from app.domains.telemetry import service as telemetry
from app.domains.telemetry.models import DeviceHealthHistory, RawMqttMessage, ReadingSummary, SensorReading
from app.domains.telemetry.queries import last_reading_times, latest_health
from tests.conftest import owner_engine
from tests.test_ingestor import add_station, ingestor, publish, set_up_farm  # noqa: F401  ingestor is a fixture

on_timescaledb = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs TimescaleDB")
NOW = datetime.now(timezone.utc).replace(microsecond=0)


async def orchard(client):
    farm, headers = await set_up_farm(client)
    sites = [await add_station(client, headers, farm, f"Plot {code}", code) for code in ("A", "B")]
    user = UUID((await client.get("/api/v1/users/me")).json()["id"])
    return farm, sites, user


def reading(farm, site, days_ago: float, value: float = 50.0) -> SensorReading:
    at = NOW - timedelta(days=days_ago)
    return SensorReading(
        tenant_id=UUID(farm["tenant_id"]), farm_id=UUID(farm["id"]), plot_id=UUID(site["plot"]["id"]),
        station_id=UUID(site["station"]["id"]), sensor_id=UUID(site["sensor"]["id"]), publisher_type="WEATHER_STATION",
        sensor_type="SOIL_7_IN_1", metric_key="soil_moisture", raw_value=value, normalized_value=value, unit="%",
        quality="valid", observed_at=at, received_at=at, message_id=uuid4().hex,
    )


def report(farm, site, days_ago: float, battery: float) -> DeviceHealthHistory:
    return DeviceHealthHistory(
        tenant_id=UUID(farm["tenant_id"]), station_id=UUID(site["station"]["id"]), battery_pct=battery,
        recorded_at=NOW - timedelta(days=days_ago),
    )


async def compress() -> int:
    """What the background job does with old parts."""
    parts = 0
    async with owner_engine.begin() as connection:
        for table in ("sensor_readings", "device_health_history", "raw_mqtt_messages"):
            parts += await connection.scalar(text(
                f"SELECT count(compress_chunk(part)) FROM show_chunks('{table}', older_than => INTERVAL '14 days') part"
            ))
        parts += await connection.scalar(text(
            "SELECT count(compress_chunk(part)) FROM show_chunks('reading_summaries', older_than => unix_now() - 1209600) part"
        ))
    return parts


async def check_newest(farm, sites, user_id):
    busy, silent = sites
    ids = [UUID(site[kind]["id"]) for site in sites for kind in ("station", "sensor")]
    async with SessionLocal() as db:
        seen = await last_reading_times(db, ids)
        assert [round((NOW - seen[device_id]) / timedelta(days=1)) for device_id in ids] == [0, 0, 100, 100]
        stations = [UUID(site["station"]["id"]) for site in sites]
        assert {key: row.battery_pct for key, row in (await latest_health(db, stations)).items()} == dict(zip(stations, (90, 40)))

        user = await db.get(User, user_id)
        detail = await telemetry.get_device_health_detail(db, stations[1], user)
        assert detail.battery_pct == 40 and [item.battery_pct for item in detail.recent_history] == [40, 45]
        latest = await telemetry.get_latest_telemetry(db, UUID(farm["id"]), user)
        values = {sensor.sensor_id: {key: item.value for key, item in sensor.metrics.items()} for sensor in latest.sensors}
        # The page shows values of the last week only, but still says when the silent station was heard last.
        assert values == {UUID(busy["sensor"]["id"]): {"soil_moisture": 52.0}, UUID(silent["sensor"]["id"]): {}}


async def fill(farm, sites):
    busy, silent = sites
    async with SessionLocal() as db:
        db.add_all([
            *(reading(farm, busy, days_ago, 52.0 if days_ago < 1 else 40.0) for days_ago in (0.01, 5, 60, 130)),
            *(reading(farm, silent, days_ago) for days_ago in (100, 130)),
            report(farm, busy, 0.01, 90), report(farm, busy, 70, 80),
            report(farm, silent, 100, 40), report(farm, silent, 101, 45), report(farm, silent, 135, 99),
        ])
        await db.commit()


async def test_a_device_that_went_silent_long_ago_is_still_found(client):
    farm, sites, user = await orchard(client)
    async with SessionLocal() as db:
        assert await last_reading_times(db, [UUID(sites[0]["station"]["id"])]) == {}
        assert await latest_health(db, [UUID(sites[0]["station"]["id"])]) == {}
    await fill(farm, sites)
    await check_newest(farm, sites, user)


async def test_a_message_that_is_sent_twice_is_stored_once(client, ingestor):  # noqa: F811
    farm, [site, _], _ = await orchard(client)

    async def send(message_id: str, observed_at: str | None) -> int:
        payload = {
            "schema_version": "2.0", "message_id": message_id, "station_id": site["station"]["device_code"],
            "sensor_id": site["sensor"]["device_code"], "readings": {"soil_moisture": {"value": 50.0, "unit": "%"}},
        }
        await publish(ingestor, f"{site['topic']}/soil/{site['sensor']['device_code']}", payload | (
            {"observed_at": observed_at} if observed_at else {}
        ))
        async with SessionLocal() as db:
            return await db.scalar(select(func.count()).where(SensorReading.message_id == message_id))

    for observed_at in ((NOW - timedelta(days=40)).isoformat(), NOW.isoformat(), None):
        message_id = uuid4().hex
        assert [await send(message_id, observed_at) for _ in range(2)] == [1, 1], observed_at


@on_timescaledb
async def test_the_sensor_tables_are_stored_in_parts_and_compressed_by_a_job(client):
    async with engine.connect() as connection:
        rows = await connection.execute(text(
            "SELECT h.hypertable_name, h.compression_enabled, count(j.job_id) FROM timescaledb_information.hypertables h "
            "LEFT JOIN timescaledb_information.jobs j ON j.hypertable_name = h.hypertable_name GROUP BY 1, 2 ORDER BY 1"
        ))
        assert [tuple(row) for row in rows] == [
            (table, True, 1) for table in ("device_health_history", "raw_mqtt_messages", "reading_summaries", "sensor_readings")
        ]


@on_timescaledb
async def test_compressed_data_gives_the_same_answers(client):
    farm, sites, user_id = await orchard(client)
    await fill(farm, sites)
    async with SessionLocal() as db:
        db.add(RawMqttMessage(topic="durian/x", payload={"a": [1, "ก"]}, validation_status="VALID", received_at=NOW - timedelta(days=90)))
        await db.commit()

    async def chart() -> list:
        async with SessionLocal() as db:
            series = await telemetry.get_time_series(
                db, UUID(farm["id"]), "soil_moisture", None, NOW - timedelta(days=200), NOW, "1d", await db.get(User, user_id)
            )
            return [(point.timestamp, point.value) for point in series.points]

    before = await chart()
    assert len(before) >= 5 and await compress() >= 8
    assert await chart() == before
    await check_newest(farm, sites, user_id)

    # A value that arrives months late still ends up in the reading and in its summary.
    busy = sites[0]
    async with SessionLocal() as db:
        db.add(reading(farm, busy, 60, 44.0))
        await db.commit()
        of_sensor = ReadingSummary.sensor_id == UUID(busy["sensor"]["id"])
        at = (NOW - timedelta(days=60)).timestamp()
        [summary] = (await db.scalars(select(ReadingSummary).where(of_sensor, ReadingSummary.bucket == int(at - at % 300)))).all()
        assert (summary.readings, summary.value_total, summary.value_low, summary.value_high) == (2, 84.0, 40.0, 44.0)
        assert (await db.scalar(select(RawMqttMessage.payload).where(RawMqttMessage.topic == "durian/x"))) == {"a": [1, "ก"]}
