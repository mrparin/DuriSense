from datetime import datetime, timezone
from functools import lru_cache
import math
from uuid import UUID

from sqlalchemy import (
    JSON, BigInteger, Boolean, DateTime, Double, ForeignKey, Index, Integer, String, Text, case, event, text,
)
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


# Readings of these qualities are shown, but never used in a calculation or for an alert.
UNTRUSTED_QUALITIES = ("out_of_bounds", "error", "missing", "suspect")
# The ingestor marks readings of a calibrated sensor "calculated". They are as good as "valid" ones.
NORMAL_QUALITIES = ("valid", "calculated")

SUMMARY_SECONDS = 300
SUMMARY_KEY = ("farm_id", "bucket", "station_id", "sensor_id", "metric_key", "plot_id")


# The four tables below are TimescaleDB hypertables in PostgreSQL: stored in parts of 28 days, the old ones compressed.
# The time is in their primary key because every unique index of a hypertable needs it. Always give a query a time range,
# or it has to open every part: seconds instead of milliseconds. See docs/phase-1/12-timescaledb-trial.md.
class SensorReading(IdMixin, TimestampMixin, Base):
    __tablename__ = "sensor_readings"

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"))
    plot_id: Mapped[UUID | None] = mapped_column(ForeignKey("plots.id", ondelete="SET NULL"), index=True)
    station_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    sensor_id: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), index=True)

    publisher_type: Mapped[str] = mapped_column(String(32))  # WEATHER_STATION, SOIL_SENSOR
    sensor_type: Mapped[str | None] = mapped_column(String(32))  # WEATHER, SOIL_TH, SOIL_7_IN_1
    metric_key: Mapped[str] = mapped_column(String(64))  # air_temperature, soil_moisture, soil_ec, etc.

    raw_value: Mapped[float | None] = mapped_column(Double)
    normalized_value: Mapped[float | None] = mapped_column(Double)
    unit: Mapped[str] = mapped_column(String(32))
    quality: Mapped[str] = mapped_column(String(32), default="valid")  # valid, degraded, suspect, out_of_bounds, missing, error

    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    message_id: Mapped[str | None] = mapped_column(String(64), index=True)

    __table_args__ = (
        Index("ix_readings_farm_time", "farm_id", "observed_at"),
        # What a station measures itself; the soil readings it passes on are found by their sensor.
        Index(
            "ix_readings_weather_metric_time", "tenant_id", "farm_id", "station_id", "metric_key", "observed_at",
            postgresql_where=text("sensor_id IS NULL"), sqlite_where=text("sensor_id IS NULL"),
        ),
        Index("ix_readings_sensor_metric_time", "tenant_id", "farm_id", "sensor_id", "metric_key", "observed_at"),
        Index("ix_readings_plot_time", "tenant_id", "plot_id", "observed_at"),
    )


class ReadingSummary(IdMixin, Base):
    """What one device measured of one metric in five minutes, so that charts and reports need not read every value.

    Filled together with SensorReading, see add_to_summaries below. Change the quality lists above, and the
    stored summaries must be calculated again. Always sum the rows up: a bucket may have more than one.
    """

    __tablename__ = "reading_summaries"

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"))
    station_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    # No foreign keys: clearing one of these on delete could make two rows of a bucket collide.
    plot_id: Mapped[UUID | None]
    sensor_id: Mapped[UUID | None]
    metric_key: Mapped[str] = mapped_column(String(64))
    unit: Mapped[str] = mapped_column(String(32))
    bucket: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # epoch second (UTC) at which the five minutes begin

    readings: Mapped[int] = mapped_column(Integer)
    normal_count: Mapped[int] = mapped_column(Integer)  # readings with a value and a quality in NORMAL_QUALITIES
    # Every value that was sent, whatever its quality.
    value_count: Mapped[int] = mapped_column(Integer)
    value_total: Mapped[float] = mapped_column(Double)
    value_low: Mapped[float | None] = mapped_column(Double)
    value_high: Mapped[float | None] = mapped_column(Double)
    # Only the values that may be used in a calculation.
    used_count: Mapped[int] = mapped_column(Integer)
    used_total: Mapped[float] = mapped_column(Double)
    used_low: Mapped[float | None] = mapped_column(Double)
    used_high: Mapped[float | None] = mapped_column(Double)

    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "uq_reading_summaries_bucket", *SUMMARY_KEY, unique=True, postgresql_nulls_not_distinct=True,
        ),
        Index("ix_reading_summaries_metric", "farm_id", "metric_key", "bucket"),
        # To find out when a device last sent something.
        Index("ix_reading_summaries_station_time", "station_id", "bucket"),
        Index("ix_reading_summaries_sensor_time", "sensor_id", "bucket"),
    )


