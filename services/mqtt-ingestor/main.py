import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import os
import sys
from uuid import UUID

import asyncpg
from paho.mqtt import client as mqtt_client
from pydantic import ValidationError
from sqlalchemy import desc, select
from sqlalchemy.exc import DBAPIError, TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Ensure identity models are loaded in SQLAlchemy metadata
from app.domains.identity import models as identity_models  # noqa: F401
from app.domains.registry import models as registry_models  # noqa: F401
from app.domains.telemetry import models as telemetry_models  # noqa: F401
from app.core.config import get_settings
from app.core.mqtt import broker_login, broker_tls
from app.domains.alerts.service import UNTRUSTED_QUALITIES, evaluate_readings
from app.domains.operations.relay_dispatch import send_issued_command
from app.domains.operations.relay_reports import apply_relay_ack, apply_relay_state, expire_pending_commands
from app.domains.operations.relay_schedules import find_due_schedules, report_last_runs, start_due_schedule
from app.domains.operations.relay_stops import report_unconfirmed_stops
from app.domains.telemetry.service import check_farm_offline_devices, farms_with_offline_rules
from app.domains.telemetry.auto_watering import follow_runs
from app.domains.telemetry.battery_alerts import report_battery
from app.domains.telemetry.watering_alerts import farms_to_advise, report_watering
from packages.contracts.relay import RelayAckPayload, RelayStatePayload

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("durisense-ingestor")

# Database setup
DATABASE_URL = os.environ.get("DURISENSE_DATABASE_URL", "postgresql+asyncpg://durisense:change-me@db:5432/durisense")
MQTT_TOPIC_ROOT = os.environ.get("DURISENSE_MQTT_TOPIC", "durian/#")

MAINTENANCE_INTERVAL_SECONDS = 30
SCHEDULE_INTERVAL_SECONDS = 10
WATERING_INTERVAL_SECONDS = 15 * 60
DATABASE_RETRY_SECONDS = 3
# Errors that pass by themselves: no connection, no room (connections, disk, memory), a restart, a deadlock.
DATABASE_AWAY = (
    OSError,
    PoolTimeoutError,
    asyncpg.PostgresConnectionError,
    asyncpg.InsufficientResourcesError,
    asyncpg.OperatorInterventionError,
    asyncpg.TransactionRollbackError,
)

