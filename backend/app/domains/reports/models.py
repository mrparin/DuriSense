from datetime import datetime
import enum
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class ExportDatasetType(str, enum.Enum):
    TELEMETRY = "TELEMETRY"
    SUMMARY = "SUMMARY"
    ACTIVITIES = "ACTIVITIES"
    ALERTS = "ALERTS"


class ExportFileFormat(str, enum.Enum):
    CSV = "CSV"
    XLSX = "XLSX"


class ExportJobStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    READY = "READY"
    FAILED = "FAILED"


class SummaryPeriodType(str, enum.Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    CUSTOM = "custom"


class ExportJob(IdMixin, TimestampMixin, Base):
    __tablename__ = "export_jobs"
    __table_args__ = (
        Index("ix_export_jobs_farm_created", "farm_id", "created_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    plot_id: Mapped[UUID | None] = mapped_column(ForeignKey("plots.id", ondelete="SET NULL"), nullable=True, index=True)
    device_id: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    requested_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    dataset_type: Mapped[ExportDatasetType] = mapped_column(
        Enum(ExportDatasetType, native_enum=False, length=32),
        default=ExportDatasetType.TELEMETRY,
        index=True,
    )
    file_format: Mapped[ExportFileFormat] = mapped_column(
        Enum(ExportFileFormat, native_enum=False, length=16),
        default=ExportFileFormat.XLSX,
    )
    period_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    interval_bucket: Mapped[str] = mapped_column(String(16), default="raw")
    metric_keys: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Bangkok")

    status: Mapped[ExportJobStatus] = mapped_column(
        Enum(ExportJobStatus, native_enum=False, length=20),
        default=ExportJobStatus.QUEUED,
        index=True,
    )
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    file_name: Mapped[str] = mapped_column(String(255))
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
