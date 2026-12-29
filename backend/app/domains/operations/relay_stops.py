"""Alerts for pumps and valves that should be off, while the device has not confirmed that they are.

The MQTT ingestor runs this, so it must not depend on the web layer. Nothing is sent to the device from here:
the alert asks a person to look at the pump.
"""

from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezones import resolve_tz
from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.operations.models import RelayChannel, RelayCommand, RelayCommandEvent, RelayCommandState
from app.domains.operations.relay_reports import ensure_utc, latest_commands, thai_moment
from app.domains.registry.models import Device, DeviceStatus, Farm, FarmStatus

# Devices send their relay state about once a minute, so a lost message is made good within this time.
STOP_GRACE = timedelta(minutes=2)
CHECK_THE_PUMP = "กรุณาตรวจดูที่สวนว่าปั๊มหรือวาล์วปิดแล้วหรือไม่"


def run_end(command: RelayCommand) -> datetime | None:
    """When the device switches off by itself after this ON command. None when it waits for an OFF command."""
    if not command.duration_seconds:
        return None
    started = command.acknowledged_at or command.expires_at  # Without an answer: the latest moment it could start.
    return ensure_utc(started) + timedelta(seconds=command.duration_seconds)


def due_off(latest: RelayCommand, executed: RelayCommand | None) -> datetime | None:
    """Since when the channel has to be off. None when no command asks for that.

    `executed` is the newest command the device confirmed. It still counts after a newer ON was refused.
    """
    if latest.target_state == "OFF":
        return ensure_utc(latest.created_at)
    runs = [executed] if executed is not None and executed.target_state == "ON" else []
    if latest.acknowledged_at is None and latest.state == RelayCommandState.TIMEOUT:
        runs.append(latest)  # It may have switched on without being able to say so.
    ends = [run_end(command) for command in runs]
    return max(ends) if ends and None not in ends else None


def is_off_confirmed(channel: RelayChannel, latest: RelayCommand) -> bool:
    """Whether the device said OFF after the newest command. What it said before that no longer counts."""
    return (
        channel.reported_state == "OFF"
        and channel.last_ack_at is not None
        and ensure_utc(channel.last_ack_at) >= ensure_utc(latest.created_at)
    )


async def report_unconfirmed_stops(db: AsyncSession, now: datetime) -> list[AlertEvent]:
    """Open one alert per channel that should be off and is not confirmed off. The caller commits.

    The alert resolves when the device reports OFF, or confirms that someone has switched the channel on again.
    One that a person has closed does not come back until the next time the channel has to go off.
    """
    unresolved = and_(
        AlertEvent.relay_channel_id == RelayChannel.id,
        AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED]),
    )
    newest = (
        select(RelayCommand.id).where(RelayCommand.channel_id == RelayChannel.id)
        .order_by(RelayCommand.created_at.desc()).limit(1).correlate(RelayChannel).scalar_subquery()
    )
    rows = (await db.execute(
        select(RelayChannel, RelayCommand, Device, Farm)
        .join(RelayCommand, RelayCommand.id == newest)
        .join(Device, Device.id == RelayChannel.station_id)
        .join(Farm, Farm.id == RelayChannel.farm_id)
        .where(
            RelayCommand.state != RelayCommandState.PENDING,
            or_(
                RelayChannel.reported_state == "ON",
                and_(RelayCommand.target_state == "OFF", RelayCommand.acknowledged_at.is_(None)),
                select(AlertEvent.id).where(unresolved).exists(),
            ),
        )
        .with_for_update(of=RelayChannel, skip_locked=True)
    )).all()
    executed = await latest_commands(db, [row.RelayChannel.id for row in rows], executed_only=True)

    changed: list[AlertEvent] = []
    for channel, latest, station, farm in rows:
        tz = resolve_tz(farm.timezone)
        off_at = due_off(latest, executed.get(channel.id))
        confirmed = is_off_confirmed(channel, latest)
        running = latest.target_state == "ON" and latest.acknowledged_at is not None and (off_at is None or now < off_at)
        alert = await db.scalar(
            select(AlertEvent).where(AlertEvent.relay_channel_id == channel.id)
            .order_by(AlertEvent.created_at.desc()).limit(1)
        )

        if alert is not None and alert.state != AlertState.RESOLVED:
            if confirmed or running:
                moment = channel.last_ack_at if confirmed else latest.acknowledged_at
                alert.state = AlertState.RESOLVED
                alert.resolved_at = now
                alert.updated_at = now
                alert.resolve_reason = (
                    f"{'อุปกรณ์ยืนยันว่าปิดแล้ว' if confirmed else 'มีการสั่งเปิดใหม่แล้ว'} "
                    f"เมื่อ {thai_moment(ensure_utc(moment), tz)}"
                )
                changed.append(alert)
            continue

        if confirmed or off_at is None or now < off_at + STOP_GRACE:
            continue
        if alert is not None and ensure_utc(alert.created_at) >= off_at:
            continue  # Someone has closed the alert of this stop.
        if station.status != DeviceStatus.ACTIVE or farm.status != FarmStatus.ACTIVE:
            continue
        if latest.target_state == "OFF":
            if latest.acknowledged_at is not None:
                continue  # It did go off. What switched it on later was no command of ours.
            cause = f"สั่งปิดเมื่อ {thai_moment(off_at, tz)} สาเหตุ: {latest.failure_reason or 'อุปกรณ์ไม่ยืนยันคำสั่ง'}"
        else:
            if channel.reported_state != "ON" or await _switched_off_in_time(db, executed.get(channel.id)):
                continue
            still_on = channel.last_ack_at is not None and ensure_utc(channel.last_ack_at) > off_at
            cause = (
                f"ครบเวลาเปิดเมื่อ {thai_moment(off_at, tz)} "
                f"{'แต่อุปกรณ์แจ้งว่ายังเปิดอยู่' if still_on else 'แต่อุปกรณ์ยังไม่แจ้งว่าปิดแล้ว'}"
            )
        event = AlertEvent(
            tenant_id=channel.tenant_id,
            farm_id=channel.farm_id,
            relay_channel_id=channel.id,
            station_id=station.id,
            source_device_id=station.id,
            plot_id=channel.plot_id,
            severity=AlertSeverity.CRITICAL,
            state=AlertState.OPEN,
            title=f"{channel.display_name} ยังไม่ยืนยันว่าปิดแล้ว",
            message=f"{station.display_name}: {cause} {CHECK_THE_PUMP}",
            created_at=now,
        )
        db.add(event)
        changed.append(event)
    return changed


async def _switched_off_in_time(db: AsyncSession, run: RelayCommand | None) -> bool:
    """Whether the device reported the end of this run. If it is on again, no command of ours did that."""
    return run is not None and await db.scalar(
        select(RelayCommandEvent.id)
        .where(RelayCommandEvent.command_id == run.id, RelayCommandEvent.event_type == "AUTO_SHUTOFF").limit(1)
    ) is not None
