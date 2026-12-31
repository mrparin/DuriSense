from datetime import datetime
import enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domains.registry.models import DeviceKind, DeviceStatus, FarmStatus


class AuditGroup(str, enum.Enum):
    ACCOUNT = "ACCOUNT"
    ADMIN = "ADMIN"
    REGISTRY = "REGISTRY"
    RELAY = "RELAY"
    RESEARCH = "RESEARCH"
    EXPORT = "EXPORT"


class PersonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    email: str


class AuditEntryResponse(BaseModel):
    id: UUID
    created_at: datetime
    action: str
    actor: PersonResponse | None  # None: nobody was signed in, or the system did it
    resource_type: str
    # Names as they are now. Empty when the thing is gone or has no name.
    resource_name: str | None = None
    farm_name: str | None = None
    person: PersonResponse | None = None  # the member the action was about
    detail: dict | None


class AuditPage(BaseModel):
    items: list[AuditEntryResponse]
    has_more: bool


class LoginEntryResponse(BaseModel):
    id: UUID
    attempted_at: datetime
    success: bool
    reason: str
    person: PersonResponse | None  # None: no account uses the e-mail that was typed


class LoginPage(BaseModel):
    items: list[LoginEntryResponse]
    has_more: bool


class AdminFarmResponse(BaseModel):
    id: UUID
    name: str
    province: str | None
    district: str | None
    status: FarmStatus
    simulated: bool
    owners: list[PersonResponse]
    member_count: int
    plot_count: int
    station_count: int
    sensor_count: int
    last_seen_at: datetime | None
    created_at: datetime


class AdminFarmPage(BaseModel):
    items: list[AdminFarmResponse]
    has_more: bool


class AdminDeviceResponse(BaseModel):
    id: UUID
    device_code: str
    display_name: str
    kind: DeviceKind
    status: DeviceStatus
    farm_id: UUID
    farm_name: str
    farm_status: FarmStatus
    plot_name: str | None
    simulated: bool
    credential_created_at: datetime | None
    firmware_version: str | None
    last_seen_at: datetime | None
    created_at: datetime


class AdminDevicePage(BaseModel):
    items: list[AdminDeviceResponse]
    has_more: bool


class ReasonRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=3, max_length=500)


class RestoredFarmResponse(BaseModel):
    message: str
    stopped_schedules: int  # times and automatic watering that were switched off, for people to look at first