@lru_cache
def _summary_upsert(dialect: str):
    table = ReadingSummary.__table__
    statement = (postgresql if dialect == "postgresql" else sqlite).insert(table)
    old, new = table.c, statement.excluded
    changes = {name: old[name] + new[name] for name in (
        "readings", "normal_count", "value_count", "value_total", "used_count", "used_total",
    )}
    for name in ("value_low", "used_low", "first_at"):
        changes[name] = case((old[name].is_(None), new[name]), (new[name] < old[name], new[name]), else_=old[name])
    for name in ("value_high", "used_high", "last_at", "last_used_at"):
        changes[name] = case((old[name].is_(None), new[name]), (new[name] > old[name], new[name]), else_=old[name])
    return statement.on_conflict_do_update(index_elements=SUMMARY_KEY, set_=changes)


@event.listens_for(Session, "after_flush")
def add_to_summaries(session: Session, _flush_context) -> None:
    """Runs in the transaction that stores the readings, so readings and summaries never differ."""
    rows = [_summary_of(item) for item in session.new if isinstance(item, SensorReading)]
    if rows:
        connection = session.connection()
        connection.execute(_summary_upsert(connection.dialect.name), rows)


def _summary_of(reading: SensorReading) -> dict:
    at = reading.observed_at
    at = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at.astimezone(timezone.utc)
    second = math.floor(at.timestamp())
    value = reading.normalized_value if reading.normalized_value is not None else reading.raw_value
    used = None if reading.quality in UNTRUSTED_QUALITIES else value
    return {
        "tenant_id": reading.tenant_id,
        "farm_id": reading.farm_id,
        "station_id": reading.station_id,
        "plot_id": reading.plot_id,
        "sensor_id": reading.sensor_id,
        "metric_key": reading.metric_key,
        "unit": reading.unit,
        "bucket": second - second % SUMMARY_SECONDS,
        "readings": 1,
        "normal_count": int(value is not None and reading.quality in NORMAL_QUALITIES),
        "value_count": int(value is not None),
        "value_total": value or 0.0,
        "value_low": value,
        "value_high": value,
        "used_count": int(used is not None),
        "used_total": used or 0.0,
        "used_low": used,
        "used_high": used,
        "first_at": at,
        "last_at": at,
        "last_used_at": None if used is None else at,
    }


class DeviceHealthHistory(IdMixin, TimestampMixin, Base):
    __tablename__ = "device_health_history"

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    station_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)

    battery_pct: Mapped[float | None] = mapped_column(Double)
    battery_voltage: Mapped[float | None] = mapped_column(Double)
    battery_ok: Mapped[bool | None] = mapped_column(Boolean)  # from stations that know no percentage
    rssi_dbm: Mapped[int | None] = mapped_column(Integer)
    uptime_seconds: Mapped[int | None] = mapped_column(Integer)
    firmware_version: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="ONLINE")  # ONLINE, OFFLINE, DEGRADED

    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True, index=True)

    __table_args__ = (
        Index("ix_health_station_time", "tenant_id", "station_id", "recorded_at"),
    )


class RawMqttMessage(IdMixin, TimestampMixin, Base):
    __tablename__ = "raw_mqtt_messages"

    tenant_id: Mapped[UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="SET NULL"), index=True)
    station_id: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), index=True)

    topic: Mapped[str] = mapped_column(String(256), index=True)
    message_id: Mapped[str | None] = mapped_column(String(64), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    validation_status: Mapped[str] = mapped_column(String(32), index=True)  # VALID, QUARANTINED, DUPLICATE
    quarantine_reason: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True, index=True)

    __table_args__ = (
        Index("ix_raw_mqtt_status_time", "validation_status", "received_at"),
    )
