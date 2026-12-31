from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.timezones import resolve_tz
from app.domains.identity.models import User
from app.domains.operations.models import AutoWatering, FarmActivity, RelayChannel, RelaySchedule
from app.domains.operations.relay_dispatch import IssuedRelayCommand, create_relay_command, send_issued_command
from app.domains.operations.relay_reports import (
    ensure_utc,
    expire_pending_commands,
    is_state_confirmed,
    latest_commands,
    pulse_deadline,
)
from app.domains.operations.relay_schedules import last_run_results, next_start, overlaps
from app.domains.operations.schemas import (
    ContactMode,
    DispatchRelayCommandRequest,
    FarmActivityCreate,
    FarmActivityResponse,
    RelayChannelResponse,
    RelayChannelUpdate,
    RelayCommandResponse,
    RelayScheduleResponse,
    RelayScheduleWrite,
)
from app.domains.registry.access import can_control_relays, check_farm_access
from app.domains.registry.models import Device, DeviceCredential, DeviceKind, DeviceStatus, Farm, Plot
from app.domains.telemetry.queries import last_reading_times, latest_health
from app.domains.telemetry.service import determine_device_health_status


# Time for the simulator to leave after a person has made the password for a real board.
HANDOVER = timedelta(minutes=1)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


async def ensure_default_relay_channels(db: AsyncSession, farm_id: UUID) -> list[RelayChannel]:
    """Ensure default 4 relay channels exist for each station in the farm."""
    farm = await db.scalar(select(Farm).where(Farm.id == farm_id))
    if not farm:
        return []

    stations = (await db.scalars(
        select(Device).where(
            Device.farm_id == farm_id,
            Device.kind == DeviceKind.WEATHER_STATION,
            Device.status == DeviceStatus.ACTIVE,
        )
    )).all()

    existing_channels = (await db.scalars(select(RelayChannel).where(RelayChannel.farm_id == farm_id))).all()
    channel_map = {(ch.station_id, ch.channel_number): ch for ch in existing_channels}

    default_names = {
        1: ("ปั๊มน้ำหลัก", 26, "ปั๊มน้ำแรงดันสูงจ่ายเข้าสวน"),
        2: ("วาล์วรดน้ำ โซน 1", 27, "วาล์วมินิสปริงเกลอร์ แปลงโซน 1"),
        3: ("วาล์วรดน้ำ โซน 2", 25, "วาล์วมินิสปริงเกลอร์ แปลงโซน 2"),
        4: ("ปั๊มผสมปุ๋ย", 18, "ปั๊มจ่ายปุ๋ยเข้าระบบน้ำ"),
    }

    added = False
    for st in stations:
        for ch_num in range(1, 5):
            if (st.id, ch_num) not in channel_map:
                name, pin, desc_text = default_names[ch_num]
                new_ch = RelayChannel(
                    tenant_id=farm.tenant_id,
                    farm_id=farm.id,
                    plot_id=st.plot_id,
                    station_id=st.id,
                    channel_number=ch_num,
                    display_name=name,
                    gpio_pin=pin,
                    description=desc_text,
                    desired_state="OFF",
                    reported_state="OFF",
                )
                db.add(new_ch)
                added = True

    if added:
        await db.commit()

    return (await db.scalars(
        select(RelayChannel)
        .where(RelayChannel.farm_id == farm_id)
        .order_by(RelayChannel.station_id.asc(), RelayChannel.channel_number.asc())
    )).all()


async def stations_last_heard(db: AsyncSession, channels: Iterable[RelayChannel]) -> dict[UUID, datetime]:
    """When each station last sent anything: a reading, a battery report or a relay report."""
    channels = list(channels)
    station_ids = {channel.station_id for channel in channels}
    heard = await last_reading_times(db, station_ids)
    reports = [(station_id, health.recorded_at) for station_id, health in (await latest_health(db, station_ids)).items()]
    reports += [(channel.station_id, channel.last_ack_at) for channel in channels if channel.last_ack_at]
    for station_id, at in reports:
        heard[station_id] = max(ensure_utc(at), heard.get(station_id, ensure_utc(at)))
    return heard


def is_connected(last_heard: datetime | None) -> bool:
    """The same limit as "ขาดการติดต่อ" on the devices page."""
    return determine_device_health_status(last_heard) in ("ONLINE", "DEGRADED")


async def real_boards_since(db: AsyncSession, station_ids: Iterable[UUID]) -> dict[UUID, datetime]:
    """From when on the reports of a station come from the real board that a person made the password for."""
    return {
        station_id: ensure_utc(made_at) + HANDOVER for station_id, made_at in await db.execute(
            select(DeviceCredential.device_id, DeviceCredential.created_at).where(
                DeviceCredential.device_id.in_(set(station_ids)),
                DeviceCredential.revoked_at.is_(None),
                DeviceCredential.issued_by.is_not(None),
            )
        )
    }


