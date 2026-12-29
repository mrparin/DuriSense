"""Relay state as reported by the device: ACKs, state snapshots and ACK timeouts.

The MQTT ingestor imports this module, so it must not depend on the web layer.
Nothing here commits; the caller owns the transaction.
"""

from datetime import datetime, timedelta, timezone, tzinfo
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.operations.models import (
    RELAY_COMMAND_TTL,
    RelayChannel,
    RelayCommand,
    RelayCommandEvent,
    RelayCommandState,
)

# A device may execute a command right before it expires, so leave time for the ACK to travel back.
RELAY_ACK_TIMEOUT = RELAY_COMMAND_TTL + timedelta(seconds=5)
# Allowed gap between the end of a pulse and the device reporting OFF.
PULSE_REPORT_GRACE = timedelta(seconds=20)
THAI_MONTHS = ("ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.")


def ensure_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def thai_moment(moment: datetime, tz: tzinfo) -> str:
    local = moment.astimezone(tz)
    return f"{local:%H:%M} น. วันที่ {local.day} {THAI_MONTHS[local.month - 1]}"


def _event(command_id: UUID, event_type: str, details: str, at: datetime) -> RelayCommandEvent:
    return RelayCommandEvent(command_id=command_id, event_type=event_type, details=details, created_at=at)


async def latest_commands(
    db: AsyncSession, channel_ids: list[UUID], *, executed_only: bool = False
) -> dict[UUID, RelayCommand]:
    """Newest command per channel, optionally only those the device confirmed executing."""
    if not channel_ids:
        return {}
    conditions = [RelayCommand.channel_id.in_(channel_ids)]
    if executed_only:
        conditions.append(RelayCommand.acknowledged_at.is_not(None))
    newest = (
        select(RelayCommand.channel_id, func.max(RelayCommand.created_at).label("created_at"))
        .where(*conditions)
        .group_by(RelayCommand.channel_id)
        .subquery()
    )
    commands = (await db.scalars(
        select(RelayCommand).join(newest, and_(
            RelayCommand.channel_id == newest.c.channel_id,
            RelayCommand.created_at == newest.c.created_at,
        )).where(*conditions)
    )).all()
    return {command.channel_id: command for command in commands}


async def expire_pending_commands(db: AsyncSession, now: datetime, *, farm_id: UUID | None = None) -> int:
    """Mark commands without an ACK as TIMEOUT. The real relay state is then unknown, and nothing is retried."""
    stmt = select(RelayCommand).where(
        RelayCommand.state == RelayCommandState.PENDING,
        RelayCommand.created_at <= now - RELAY_ACK_TIMEOUT,
    )
    if farm_id is not None:
        stmt = stmt.where(RelayCommand.farm_id == farm_id)
    commands = (await db.scalars(stmt.with_for_update(skip_locked=True))).all()
    for command in commands:
        command.state = RelayCommandState.TIMEOUT
        command.failure_reason = "อุปกรณ์ไม่ตอบกลับในเวลาที่กำหนด"
        db.add(_event(command.id, "TIMEOUT", "No ACK received from the device in time", now))
    return len(commands)


