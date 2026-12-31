from datetime import datetime, timedelta, timezone
import enum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, JSON, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

# A device must reject a command it receives after this, so a stale ON never runs late.
RELAY_COMMAND_TTL = timedelta(seconds=15)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class RelayCommandState(str, enum.Enum):
    PENDING = "PENDING"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    EXPIRED = "EXPIRED"
    STATE_MISMATCH = "STATE_MISMATCH"


class ActivityType(str, enum.Enum):
    IRRIGATION = "IRRIGATION"
    FERTILIZATION = "FERTILIZATION"
    PESTICIDE = "PESTICIDE"
    PRUNING = "PRUNING"
    HARVEST = "HARVEST"
    OTHER = "OTHER"


class RelayChannel(Base):
    __tablename__ = "relay_channels"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    plot_id: Mapped[UUID | None] = mapped_column(ForeignKey("plots.id", ondelete="SET NULL"), nullable=True, index=True)
    station_id: Mapped[UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)

    channel_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1, 2, 3, 4
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g., ปั๊มน้ำหลัก, วาล์วโซน 1
    gpio_pin: Mapped[int | None] = mapped_column(Integer, nullable=True)  # e.g., 26, 27, 25, 18
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # How the load is wired. On NC the load runs while the relay is off, also when the board has no power.
    contact_mode: Mapped[str] = mapped_column(String(2), nullable=False, default="NO", server_default="NO")  # NO / NC
    # What the relay should do when the power is back: OFF or RESTORE. Kept for people; the board's own program decides.
    power_on_state: Mapped[str] = mapped_column(String(8), nullable=False, default="OFF", server_default="OFF")

    desired_state: Mapped[str] = mapped_column(String(10), nullable=False, default="OFF")  # ON / OFF
    reported_state: Mapped[str] = mapped_column(String(10), nullable=False, default="OFF")  # ON / OFF
    last_command_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)

    commands: Mapped[list["RelayCommand"]] = relationship("RelayCommand", back_populates="channel", cascade="all, delete-orphan")


class RelaySchedule(Base):
    """Weekly on/off time of one channel, in the farm's local time."""

    __tablename__ = "relay_schedules"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    channel_id: Mapped[UUID] = mapped_column(ForeignKey("relay_channels.id", ondelete="CASCADE"), nullable=False, index=True)

    start_time: Mapped[str] = mapped_column(String(5), nullable=False)  # e.g. "06:00"
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)  # At or before start_time: the next day
    days: Mapped[list[int]] = mapped_column(JSON, nullable=False)  # 0 = Monday ... 6 = Sunday
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Starts planned before this are ignored, so saving a schedule never starts a run that already began.
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)

    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # Planned start
    last_run_error: Mapped[str | None] = mapped_column(String(255), nullable=True)  # Set when no command was sent
    last_run_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # Newest run whose result was handled

    # The person behind the commands this schedule sends.
    updated_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)


class AutoRunState(str, enum.Enum):
    """How far the last watering by the system got."""

    OPENING = "OPENING"  # the pump has not answered yet
    SOAKING = "SOAKING"  # the pump did open, and the soil has to get wet
    WETTED = "WETTED"
    FAILED = "FAILED"
    LEFT = "LEFT"  # a person took over


class AutoWatering(Base):
    """Lets the system order the pump of a plot. A plot without a row, or with `enabled` off, is watered by people."""

    __tablename__ = "auto_waterings"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    plot_id: Mapped[UUID] = mapped_column(ForeignKey("plots.id", ondelete="CASCADE"), nullable=False, index=True, unique=True)
    channel_id: Mapped[UUID] = mapped_column(ForeignKey("relay_channels.id", ondelete="CASCADE"), nullable=False, index=True)
    max_minutes: Mapped[int] = mapped_column(Integer, nullable=False)  # for one run, and there is one run a day
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Set when the system gave the plot back to people, and not when a person switched it off.
    stop_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_command_id: Mapped[UUID | None] = mapped_column(ForeignKey("relay_commands.id", ondelete="SET NULL"), nullable=True, index=True)
    last_run_state: Mapped[str | None] = mapped_column(String(16), nullable=True)  # AutoRunState
    last_run_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_run_from_pct: Mapped[float | None] = mapped_column(nullable=True)  # soil moisture before and after
    last_run_to_pct: Mapped[float | None] = mapped_column(nullable=True)

    # The person behind the commands the system sends.
    updated_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)


class RelayCommand(Base):
    __tablename__ = "relay_commands"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    channel_id: Mapped[UUID] = mapped_column(ForeignKey("relay_channels.id", ondelete="CASCADE"), nullable=False, index=True)
    issued_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # Set when a schedule sent the command instead of a person.
    schedule_id: Mapped[UUID | None] = mapped_column(ForeignKey("relay_schedules.id", ondelete="SET NULL"), nullable=True, index=True)

    target_state: Mapped[str] = mapped_column(String(10), nullable=False)  # ON / OFF
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Pulse duration
    state: Mapped[RelayCommandState] = mapped_column(Enum(RelayCommandState), nullable=False, default=RelayCommandState.PENDING)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    channel: Mapped["RelayChannel"] = relationship("RelayChannel", back_populates="commands")
    events: Mapped[list["RelayCommandEvent"]] = relationship("RelayCommandEvent", back_populates="command", cascade="all, delete-orphan")

    @property
    def expires_at(self) -> datetime:
        issued_at = self.created_at if self.created_at.tzinfo else self.created_at.replace(tzinfo=timezone.utc)
        return issued_at + RELAY_COMMAND_TTL


class RelayCommandEvent(Base):
    __tablename__ = "relay_command_events"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    command_id: Mapped[UUID] = mapped_column(ForeignKey("relay_commands.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)  # ISSUED, DISPATCHED, a final command state, LATE_ACK, AUTO_SHUTOFF, STATE_REPORTED
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)

    command: Mapped["RelayCommand"] = relationship("RelayCommand", back_populates="events")


class FarmActivity(Base):
    __tablename__ = "farm_activities"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id: Mapped[UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    plot_id: Mapped[UUID | None] = mapped_column(ForeignKey("plots.id", ondelete="SET NULL"), nullable=True, index=True)
    recorded_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    activity_type: Mapped[ActivityType] = mapped_column(Enum(ActivityType), nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)  # e.g., ให้น้ำแปลง ZoneA 30 นาที, ใส่ปุ๋ยสูตร 8-24-24
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)

    # Specific operational data
    volume_liters: Mapped[float | None] = mapped_column(nullable=True)  # ปริมาณน้ำ (ลิตร)
    product_name: Mapped[str | None] = mapped_column(String(150), nullable=True)  # ชื่อปุ๋ย/สารเคมี
    amount_kg: Mapped[float | None] = mapped_column(nullable=True)  # ปริมาณปุ๋ย (กก.)
    harvest_weight_kg: Mapped[float | None] = mapped_column(nullable=True)  # ผลผลิตที่เก็บเกี่ยวได้ (กก.)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)


class BackupStatus(Base):
    """One row, written by infrastructure/backup/backup.sh after every round. See operations/backups.py."""

    __tablename__ = "backup_status"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_backup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # When the last e-mail about it was written. Empty while all is well.
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
