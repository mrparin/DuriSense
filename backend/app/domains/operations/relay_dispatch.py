"""Create relay commands and hand them to the broker.

Shared by the API and the schedule runner in the MQTT ingestor, so it must not depend on the web layer.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from uuid import UUID

from paho.mqtt import publish as mqtt_publish
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.mqtt import broker_login, broker_tls
from app.domains.operations.models import RelayChannel, RelayCommand, RelayCommandEvent, RelayCommandState
from app.domains.operations.relay_reports import expire_pending_commands
from app.domains.registry.models import Device

MQTT_PUBLISH_TIMEOUT_SECONDS = 5

logger = logging.getLogger("durisense-operations")


@dataclass
class IssuedRelayCommand:
    command: RelayCommand
    topic: str
    payload: dict


async def create_relay_command(
    db: AsyncSession,
    channel: RelayChannel,
    *,
    target_state: str,
    duration_seconds: int | None,
    issued_by_id: UUID,
    origin: str,
    now: datetime,
    schedule_id: UUID | None = None,
) -> IssuedRelayCommand | None:
    """Create a PENDING command, or return None while the previous one still waits for the device.

    The caller must hold the channel's row lock, so that requests for one channel queue up behind the
    pending check, and must commit before sending, so that a fast ACK finds the row.
    """
    await expire_pending_commands(db, now, farm_id=channel.farm_id)
    await db.flush()
    pending = await db.scalar(select(RelayCommand.id).where(
        RelayCommand.channel_id == channel.id,
        RelayCommand.state == RelayCommandState.PENDING,
    ).limit(1))
    if pending:
        return None

    station = await db.scalar(select(Device).where(Device.id == channel.station_id))
    command = RelayCommand(
        tenant_id=channel.tenant_id,
        farm_id=channel.farm_id,
        channel_id=channel.id,
        issued_by_id=issued_by_id,
        schedule_id=schedule_id,
        target_state=target_state,
        duration_seconds=duration_seconds if target_state == "ON" else None,
        state=RelayCommandState.PENDING,
        created_at=now,
    )
    db.add(command)
    await db.flush()
    db.add(RelayCommandEvent(
        command_id=command.id,
        event_type="ISSUED",
        details=f"Command issued by {origin}: Set Ch {channel.channel_number} ({channel.display_name}) to {target_state}",
        created_at=now,
    ))
    channel.desired_state = target_state
    channel.last_command_at = now

    plot_segment = str(channel.plot_id) if channel.plot_id else "unassigned"
    return IssuedRelayCommand(
        command=command,
        topic=f"durian/{channel.tenant_id}/{channel.farm_id}/{plot_segment}/{station.device_code}/relay/command",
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
            auth=broker_login(settings),
            tls=broker_tls(settings),
        ),
        timeout=MQTT_PUBLISH_TIMEOUT_SECONDS,
    )


async def send_issued_command(db: AsyncSession, issued: IssuedRelayCommand) -> bool:
    """Hand the command to the broker and commit. True only means PENDING; the ACK arrives via the ingestor."""
    sent_at = datetime.now(timezone.utc)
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
                created_at=datetime.now(timezone.utc),
            ))
        await db.commit()
        return False

    db.add(RelayCommandEvent(
        command_id=issued.command.id,
        event_type="DISPATCHED",
        details=f"Published to {issued.topic}",
        created_at=sent_at,
    ))
    await db.commit()
    return True
