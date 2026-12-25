import enum
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, Index, Integer, JSON, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class ResearchDatasetStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


class ResearchConsent(IdMixin, Base):
    """A farm owner's permission. Rows are only closed, never changed, so the history stays provable."""

    __tablename__ = "research_consents"
    __table_args__ = (
        Index(
            "uq_research_consents_active_farm", "farm_id", unique=True,
            postgresql_where=text("revoked_at IS NULL"), sqlite_where=text("revoked_at IS NULL"),
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    granted_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    terms_version: Mapped[str] = mapped_column(String(32))
    data_from: Mapped[date] = mapped_column(Date)  # Older readings are never shared
    include_province: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    revoked_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ResearchDataset(IdMixin, TimestampMixin, Base):
    """A researcher's request for data, usable only while an administrator's approval is valid."""

    __tablename__ = "research_datasets"

    requested_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(Text)
    metric_keys: Mapped[list[str]] = mapped_column(JSON)
    interval_bucket: Mapped[str] = mapped_column(String(8))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)  # Included
    terms_version: Mapped[str] = mapped_column(String(32))

    status: Mapped[ResearchDatasetStatus] = mapped_column(
        Enum(ResearchDatasetStatus, native_enum=False), default=ResearchDatasetStatus.PENDING, index=True
    )
    decided_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(500))
    access_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Pseudonyms are keyed per dataset, so two datasets cannot be joined on them. Never returned by the API.
    pseudonym_key: Mapped[str] = mapped_column(String(64))


class ResearchDownload(IdMixin, Base):
    __tablename__ = "research_downloads"

    dataset_id: Mapped[UUID] = mapped_column(ForeignKey("research_datasets.id", ondelete="CASCADE"), index=True)
    downloaded_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    file_format: Mapped[str] = mapped_column(String(8))
    schema_version: Mapped[str] = mapped_column(String(16))
    row_count: Mapped[int] = mapped_column(Integer)
    content_sha256: Mapped[str] = mapped_column(String(64))


class ResearchDownloadFarm(Base):
    """Which farms were in a file, so that every owner can see who received their data."""

    __tablename__ = "research_download_farms"

    download_id: Mapped[UUID] = mapped_column(ForeignKey("research_downloads.id", ondelete="CASCADE"), primary_key=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), primary_key=True, index=True)