engine = create_async_engine(DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

# Messages are handled one by one in arrival order (asyncio.Lock is FIFO): the broker can deliver one twice, and an older
# relay report must not replace a newer one. Relay reports have their own line, so that they need not wait for readings.
readings_lock = asyncio.Lock()
relay_lock = asyncio.Lock()
# Two evaluations of one breach must not both open an alert.
alert_lock = asyncio.Lock()

# Since when messages reach us directly. One that was sent before has waited at the broker.
connected_since: datetime | None = None

# Metric limits
METRIC_RANGE_LIMITS = {
    "air_temperature": (-10.0, 60.0, "degC"),
    "air_relative_humidity": (0.0, 100.0, "%RH"),
    "wind_speed_avg_5m": (0.0, 60.0, "m/s"),
    "wind_gust": (0.0, 90.0, "m/s"),
    "wind_direction_deg": (0.0, 360.0, "degree"),
    "illuminance": (0.0, 200000.0, "lux"),
    "uv_index": (0.0, 25.0, "index"),
    "solar_radiation": (0.0, 1500.0, "W/m2"),
    # The running total of a gauge since it was new, not the rain of one day.
    "rain_accumulation": (0.0, 100000.0, "mm"),
    "soil_temperature": (-10.0, 60.0, "degC"),
    "soil_moisture": (0.0, 100.0, "%"),
    "soil_ec": (0.0, 20000.0, "uS/cm"),
    "soil_ph": (0.0, 14.0, "pH"),
    "soil_n": (0.0, 2000.0, "mg/kg"),
    "soil_p": (0.0, 2000.0, "mg/kg"),
    "soil_k": (0.0, 2000.0, "mg/kg"),
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(dt_str: str | None) -> datetime:
    if not dt_str:
        return now_utc()
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except Exception:
        return now_utc()


def parse_uuid(value: str | None) -> UUID | None:
    try:
        return UUID(str(value))
    except ValueError:
        return None


async def find_device(db: AsyncSession, tenant_id: UUID | None, code: str, kind):
    """Look a device up by code or id. Codes are only unique within a tenant."""
    from app.domains.registry.models import Device

    if tenant_id is None or not code:
        return None
    device_id = parse_uuid(code)
    matches = Device.device_code == code
    if device_id is not None:
        matches = matches | (Device.id == device_id)
    return await db.scalar(select(Device).where(Device.tenant_id == tenant_id, matches, Device.kind == kind))


def reported_at(device_time: datetime | None, received_at: datetime) -> datetime:
    """When a relay was in the reported state. The device's own clock counts only for a report that has waited."""
    if device_time is None or connected_since is None:
        return received_at
    device_time = device_time if device_time.tzinfo else device_time.replace(tzinfo=timezone.utc)
    # A clock that was never set starts in 1970.
    waited = connected_since - timedelta(days=30) < device_time < connected_since
    return device_time if waited else received_at


async def process_relay_report(topic: str, payload: dict, received_at: datetime):
    """Apply `relay/command_ack` and `relay/state` messages from a station."""
    from app.domains.registry.models import DeviceKind
    from app.domains.telemetry.models import RawMqttMessage

    _, tenant_part, farm_part, _, station_code, _, report_type = topic.strip("/").split("/")
    async with SessionLocal() as db:
        station = await find_device(db, parse_uuid(tenant_part), station_code, DeviceKind.WEATHER_STATION)
        if station is not None and station.farm_id != parse_uuid(farm_part):
            station = None
        rejection = None
        if station is None:
            rejection = f"Weather Station '{station_code}' not found in registry"
        else:
            try:
                if report_type == "command_ack":
                    ack = RelayAckPayload.model_validate(payload)
                    rejection = await apply_relay_ack(
                        db,
                        station_id=station.id,
                        command_id=ack.command_id,
                        relay_channel=ack.relay_channel,
                        accepted=ack.accepted,
                        reported_state=ack.reported_state,
                        error_code=ack.error_code,
                        message=ack.message,
                        received_at=reported_at(ack.executed_at, received_at),
                    )
                else:
                    snapshot = RelayStatePayload.model_validate(payload)
                    if snapshot.station_id != station.device_code:
                        rejection = f"station_id '{snapshot.station_id}' does not match the topic"
                    else:
                        await apply_relay_state(
                            db,
                            station_id=station.id,
                            states={item.relay_channel: item.reported_state for item in snapshot.channels},
                            received_at=reported_at(snapshot.observed_at, received_at),
                        )
            except ValidationError as exc:
                rejection = f"Invalid relay payload: {exc.errors(include_url=False, include_input=False)}"
        if rejection:
            logger.warning(f"Quarantined relay report on {topic}: {rejection}")
        db.add(RawMqttMessage(
            tenant_id=station.tenant_id if station else None,
            station_id=station.id if station else None,
            topic=topic,
            message_id=None,
            payload=payload,
            validation_status="QUARANTINED" if rejection else "VALID",
            quarantine_reason=rejection,
            received_at=received_at,
        ))
        await db.commit()


async def evaluate_alerts(db: AsyncSession, **reading_context):
    """Run alert rules after telemetry is committed, so a failure here never loses readings."""
    try:
        async with alert_lock:
            events = await evaluate_readings(db, **reading_context)
        for event in events:
            logger.info(f"Alert {event.state.value}: {event.title} (value={event.triggered_value})")
    except Exception:
        await db.rollback()
        logger.exception("Alert evaluation failed")


async def watch_battery(db: AsyncSession, station, report):
    """After the report is committed, so a failure here never loses it."""
    try:
        async with alert_lock:
            event = await report_battery(db, station, report, now_utc())
            await db.commit()
        if event:
            logger.warning(f"Alert {event.state.value}: {event.title}")
    except Exception:
        await db.rollback()
        logger.exception("Battery check failed")


async def process_mqtt_message(topic: str, payload_raw: bytes, received_at: datetime | None = None):
    received_at = received_at or now_utc()
    try:
        payload_str = payload_raw.decode("utf-8")
        payload = json.loads(payload_str)
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
    except Exception as exc:
        logger.warning(f"Failed to parse JSON payload on {topic}: {exc}")
        async with SessionLocal() as db:
            from app.domains.telemetry.models import RawMqttMessage
            db.add(RawMqttMessage(
                topic=topic,
                payload={"raw": payload_raw.decode("utf-8", errors="replace")},
                validation_status="QUARANTINED",
                quarantine_reason=f"Invalid JSON: {exc}",
                received_at=received_at,
            ))
            await db.commit()
        return

    # Topic convention: durian/{tenant_id}/{farm_id}/{plot_id}/{station_code}/{type}[/{sensor_code}]
    parts = topic.strip("/").split("/")
    if len(parts) < 5 or parts[0] != "durian":
        logger.debug(f"Ignored non-durian topic: {topic}")
        return

    msg_type = parts[5] if len(parts) >= 6 else parts[-1]
    if msg_type == "relay":
        if len(parts) == 7 and parts[6] in ("command_ack", "state"):
            await process_relay_report(topic, payload, received_at)
        return  # relay/command is our own outgoing message
    message_id = payload.get("message_id")
    # The broker lets a station write only under its own code, so the topic says who sent this.
    station_code = parts[4]

    async with SessionLocal() as db:
        from app.domains.registry.models import CalibrationRecord, DeviceKind, SensorAssignment
        from app.domains.telemetry.models import DeviceHealthHistory, RawMqttMessage, SensorReading

        # A message that is sent again has the same time as well. With the time, only one part of the table is searched.
        observed_at = parse_datetime(payload.get("observed_at"))
        if message_id:
            same_time = (
                SensorReading.observed_at == observed_at if payload.get("observed_at")
                else SensorReading.observed_at > received_at - timedelta(days=1)
            )
            dup = await db.scalar(
                select(SensorReading.id).where(SensorReading.message_id == message_id, same_time).limit(1)
            )
            if dup:
                logger.info(f"Duplicate message_id {message_id} on {topic} ignored.")
                return

        # Find Weather Station
        station = await find_device(db, parse_uuid(parts[1]), station_code, DeviceKind.WEATHER_STATION)
        if station is not None and station.farm_id != parse_uuid(parts[2]):
            station = None
        quarantine_reason = None
        if station is None:
            quarantine_reason = f"Weather Station '{station_code}' not found in registry"
        elif payload.get("station_id") not in (None, station_code):
            quarantine_reason = f"station_id '{payload['station_id']}' does not match the topic"
        if quarantine_reason:
            logger.warning(quarantine_reason)
            db.add(RawMqttMessage(
                tenant_id=station.tenant_id if station else None,
                station_id=station.id if station else None,
                topic=topic,
                message_id=message_id,
                payload=payload,
                validation_status="QUARANTINED",
                quarantine_reason=quarantine_reason,
                received_at=received_at,
            ))
            await db.commit()
            return

        tenant_id = station.tenant_id
        farm_id = station.farm_id
        plot_id = station.plot_id

        # Process Status Payload
        if msg_type == "status":
            battery_pct = payload.get("battery_pct")
            battery_voltage = payload.get("battery_voltage")
            battery_ok = payload.get("battery_ok")  # true, false, 1 or 0
            rssi_dbm = payload.get("rssi_dbm")
            uptime_seconds = payload.get("uptime_seconds")
            firmware_version = payload.get("firmware_version")
            status_val = payload.get("status", "ONLINE")

            report = DeviceHealthHistory(
                tenant_id=tenant_id,
                station_id=station.id,
                battery_pct=battery_pct,
                battery_voltage=battery_voltage,
                battery_ok=None if battery_ok is None else bool(battery_ok),
                rssi_dbm=rssi_dbm,
                uptime_seconds=uptime_seconds,
                firmware_version=firmware_version,
                status=status_val,
                recorded_at=observed_at,
            )
            db.add(report)
            db.add(RawMqttMessage(
                tenant_id=tenant_id,
                station_id=station.id,
                topic=topic,
                message_id=message_id,
                payload=payload,
                validation_status="VALID",
                quarantine_reason=None,
                received_at=received_at,
            ))
            await db.commit()
            logger.info(f"Recorded health status for {station.display_name} ({status_val})")
            await watch_battery(db, station, report)
            return

        # Process Weather Readings
        if msg_type == "weather":
            readings_dict = payload.get("readings", {})
            alert_values: dict[str, float] = {}
            for key, item in readings_dict.items():
                if isinstance(item, dict):
                    raw_val = item.get("value")
                    unit_val = item.get("unit", "")
                    quality_val = item.get("quality", "valid")
                else:
                    raw_val = float(item) if item is not None else None
                    unit_val = METRIC_RANGE_LIMITS.get(key, (0, 0, ""))[2]
                    quality_val = "valid"

                # Check range limits
                if raw_val is not None and key in METRIC_RANGE_LIMITS:
                    min_v, max_v, default_u = METRIC_RANGE_LIMITS[key]
                    if not (min_v <= raw_val <= max_v):
                        quality_val = "out_of_bounds"
                    if not unit_val:
                        unit_val = default_u

                if raw_val is not None and quality_val not in UNTRUSTED_QUALITIES:
                    alert_values[key] = raw_val

                db.add(SensorReading(
                    tenant_id=tenant_id,
                    farm_id=farm_id,
                    plot_id=plot_id,
                    station_id=station.id,
                    sensor_id=None,
                    publisher_type="WEATHER_STATION",
                    sensor_type="WEATHER",
                    metric_key=key,
                    raw_value=raw_val,
                    normalized_value=raw_val,
                    unit=unit_val,
                    quality=quality_val,
                    observed_at=observed_at,
                    received_at=received_at,
                    message_id=message_id,
                ))

            db.add(RawMqttMessage(
                tenant_id=tenant_id,
                station_id=station.id,
                topic=topic,
                message_id=message_id,
                payload=payload,
                validation_status="VALID",
                quarantine_reason=None,
                received_at=received_at,
            ))
            await db.commit()
            logger.info(f"Ingested {len(readings_dict)} weather metrics for {station.display_name}")
            await evaluate_alerts(
                db, station=station, source=station, plot_id=plot_id, readings=alert_values, observed_at=observed_at
            )
            return

        # Process Soil Sensor Readings
        if msg_type == "soil" or len(parts) >= 7 and parts[5] == "soil":
            sensor_code = payload.get("sensor_id") or (parts[6] if len(parts) >= 7 else None)
            sensor = await find_device(db, tenant_id, sensor_code, DeviceKind.SOIL_SENSOR)
            if sensor is not None and sensor.farm_id != farm_id:
                sensor = None

            if not sensor:
                quarantine_reason = f"Soil Sensor '{sensor_code}' not found in registry"
                logger.warning(quarantine_reason)
                db.add(RawMqttMessage(
                    tenant_id=tenant_id,
                    station_id=station.id,
                    topic=topic,
                    message_id=message_id,
                    payload=payload,
                    validation_status="QUARANTINED",
                    quarantine_reason=quarantine_reason,
                    received_at=received_at,
                ))
                await db.commit()
                return

            # Check active sensor assignment at observed_at
            assignment = await db.scalar(
                select(SensorAssignment).where(
                    SensorAssignment.sensor_id == sensor.id,
                    SensorAssignment.valid_from <= observed_at,
                    (SensorAssignment.valid_to.is_(None) | (SensorAssignment.valid_to >= observed_at)),
                ).order_by(desc(SensorAssignment.valid_from)).limit(1)
            )

            sensor_plot_id = assignment.plot_id if assignment else (sensor.plot_id or plot_id)

            # The latest formula of each value: a pH liquid says nothing about EC or moisture.
            formulas: dict[str, tuple[float, float]] = {}
            for record in await db.scalars(
                select(CalibrationRecord).where(
                    CalibrationRecord.sensor_id == sensor.id,
                    CalibrationRecord.calibrated_at <= observed_at,
                ).order_by(CalibrationRecord.calibrated_at)
            ):
                formulas.update(dict.fromkeys(record.metric_keys, record.formula))

            readings_dict = payload.get("readings", {})
            alert_values: dict[str, float] = {}
            for key, item in readings_dict.items():
                if isinstance(item, dict):
                    raw_val = item.get("value")
                    unit_val = item.get("unit", "")
                    quality_val = item.get("quality", "valid")
                else:
                    raw_val = float(item) if item is not None else None
                    unit_val = METRIC_RANGE_LIMITS.get(key, (0, 0, ""))[2]
                    quality_val = "valid"

                # Calculate normalized value using calibration formula y = ax + b
                norm_val = None
                if raw_val is not None:
                    scale_a, offset_b = formulas.get(key, (1.0, 0.0))
                    if (scale_a, offset_b) != (1.0, 0.0):
                        norm_val = round((scale_a * raw_val) + offset_b, 2)
                        quality_val = "calculated"
                    else:
                        norm_val = raw_val

                    # Range validation
                    if key in METRIC_RANGE_LIMITS:
                        min_v, max_v, default_u = METRIC_RANGE_LIMITS[key]
                        if not (min_v <= norm_val <= max_v):
                            quality_val = "out_of_bounds"
                        if not unit_val:
                            unit_val = default_u

                if norm_val is not None and quality_val not in UNTRUSTED_QUALITIES:
                    alert_values[key] = norm_val

                db.add(SensorReading(
                    tenant_id=tenant_id,
                    farm_id=farm_id,
                    plot_id=sensor_plot_id,
                    station_id=station.id,
                    sensor_id=sensor.id,
                    publisher_type="SOIL_SENSOR",
                    sensor_type=sensor.soil_sensor.sensor_type if sensor.soil_sensor else "SOIL_7_IN_1",
                    metric_key=key,
                    raw_value=raw_val,
                    normalized_value=norm_val,
                    unit=unit_val,
                    quality=quality_val,
                    observed_at=observed_at,
                    received_at=received_at,
                    message_id=message_id,
                ))

            db.add(RawMqttMessage(
                tenant_id=tenant_id,
                station_id=station.id,
                topic=topic,
                message_id=message_id,
                payload=payload,
                validation_status="VALID",
                quarantine_reason=None,
                received_at=received_at,
            ))
            await db.commit()
            logger.info(f"Ingested {len(readings_dict)} soil metrics for {sensor.display_name} (calibration (scale, offset): {formulas or 'none'})")
            await evaluate_alerts(
                db, station=station, source=sensor, plot_id=sensor_plot_id, readings=alert_values, observed_at=observed_at
            )


def database_is_away(exc: Exception) -> bool:
    if isinstance(exc, DBAPIError):
        # SQLAlchemy wraps the error of asyncpg twice.
        return exc.connection_invalidated or isinstance(exc.orig and exc.orig.__cause__, DATABASE_AWAY)
    return isinstance(exc, DATABASE_AWAY)


async def handle_message(topic: str, payload: bytes):
    """Returns when the message is dealt with. The broker keeps it until then."""
    received_at = now_utc()
    async with relay_lock if "/relay/" in topic else readings_lock:
        while True:
            try:
                return await process_mqtt_message(topic, payload, received_at)
            except Exception as exc:
                if not database_is_away(exc):
                    # Trying again would not help, and would hold up all messages behind this one.
                    logger.exception(f"Failed to process message on {topic}")
                    return
                logger.warning(f"The database is away, messages wait: {type(exc).__name__}")
            await asyncio.sleep(DATABASE_RETRY_SECONDS)


async def run_maintenance_once(monitoring_since: datetime):
    """Detect what no incoming message can report: missing ACKs and silent stations."""
    async with relay_lock, SessionLocal() as db:
        expired = await expire_pending_commands(db, now_utc())
        await db.commit()
    if expired:
        logger.warning(f"{expired} relay command(s) timed out without an ACK")

    async with alert_lock, SessionLocal() as db:
        for farm_id in await farms_with_offline_rules(db):
            result = await check_farm_offline_devices(db, farm_id, monitoring_since=monitoring_since)
            if result.alerts_triggered:
                logger.warning(f"Farm {farm_id}: {result.alerts_triggered} station(s) went offline")


async def run_maintenance():
    monitoring_since = now_utc()
    while True:
        await asyncio.sleep(MAINTENANCE_INTERVAL_SECONDS)
        try:
            await run_maintenance_once(monitoring_since)
        except Exception:
            logger.exception("Maintenance run failed")


async def run_schedules_once():
    """Switch on every relay whose planned time has come. The device switches it off by itself."""
    async with SessionLocal() as db:
        due = await find_due_schedules(db, now_utc())
    for schedule_id, channel_id in due:
        # One session each: a schedule that fails must not hold back the others.
        try:
            async with SessionLocal() as db:
                issued = await start_due_schedule(db, schedule_id, channel_id, now_utc())
                await db.commit()
                if issued:
                    sent = await send_issued_command(db, issued)
                    logger.info(f"Schedule {schedule_id}: relay command {'sent' if sent else 'could not be sent'}")
        except Exception:
            logger.exception(f"Schedule {schedule_id} failed to start")

    # One transaction each: a problem with starts must not hide a pump that stays on.
    for report in (report_last_runs, report_unconfirmed_stops, follow_runs):
        try:
            async with SessionLocal() as db:
                events = await report(db, now_utc())
                await db.commit()
        except Exception:
            logger.exception(f"{report.__name__} failed")
            continue
        for event in events:
            logger.warning(f"Alert {event.state.value}: {event.title}")


async def run_schedules():
    while True:
        try:
            await run_schedules_once()
        except Exception:
            logger.exception("Schedule run failed")
        await asyncio.sleep(SCHEDULE_INTERVAL_SECONDS)


async def run_watering_once():
    """Tell people which plots need water, and order the pumps of the simulated plots that the system waters."""
    async with SessionLocal() as db:
        farm_ids = await farms_to_advise(db)
    for farm_id in farm_ids:
        # One session each: trouble with one farm must not keep the advice from the others.
        try:
            async with SessionLocal() as db:
                result = await report_watering(db, farm_id, now_utc())
                await db.commit()
                for event in result.alerts:
                    logger.info(f"Farm {farm_id}: watering notice {event.watering_notice} {event.state.value}")
                for issued in result.orders:
                    sent = await send_issued_command(db, issued)
                    logger.info(f"Farm {farm_id}: automatic watering {'sent' if sent else 'could not be sent'}")
        except Exception:
            logger.exception(f"Farm {farm_id}: watering advice failed")


async def run_watering():
    while True:
        try:
            await run_watering_once()
        except Exception:
            logger.exception("Watering run failed")
        await asyncio.sleep(WATERING_INTERVAL_SECONDS)


class MqttIngestorWorker:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.settings = get_settings()
        self.broker = f"{self.settings.mqtt_host}:{self.settings.mqtt_port}"
        # The broker keeps messages for this client id while the ingestor is away (clean_session), and until each is
        # stored (manual_ack). A station takes the broker's word for it and does not send again.
        self.client = mqtt_client.Client(
            mqtt_client.CallbackAPIVersion.VERSION2,
            client_id="durisense_ingestor_worker",
            clean_session=False,
            manual_ack=True,
        )
        if login := broker_login(self.settings):
            self.client.username_pw_set(**login)
        if tls := broker_tls(self.settings):
            self.client.tls_set(**tls)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.on_disconnect = self.on_disconnect

    def on_connect(self, client, userdata, flags, reason_code, properties=None):
        global connected_since
        if reason_code == 0:
            connected_since = now_utc()
            logger.info(f"Connected to Mosquitto Broker at {self.broker}")
            client.subscribe(MQTT_TOPIC_ROOT, qos=1)
            logger.info(f"Subscribed to topic pattern: {MQTT_TOPIC_ROOT}")
        else:
            logger.error(f"Failed to connect to MQTT broker: reason_code={reason_code}")

    def on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        logger.warning(f"Disconnected from MQTT broker: reason_code={reason_code}")

    def on_message(self, client, userdata, message):
        handled = asyncio.run_coroutine_threadsafe(handle_message(message.topic, message.payload), self.loop)

        def confirm(future):
            if not future.cancelled() and future.exception() is None:
                client.ack(message.mid, message.qos)

        handled.add_done_callback(confirm)

    def start(self):
        while True:
            try:
                logger.info(f"Connecting to MQTT broker at {self.broker}...")
                self.client.connect(self.settings.mqtt_host, self.settings.mqtt_port, keepalive=60)
                self.client.loop_start()
                break
            except Exception as e:
                logger.warning(f"MQTT connect retry in 3s: {e}")
                import time
                time.sleep(3)


async def main():
    loop = asyncio.get_running_loop()
    worker = MqttIngestorWorker(loop)
    worker.start()
    logger.info("MQTT Ingestion Service is running...")
    await asyncio.gather(run_maintenance(), run_schedules(), run_watering())


if __name__ == "__main__":
    asyncio.run(main())
