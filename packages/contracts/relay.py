from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator

RelayState = Literal["ON", "OFF"]


class RelayCommandMessage(BaseModel):
    """Server to device on `relay/command`."""

    schema_version: str = "1.0"
    command_id: UUID
    type: Literal["SET_RELAY"]
    relay_channel: int = Field(ge=1, le=4)
    desired_state: RelayState
    # The device switches OFF by itself after this long, even without a connection.
    duration_seconds: int | None = Field(default=None, ge=1, le=86400)
    issued_at: AwareDatetime
    expires_at: AwareDatetime


class RelayAckPayload(BaseModel):
    """Device to server on `relay/command_ack`."""

    schema_version: str = "1.0"
    command_id: UUID
    accepted: bool
    relay_channel: int = Field(ge=1, le=4)
    reported_state: RelayState | None = None
    executed_at: datetime | None = None
    error_code: str | None = Field(default=None, max_length=64)
    message: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def accepted_ack_reports_state(self):
        if self.accepted and self.reported_state is None:
            raise ValueError("an accepted command must include reported_state")
        return self


class RelayChannelState(BaseModel):
    relay_channel: int = Field(ge=1, le=4)
    reported_state: RelayState


class RelayStatePayload(BaseModel):
    """Device to server on `relay/state`: sent on boot, reconnect, state change and as a heartbeat."""

    schema_version: str = "1.0"
    station_id: str
    observed_at: datetime
    channels: list[RelayChannelState] = Field(min_length=1, max_length=4)