def state_reported_at(channel: RelayChannel, real_since: datetime | None) -> datetime | None:
    """When the control box last told the state. None: it never did, so nobody knows whether the pump is on.

    What the simulator said before a real board took over does not count.
    """
    at = ensure_utc(channel.last_ack_at) if channel.last_ack_at else None
    return None if at is None or (real_since is not None and at < real_since) else at


async def get_farm_relay_channels(db: AsyncSession, farm_id: UUID, user: User) -> list[RelayChannelResponse] | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    now = now_utc()
    if await expire_pending_commands(db, now, farm_id=farm_id):
        await db.commit()

    channels = await ensure_default_relay_channels(db, farm_id)
    channel_ids = [ch.id for ch in channels]
    latest = await latest_commands(db, channel_ids)
    executed = await latest_commands(db, channel_ids, executed_only=True)
    heard = await stations_last_heard(db, channels)
    real_since = await real_boards_since(db, (ch.station_id for ch in channels))
    can_control = await can_control_relays(db, farm_id, user)

    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm_id))).all()}
    stations = {d.id: d for d in (await db.scalars(select(Device).where(Device.farm_id == farm_id))).all()}

    schedules = (await db.scalars(
        select(RelaySchedule).where(RelaySchedule.farm_id == farm_id).order_by(RelaySchedule.start_time, RelaySchedule.id)
    )).all()
    stopped = {ch.id for ch in channels if stations[ch.station_id].status != DeviceStatus.ACTIVE}
    by_channel: dict[UUID, list[RelayScheduleResponse]] = {}
    for item in await schedule_responses(db, farm, schedules, stopped):
        by_channel.setdefault(item.channel_id, []).append(item)

    res: list[RelayChannelResponse] = []
    for ch in channels:
        st = stations.get(ch.station_id)
        command = latest.get(ch.id)
        deadline = pulse_deadline(executed.get(ch.id)) if ch.reported_state == "ON" else None
        reported_at = state_reported_at(ch, real_since.get(ch.station_id))
        res.append(RelayChannelResponse(
            id=ch.id,
            farm_id=ch.farm_id,
            plot_id=ch.plot_id,
            plot_name=plots.get(ch.plot_id) if ch.plot_id else None,
            station_id=ch.station_id,
            station_code=st.device_code if st else "STATION-01",
            channel_number=ch.channel_number,
            display_name=ch.display_name,
            gpio_pin=ch.gpio_pin,
            description=ch.description,
            contact_mode=ch.contact_mode,
            power_on_state=ch.power_on_state,
            desired_state=ch.desired_state,
            reported_state=ch.reported_state,
            last_command_at=ensure_utc(ch.last_command_at) if ch.last_command_at else None,
            last_ack_at=reported_at,
            active_duration_seconds=executed[ch.id].duration_seconds if deadline else None,
            auto_off_at=deadline,
            remaining_seconds=max(0, round((deadline - now).total_seconds())) if deadline else None,
            command_id=command.id if command else None,
            command_state=command.state if command else None,
            failure_reason=command.failure_reason if command else None,
            state_confirmed=reported_at is not None and is_state_confirmed(ch, command, deadline, now),
            station_online=is_connected(heard.get(ch.station_id)),
            station_last_heard_at=heard.get(ch.station_id),
            can_control=can_control,
            schedules=by_channel.get(ch.id, []),
        ))

    return res


async def rename_relay_channel(
    db: AsyncSession, farm_id: UUID, channel_id: UUID, req: RelayChannelUpdate, user: User
) -> tuple[RelayChannel, str] | None:
    """Change the labels and what people noted about the wiring. Returns the channel and its previous name; the caller commits.

    Commands address a relay by station and channel number, so this never affects the device: its own program must be set the same.
    """
    if not await check_farm_access(db, farm_id, user):
        return None
    if not await can_control_relays(db, farm_id, user):
        raise APIError(403, "FARM_MANAGER_REQUIRED", "Farm owner or manager permission is required")
    channel = await db.scalar(
        select(RelayChannel).where(RelayChannel.id == channel_id, RelayChannel.farm_id == farm_id)
    )
    if not channel:
        return None
    previous_name = channel.display_name
    channel.display_name = req.display_name
    if "description" in req.model_fields_set:
        channel.description = req.description or None
    if req.contact_mode:
        if req.contact_mode == ContactMode.NC and await db.scalar(
            select(AutoWatering.id).where(AutoWatering.channel_id == channel.id, AutoWatering.enabled.is_(True)).limit(1)
        ):
            raise APIError(409, "AUTO_WATERING_NEEDS_NO", "The system waters with this channel, which needs a normally open contact")
        channel.contact_mode = req.contact_mode.value
    if req.power_on_state:
        channel.power_on_state = req.power_on_state.value
    return channel, previous_name


