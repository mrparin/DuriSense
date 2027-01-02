"""Messages go through the real ingestor entry point, so a missing hook-up fails here."""

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import asyncpg
import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.db.session import SessionLocal
from app.domains.alerts.models import AlertEvent
from app.domains.registry.models import CalibrationRecord, Device
from app.domains.telemetry.models import RawMqttMessage, SensorReading

from .conftest import use_rights_of
from .test_auth import REGISTRATION, login, register_and_activate
from .test_operations import relay, send, set_up_station
from .test_registry import mutation_headers

SERVICES_DIR = Path(os.environ.get("DURISENSE_SERVICES_DIR", Path(__file__).parents[2] / "services"))


@pytest.fixture(scope="module")
def ingestor():
    spec = importlib.util.spec_from_file_location("mqtt_ingestor", SERVICES_DIR / "mqtt-ingestor" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    use_rights_of("ingestor", module.engine)
    return module


async def add_station(client, headers, farm, plot_name, code):
    plot = (await client.post(
        f"/api/v1/farms/{farm['id']}/plots", json={"name": plot_name, "area_rai": 5.0}, headers=headers
    )).json()
    common = {"farm_id": farm["id"], "plot_id": plot["id"]}
    station = await client.post("/api/v1/weather-stations", json={
        **common, "device_code": f"WS-{code}", "display_name": f"Station {code}", "model": "WS",
    }, headers=headers)
    sensor = await client.post("/api/v1/soil-sensors", json={
        **common, "device_code": f"SOIL-{code}", "display_name": f"Sensor {code}",
        "sensor_type": "SOIL_7_IN_1", "modbus_address": 1,
    }, headers=headers)
    assert (station.status_code, sensor.status_code) == (201, 201)
    return {
        "station": station.json(), "sensor": sensor.json(), "plot": plot,
        "topic": f"durian/{farm['tenant_id']}/{farm['id']}/{plot['id']}/WS-{code}",
    }


async def set_up_farm(client, registration=None):
    await register_and_activate(client, registration)
    email = (registration or REGISTRATION)["email"]
    headers = mutation_headers((await login(client, email=email)).json()["csrf_token"])
    return (await client.get("/api/v1/farms")).json()[0], headers


async def create_rule(client, headers, farm, **overrides):
    rule = {
        "name": "ดินแห้ง", "metric_type": "SOIL_MOISTURE", "operator": "LESS_THAN",
        "threshold_min": 30.0, "hysteresis": 2.0, **overrides,
    }
    response = await client.post(f"/api/v1/farms/{farm['id']}/alerts/rules", json=rule, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def publish(ingestor, topic, payload):
    await ingestor.process_mqtt_message(topic, json.dumps(payload).encode())


async def report_moisture(ingestor, site, value, at=None, **item):
    await publish(ingestor, f"{site['topic']}/soil/{site['sensor']['device_code']}", {
        "schema_version": "2.0", "message_id": uuid4().hex, "station_id": site["station"]["device_code"],
        "sensor_id": site["sensor"]["device_code"],
        "observed_at": (at or datetime.now(timezone.utc)).isoformat(),
        "readings": {"soil_moisture": {"value": value, "unit": "%", **item}},
    })


async def alert_states(client, farm):
    events = (await client.get(f"/api/v1/farms/{farm['id']}/alerts/events")).json()
    return sorted((event["plot_id"], event["state"]) for event in events)


async def test_dry_plot_alerts_and_is_not_resolved_by_a_wet_plot(client, ingestor):
    farm, headers = await set_up_farm(client)
    dry = await add_station(client, headers, farm, "Dry", "A")
    wet = await add_station(client, headers, farm, "Wet", "B")
    await create_rule(client, headers, farm)
    plot_id = dry["plot"]["id"]

    await report_moisture(ingestor, dry, 25.0)
    await report_moisture(ingestor, dry, 24.0)
    await report_moisture(ingestor, wet, 55.0)
    assert await alert_states(client, farm) == [(plot_id, "OPEN")]
    assert len((await client.get("/api/v1/notifications/inbox")).json()) == 1

    await report_moisture(ingestor, dry, 31.0)  # above the threshold, inside the hysteresis band
    assert await alert_states(client, farm) == [(plot_id, "OPEN")]
    await report_moisture(ingestor, dry, 33.0)
    assert await alert_states(client, farm) == [(plot_id, "RESOLVED")]


async def test_series_can_be_limited_to_one_device(client, ingestor):
    farm, headers = await set_up_farm(client)
    dry = await add_station(client, headers, farm, "Dry", "A")
    wet = await add_station(client, headers, farm, "Wet", "B")
    await report_moisture(ingestor, dry, 20.0)
    await report_moisture(ingestor, wet, 60.0)

    async def series(**params):
        response = await client.get(
            f"/api/v1/farms/{farm['id']}/telemetry/series",
            params={"metric_key": "soil_moisture", "interval": "1d", **params},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        return body["device_id"], [point["value"] for point in body["points"]]

    assert await series(device_id=dry["sensor"]["id"]) == (dry["sensor"]["id"], [20.0])
    assert await series(device_id=wet["sensor"]["id"]) == (wet["sensor"]["id"], [60.0])
    assert await series() == (None, [40.0])


async def test_alert_waits_for_the_configured_duration(client, ingestor):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Dry", "A")
    await create_rule(client, headers, farm, duration_seconds=300)
    start = datetime.now(timezone.utc) - timedelta(minutes=30)

    async def at(second, value):
        await report_moisture(ingestor, site, value, start + timedelta(seconds=second))
        return [state for _, state in await alert_states(client, farm)]

    assert await at(0, 25.0) == []
    assert await at(200, 40.0) == []  # recovery restarts the clock
    assert await at(240, 25.0) == []
    assert await at(400, 25.0) == []
    assert await at(560, 25.0) == ["OPEN"]


async def test_faulty_and_delayed_readings_do_not_change_alerts(client, ingestor):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Dry", "A")
    await create_rule(client, headers, farm)

    await report_moisture(ingestor, site, -5.0)  # out of physical range
    await report_moisture(ingestor, site, 10.0, quality="error")
    assert await alert_states(client, farm) == []
    await report_moisture(ingestor, site, 50.0)
    await report_moisture(ingestor, site, 10.0, datetime.now(timezone.utc) - timedelta(hours=1))
    assert await alert_states(client, farm) == []


async def test_weather_reading_triggers_only_the_rules_plot(client, ingestor):
    farm, headers = await set_up_farm(client)
    hot = await add_station(client, headers, farm, "Hot", "A")
    other = await add_station(client, headers, farm, "Other", "B")
    await create_rule(
        client, headers, farm, metric_type="AIR_TEMP", operator="GREATER_THAN",
        threshold_min=None, threshold_max=38.0, plot_id=hot["plot"]["id"],
    )
    for site in (other, hot):
        await publish(ingestor, f"{site['topic']}/weather", {
            "message_id": uuid4().hex, "station_id": site["station"]["device_code"],
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "readings": {"air_temperature": {"value": 41.0, "unit": "degC"}},
        })
    assert await alert_states(client, farm) == [(hot["plot"]["id"], "OPEN")]


async def test_same_device_code_in_two_tenants_is_routed_by_topic(client, ingestor):
    farm_a, headers = await set_up_farm(client)
    await add_station(client, headers, farm_a, "Plot", "A")
    client.cookies.clear()
    second = deepcopy(REGISTRATION)
    second.update({"email": "farmer2@example.com", "farm_name": "Orchard Two"})
    farm_b, headers = await set_up_farm(client, second)
    site_b = await add_station(client, headers, farm_b, "Plot", "A")

    await report_moisture(ingestor, site_b, 40.0)
    async with SessionLocal() as db:
        readings = (await db.scalars(select(SensorReading))).all()
        assert [str(reading.farm_id) for reading in readings] == [farm_b["id"]]


async def test_maintenance_raises_and_resolves_offline_alerts(client, ingestor):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Plot", "A")
    await create_rule(
        client, headers, farm, name="offline", metric_type="OFFLINE_TIMEOUT",
        operator="OFFLINE_TIMEOUT", threshold_min=None, duration_seconds=300,
    )
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        (await db.get(Device, UUID(site["station"]["id"]))).created_at = now - timedelta(days=1)
        await db.commit()
    await report_moisture(ingestor, site, 40.0, now - timedelta(minutes=10))

    await ingestor.run_maintenance_once(now)  # just started: the silence may be our own outage
    assert await alert_states(client, farm) == []
    long_running = now - timedelta(hours=1)
    await ingestor.run_maintenance_once(long_running)
    await ingestor.run_maintenance_once(long_running)
    assert [state for _, state in await alert_states(client, farm)] == ["OPEN"]

    await ingestor.run_maintenance_once(now)  # a restart must not hide a real outage
    assert [state for _, state in await alert_states(client, farm)] == ["OPEN"]
    await report_moisture(ingestor, site, 40.0)
    await ingestor.run_maintenance_once(long_running)
    assert [state for _, state in await alert_states(client, farm)] == ["RESOLVED"]


async def test_a_station_that_never_reported_is_not_said_to_have_lost_contact(client, ingestor):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Plot", "A")
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        (await db.get(Device, UUID(site["station"]["id"]))).created_at = now - timedelta(days=1)
        await db.commit()
    await ingestor.run_maintenance_once(now - timedelta(hours=1))
    [event] = (await client.get(f"/api/v1/farms/{farm['id']}/alerts/events")).json()
    assert event["title"] == "สถานี WS-A ยังไม่เคยส่งข้อมูล"
    assert "ยังไม่เคยส่งข้อมูลเข้ามา รอมาแล้ว 1 ชม." in event["message"]


async def test_every_new_farm_hears_of_a_silent_station(client, ingestor):
    first, headers = await set_up_farm(client)
    second = (await client.post("/api/v1/farms", json={"tenant_id": first["tenant_id"], "name": "สวนที่สอง"}, headers=headers)).json()
    now = datetime.now(timezone.utc)
    for farm, code in ((first, "A"), (second, "B")):
        [rule] = (await client.get(f"/api/v1/farms/{farm['id']}/alerts/rules")).json()
        assert {name: rule[name] for name in ("name", "operator", "duration_seconds", "severity", "is_active", "notify_channels")} == {
            "name": "สถานีขาดการติดต่อ", "operator": "OFFLINE_TIMEOUT", "duration_seconds": 1800, "severity": "WARNING", "is_active": True,
            "notify_channels": ["IN_APP", "EMAIL"],
        }
        site = await add_station(client, headers, farm, "Plot", code)
        await report_moisture(ingestor, site, 40.0, now - timedelta(minutes=29 if farm is first else 31))
    await ingestor.run_maintenance_once(now - timedelta(hours=1))
    assert await alert_states(client, first) == []
    assert [state for _, state in await alert_states(client, second)] == ["OPEN"]

    # It is a rule like any other: who deletes it does not get it back.
    assert (await client.delete(f"/api/v1/farms/{first['id']}/alerts/rules/{rule['id']}", headers=headers)).status_code == 404
    [rule] = (await client.get(f"/api/v1/farms/{first['id']}/alerts/rules")).json()
    assert (await client.delete(f"/api/v1/farms/{first['id']}/alerts/rules/{rule['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"/api/v1/farms/{first['id']}/alerts/rules")).json() == []


async def test_a_calibration_changes_only_the_value_it_was_made_for(client, ingestor):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Plot", "A")
    sensor, now = site["sensor"]["id"], datetime.now(timezone.utc)

    async def calibrate(days_ago, metric, scale, offset):
        response = await client.post(f"/api/v1/soil-sensors/{sensor}/calibrations", headers=headers, json={
            "calibrated_at": (now - timedelta(days=days_ago)).isoformat(), "metric_key": metric,
            "scale_factor": scale, "offset_value": offset,
        })
        assert response.status_code == 201, response.text

    async def measured(days_ago):
        message = uuid4().hex
        await publish(ingestor, f"{site['topic']}/soil/{site['sensor']['device_code']}", {
            "schema_version": "2.0", "message_id": message, "station_id": site["station"]["device_code"],
            "sensor_id": site["sensor"]["device_code"], "observed_at": (now - timedelta(days=days_ago)).isoformat(),
            "readings": {
                "soil_moisture": {"value": 50.0, "unit": "%"}, "soil_ec": {"value": 1000.0, "unit": "uS/cm"},
                "soil_ph": {"value": 6.0, "unit": "pH"}, "soil_n": {"value": 40.0, "unit": "mg/kg"},
            },
        })
        async with SessionLocal() as db:
            rows = (await db.scalars(select(SensorReading).where(SensorReading.message_id == message))).all()
        assert {r.metric_key: r.raw_value for r in rows} == {
            "soil_moisture": 50.0, "soil_ec": 1000.0, "soil_ph": 6.0, "soil_n": 40.0,
        }
        assert {r.quality for r in rows if r.normalized_value != r.raw_value} <= {"calculated"}
        assert {r.quality for r in rows if r.normalized_value == r.raw_value} <= {"valid"}
        return {r.metric_key.removeprefix("soil_"): r.normalized_value for r in rows}

    # One from before each value had its own still counts for all three.
    async with SessionLocal() as db:
        device = await db.get(Device, UUID(sensor))
        db.add(CalibrationRecord(
            tenant_id=device.tenant_id, farm_id=device.farm_id, sensor_id=device.id, calibrated_at=now - timedelta(days=9),
            operator_id=UUID((await client.get("/api/v1/users/me")).json()["id"]), scale_factor=1.1, offset_value=0.0,
        ))
        await db.commit()
    await calibrate(7, "soil_ph", 1.0, 0.2)
    await calibrate(5, "soil_ec", 1.0, 13.0)
    await calibrate(3, "soil_ph", 1.0, 0.0)  # checked again: reads right without a change

    assert await measured(10) == {"moisture": 50.0, "ec": 1000.0, "ph": 6.0, "n": 40.0}
    assert await measured(8) == {"moisture": 55.0, "ec": 1100.0, "ph": 6.6, "n": 40.0}
    assert await measured(6) == {"moisture": 55.0, "ec": 1100.0, "ph": 6.2, "n": 40.0}
    assert await measured(4) == {"moisture": 55.0, "ec": 1013.0, "ph": 6.2, "n": 40.0}
    assert await measured(1) == {"moisture": 55.0, "ec": 1013.0, "ph": 6.0, "n": 40.0}


async def test_a_sensor_that_could_not_measure_anything_is_no_error(client, ingestor, caplog):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Plot", "A")
    await report_moisture(ingestor, site, None, quality="missing")
    async with SessionLocal() as db:
        [row] = (await db.scalars(select(SensorReading))).all()
    assert (row.raw_value, row.normalized_value, row.quality) == (None, None, "missing")
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


async def test_relay_ack_and_state_topics_update_the_channel(client, ingestor, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    command = (await send(client, farm_id, ch1, headers)).json()
    base = sent_relay_messages[0][0].removesuffix("/command")
    ack = {
        "command_id": command["id"], "accepted": True, "relay_channel": 1,
        "reported_state": "ON", "executed_at": datetime.now(timezone.utc).isoformat(), "error_code": None,
    }

    foreign = base.replace(base.split("/")[1], str(uuid4()))
    await publish(ingestor, f"{foreign}/command_ack", ack)
    await publish(ingestor, f"{base}/command_ack", {**ack, "reported_state": None})
    await publish(ingestor, f"{base}/command", sent_relay_messages[0][1])
    assert (await relay(client, farm_id, ch1))["command_state"] == "PENDING"

    await publish(ingestor, f"{base}/command_ack", ack)
    on = await relay(client, farm_id, ch1)
    assert (on["command_state"], on["reported_state"]) == ("ACKNOWLEDGED", "ON")

    await publish(ingestor, f"{base}/state", {
        "station_id": "WS-ZONEA-01", "observed_at": datetime.now(timezone.utc).isoformat(),
        "channels": [{"relay_channel": 1, "reported_state": "OFF"}],
    })
    assert (await relay(client, farm_id, ch1))["reported_state"] == "OFF"

    async with SessionLocal() as db:
        statuses = (await db.scalars(select(RawMqttMessage.validation_status))).all()
        assert sorted(statuses) == ["QUARANTINED", "QUARANTINED", "VALID", "VALID"]
        assert await db.scalar(select(AlertEvent)) is None


async def test_station_cannot_report_for_another_station_or_farm(client, ingestor):
    farm, headers = await set_up_farm(client)
    mine = await add_station(client, headers, farm, "Mine", "A")
    other = await add_station(client, headers, farm, "Other", "B")
    second = (await client.post("/api/v1/farms", json={"tenant_id": farm["tenant_id"], "name": "สวนที่สอง"}, headers=headers)).json()
    far = await add_station(client, headers, second, "Far", "C")

    def weather(station_id):
        return {
            "message_id": uuid4().hex, "observed_at": datetime.now(timezone.utc).isoformat(),
            "readings": {"air_temperature": {"value": 30.0, "unit": "degC"}},
            **({"station_id": station_id} if station_id else {}),
        }

    # The broker checks the topic, so the topic decides who is speaking.
    await publish(ingestor, f"{mine['topic']}/weather", weather(other["station"]["device_code"]))
    await publish(ingestor, f"{mine['topic'].replace(farm['id'], second['id'])}/weather", weather("WS-A"))
    await publish(ingestor, f"{mine['topic']}/soil/SOIL-C", {
        **weather("WS-A"), "sensor_id": far["sensor"]["device_code"],
        "readings": {"soil_moisture": {"value": 1.0, "unit": "%"}},
    })
    async with SessionLocal() as db:
        assert (await db.scalars(select(SensorReading))).all() == []
        assert set(await db.scalars(select(RawMqttMessage.validation_status))) == {"QUARANTINED"}

    await publish(ingestor, f"{mine['topic']}/weather", weather(None))
    async with SessionLocal() as db:
        assert str(await db.scalar(select(SensorReading.station_id))) == mine["station"]["id"]


class Broker:
    """Stands in for the connection: what was confirmed, and to which message."""

    def __init__(self):
        self.confirmed = []

    def ack(self, mid, qos):
        self.confirmed.append((mid, qos))


def deliver(worker, broker, mid, topic, payload):
    worker.on_message(broker, None, SimpleNamespace(topic=topic, payload=json.dumps(payload).encode(), mid=mid, qos=1))


async def until(condition):
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


def temperature(value=30.0):
    return {
        "message_id": uuid4().hex, "observed_at": datetime.now(timezone.utc).isoformat(),
        "readings": {"air_temperature": {"value": value, "unit": "degC"}},
    }


async def test_a_message_is_confirmed_only_after_it_is_stored(client, ingestor, monkeypatch):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Plot", "A")
    topic, broker = f"{site['topic']}/weather", Broker()
    worker = ingestor.MqttIngestorWorker(asyncio.get_running_loop())
    assert not worker.client._clean_session  # the broker keeps what arrives while we are away

    tries = []

    def away():
        tries.append(1)
        raise ConnectionRefusedError("the database restarts")

    sessions = ingestor.SessionLocal
    monkeypatch.setattr(ingestor, "DATABASE_RETRY_SECONDS", 0.01)
    monkeypatch.setattr(ingestor, "SessionLocal", away)
    first, second = temperature(31.0), temperature(32.0)
    deliver(worker, broker, 1, topic, first)
    deliver(worker, broker, 2, topic, second)
    await until(lambda: len(tries) > 3)
    assert broker.confirmed == []

    monkeypatch.setattr(ingestor, "SessionLocal", sessions)
    deliver(worker, broker, 1, topic, first)  # the broker sends it again after a new connection
    await until(lambda: len(broker.confirmed) == 3)
    assert broker.confirmed == [(1, 1), (2, 1), (1, 1)]
    async with SessionLocal() as db:
        stored = (await db.scalars(select(SensorReading.raw_value).order_by(SensorReading.raw_value))).all()
    assert [float(value) for value in stored] == [31.0, 32.0]


async def test_a_message_that_can_never_be_stored_does_not_hold_up_the_others(client, ingestor, monkeypatch):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Plot", "A")
    topic, broker = f"{site['topic']}/weather", Broker()
    errors = []
    monkeypatch.setattr(ingestor.logger, "exception", errors.append)
    worker = ingestor.MqttIngestorWorker(asyncio.get_running_loop())
    deliver(worker, broker, 1, topic, {**temperature(), "readings": {"air_temperature": {"value": "warm"}}})
    deliver(worker, broker, 2, topic, temperature(32.0))
    await until(lambda: len(broker.confirmed) == 2)
    assert errors == [f"Failed to process message on {topic}"]
    async with SessionLocal() as db:
        assert [float(value) for value in await db.scalars(select(SensorReading.raw_value))] == [32.0]


async def test_a_relay_report_that_waited_keeps_its_own_time(client, ingestor, monkeypatch, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await send(client, farm_id, ch1, headers)
    base = sent_relay_messages[0][0].removesuffix("/command")
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(ingestor, "connected_since", now)

    async def last_report(device_time):
        await publish(ingestor, f"{base}/state", {
            "station_id": "WS-ZONEA-01", "observed_at": device_time.isoformat(),
            "channels": [{"relay_channel": 1, "reported_state": "OFF"}],
        })
        return datetime.fromisoformat((await relay(client, farm_id, ch1))["last_ack_at"])

    ten_minutes_ago = now - timedelta(minutes=10)
    assert await last_report(ten_minutes_ago) == ten_minutes_ago
    assert await last_report(now + timedelta(seconds=1)) >= now
    assert await last_report(datetime(1970, 1, 1, tzinfo=timezone.utc)) >= now  # a clock that was never set


@pytest.mark.parametrize("passes_by, error", [
    (True, ConnectionRefusedError()),
    (True, asyncpg.CannotConnectNowError("the database system is starting up")),
    (True, asyncpg.TooManyConnectionsError("too many clients")),
    (True, asyncpg.DiskFullError("no space left")),
    (False, asyncpg.UniqueViolationError("duplicate key")),
    (False, ValueError("no number")),
])
def test_only_a_database_that_is_away_is_waited_for(ingestor, passes_by, error):
    assert ingestor.database_is_away(error) is passes_by
    wrapped = Exception("asyncpg adapter")
    wrapped.__cause__ = error
    assert ingestor.database_is_away(DBAPIError("INSERT", {}, wrapped)) is passes_by
