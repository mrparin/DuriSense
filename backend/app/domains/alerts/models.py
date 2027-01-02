from datetime import date, datetime, timezone
import enum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, Date, DateTime, Enum, Float, ForeignKey, Index, Integer, JSON, String, Text, false, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class AlertSeverity(str, enum.Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertState(str, enum.Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class AlertMetricType(str, enum.Enum):
    SOIL_MOISTURE = "SOIL_MOISTURE"
    AIR_TEMP = "AIR_TEMP"
    AIR_HUMIDITY = "AIR_HUMIDITY"
    SOIL_EC = "SOIL_EC"
    SOIL_PH = "SOIL_PH"
    SOIL_TEMP = "SOIL_TEMP"
    OFFLINE_TIMEOUT = "OFFLINE_TIMEOUT"


class AlertOperator(str, enum.Enum):
    GREATER_THAN = "GREATER_THAN"
    LESS_THAN = "LESS_THAN"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    OFFLINE_TIMEOUT = "OFFLINE_TIMEOUT"


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    plot_id: Mapped[UUID | None] = mapped_column(ForeignKey("plots.id", ondelete="SET NULL"), nullable=True, index=True)
    station_id: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    metric_type: Mapped[str] = mapped_column(String(50), nullable=False)
    operator: Mapped[str] = mapped_column(String(30), nullable=False)
    threshold_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hysteresis: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity),
        nullable=False,
        default=AlertSeverity.WARNING,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_channels: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=lambda: ["IN_APP"])

    created_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)

    events: Mapped[list["AlertEvent"]] = relationship("AlertEvent", back_populates="rule", cascade="all, delete-orphan")


class AlertEvent(Base):
    __tablename__ = "alert_events"
    __table_args__ = (
        Index(
            "ix_alert_events_without_recipients", "created_at", postgresql_where=text("recipients_assigned_at IS NULL")
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    # What raised the alert: a rule set by the user, a planned relay run that did not switch on, a relay
    # channel that is not confirmed off, the advice on watering a plot, a device itself, or the weather forecast.
    rule_id: Mapped[UUID | None] = mapped_column(ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=True, index=True)
    relay_schedule_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("relay_schedules.id", ondelete="SET NULL"), nullable=True, index=True
    )
    relay_channel_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("relay_channels.id", ondelete="SET NULL"), nullable=True, index=True
    )
    watering_notice: Mapped[str | None] = mapped_column(String(24))  # see telemetry/watering_alerts.py and auto_watering.py
    device_notice: Mapped[str | None] = mapped_column(String(24))  # see telemetry/battery_alerts.py
    weather_notice: Mapped[str | None] = mapped_column(String(24))  # see weather/warnings.py
    # The day that a weather alert is about.
    notice_day: Mapped[date | None] = mapped_column(Date)
    station_id: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    # Device that measured the value: a soil sensor, or the station itself.
    source_device_id: Mapped[UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    plot_id: Mapped[UUID | None] = mapped_column(ForeignKey("plots.id", ondelete="SET NULL"), nullable=True, index=True)

    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity),
        nullable=False,
        default=AlertSeverity.WARNING,
    )
    state: Mapped[AlertState] = mapped_column(
        Enum(AlertState),
        nullable=False,
        default=AlertState.OPEN,
        index=True,
    )

    triggered_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    acknowledged_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledge_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolve_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)

    # Set once it is decided who gets this alert by e-mail (see alerts/emails.py).
    recipients_assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    rule: Mapped["AlertRule | None"] = relationship("AlertRule", back_populates="events")


class AlertEmail(Base):
    """An alert that a person has to get by e-mail, and when that e-mail was handed to the mail worker."""

    __tablename__ = "alert_emails"
    __table_args__ = (
        Index("ix_alert_emails_waiting", "event_id", postgresql_where=text("queued_at IS NULL")),
    )

    event_id: Mapped[UUID] = mapped_column(ForeignKey("alert_events.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    tenant_id: Mapped[UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)

    email_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Matters that are only for information stay at the bell, unless a person wants them by mail as well.
    email_info: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    in_app_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    quiet_hours_start: Mapped[str | None] = mapped_column(String(5), nullable=True)  # e.g. "22:00"
    quiet_hours_end: Mapped[str | None] = mapped_column(String(5), nullable=True)    # e.g. "06:00"

    min_severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity),
        nullable=False,
        default=AlertSeverity.INFO,
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)