async def issue_relay_command(
    db: AsyncSession,
    farm_id: UUID,
    channel_id: UUID,
    req: DispatchRelayCommandRequest,
    user: User,
) -> IssuedRelayCommand | None:
    """Create a PENDING command. The caller commits before sending it, so a fast ACK finds the row."""
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None
    if not await can_control_relays(db, farm_id, user):
        raise APIError(403, "RELAY_CONTROL_FORBIDDEN", "Relay control permission is required")

    # The row lock makes concurrent requests for one channel queue up behind the pending check.
    channel = await db.scalar(
        select(RelayChannel).where(
            RelayChannel.id == channel_id,
            RelayChannel.farm_id == farm_id,
        ).with_for_update()
    )
    if not channel:
        return None
    # Switching off is always tried: the station may only seem to be away, and trying cannot do harm.
    if req.target_state == "ON":
        of_station = await db.scalars(select(RelayChannel).where(RelayChannel.station_id == channel.station_id))
        if not is_connected((await stations_last_heard(db, of_station)).get(channel.station_id)):
            raise APIError(409, "STATION_OFFLINE", "The station has not reported for too long to be switched on")
        # Readings alone do not show that there is a control box, or whether the pump is off now.
        real_since = await real_boards_since(db, [channel.station_id])
        if state_reported_at(channel, real_since.get(channel.station_id)) is None:
            raise APIError(409, "RELAY_NEVER_REPORTED", "The control box has never reported the state of its relays")

    issued = await create_relay_command(
        db, channel,
        target_state=req.target_state,
        duration_seconds=req.duration_seconds,
        issued_by_id=user.id,
        origin=user.email,
        now=now_utc(),
    )
    if issued is None:
        raise APIError(409, "RELAY_COMMAND_PENDING", "The previous command is still waiting for the device")
    return issued


async def send_relay_command(db: AsyncSession, issued: IssuedRelayCommand) -> RelayCommandResponse:
    if not await send_issued_command(db, issued):
        raise APIError(503, "RELAY_DISPATCH_FAILED", "The command could not be sent to the device")
    return RelayCommandResponse.model_validate(issued.command)


async def schedule_responses(
    db: AsyncSession, farm: Farm, schedules: list[RelaySchedule], stopped_channels: set[UUID] = frozenset()
) -> list[RelayScheduleResponse]:
    """`stopped_channels`: channels of decommissioned stations, whose schedules never run."""
    tz, now = resolve_tz(farm.timezone), now_utc()
    results = await last_run_results(db, schedules)

    responses = []
    for schedule in schedules:
        ok, error = results[schedule.id]
        responses.append(RelayScheduleResponse(
            id=schedule.id,
            channel_id=schedule.channel_id,
            start_time=schedule.start_time,
            end_time=schedule.end_time,
            days=schedule.days,
            enabled=schedule.enabled,
            next_run_at=None if schedule.channel_id in stopped_channels else next_start(schedule, tz, now),
            last_run_at=ensure_utc(schedule.last_run_at) if schedule.last_run_at else None,
            last_run_ok=ok,
            last_run_error=error,
        ))
    return responses


async def lock_channel_for_schedules(
    db: AsyncSession, farm_id: UUID, channel_id: UUID, user: User
) -> tuple[Farm, RelayChannel] | None:
    """The runner takes the same lock, so a schedule never changes while it is being started."""
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None
    if not await can_control_relays(db, farm_id, user):
        raise APIError(403, "FARM_MANAGER_REQUIRED", "Farm owner or manager permission is required")
    channel = await db.scalar(
        select(RelayChannel).where(RelayChannel.id == channel_id, RelayChannel.farm_id == farm_id).with_for_update()
    )
    return (farm, channel) if channel else None


async def find_schedule(db: AsyncSession, channel_id: UUID, schedule_id: UUID) -> RelaySchedule:
    schedule = await db.scalar(
        select(RelaySchedule).where(RelaySchedule.id == schedule_id, RelaySchedule.channel_id == channel_id)
    )
    if not schedule:
        raise APIError(404, "RELAY_SCHEDULE_NOT_FOUND", "Relay schedule not found")
    return schedule


