from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class PasswordConfirmation(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class DeletionRequestCreate(PasswordConfirmation):
    reason: str | None = Field(default=None, max_length=500)


class DeletionRequestResponse(BaseModel):
    """`request_id` is empty when the person has not asked for it."""

    request_id: UUID | None = None
    requested_at: datetime | None = None
    closing_farms: list[str]  # nobody else owns these: they are closed together with the account
    shared_farms: list[str]  # closed as well, but other members still use them, so those have to leave first


class AdminDeletionRequest(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str
    email: str
    reason: str | None
    requested_at: datetime
    closing_farms: list[str]
    shared_farms: list[str]
