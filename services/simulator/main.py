import asyncio
from datetime import datetime, timedelta, timezone
from itertools import count
import json
import logging
import math
import os
import random
import time
from uuid import UUID, uuid4

from paho.mqtt import client as mqtt_client
from pydantic import ValidationError
from sqlalchemy import BigInteger, cast, exists, extract, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Ensure identity models are loaded in SQLAlchemy metadata
from app.domains.identity import models as identity_models  # noqa: F401
from app.domains.operations.models import AutoWatering, RelayChannel
from app.domains.registry.models import (
    CalibrationRecord, Device, DeviceCredential, DeviceKind, DeviceStatus, Farm, FarmStatus, Plot, SensorAssignment,
    SoilSensor, SoilSensorType, WeatherStation,
)
from app.domains.registry.station_credentials import active_credential, issue_station_credential, lock_station
from app.domains.telemetry.models import ReadingSummary, SensorReading
from packages.contracts.relay import RelayCommandMessage

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("durisense-simulator")

DATABASE_URL = os.environ.get("DURISENSE_DATABASE_URL", "postgresql+asyncpg://durisense:change-me@db:5432/durisense")
MQTT_HOST = os.environ.get("DURISENSE_MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.environ.get("DURISENSE_MQTT_PORT", "8883"))
MQTT_CA_FILE = os.environ.get("DURISENSE_MQTT_CA_FILE")
PUBLISH_INTERVAL_SECONDS = int(os.environ.get("DURISENSE_SIMULATOR_INTERVAL", "60"))
# About once a minute, as real boards do. The alerts for pumps that stay on count on that.
RELAY_HEARTBEAT_ITERATIONS = max(1, round(60 / PUBLISH_INTERVAL_SECONDS))
# ack: normal device, reject: refuses commands, no_ack: never answers, mismatch: relay does not move,
# no_water: the relay moves, but no water comes out and the soil stays dry
RELAY_SCENARIOS = ("ack", "reject", "no_ack", "mismatch", "no_water")
RELAY_SCENARIO = os.environ.get("DURISENSE_SIMULATOR_RELAY_SCENARIO", "ack")
if RELAY_SCENARIO not in RELAY_SCENARIOS:
    raise ValueError(f"DURISENSE_SIMULATOR_RELAY_SCENARIO must be one of {RELAY_SCENARIOS}")

engine = create_async_engine(DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def thai_hour(at: datetime) -> float:
    """Hour of the day in Thailand, where the simulated farms are."""
    local = at.astimezone(timezone(timedelta(hours=7)))
    return local.hour + local.minute / 60.0


def simulated_rain_total(at: datetime) -> float:
    """Running total in mm of a gauge that tips every 0.2 mm, with a shower of 40 minutes every other afternoon.

    It depends on the time alone, so the total goes on where it was when the simulator starts again.
    """
    hours = (at - datetime(2026, 1, 1, tzinfo=timezone.utc)).total_seconds() / 3600
    showers, since_last = divmod(hours, 48)
    shower_mm = 12.0
    # The shower begins at 08:20 UTC, 15:20 in Thailand.
    fallen = min(max((since_last - 8.33) / 0.67, 0.0), 1.0) * shower_mm
    return round(math.floor((showers * shower_mm + fallen) / 0.2 + 1e-6) * 0.2, 1)


def generate_weather_readings(hour_of_day: float) -> dict:
    # Daylight from 06:00 to 18:00, strongest at noon.
    solar_factor = max(0.0, math.sin((hour_of_day - 6.0) / 12.0 * math.pi))

    air_temp = round(24.0 + (10.5 * solar_factor) + random.uniform(-0.4, 0.4), 1)
    air_rh = round(88.0 - (33.0 * solar_factor) + random.uniform(-1.0, 1.0), 1)
    illuminance = round(solar_factor * (65000.0 + random.uniform(0, 500)), 0)
    wind_speed = round(0.8 + (1.8 * solar_factor) + random.uniform(-0.3, 0.5), 1)
    wind_gust = round(wind_speed * 1.6 + random.uniform(0.0, 0.8), 1)
    uv_index = round(solar_factor * 11.0, 1)
    wind_dir = round((180 + (hour_of_day * 15) + random.uniform(-20, 20)) % 360, 0)

    return {
        "air_temperature": {"value": air_temp, "unit": "degC", "quality": "valid"},
        "air_relative_humidity": {"value": air_rh, "unit": "%RH", "quality": "valid"},
        "illuminance": {"value": illuminance, "unit": "lux", "quality": "valid"},
        "wind_speed_avg_5m": {"value": wind_speed, "unit": "m/s", "quality": "valid"},
        "wind_gust": {"value": wind_gust, "unit": "m/s", "quality": "valid"},
        "wind_direction_deg": {"value": wind_dir, "unit": "degree", "quality": "valid"},
        "uv_index": {"value": uv_index, "unit": "index", "quality": "valid"},
    }


PumpRun = tuple[datetime, datetime | None]  # when a pump was opened and closed; no end while it is open


class DryingSoil:
    """Soil of the plots that the system waters: it dries, mostly by day, and gets wet while the pump of the plot is open.

    Everywhere else moisture stays around 52%, so that nobody gets e-mails about made-up drought. A plot that people water
    again dries down to that first: a sudden drop would look like a broken sensor.
    """

    DRIEST, USUAL, WETTEST = 15.0, 52.0, 75.0
    WETTED_AN_HOUR = 42.0  # 0.7 points a minute, so a run of a quarter of an hour can be seen well

    def __init__(self):
        self.levels: dict[UUID, tuple[float, datetime]] = {}

    async def moisture(
        self, db: AsyncSession, sensor_id: UUID, now: datetime, runs: list[PumpRun], by_people: bool = False
    ) -> float | None:
        """`runs` are those of the pump of the plot. None when the soil is as usual again."""
        if sensor_id not in self.levels:
            # Goes on where it was before the simulator started again.
            newest = await db.scalar(
                select(SensorReading.raw_value).where(
                    SensorReading.sensor_id == sensor_id, SensorReading.metric_key == "soil_moisture",
                    SensorReading.observed_at > now - timedelta(days=28),
                )
                .order_by(SensorReading.observed_at.desc()).limit(1)
            )
            self.levels[sensor_id] = (self.USUAL if newest is None else float(newest), now)
        level, before = self.levels[sensor_id]
        hours = (now - before).total_seconds() / 3600
        # About 10 points a day: 0.2 an hour at night and up to 0.9 at noon.
        dried = 0.2 + 0.7 * max(0.0, math.sin((thai_hour(now) - 6.0) / 12.0 * math.pi))
        # Values are sent once a minute, but a run may begin and end in between.
        wet = sum(max(0.0, (min(end or now, now) - max(start, before)).total_seconds()) for start, end in runs) / 3600
        level += wet * self.WETTED_AN_HOUR - max(0.0, hours - wet) * dried
        self.levels[sensor_id] = (min(self.WETTEST, max(self.USUAL if by_people else self.DRIEST, level)), now)
        level = self.levels[sensor_id][0]
        return None if by_people and level == self.USUAL else level

    def forget_others(self, sensor_ids: set[UUID]) -> None:
        self.levels = {sensor_id: level for sensor_id, level in self.levels.items() if sensor_id in sensor_ids}


async def pumps_of_auto_plots(db: AsyncSession) -> dict[UUID, tuple[UUID, int, bool]]:
    """Station and channel that water each plot, and whether people have chosen to water it themselves again.

    A plot that the system gave back goes on drying until somebody waters it.
    """
    by_people = AutoWatering.enabled.is_(False) & AutoWatering.stop_reason.is_(None)
    return {
        plot_id: (station_id, channel, back) for plot_id, station_id, channel, back in await db.execute(
            select(AutoWatering.plot_id, RelayChannel.station_id, RelayChannel.channel_number, by_people)
            .join(RelayChannel, RelayChannel.id == AutoWatering.channel_id)
        )
    }


def generate_soil_readings(hour_of_day: float, moisture: float | None = None) -> dict:
    soil_temp = round(26.5 + (2.5 * math.sin((hour_of_day - 10.0) / 12.0 * math.pi)) + random.uniform(-0.2, 0.2), 1)
    soil_moisture = round(52.0 + random.uniform(-1.5, 1.5) if moisture is None else moisture + random.uniform(-0.1, 0.1), 2)
    soil_ec = round(1220 + random.uniform(-25, 25), 0)
    soil_ph = round(6.45 + random.uniform(-0.05, 0.05), 2)
    soil_n = round(42.0 + random.uniform(-1.5, 1.5), 1)
    soil_p = round(21.0 + random.uniform(-1.0, 1.0), 1)
    soil_k = round(32.0 + random.uniform(-1.0, 1.0), 1)

    return {
        "soil_temperature": {"value": soil_temp, "unit": "degC", "quality": "valid"},
        "soil_moisture": {"value": soil_moisture, "unit": "%", "quality": "valid"},
        "soil_ec": {"value": soil_ec, "unit": "uS/cm", "quality": "valid"},
        "soil_ph": {"value": soil_ph, "unit": "pH", "quality": "valid"},
        "soil_n": {"value": soil_n, "unit": "mg/kg", "quality": "valid"},
        "soil_p": {"value": soil_p, "unit": "mg/kg", "quality": "valid"},
        "soil_k": {"value": soil_k, "unit": "mg/kg", "quality": "valid"},
    }


async def next_device_code(db: AsyncSession, tenant_id, prefix: str) -> str:
    """First free WS-001, WS-002, ... in the tenant.

    Not built from farm or plot names: registration only accepts A-Z, 0-9, dot, dash and underscore,
    and shortened Thai names collide or turn into other words.
    """
    codes = await db.scalars(select(Device.device_code).where(Device.tenant_id == tenant_id))
    taken = {code.upper() for code in codes}
    return next(code for number in count(1) if (code := f"{prefix}-{number:03d}") not in taken)


async def farms_with_real_boards(db: AsyncSession) -> set[UUID]:
    """Farms to leave alone, so that made-up values never end up among those of a real sensor.

    A real board uses a password made by a person. One that sent readings counts after its password has ended as well:
    otherwise the farm would fill with made-up values while a station is being replaced.
    """
    has_reported = exists().where(
        ReadingSummary.station_id == DeviceCredential.device_id,
        ReadingSummary.bucket >= cast(extract("epoch", DeviceCredential.created_at), BigInteger),
        ReadingSummary.bucket < cast(extract("epoch", DeviceCredential.revoked_at), BigInteger),
    )
    return set(await db.scalars(
        select(Device.farm_id).join(DeviceCredential, DeviceCredential.device_id == Device.id)
        .where(DeviceCredential.issued_by.is_not(None), or_(DeviceCredential.revoked_at.is_(None), has_reported))
    ))


async def leave_farms(db: AsyncSession, farm_ids: set[UUID]) -> None:
    """End our own passwords there. They are what marks the data of a farm as simulated."""
    await db.execute(
        update(DeviceCredential)
        .where(
            DeviceCredential.issued_by.is_(None), DeviceCredential.revoked_at.is_(None),
            DeviceCredential.device_id.in_(select(Device.id).where(Device.farm_id.in_(farm_ids))),
        )
        .values(revoked_at=now_utc())
        .execution_options(synchronize_session=False)
    )
    await db.commit()


async def ensure_demo_devices(db: AsyncSession, skip_farms: set[UUID] = frozenset()):
    farms = (await db.scalars(select(Farm).where(Farm.id.not_in(skip_farms)))).all()
    user_id = await db.scalar(select(identity_models.User.id).limit(1))

    for farm in farms:
        farm_plots = (await db.scalars(select(Plot).where(Plot.farm_id == farm.id))).all()
        if not farm_plots:
            continue

        for plot in farm_plots:
            # 1. Ensure Weather Station for this Plot
            station = await db.scalar(
                select(Device).where(
                    Device.farm_id == farm.id,
                    Device.plot_id == plot.id,
                    Device.kind == DeviceKind.WEATHER_STATION,
                    Device.status == DeviceStatus.ACTIVE,
                )
            )
            if not station:
                station_code = await next_device_code(db, farm.tenant_id, "WS")
                station = Device(
                    tenant_id=farm.tenant_id,
                    farm_id=farm.id,
                    plot_id=plot.id,
                    device_code=station_code,
                    display_name=f"สถานีตรวจอากาศ ({plot.name})",
                    kind=DeviceKind.WEATHER_STATION,
                    status=DeviceStatus.ACTIVE,
                    firmware_version="2.1.0",
                    weather_station=WeatherStation(model="ALL_IN_ONE", serial_number=f"SN-{uuid4().hex[:8].upper()}"),
                )
                db.add(station)
                await db.flush()
                logger.info(f"Auto-created Weather Station {station.device_code} for plot {plot.name} in farm {farm.name}")

            # 2. Ensure Soil Sensor for this Plot
            sensor = await db.scalar(
                select(Device).where(
                    Device.farm_id == farm.id,
                    Device.plot_id == plot.id,
                    Device.kind == DeviceKind.SOIL_SENSOR,
                    Device.status == DeviceStatus.ACTIVE,
                )
            )
            if not sensor:
                sensor_code = await next_device_code(db, farm.tenant_id, "SOIL")
                sensor = Device(
                    tenant_id=farm.tenant_id,
                    farm_id=farm.id,
                    plot_id=plot.id,
                    device_code=sensor_code,
                    display_name=f"โพรบวัดดิน 7-in-1 ({plot.name})",
                    kind=DeviceKind.SOIL_SENSOR,
                    status=DeviceStatus.ACTIVE,
                    firmware_version="1.4.2",
                    soil_sensor=SoilSensor(sensor_type=SoilSensorType.SOIL_7_IN_1, modbus_address=1),
                )
                db.add(sensor)
                await db.flush()

                if user_id:
                    db.add(CalibrationRecord(
                        tenant_id=farm.tenant_id,
                        farm_id=farm.id,
                        sensor_id=sensor.id,
                        operator_id=user_id,
                        metric_key="soil_moisture",
                        formula_type="LINEAR",
                        scale_factor=1.02,
                        offset_value=-0.10,
                        notes="Auto-Calibration Baseline",
                        calibrated_at=now_utc(),
                    ))
                    db.add(SensorAssignment(
                        tenant_id=farm.tenant_id,
                        farm_id=farm.id,
                        station_id=station.id,
                        sensor_id=sensor.id,
                        plot_id=plot.id,
                        installation_depth_cm=30.0,
                        installed_by=user_id,
                        valid_from=now_utc(),
                    ))
                logger.info(f"Auto-created Soil Sensor {sensor.device_code} for plot {plot.name} in farm {farm.name}")

    await db.commit()


class RelaySimulator:
    """Four-channel relay board of a simulated station. All relays start OFF, as on a real boot.

    Methods run on the asyncio loop; `on_message` only hands the message over from the MQTT thread.
    """

    def __init__(self, client: mqtt_client.Client, loop: asyncio.AbstractEventLoop, scenario: str):
        self.client = client
        self.loop = loop
        self.scenario = scenario
        self.states: dict[str, dict[int, str]] = {}  # station topic prefix -> channel -> ON/OFF
        self.pulse_timers: dict[tuple[str, int], asyncio.TimerHandle] = {}
        self.runs: dict[int, list[PumpRun]] = {}  # of the last hour

    def on_message(self, client, userdata, message):
        self.loop.call_soon_threadsafe(self.handle_command, message.topic, message.payload)

    def handle_command(self, topic: str, raw: bytes):
        prefix = topic.removesuffix("/relay/command")
        try:
            command = RelayCommandMessage.model_validate_json(raw)
        except ValidationError as exc:
            logger.warning(f"Ignored invalid relay command on {topic}: {exc}")
            return
        if self.scenario == "no_ack":
            logger.info(f"Scenario no_ack: ignored relay command {command.command_id}")
            return
        if command.expires_at <= now_utc():
            self.send_ack(prefix, command, accepted=False, error_code="COMMAND_EXPIRED", message="คำสั่งหมดอายุก่อนถึงอุปกรณ์")
            return
        if self.scenario == "reject":
            self.send_ack(prefix, command, accepted=False, error_code="INTERLOCK_ACTIVE", message="อุปกรณ์ปฏิเสธคำสั่ง (จำลอง)")
            return
        if self.scenario in ("ack", "no_water"):
            self.set_relay(prefix, command.relay_channel, command.desired_state, command.duration_seconds)
        self.send_ack(prefix, command, accepted=True)
        self.send_state(prefix)

    def set_relay(self, prefix: str, channel: int, state: str, duration_seconds: int | None = None):
        timer = self.pulse_timers.pop((prefix, channel), None)
        if timer:
            timer.cancel()
        if state != self.channels(prefix)[channel]:
            self.note_run(channel, state, now_utc())
        self.channels(prefix)[channel] = state
        if state == "ON" and duration_seconds:
            self.pulse_timers[(prefix, channel)] = self.loop.call_later(
                duration_seconds, self.end_pulse, prefix, channel
            )

    def end_pulse(self, prefix: str, channel: int):
        self.set_relay(prefix, channel, "OFF")
        logger.info(f"Pulse finished: {prefix} channel {channel} is OFF")
        self.send_state(prefix)

    def note_run(self, channel: int, state: str, now: datetime):
        runs = [run for run in self.runs.get(channel, []) if run[1] is None or run[1] > now - timedelta(hours=1)]
        if state == "ON":
            runs.append((now, None))
        elif runs and runs[-1][1] is None:
            runs[-1] = (runs[-1][0], now)
        self.runs[channel] = runs

    def water_runs(self, channel: int) -> list[PumpRun]:
        return [] if self.scenario == "no_water" else self.runs.get(channel, [])

    def channels(self, prefix: str) -> dict[int, str]:
        return self.states.setdefault(prefix, {channel: "OFF" for channel in range(1, 5)})

    def send_ack(self, prefix: str, command: RelayCommandMessage, *, accepted: bool, error_code: str | None = None, message: str | None = None):
        self.client.publish(f"{prefix}/relay/command_ack", json.dumps({
            "schema_version": "1.0",
            "command_id": str(command.command_id),
            "accepted": accepted,
            "relay_channel": command.relay_channel,
            "reported_state": self.channels(prefix)[command.relay_channel],
            "executed_at": now_utc().isoformat(),
            "error_code": error_code,
            "message": message,
        }), qos=1)
        logger.info(f"Relay command {command.command_id}: accepted={accepted} channel={command.relay_channel} state={self.channels(prefix)[command.relay_channel]}")

    def send_state(self, prefix: str):
        self.client.publish(f"{prefix}/relay/state", json.dumps({
            "schema_version": "1.0",
            "station_id": prefix.rsplit("/", 1)[-1],
            "observed_at": now_utc().isoformat(),
            "channels": [
                {"relay_channel": channel, "reported_state": state}
                for channel, state in sorted(self.channels(prefix).items())
            ],
        }), qos=1)

    def heartbeat(self, prefix: str, sequence: int):
        """Snapshot on first sight (boot) and periodically. A silent device sends none."""
        if self.scenario != "no_ack" and (prefix not in self.states or sequence % RELAY_HEARTBEAT_ITERATIONS == 0):
            self.send_state(prefix)


class SimulatedStation:
    """A station with its own password and connection, so it is held to the same permissions as a real board."""

    def __init__(self, station: Device, credential_id: UUID, password: str):
        self.credential_id = credential_id
        self.client = mqtt_client.Client(mqtt_client.CallbackAPIVersion.VERSION2, client_id=str(station.id))
        self.client.username_pw_set(str(station.id), password)
        if MQTT_CA_FILE:
            self.client.tls_set(ca_certs=MQTT_CA_FILE)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)  # the broker learns a new password within seconds
        self.relays = RelaySimulator(self.client, asyncio.get_running_loop(), RELAY_SCENARIO)
        commands = f"durian/{station.tenant_id}/{station.farm_id}/+/{station.device_code}/relay/command"
        self.client.on_connect = lambda client, _userdata, _flags, reason, _properties: (
            client.subscribe(commands, qos=1) if reason == 0 else None
        )
        self.client.on_message = self.relays.on_message
        self.client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
        self.client.loop_start()

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()


async def connect_station(
    db: AsyncSession, station: Device, connected: dict[UUID, SimulatedStation | None]
) -> SimulatedStation | None:
    """None when a person has created a password for this station: then a real board speaks for it."""
    credential = await active_credential(db, station.id)
    current = connected.get(station.id)
    if current and credential and credential.id == current.credential_id:
        return current
    if current:
        current.close()
    if credential is None or credential.issued_by is None:
        await lock_station(db, station.id)
        credential = await active_credential(db, station.id)
    if credential and credential.issued_by:
        if station.id not in connected or current:
            logger.info(f"{station.device_code} has a password for a real board, so it is not simulated")
        connected[station.id] = None
        await db.commit()
        return None
    credential, password = await issue_station_credential(db, station.id, issued_by=None)
    await db.commit()
    connected[station.id] = SimulatedStation(station, credential.id, password)
    return connected[station.id]


async def simulate_iteration(connected: dict[UUID, SimulatedStation | None], sequence: int, soil: DryingSoil):
    now = now_utc()
    hour = thai_hour(now)

    async with SessionLocal() as db:
        real_farms = await farms_with_real_boards(db)
        await leave_farms(db, real_farms)
        # A farm that is no longer in use gets no values, but stays marked as simulated in case it comes back.
        skip_farms = real_farms | set(await db.scalars(select(Farm.id).where(Farm.status != FarmStatus.ACTIVE)))
        await ensure_demo_devices(db, skip_farms)

        stations = (await db.scalars(
            select(Device).where(
                Device.farm_id.not_in(skip_farms),
                Device.kind == DeviceKind.WEATHER_STATION,
                Device.status == DeviceStatus.ACTIVE,
            )
        )).all()

        for station_id in set(connected) - {st.id for st in stations}:  # no longer in use, or in a farm that is skipped
            if board := connected.pop(station_id):
                board.close()

        pumps = await pumps_of_auto_plots(db)
        soil.forget_others(set(await db.scalars(select(Device.id).where(Device.plot_id.in_(pumps)))))

        for st in stations:
            board = await connect_station(db, st, connected)
            if board is None:
                continue
            client, relays = board.client, board.relays
            tenant_id = str(st.tenant_id)
            farm_id = str(st.farm_id)
            plot_id = str(st.plot_id) if st.plot_id else "unassigned"
            station_code = st.device_code

            # 1. Publish Weather Payload
            weather_payload = {
                "schema_version": "2.0",
                "message_id": f"msg_w_{uuid4().hex[:16]}",
                "station_id": station_code,
                "plot_id": plot_id,
                "sequence": sequence,
                "observed_at": now.isoformat(),
                "readings": {
                    **generate_weather_readings(hour),
                    "rain_accumulation": {"value": simulated_rain_total(now), "unit": "mm", "quality": "valid"},
                },
            }
            relays.heartbeat(f"durian/{tenant_id}/{farm_id}/{plot_id}/{station_code}", sequence)
            weather_topic = f"durian/{tenant_id}/{farm_id}/{plot_id}/{station_code}/weather"
            client.publish(weather_topic, json.dumps(weather_payload), qos=1)

            # 2. Publish Device Health Status
            status_payload = {
                "schema_version": "2.0",
                "message_id": f"msg_s_{uuid4().hex[:16]}",
                "station_id": station_code,
                "observed_at": now.isoformat(),
                "battery_pct": round(88.0 + random.uniform(-1.0, 1.0), 1),
                "battery_voltage": 4.15,
                "rssi_dbm": -65 + random.randint(-3, 3),
                "uptime_seconds": sequence * PUBLISH_INTERVAL_SECONDS,
                "firmware_version": st.firmware_version or "2.1.0",
                "status": "ONLINE",
            }
            status_topic = f"durian/{tenant_id}/{farm_id}/{plot_id}/{station_code}/status"
            client.publish(status_topic, json.dumps(status_payload), qos=1)

            # 3. Find Soil Sensors for this farm / station
            sensors = (await db.scalars(
                select(Device).where(
                    Device.farm_id == st.farm_id,
                    Device.kind == DeviceKind.SOIL_SENSOR,
                    Device.status == DeviceStatus.ACTIVE,
                )
            )).all()

            for sensor in sensors:
                sensor_code = sensor.device_code
                sensor_type = sensor.soil_sensor.sensor_type.value if sensor.soil_sensor else "SOIL_7_IN_1"
                sensor_plot_id = str(sensor.plot_id) if sensor.plot_id else plot_id
                moisture = None
                if sensor.plot_id in pumps:
                    pump_station, channel, by_people = pumps[sensor.plot_id]
                    pump = connected.get(pump_station)
                    runs = pump.relays.water_runs(channel) if pump else []
                    moisture = await soil.moisture(db, sensor.id, now, runs, by_people)

                soil_payload = {
                    "schema_version": "2.0",
                    "message_id": f"msg_soil_{uuid4().hex[:16]}",
                    "station_id": station_code,
                    "plot_id": sensor_plot_id,
                    "sensor_id": sensor_code,
                    "sensor_type": sensor_type,
                    "sequence": sequence,
                    "observed_at": now.isoformat(),
                    "readings": generate_soil_readings(hour, moisture),
                }
                soil_topic = f"durian/{tenant_id}/{farm_id}/{plot_id}/{station_code}/soil/{sensor_code}"
                client.publish(soil_topic, json.dumps(soil_payload), qos=1)

        simulated = sum(board is not None for board in connected.values())
        logger.info(f"Published live telemetry for {simulated} station(s) [sequence={sequence}]")


async def main():
    logger.info(f"Simulating stations on MQTT broker {MQTT_HOST}:{MQTT_PORT}")
    connected: dict[UUID, SimulatedStation | None] = {}
    soil = DryingSoil()
    sequence = 1
    while True:
        try:
            await simulate_iteration(connected, sequence, soil)
            sequence += 1
        except Exception as err:
            logger.error(f"Simulator iteration error: {err}")
        await asyncio.sleep(PUBLISH_INTERVAL_SECONDS)


if __name__ == "__main__":
    asyncio.run(main())
