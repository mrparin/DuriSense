import enum
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Enum, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin


class FarmStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class FarmRole(str, enum.Enum):
    OWNER = "OWNER"
    MANAGER = "MANAGER"
    MEMBER = "MEMBER"
    TECHNICIAN = "TECHNICIAN"


class DeviceKind(str, enum.Enum):
    WEATHER_STATION = "WEATHER_STATION"
    SOIL_SENSOR = "SOIL_SENSOR"


class DeviceStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    DECOMMISSIONED = "DECOMMISSIONED"


class SoilSensorType(str, enum.Enum):
    SOIL_TH = "SOIL_TH"
    SOIL_7_IN_1 = "SOIL_7_IN_1"


class GrowthStage(str, enum.Enum):
    BRANCH = "BRANCH"
    FLOWER_INDUCTION = "FLOWER_INDUCTION"  # water is held back on purpose (กักโศก)
    FIRST_WATERING = "FIRST_WATERING"  # watering starts again, to bring out the flower buds (ชักนำตาดอก)
    FLOWERING = "FLOWERING"
    FRUIT_SET = "FRUIT_SET"
    YOUNG_FRUIT = "YOUNG_FRUIT"
    FRUIT_GROWTH = "FRUIT_GROWTH"
    RIPENING = "RIPENING"


class Farm(IdMixin, TimestampMixin, Base):
    __tablename__ = "farms"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Bangkok")
    province: Mapped[str | None] = mapped_column(String(100))
    district: Mapped[str | None] = mapped_column(String(100))
    subdistrict: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[FarmStatus] = mapped_column(Enum(FarmStatus, native_enum=False), default=FarmStatus.ACTIVE, index=True)
    # What its people are told of from the forecast, see weather/warnings.py.
    warn_heavy_rain: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    warn_strong_wind: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    warn_dry_spell: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    plots: Mapped[list["Plot"]] = relationship(back_populates="farm", lazy="selectin")


class FarmMembership(IdMixin, TimestampMixin, Base):
    __tablename__ = "farm_memberships"
    __table_args__ = (UniqueConstraint("farm_id", "user_id"),)

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[FarmRole] = mapped_column(Enum(FarmRole, native_enum=False), default=FarmRole.MEMBER)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Plot(IdMixin, TimestampMixin, Base):
    __tablename__ = "plots"
    __table_args__ = (
        UniqueConstraint("farm_id", "name"),
        CheckConstraint("area_rai IS NULL OR area_rai >= 0", name="area_rai_nonnegative"),
        CheckConstraint("water_below_pct IS NULL OR (water_below_pct >= 5 AND water_below_pct < 60)", name="water_below_range"),
        CheckConstraint("canopy_width_m IS NULL OR (canopy_width_m >= 0.5 AND canopy_width_m <= 30)", name="canopy_width_m_range"),
        CheckConstraint("emitters_per_tree IS NULL OR (emitters_per_tree >= 1 AND emitters_per_tree <= 50)", name="emitters_per_tree_range"),
        CheckConstraint("emitter_lph IS NULL OR (emitter_lph >= 1 AND emitter_lph <= 5000)", name="emitter_lph_range"),
        CheckConstraint("watering_minutes IS NULL OR (watering_minutes >= 1 AND watering_minutes <= 1440)", name="watering_minutes_range"),
        CheckConstraint("watering_every_days IS NULL OR (watering_every_days >= 1 AND watering_every_days <= 30)", name="watering_every_days_range"),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    area_rai: Mapped[float | None] = mapped_column(Float)
    crop_variety: Mapped[str | None] = mapped_column(String(120))
    # Soil moisture (%) below which this plot should be watered. Empty means the default, see telemetry/forecast.py.
    water_below_pct: Mapped[float | None] = mapped_column(Float)
    # What it takes to tell how long one watering lasts and should take, see telemetry/watering.py.
    canopy_width_m: Mapped[float | None] = mapped_column(Float)
    emitters_per_tree: Mapped[int | None] = mapped_column(Integer)
    emitter_lph: Mapped[float | None] = mapped_column(Float)
    watering_minutes: Mapped[int | None] = mapped_column(Integer)
    watering_every_days: Mapped[int | None] = mapped_column(Integer)
    growth_stage: Mapped[GrowthStage | None] = mapped_column(Enum(GrowthStage, native_enum=False, length=24))
    growth_stage_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    farm: Mapped[Farm] = relationship(back_populates="plots")


class Device(IdMixin, TimestampMixin, Base):
    __tablename__ = "devices"
    __table_args__ = (UniqueConstraint("tenant_id", "device_code"),)

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    plot_id: Mapped[UUID | None] = mapped_column(ForeignKey("plots.id", ondelete="SET NULL"), index=True)
    device_code: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[DeviceKind] = mapped_column(Enum(DeviceKind, native_enum=False), index=True)
    status: Mapped[DeviceStatus] = mapped_column(Enum(DeviceStatus, native_enum=False), default=DeviceStatus.ACTIVE, index=True)
    firmware_version: Mapped[str | None] = mapped_column(String(100))
    # Nothing has ever filled this column. When a device was last heard is in telemetry.queries.last_heard_times.
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    weather_station: Mapped["WeatherStation | None"] = relationship(back_populates="device", lazy="joined", uselist=False)
    soil_sensor: Mapped["SoilSensor | None"] = relationship(back_populates="device", lazy="joined", uselist=False)


class WeatherStation(Base):
    __tablename__ = "weather_stations"
    __table_args__ = (
        CheckConstraint("max_soil_sensors IS NULL OR (max_soil_sensors >= 1 AND max_soil_sensors <= 247)", name="max_soil_sensors_range"),
    )

    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str | None] = mapped_column(String(120))
    serial_number: Mapped[str | None] = mapped_column(String(120))
    # How many soil sensors this board can read. Empty: not known, so not limited.
    max_soil_sensors: Mapped[int | None] = mapped_column(Integer)

    device: Mapped[Device] = relationship(back_populates="weather_station")