async def apply_relay_ack(
    db: AsyncSession,
    *,
    station_id: UUID,
    command_id: UUID,
    relay_channel: int,
    accepted: bool,
    reported_state: str | None,
    error_code: str | None,
    message: str | None,
    received_at: datetime,
) -> str | None:
    """Record a device ACK. Returns a reason when it matches no command of this station."""
    command = await db.scalar(select(RelayCommand).where(RelayCommand.id == command_id).with_for_update())
    if command is None:
        return f"Relay command '{command_id}' not found"
    channel = await db.scalar(
        select(RelayChannel).where(RelayChannel.id == command.channel_id).with_for_update()
    )
    if channel.station_id != station_id or channel.channel_number != relay_channel:
        return f"ACK does not match the station or channel of relay command '{command_id}'"

    if command.state == RelayCommandState.PENDING:
        if not accepted:
            expired = error_code == "COMMAND_EXPIRED"
            command.state = RelayCommandState.EXPIRED if expired else RelayCommandState.FAILED
            command.failure_reason = (message or (f"อุปกรณ์ไม่ทำตามคำสั่ง (รหัส {error_code})" if error_code else "อุปกรณ์ไม่ทำตามคำสั่ง"))[:255]
        elif reported_state != command.target_state:
            command.state = RelayCommandState.STATE_MISMATCH
            command.failure_reason = ("สั่งเปิดแล้ว แต่อุปกรณ์แจ้งว่ายังปิดอยู่" if command.target_state == "ON" else "สั่งปิดแล้ว แต่อุปกรณ์แจ้งว่ายังเปิดอยู่")
        else:
            command.state = RelayCommandState.ACKNOWLEDGED
            command.acknowledged_at = received_at
        db.add(_event(
            command.id,
            command.state.value,
            command.failure_reason or f"Device confirmed channel {relay_channel} is {reported_state}",
            received_at,
        ))
    elif (
        accepted
        and command.acknowledged_at is None
        and command.state in (RelayCommandState.TIMEOUT, RelayCommandState.FAILED)
    ):
        # The command keeps its final state as evidence, but the relay did move.
        if reported_state == command.target_state:
            command.acknowledged_at = received_at
        db.add(_event(command.id, "LATE_ACK", f"Device reported {reported_state} after the deadline", received_at))
    else:
        return None  # Redelivered ACK: applying it again could overwrite a newer state.

    if reported_state is not None:
        channel.reported_state = reported_state
        channel.last_ack_at = received_at
    return None


async def apply_relay_state(
    db: AsyncSession, *, station_id: UUID, states: dict[int, str], received_at: datetime
) -> None:
    """Sync channels with a device snapshot sent on boot, reconnect, state change or heartbeat."""
    channels = (await db.scalars(
        select(RelayChannel).where(RelayChannel.station_id == station_id).with_for_update()
    )).all()
    executed = await latest_commands(db, [channel.id for channel in channels], executed_only=True)
    for channel in channels:
        reported = states.get(channel.channel_number)
        if reported is None:
            continue
        command = executed.get(channel.id)
        if command is not None and reported != channel.reported_state:
            if reported == "OFF" and pulse_deadline(command) is not None and (
                received_at >= pulse_deadline(command) - timedelta(seconds=5)
            ):
                channel.desired_state = "OFF"
                db.add(_event(
                    command.id, "AUTO_SHUTOFF",
                    f"Device turned OFF after the {command.duration_seconds}s pulse", received_at,
                ))
            else:
                db.add(_event(command.id, "STATE_REPORTED", f"Device reported {reported} without a command", received_at))
        channel.reported_state = reported
        channel.last_ack_at = received_at


def pulse_deadline(command: RelayCommand | None) -> datetime | None:
    """When a confirmed ON pulse ends. The device starts counting when it executes the command."""
    if (
        command is None
        or command.target_state != "ON"
        or not command.duration_seconds
        or command.acknowledged_at is None
    ):
        return None
    return ensure_utc(command.acknowledged_at) + timedelta(seconds=command.duration_seconds)


def is_state_confirmed(
    channel: RelayChannel, latest: RelayCommand | None, deadline: datetime | None, now: datetime
) -> bool:
    """False when the last reported state can no longer be trusted."""
    reported_at = ensure_utc(channel.last_ack_at) if channel.last_ack_at else None
    if latest is not None and latest.state == RelayCommandState.TIMEOUT:
        # The device could execute the command until it expired; only a later report settles it.
        if reported_at is None or reported_at < latest.expires_at:
            return False
    if channel.reported_state == "ON" and deadline is not None and now > deadline + PULSE_REPORT_GRACE:
        return False
    return True
