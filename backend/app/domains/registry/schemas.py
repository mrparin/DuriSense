from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.domains.registry.models import CalibratedMetric, DeviceKind, DeviceStatus, FarmRole, FarmStatus, GrowthStage, SoilSensorType


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class FarmCreate(BaseModel):
    tenant_id: UUID
    name: str = Field(min_length=2, max_length=200)
    timezone: str = Field(default="Asia/Bangkok", max_length=64)
    province: str | None = Field(default=None, max_length=100)
    district: str | None = Field(default=None, max_length=100)
    subdistrict: str | None = Field(default=None, max_length=100)


class FarmUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)
    province: str | None = Field(default=None, max_length=100)
    district: str | None = Field(default=None, max_length=100)
    subdistrict: str | None = Field(default=None, max_length=100)


class FarmResponse(ORMModel):
    id: UUID
    tenant_id: UUID
    name: str
    timezone: str
    province: str | None
    district: str | None
    subdistrict: str | None
    status: FarmStatus
    membership_role: FarmRole
    # The simulator speaks for its stations, so none of the values come from an orchard.
    simulated: bool = False
    created_at: datetime


class FarmMembershipCreate(BaseModel):
    email: EmailStr
    role: FarmRole


class FarmMembershipUpdate(BaseModel):
    role: FarmRole


class FarmMembershipResponse(BaseModel):
    id: UUID
    farm_id: UUID
    user_id: UUID
    email: EmailStr
    full_name: str
    role: FarmRole
    active: bool
    created_at: datetime


class PlotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    area_rai: float | None = Field(default=None, ge=0)
    crop_variety: str | None = Field(default=None, max_length=120)
    water_below_pct: float | None = Field(default=None, ge=5, lt=60)
    canopy_width_m: float | None = Field(default=None, ge=0.5, le=30)
    emitters_per_tree: int | None = Field(default=None, ge=1, le=50)
    emitter_lph: float | None = Field(default=None, ge=1, le=5000)
    watering_minutes: int | None = Field(default=None, ge=1, le=1440)
    watering_every_days: int | None = Field(default=None, ge=1, le=30)
    growth_stage: GrowthStage | None = None
    notes: str | None = Field(default=None, max_length=2000)


class PlotUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    area_rai: float | None = Field(default=None, ge=0)
    crop_variety: str | None = Field(default=None, max_length=120)
    water_below_pct: float | None = Field(default=None, ge=5, lt=60)
    canopy_width_m: float | None = Field(default=None, ge=0.5, le=30)
    emitters_per_tree: int | None = Field(default=None, ge=1, le=50)
    emitter_lph: float | None = Field(default=None, ge=1, le=5000)
    watering_minutes: int | None = Field(default=None, ge=1, le=1440)
    watering_every_days: int | None = Field(default=None, ge=1, le=30)
    growth_stage: GrowthStage | None = None
    # Only to take a change of the stage back: the days of the old stage go on from where they were.
    growth_stage_since: AwareDatetime | None = None
    notes: str | None = Field(default=None, max_length=2000)


class PlotResponse(ORMModel):
    id: UUID
    tenant_id: UUID
    farm_id: UUID
    name: str
    area_rai: float | None
    crop_variety: str | None
    water_below_pct: float | None
    canopy_width_m: float | None
    emitters_per_tree: int | None
    emitter_lph: float | None
    watering_minutes: int | None
    watering_every_days: int | None
    growth_stage: GrowthStage | None
    growth_stage_since: datetime | None
    notes: str | None
    active: bool
    created_at: datetime


class WeatherStationCreate(BaseModel):
    farm_id: UUID
    plot_id: UUID | None = None
    device_code: str = Field(min_length=2, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=200)
    firmware_version: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    max_soil_sensors: int | None = Field(default=None, ge=1, le=247)


class SoilSensorCreate(BaseModel):
    farm_id: UUID
    plot_id: UUID | None = None
    device_code: str = Field(min_length=2, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=200)
    firmware_version: str | None = Field(default=None, max_length=100)
    sensor_type: SoilSensorType
    modbus_address: int | None = Field(default=None, ge=1, le=247)


class DeviceUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=200)
    plot_id: UUID | None = None
    firmware_version: str | None = Field(default=None, max_length=100)
    max_soil_sensors: int | None = Field(default=None, ge=1, le=247)  # weather stations only


class DeviceResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    farm_id: UUID
    plot_id: UUID | None
    device_code: str
    display_name: str
    kind: DeviceKind
    status: DeviceStatus
    firmware_version: str | None
    sensor_type: SoilSensorType | None = None
    modbus_address: int | None = None
    model: str | None = None
    serial_number: str | None = None
    max_soil_sensors: int | None = None
    # The first date one of the calibrations now in use is due again.
    calibration_due_on: date | None = None
    credential_created_at: datetime | None = None
    created_at: datetime


class AssignmentCreate(BaseModel):
    sensor_id: UUID
    station_id: UUID
    plot_id: UUID
    valid_from: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    installation_depth_cm: float | None = Field(default=None, ge=0, le=500)
    note: str | None = Field(default=None, max_length=2000)


class AssignmentResponse(ORMModel):
    id: UUID
    tenant_id: UUID
    farm_id: UUID
    plot_id: UUID
    sensor_id: UUID
    station_id: UUID
    valid_from: datetime
    valid_to: datetime | None
    installation_depth_cm: float | None
    installed_by: UUID
    note: str | None


class CredentialResponse(BaseModel):
    credential_id: UUID
    device_id: UUID
    host: str
    port: int
    username: str
    secret: str
    topic_prefix: str
    ca_certificate: str | None
    created_at: datetime
    message: str


class DecommissionRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class CalibrationCreate(BaseModel):
    metric_key: CalibratedMetric
    calibrated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    formula_type: str | None = Field(default="LINEAR", max_length=50)
    offset_value: float | None = Field(default=0.0)
    scale_factor: float | None = Field(default=1.0)
    temperature_compensation: bool = False
    next_due_on: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def check_next_due(self):
        # The day of the calibration depends on the time zone, so one day of difference is let through.
        if self.next_due_on and self.next_due_on < self.calibrated_at.date() - timedelta(days=1):
            raise ValueError("next_due_on must be after the calibration")
        return self


class CalibrationResponse(ORMModel):
    id: UUID
    tenant_id: UUID
    farm_id: UUID
    sensor_id: UUID
    operator_id: UUID
    calibrated_at: datetime
    metric_key: CalibratedMetric | None
    formula_type: str | None
    offset_value: float | None
    scale_factor: float | None
    temperature_compensation: bool
    next_due_on: date | None
    notes: str | None

