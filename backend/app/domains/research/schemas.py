from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.domains.research.builder import INTERVAL_SECONDS, RESEARCH_METRICS

MAX_PERIOD = timedelta(days=366)


class ResearchConsentWrite(BaseModel):
    terms_version: str = Field(max_length=32)
    data_from: date
    include_province: bool = False


class ActiveConsent(BaseModel):
    granted_at: datetime
    granted_by_name: str
    terms_version: str
    data_from: date
    include_province: bool


class ResearchUse(BaseModel):
    """A dataset that already contained data of this farm."""

    title: str
    purpose: str
    researcher_name: str
    last_downloaded_at: datetime


class ResearchConsentResponse(BaseModel):
    farm_id: UUID
    can_manage: bool
    terms_version: str
    earliest_date: date
    consent: ActiveConsent | None
    needs_renewal: bool = False  # Given for older terms, so the data is not used until it is renewed
    uses: list[ResearchUse] = []


class ResearchMetric(BaseModel):
    key: str
    label: str
    unit: str


class ResearchOptions(BaseModel):
    terms_version: str
    earliest_date: date
    metrics: list[ResearchMetric]
    intervals: list[str]


class ResearchDatasetCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    purpose: str = Field(min_length=20, max_length=2000)
    metric_keys: list[str] = Field(min_length=1, max_length=len(RESEARCH_METRICS))
    interval_bucket: str
    start_date: date
    end_date: date
    terms_version: str = Field(max_length=32)
    accept_terms: Literal[True]

    @field_validator("title", "purpose", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("metric_keys")
    @classmethod
    def known_metrics(cls, value: list[str]) -> list[str]:
        if unknown := set(value) - RESEARCH_METRICS.keys():
            raise ValueError(f"unknown metrics: {sorted(unknown)}")
        return [key for key in RESEARCH_METRICS if key in value]

    @field_validator("interval_bucket")
    @classmethod
    def known_interval(cls, value: str) -> str:
        if value not in INTERVAL_SECONDS:
            raise ValueError(f"interval must be one of {list(INTERVAL_SECONDS)}")
        return value

    @model_validator(mode="after")
    def valid_period(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        if self.end_date - self.start_date >= MAX_PERIOD:
            raise ValueError(f"a dataset covers at most {MAX_PERIOD.days} days")
        return self


class ResearchDatasetResponse(BaseModel):
    id: UUID
    title: str
    purpose: str
    metric_labels: list[str]
    interval_bucket: str
    start_date: date
    end_date: date
    status: Literal["PENDING", "APPROVED", "EXPIRED", "REJECTED", "REVOKED"]
    created_at: datetime
    decided_at: datetime | None
    decision_note: str | None
    access_until: datetime | None
    farm_count: int  # Farms whose consent covers this dataset right now
    small_group: bool  # So few farms that someone who knows them could guess which one is which
    download_count: int
    last_downloaded_at: datetime | None


class AdminResearchDatasetResponse(ResearchDatasetResponse):
    requested_by_name: str
    requested_by_email: str


class AdminResearchOverview(BaseModel):
    consenting_farms: int
    datasets: list[AdminResearchDatasetResponse]


class ApproveDatasetRequest(BaseModel):
    access_days: int = Field(default=90, ge=1, le=365)
    note: str | None = Field(default=None, max_length=500)


class CloseDatasetRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class ResearcherAdd(BaseModel):
    email: EmailStr


class ResearcherResponse(BaseModel):
    id: UUID
    email: str
    full_name: str
