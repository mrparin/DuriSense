"""Weekly on/off times for relay channels: calendar maths and the runner.

The MQTT ingestor runs the due schedules, so this module must not depend on the web layer.

A schedule sends one ON command per planned start, with the time left until its end as the duration.
The device then switches OFF by itself, even without a connection. A start that cannot be sent within
START_GRACE is recorded as missed, and nothing is retried: a pump must not start at an unexpected time.
"""

from collections.abc import Iterable, Iterator
from datetime import datetime, time, timedelta, timezone, tzinfo
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezones import resolve_tz
from app.domains.operations.models import RelayChannel, RelaySchedule
from app.domains.operations.relay_dispatch import IssuedRelayCommand, create_relay_command
from app.domains.operations.relay_reports import ensure_utc
from app.domains.registry.models import Device, DeviceStatus, Farm, FarmStatus

START_GRACE = timedelta(minutes=5)
MIN_RUN = timedelta(seconds=30)  # Not worth starting a pump for less than this.
MISSED_REASON = "ระบบไม่พร้อมทำงานในเวลาที่ตั้งไว้"
DAY_MINUTES = 24 * 60
WEEK_MINUTES = 7 * DAY_MINUTES


def minute_of_day(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def run_minutes(start_time: str, end_time: str) -> int:
    """Length of a run. An end at or before the start means the next day."""
    return (minute_of_day(end_time) - minute_of_day(start_time)) % DAY_MINUTES or DAY_MINUTES


def overlaps(first: RelaySchedule, second: RelaySchedule) -> bool:
    """Whether two schedules are ever on at the same time. Back-to-back runs do not overlap."""
    first_length = run_minutes(first.start_time, first.end_time)
    second_length = run_minutes(second.start_time, second.end_time)
    for first_day in first.days:
        for second_day in second.days:
            gap = (
                second_day * DAY_MINUTES + minute_of_day(second.start_time)
                - first_day * DAY_MINUTES - minute_of_day(first.start_time)
            ) % WEEK_MINUTES
            if gap < first_length or WEEK_MINUTES - gap < second_length:
                return True
    return False


def _runs(schedule: RelaySchedule, tz: tzinfo, around: datetime, offsets: Iterable[int]) -> Iterator[tuple[datetime, datetime]]:
    """Planned (start, end) in UTC for the local days at the given offsets from `around`."""
    today = around.astimezone(tz).date()
    crosses_midnight = minute_of_day(schedule.end_time) <= minute_of_day(schedule.start_time)
    for offset in offsets:
        day = today + timedelta(days=offset)
        if day.weekday() not in schedule.days:
            continue
        end_day = day + timedelta(days=1) if crosses_midnight else day
        start = datetime.combine(day, time.fromisoformat(schedule.start_time), tz)
        end = datetime.combine(end_day, time.fromisoformat(schedule.end_time), tz)
        yield start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def next_start(schedule: RelaySchedule, tz: tzinfo, now: datetime) -> datetime | None:
    if not schedule.enabled:
        return None
    return next((start for start, _ in _runs(schedule, tz, now, range(8)) if start > now), None)


def due_run(schedule: RelaySchedule, tz: tzinfo, now: datetime) -> tuple[datetime, datetime] | None:
    """The latest planned run that has started and was not handled yet."""
    if not schedule.enabled:
        return None
    for start, end in _runs(schedule, tz, now, range(0, -8, -1)):
        if start > now:
            continue
        # Saving a schedule at 06:10 must not start the 06:00 run.
        if start < ensure_utc(schedule.effective_from):
            return None
        handled = schedule.last_run_at is not None and ensure_utc(schedule.last_run_at) >= start
        return None if handled else (start, end)
    return None


async def find_due_schedules(db: AsyncSession, now: datetime) -> list[tuple[UUID, UUID]]:
    """(schedule id, channel id) of every schedule of an active station that should start now."""
    rows = await db.execute(
        select(RelaySchedule, Farm.timezone)
        .join(Farm, Farm.id == RelaySchedule.farm_id)
        .join(RelayChannel, RelayChannel.id == RelaySchedule.channel_id)
        .join(Device, Device.id == RelayChannel.station_id)
        .where(
            RelaySchedule.enabled.is_(True),
            Farm.status == FarmStatus.ACTIVE,
            Device.status == DeviceStatus.ACTIVE,
        )
    )
    return [
        (schedule.id, schedule.channel_id)
        for schedule, tz_name in rows
        if due_run(schedule, resolve_tz(tz_name), now)
    ]


async def start_due_schedule(
    db: AsyncSession, schedule_id: UUID, channel_id: UUID, now: datetime
) -> IssuedRelayCommand | None:
    """Claim one planned run and create its command. The caller commits, then sends it.

    Returns None when there is nothing to send: already handled, missed, or the channel is still
    waiting for another command. In that last case the run stays due until START_GRACE is over.
    """
    # Every change to a channel's schedules takes this lock first, so the schedule cannot change below.
    channel = await db.scalar(select(RelayChannel).where(RelayChannel.id == channel_id).with_for_update())
    schedule = await db.scalar(
        select(RelaySchedule).where(RelaySchedule.id == schedule_id).execution_options(populate_existing=True)
    )
    if channel is None or schedule is None:
        return None
    farm_tz = resolve_tz(await db.scalar(select(Farm.timezone).where(Farm.id == schedule.farm_id)))
    run = due_run(schedule, farm_tz, now)
    if run is None:
        return None
    start, end = run
    remaining = end - now
    if now - start > START_GRACE or remaining < MIN_RUN:
        schedule.last_run_at = start
        schedule.last_run_error = MISSED_REASON
        return None

    issued = await create_relay_command(
        db, channel,
        target_state="ON",
        duration_seconds=round(remaining.total_seconds()),
        issued_by_id=schedule.updated_by_id,
        origin=f"schedule {schedule.start_time}-{schedule.end_time}",
        now=now,
        schedule_id=schedule.id,
    )
    if issued is not None:
        schedule.last_run_at = start
        schedule.last_run_error = None
    return issued