class SoilSensor(Base):
    __tablename__ = "soil_sensors"
    __table_args__ = (CheckConstraint("modbus_address IS NULL OR (modbus_address >= 1 AND modbus_address <= 247)", name="modbus_address_range"),)

    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    sensor_type: Mapped[SoilSensorType] = mapped_column(Enum(SoilSensorType, native_enum=False))
    modbus_address: Mapped[int | None] = mapped_column(Integer)

    device: Mapped[Device] = relationship(back_populates="soil_sensor")


class SensorAssignment(IdMixin, Base):
    __tablename__ = "sensor_assignments"
    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_time_order"),
        Index("ix_sensor_assignments_lookup", "sensor_id", "valid_from", "valid_to"),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    plot_id: Mapped[UUID] = mapped_column(ForeignKey("plots.id", ondelete="RESTRICT"), index=True)
    sensor_id: Mapped[UUID] = mapped_column(ForeignKey("soil_sensors.device_id", ondelete="RESTRICT"), index=True)
    station_id: Mapped[UUID] = mapped_column(ForeignKey("weather_stations.device_id", ondelete="RESTRICT"), index=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    installation_depth_cm: Mapped[float | None] = mapped_column(Float)
    installed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    note: Mapped[str | None] = mapped_column(Text)


class DeviceCredential(IdMixin, Base):
    __tablename__ = "device_credentials"

    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    secret_hash: Mapped[str] = mapped_column(String(255), unique=True)
    # Empty when the simulator made the password for itself, so a person's password always means a real board.
    issued_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class DecommissionRecord(IdMixin, Base):
    __tablename__ = "decommission_records"

    device_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="RESTRICT"), index=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class CalibratedMetric(str, enum.Enum):
    SOIL_MOISTURE = "soil_moisture"
    SOIL_EC = "soil_ec"
    SOIL_PH = "soil_ph"


class CalibrationRecord(IdMixin, Base):
    __tablename__ = "calibration_records"

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    sensor_id: Mapped[UUID] = mapped_column(ForeignKey("soil_sensors.device_id", ondelete="RESTRICT"), index=True)
    operator_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    calibrated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Empty on records from before each value had its own: those count for all of them.
    metric_key: Mapped[str | None] = mapped_column(String(32))
    formula_type: Mapped[str | None] = mapped_column(String(50), default="LINEAR")
    offset_value: Mapped[float | None] = mapped_column(Float, default=0.0)
    scale_factor: Mapped[float | None] = mapped_column(Float, default=1.0)
    temperature_compensation: Mapped[bool] = mapped_column(Boolean, default=False)
    next_due_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)

    @property
    def metric_keys(self) -> tuple[str, ...]:
        return (self.metric_key,) if self.metric_key else tuple(metric.value for metric in CalibratedMetric)

    @property
    def formula(self) -> tuple[float, float]:
        """(scale, offset) of scale x raw + offset."""
        return (
            1.0 if self.scale_factor is None else self.scale_factor,
            0.0 if self.offset_value is None else self.offset_value,
        )