async def save_relay_schedule(
    db: AsyncSession, farm_id: UUID, channel_id: UUID, req: RelayScheduleWrite, user: User, schedule_id: UUID | None = None
) -> tuple[Farm, RelaySchedule] | None:
    """Create a schedule, or replace the one with `schedule_id`. The caller commits."""
    locked = await lock_channel_for_schedules(db, farm_id, channel_id, user)
    if locked is None:
        return None
    farm, channel = locked
    if schedule_id is None:
        schedule = RelaySchedule(id=uuid4(), tenant_id=farm.tenant_id, farm_id=farm.id, channel_id=channel.id)
    else:
        schedule = await find_schedule(db, channel_id, schedule_id)

    others = (await db.scalars(select(RelaySchedule).where(
        RelaySchedule.channel_id == channel.id,
        RelaySchedule.enabled.is_(True),
        RelaySchedule.id != schedule.id,
    ))).all()
    schedule.start_time, schedule.end_time = req.start_time, req.end_time
    schedule.days, schedule.enabled = req.days, req.enabled
    if schedule.enabled and any(overlaps(schedule, other) for other in others):
        raise APIError(409, "RELAY_SCHEDULE_OVERLAP", "The channel already has a schedule at this time")
    if schedule.enabled and await db.scalar(
        select(AutoWatering.id).where(AutoWatering.channel_id == channel.id, AutoWatering.enabled.is_(True)).limit(1)
    ):
        raise APIError(409, "RELAY_SCHEDULE_AUTO_WATERING", "The system orders this channel by itself")
    schedule.effective_from = now_utc()
    schedule.updated_by_id = user.id
    db.add(schedule)
    await db.flush()
    return farm, schedule


async def delete_relay_schedule(
    db: AsyncSession, farm_id: UUID, channel_id: UUID, schedule_id: UUID, user: User
) -> RelaySchedule | None:
    if await lock_channel_for_schedules(db, farm_id, channel_id, user) is None:
        return None
    schedule = await find_schedule(db, channel_id, schedule_id)
    await db.delete(schedule)
    return schedule


async def get_farm_activities(db: AsyncSession, farm_id: UUID, user: User) -> list[FarmActivityResponse] | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    query = select(FarmActivity).where(FarmActivity.farm_id == farm_id).order_by(desc(FarmActivity.performed_at))
    activities = (await db.scalars(query)).all()

    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm_id))).all()}
    users = {u.id: u.full_name or u.email for u in (await db.scalars(select(User))).all()}

    res: list[FarmActivityResponse] = []
    for act in activities:
        res.append(FarmActivityResponse(
            id=act.id,
            farm_id=act.farm_id,
            plot_id=act.plot_id,
            plot_name=plots.get(act.plot_id) if act.plot_id else None,
            recorded_by_id=act.recorded_by_id,
            recorded_by_name=users.get(act.recorded_by_id, "เจ้าของสวน"),
            activity_type=act.activity_type,
            title=act.title,
            description=act.description,
            performed_at=act.performed_at,
            volume_liters=act.volume_liters,
            product_name=act.product_name,
            amount_kg=act.amount_kg,
            harvest_weight_kg=act.harvest_weight_kg,
            created_at=act.created_at,
        ))

    return res


async def create_farm_activity(
    db: AsyncSession,
    farm_id: UUID,
    req: FarmActivityCreate,
    user: User,
) -> FarmActivityResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    now = now_utc()
    activity = FarmActivity(
        tenant_id=farm.tenant_id,
        farm_id=farm.id,
        plot_id=req.plot_id,
        recorded_by_id=user.id,
        activity_type=req.activity_type,
        title=req.title,
        description=req.description,
        performed_at=req.performed_at or now,
        volume_liters=req.volume_liters,
        product_name=req.product_name,
        amount_kg=req.amount_kg,
        harvest_weight_kg=req.harvest_weight_kg,
        created_at=now,
    )
    db.add(activity)
    await db.commit()
    await db.refresh(activity)

    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm_id))).all()}

    return FarmActivityResponse(
        id=activity.id,
        farm_id=activity.farm_id,
        plot_id=activity.plot_id,
        plot_name=plots.get(activity.plot_id) if activity.plot_id else None,
        recorded_by_id=activity.recorded_by_id,
        recorded_by_name=user.full_name or user.email,
        activity_type=activity.activity_type,
        title=activity.title,
        description=activity.description,
        performed_at=activity.performed_at,
        volume_liters=activity.volume_liters,
        product_name=activity.product_name,
        amount_kg=activity.amount_kg,
        harvest_weight_kg=activity.harvest_weight_kg,
        created_at=activity.created_at,
    )


async def delete_farm_activity(db: AsyncSession, farm_id: UUID, activity_id: UUID, user: User) -> bool:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return False

    activity = await db.scalar(
        select(FarmActivity).where(
            FarmActivity.id == activity_id,
            FarmActivity.farm_id == farm_id,
        )
    )
    if not activity:
        return False

    await db.delete(activity)
    await db.commit()
    return True
