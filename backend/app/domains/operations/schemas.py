from datetime import datetime
import enum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domains.operations.models import ActivityType, RelayCommandState


class RelayScheduleWrite(BaseModel):
    start_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    end_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1, max_length=7)  # 0 = Monday
    enabled: bool = True

    @field_validator("days")
    @classmethod
    def sort_days(cls, value: list[int]) -> list[int]:
        return sorted(set(value))

    @model_validator(mode="after")
    def check_length(self):
        if self.start_time == self.end_time:
            raise ValueError("start_time and end_time must differ")
        return self


class RelayScheduleResponse(BaseModel):
    id: UUID
    channel_id: UUID
    start_time: str
    end_time: str
    days: list[int]
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    # None while the device has not answered yet, or when there was no run.
    last_run_ok: bool | None
    last_run_error: str | None


class ContactMode(str, enum.Enum):
    NO = "NO"  # the load runs while the relay is on
    NC = "NC"  # the load runs while the relay is off


class PowerOnState(str, enum.Enum):
    OFF = "OFF"
    RESTORE = "RESTORE"  # as it was before the power went away


class RelayChannelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    farm_id: UUID
    plot_id: UUID | None
    plot_name: str | None
    station_id: UUID
    station_code: str
    channel_number: int
    display_name: str
    gpio_pin: int | None
    description: str | None
    contact_mode: ContactMode
    power_on_state: PowerOnState
    desired_state: str
    reported_state: str
    last_command_at: datetime | None
    last_ack_at: datetime | None  # None: the control box has never told its state, so ON commands are refused
    active_duration_seconds: int | None = None
    auto_off_at: datetime | None = None
    remaining_seconds: int | None = None
    # Latest command, so the UI can follow PENDING to its outcome.
    command_id: UUID | None = None
    command_state: RelayCommandState | None = None
    failure_reason: str | None = None
    # False: reported_state is only the last known value and must be shown as unknown.
    state_confirmed: bool = True
    # False: the station has been silent too long, so ON commands are refused.
    station_online: bool = True
    station_last_heard_at: datetime | None = None
    can_control: bool = False
    schedules: list[RelayScheduleResponse] = []


class RelayChannelUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    display_name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    # Left out: unchanged.
    contact_mode: ContactMode | None = None
    power_on_state: PowerOnState | None = None


class DispatchRelayCommandRequest(BaseModel):
    target_state: str = Field(..., pattern="^(ON|OFF)$")
    duration_seconds: int | None = Field(default=None, ge=1, le=86400)  # max 24 hrs


class WateringMode(str, enum.Enum):
    MANUAL = "MANUAL"  # the system tells people when to water
    AUTO = "AUTO"  # the system orders the pump


class WateringModeWrite(BaseModel):
    mode: WateringMode
    # Only for AUTO.
    channel_id: UUID | None = None
    max_minutes: int | None = Field(default=None, ge=1, le=240)

    @model_validator(mode="after")
    def check_auto(self):
        if self.mode is WateringMode.AUTO and (self.channel_id is None or self.max_minutes is None):
            raise ValueError("channel_id and max_minutes are required for AUTO")
        return self


class StageWatering(BaseModel):
    """One watering of a tree in a growth stage, in this month. Low and high differ only for the first watering after the drought."""

    stage: str
    minutes_low: float  # 0: no water in this stage
    minutes_high: float
    litres_low: float
    litres_high: float


class WateringModeItem(BaseModel):
    plot_id: UUID
    plot_name: str
    mode: WateringMode
    growth_stage: str | None
    # SOIL_SENSOR, EMITTERS, CANOPY_WIDTH, WATERING_INTERVAL: what is needed before AUTO can be chosen
    missing: list[str]
    minutes_now: float | None  # how long one watering should take today
    every_days: int | None = None
    stages: list[StageWatering] = []  # in the order of the year; only those that the figures of the plot are enough for
    # As chosen last time, also while people water the plot.
    channel_id: UUID | None = None
    max_minutes: int | None = None
    # Why the system gave the plot back to people.
    stop_reason: str | None = None
    stopped_at: datetime | None = None
    last_run_at: datetime | None = None
    last_run_state: str | None = None  # models.AutoRunState
    last_run_minutes: int | None = None
    last_run_from_pct: float | None = None
    last_run_to_pct: float | None = None


class WateringModesResponse(BaseModel):
    auto_available: bool  # only in farms where the simulator plays every station
    can_control: bool
    plots: list[WateringModeItem]


class RelayCommandResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel_id: UUID
    issued_by_id: UUID
    target_state: str
    duration_seconds: int | None
    state: RelayCommandState
    failure_reason: str | None
    created_at: datetime
    expires_at: datetime
    acknowledged_at: datetime | None


class FarmActivityCreate(BaseModel):
    plot_id: UUID | None = None
    activity_type: ActivityType
    title: str = Field(..., min_length=2, max_length=150)
    description: str | None = None
    performed_at: datetime | None = None
    volume_liters: float | None = Field(default=None, ge=0)
    product_name: str | None = Field(default=None, max_length=150)
    amount_kg: float | None = Field(default=None, ge=0)
    harvest_weight_kg: float | None = Field(default=None, ge=0)


class FarmActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    farm_id: UUID
    plot_id: UUID | None
    plot_name: str | None
    recorded_by_id: UUID
    recorded_by_name: str
    activity_type: ActivityType
    title: str
    description: str | None
    performed_at: datetime
    volume_liters: float | None
    product_name: str | None
    amount_kg: float | None
    harvest_weight_kg: float | None
    created_at: datetime
