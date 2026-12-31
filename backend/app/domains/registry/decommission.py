"""Taking a device or a farm out of use. Readings and history stay."""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.domains.identity.service import now_utc
from app.domains.operations.models import AutoWatering, RelayChannel, RelaySchedule
from app.domains.registry.models import (
    DecommissionRecord,
    Device,
    DeviceKind,
    DeviceStatus,
    SensorAssignment,
)
from app.domains.registry.station_credentials import lock_station, revoke_station_credential
from app.domains.telemetry.queries import as_utc, last_heard_times
from app.domains.telemetry.service import LATE_AFTER


async def refuse_while_running(db: AsyncSession, *, farm_id: UUID | None = None, station_id: UUID | None = None) -> None:
    """Without its station or farm nobody could switch a pump off here any more.

    A station that has been silent for long does not count: it hears no command anyway, and a broken one must be removable.
    """
    query = select(RelayChannel.station_id, RelayChannel.last_ack_at).join(Device, Device.id == RelayChannel.station_id).where(
        RelayChannel.reported_state == "ON", Device.status == DeviceStatus.ACTIVE,
    )
    if farm_id:
        query = query.where(RelayChannel.farm_id == farm_id)
    if station_id:
        query = query.where(RelayChannel.station_id == station_id)
    running = (await db.execute(query)).all()
    if not running:
        return
    # A board that only switches pumps measures nothing, but it does report the state of its relays.
    heard = [as_utc(reported) for _, reported in running if reported]
    heard += (await last_heard_times(db, list({station for station, _ in running}))).values()
    if any(at >= now_utc() - LATE_AFTER for at in heard):
        raise APIError(409, "PUMP_STILL_RUNNING", "A pump or valve is still on")


async def retire_device(db: AsyncSession, device: Device, actor_id: UUID, reason: str) -> None:
    """The caller checks the rights, writes the audit log and commits."""
    timestamp = now_utc()
    await lock_station(db, device.id)
    device.status = DeviceStatus.DECOMMISSIONED
    await revoke_station_credential(db, device.id)
    installed = SensorAssignment.sensor_id if device.kind == DeviceKind.SOIL_SENSOR else SensorAssignment.station_id
    await db.execute(update(SensorAssignment).where(installed == device.id, SensorAssignment.valid_to.is_(None)).values(valid_to=timestamp))
    db.add(DecommissionRecord(device_id=device.id, actor_id=actor_id, reason=reason, created_at=timestamp))


async def stop_automatic_watering(db: AsyncSession, farm_id: UUID) -> int:
    """Switch off every schedule and automatic watering of a farm. Returns how many there were."""
    stopped = 0
    for model in (RelaySchedule, AutoWatering):
        result = await db.execute(update(model).where(model.farm_id == farm_id, model.enabled.is_(True)).values(enabled=False))
        stopped += result.rowcount
    return stopped
