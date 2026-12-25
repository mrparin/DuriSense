import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from uuid import UUID

from paho.mqtt import publish as mqtt_publish
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.config import get_settings
from app.domains.identity.models import User
from app.domains.operations.models import FarmActivity, RelayChannel, RelayCommand, RelayCommandEvent, RelayCommandState
from app.domains.operations.relay_reports import (
    ensure_utc,
    expire_pending_commands,
    is_state_confirmed,
    latest_commands,
    pulse_deadline,
)
from app.domains.operations.schemas import (
    DispatchRelayCommandRequest,
    FarmActivityCreate,
    FarmActivityResponse,
    RelayChannelResponse,
    RelayChannelUpdate,
    RelayCommandResponse,
)
from app.domains.registry.access import can_control_relays, check_farm_access
from app.domains.registry.models import Device, DeviceKind, DeviceStatus, Farm, Plot

MQTT_PUBLISH_TIMEOUT_SECONDS = 5

logger = logging.getLogger("durisense-operations")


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
    can_control = await can_control_relays(db, farm_id, user)

    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm_id))).all()}
    stations = {d.id: d for d in (await db.scalars(select(Device).where(Device.farm_id == farm_id))).all()}

    res: list[RelayChannelResponse] = []
    for ch in channels:
        st = stations.get(ch.station_id)
        command = latest.get(ch.id)
        deadline = pulse_deadline(executed.get(ch.id)) if ch.reported_state == "ON" else None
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
            desired_state=ch.desired_state,
            reported_state=ch.reported_state,
            last_command_at=ensure_utc(ch.last_command_at) if ch.last_command_at else None,
            last_ack_at=ensure_utc(ch.last_ack_at) if ch.last_ack_at else None,
            active_duration_seconds=executed[ch.id].duration_seconds if deadline else None,
            auto_off_at=deadline,
            remaining_seconds=max(0, round((deadline - now).total_seconds())) if deadline else None,
            command_id=command.id if command else None,
            command_state=command.state if command else None,
            failure_reason=command.failure_reason if command else None,
            state_confirmed=is_state_confirmed(ch, command, deadline, now),
            can_control=can_control,
        ))

    return res


async def rename_relay_channel(
    db: AsyncSession, farm_id: UUID, channel_id: UUID, req: RelayChannelUpdate, user: User
) -> tuple[RelayChannel, str] | None:
    """Change the labels people see. Returns the channel and its previous name; the caller commits.

    Commands address a relay by station and channel number, so this never affects the device.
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
    return channel, previous_name


@dataclass
class IssuedRelayCommand:
    command: RelayCommand
    topic: str
    payload: dict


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

    now = now_utc()
    await expire_pending_commands(db, now, farm_id=farm_id)
    await db.flush()
    pending = await db.scalar(select(RelayCommand.id).where(
        RelayCommand.channel_id == channel.id,
        RelayCommand.state == RelayCommandState.PENDING,
    ).limit(1))
    if pending:
        raise APIError(409, "RELAY_COMMAND_PENDING", "The previous command is still waiting for the device")

    station = await db.scalar(select(Device).where(Device.id == channel.station_id))
    command = RelayCommand(
        tenant_id=farm.tenant_id,
        farm_id=farm.id,
        channel_id=channel.id,
        issued_by_id=user.id,
        target_state=req.target_state,
        duration_seconds=req.duration_seconds if req.target_state == "ON" else None,
        state=RelayCommandState.PENDING,
        created_at=now,
    )
    db.add(command)
    await db.flush()
    db.add(RelayCommandEvent(
        command_id=command.id,
        event_type="ISSUED",
        details=f"Command issued by {user.email}: Set Ch {channel.channel_number} ({channel.display_name}) to {req.target_state}",
        created_at=now,
    ))
    channel.desired_state = req.target_state
    channel.last_command_at = now

    plot_segment = str(channel.plot_id) if channel.plot_id else "unassigned"
    return IssuedRelayCommand(
        command=command,
        topic=f"durian/{farm.tenant_id}/{farm.id}/{plot_segment}/{station.device_code}/relay/command",
        payload={
            "schema_version": "1.0",
            "command_id": str(command.id),
            "type": "SET_RELAY",
            "relay_channel": channel.channel_number,
            "desired_state": command.target_state,
            "duration_seconds": command.duration_seconds,
            "issued_at": now.isoformat(),
            "expires_at": command.expires_at.isoformat(),
        },
    )


async def publish_relay_message(topic: str, payload: dict) -> None:
    settings = get_settings()
    await asyncio.wait_for(
        asyncio.to_thread(
            mqtt_publish.single,
            topic,
            payload=json.dumps(payload),
            hostname=settings.mqtt_host,
            port=settings.mqtt_port,
            qos=1,
        ),
        timeout=MQTT_PUBLISH_TIMEOUT_SECONDS,
    )


async def send_relay_command(db: AsyncSession, issued: IssuedRelayCommand) -> RelayCommandResponse:
    """Hand the command to the broker. Success only means PENDING; the device ACK arrives via the ingestor."""
    sent_at = now_utc()
    try:
        await publish_relay_message(issued.topic, issued.payload)
    except Exception as exc:
        logger.exception("Could not publish relay command %s", issued.command.id)
        command = await db.scalar(
            select(RelayCommand).where(RelayCommand.id == issued.command.id)
            .with_for_update().execution_options(populate_existing=True)
        )
        if command.state == RelayCommandState.PENDING:
            command.state = RelayCommandState.FAILED
            command.failure_reason = "ส่งคำสั่งไปไม่ถึงอุปกรณ์"
            db.add(RelayCommandEvent(
                command_id=command.id,
                event_type="FAILED",
                details=f"MQTT publish failed: {type(exc).__name__}",
                created_at=now_utc(),
            ))
        await db.commit()
        raise APIError(503, "RELAY_DISPATCH_FAILED", "The command could not be sent to the device") from exc

    db.add(RelayCommandEvent(
        command_id=issued.command.id,
        event_type="DISPATCHED",
        details=f"Published to {issued.topic}",
        created_at=sent_at,
    ))
    await db.commit()
    return RelayCommandResponse.model_validate(issued.command)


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
