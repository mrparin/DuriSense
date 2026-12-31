from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.dependencies import AuthContext, csrf_protected, current_auth
from app.domains.identity.service import audit
from app.domains.operations import service, watering_modes
from app.domains.operations.schemas import (
    DispatchRelayCommandRequest,
    FarmActivityCreate,
    FarmActivityResponse,
    RelayChannelResponse,
    RelayChannelUpdate,
    RelayCommandResponse,
    RelayScheduleResponse,
    RelayScheduleWrite,
    WateringModesResponse,
    WateringModeWrite,
)
from app.api.errors import APIError

router = APIRouter(tags=["Operations"])


@router.get("/farms/{farm_id}/relays", response_model=list[RelayChannelResponse])
async def get_farm_relays(
    farm_id: UUID = Path(...),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    channels = await service.get_farm_relay_channels(db, farm_id, auth.user)
    if channels is None:
        raise APIError(404, "FARM_NOT_FOUND", "Farm not found or access denied")
    return channels


@router.patch("/farms/{farm_id}/relays/{channel_id}", response_model=RelayChannelResponse)
async def rename_relay_channel(
    request: Request,
    farm_id: UUID = Path(...),
    channel_id: UUID = Path(...),
    req: RelayChannelUpdate = ...,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    renamed = await service.rename_relay_channel(db, farm_id, channel_id, req, auth.user)
    if renamed is None:
        raise APIError(404, "RELAY_CHANNEL_NOT_FOUND", "Relay channel not found or access denied")
    channel, previous_name = renamed
    await audit(
        db,
        request.state.request_id,
        "operations.relay_channel_renamed",
        "relay_channel",
        channel.id,
        actor_id=auth.user.id,
        tenant_id=channel.tenant_id,
        detail={
            "farm_id": str(farm_id), "previous_name": previous_name, "display_name": channel.display_name,
            "contact_mode": channel.contact_mode, "power_on_state": channel.power_on_state,
        },
    )
    await db.commit()
    channels = await service.get_farm_relay_channels(db, farm_id, auth.user)
    return next(item for item in channels if item.id == channel_id)


@router.post("/farms/{farm_id}/relays/{channel_id}/command", response_model=RelayCommandResponse, status_code=202)
async def dispatch_relay_command(
    request: Request,
    farm_id: UUID = Path(...),
    channel_id: UUID = Path(...),
    req: DispatchRelayCommandRequest = ...,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    issued = await service.issue_relay_command(db, farm_id, channel_id, req, auth.user)
    if issued is None:
        raise APIError(404, "RELAY_CHANNEL_NOT_FOUND", "Relay channel not found or access denied")
    await audit(
        db,
        request.state.request_id,
        "operations.relay_command_issued",
        "relay_command",
        issued.command.id,
        actor_id=auth.user.id,
        tenant_id=issued.command.tenant_id,
        detail={
            "farm_id": str(farm_id),
            "channel_id": str(channel_id),
            "target_state": issued.command.target_state,
            "duration_seconds": issued.command.duration_seconds,
        },
    )
    await db.commit()
    return await service.send_relay_command(db, issued)


async def save_relay_schedule(request, db, auth, farm_id, channel_id, req, schedule_id=None) -> RelayScheduleResponse:
    saved = await service.save_relay_schedule(db, farm_id, channel_id, req, auth.user, schedule_id)
    if saved is None:
        raise APIError(404, "RELAY_CHANNEL_NOT_FOUND", "Relay channel not found or access denied")
    farm, schedule = saved
    await audit(
        db,
        request.state.request_id,
        "operations.relay_schedule_updated" if schedule_id else "operations.relay_schedule_created",
        "relay_schedule",
        schedule.id,
        actor_id=auth.user.id,
        tenant_id=farm.tenant_id,
        detail={"farm_id": str(farm_id), "channel_id": str(channel_id), **req.model_dump()},
    )
    await db.commit()
    return (await service.schedule_responses(db, farm, [schedule]))[0]


@router.post("/farms/{farm_id}/relays/{channel_id}/schedules", response_model=RelayScheduleResponse, status_code=201)
async def create_relay_schedule(
    request: Request,
    farm_id: UUID = Path(...),
    channel_id: UUID = Path(...),
    req: RelayScheduleWrite = ...,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    return await save_relay_schedule(request, db, auth, farm_id, channel_id, req)


@router.put("/farms/{farm_id}/relays/{channel_id}/schedules/{schedule_id}", response_model=RelayScheduleResponse)
async def update_relay_schedule(
    request: Request,
    farm_id: UUID = Path(...),
    channel_id: UUID = Path(...),
    schedule_id: UUID = Path(...),
    req: RelayScheduleWrite = ...,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    return await save_relay_schedule(request, db, auth, farm_id, channel_id, req, schedule_id)


@router.delete("/farms/{farm_id}/relays/{channel_id}/schedules/{schedule_id}", status_code=204)
async def delete_relay_schedule(
    request: Request,
    farm_id: UUID = Path(...),
    channel_id: UUID = Path(...),
    schedule_id: UUID = Path(...),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    deleted = await service.delete_relay_schedule(db, farm_id, channel_id, schedule_id, auth.user)
    if deleted is None:
        raise APIError(404, "RELAY_CHANNEL_NOT_FOUND", "Relay channel not found or access denied")
    await audit(
        db,
        request.state.request_id,
        "operations.relay_schedule_deleted",
        "relay_schedule",
        schedule_id,
        actor_id=auth.user.id,
        tenant_id=deleted.tenant_id,
        detail={
            "farm_id": str(farm_id), "channel_id": str(channel_id),
            "start_time": deleted.start_time, "end_time": deleted.end_time, "days": deleted.days,
        },
    )
    await db.commit()
    return None


@router.get("/farms/{farm_id}/watering-modes", response_model=WateringModesResponse)
async def get_watering_modes(
    farm_id: UUID = Path(...),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    modes = await watering_modes.get_watering_modes(db, farm_id, auth.user)
    if modes is None:
        raise APIError(404, "FARM_NOT_FOUND", "Farm not found or access denied")
    return modes


@router.put("/farms/{farm_id}/plots/{plot_id}/watering-mode", response_model=WateringModesResponse)
async def save_watering_mode(
    request: Request,
    farm_id: UUID = Path(...),
    plot_id: UUID = Path(...),
    req: WateringModeWrite = ...,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    saved = await watering_modes.save_watering_mode(db, farm_id, plot_id, req, auth.user)
    if saved is None:
        raise APIError(404, "FARM_NOT_FOUND", "Farm not found or access denied")
    await audit(
        db,
        request.state.request_id,
        "operations.watering_mode_changed",
        "plot",
        plot_id,
        actor_id=auth.user.id,
        tenant_id=saved.farm.tenant_id,
        detail={"farm_id": str(farm_id), **req.model_dump(mode="json")},
    )
    await db.commit()
    if saved.still_open:
        try:
            issued = await service.issue_relay_command(
                db, farm_id, saved.still_open, DispatchRelayCommandRequest(target_state="OFF"), auth.user
            )
            await db.commit()
            await service.send_relay_command(db, issued)
        except APIError:
            # The order to open is seconds old and still waits for its answer. The pump closes by itself, and the page shows it.
            await db.rollback()
    return await watering_modes.get_watering_modes(db, farm_id, auth.user)


@router.get("/farms/{farm_id}/activities", response_model=list[FarmActivityResponse])
async def get_farm_activities(
    farm_id: UUID = Path(...),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    activities = await service.get_farm_activities(db, farm_id, auth.user)
    if activities is None:
        raise APIError(404, "FARM_NOT_FOUND", "Farm not found or access denied")
    return activities


@router.post("/farms/{farm_id}/activities", response_model=FarmActivityResponse, status_code=201)
async def create_farm_activity(
    farm_id: UUID = Path(...),
    req: FarmActivityCreate = ...,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    activity = await service.create_farm_activity(db, farm_id, req, auth.user)
    if activity is None:
        raise APIError(404, "FARM_NOT_FOUND", "Farm not found or access denied")
    return activity


@router.delete("/farms/{farm_id}/activities/{activity_id}", status_code=204)
async def delete_farm_activity(
    farm_id: UUID = Path(...),
    activity_id: UUID = Path(...),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    success = await service.delete_farm_activity(db, farm_id, activity_id, auth.user)
    if not success:
        raise APIError(404, "ACTIVITY_NOT_FOUND", "Farm activity not found or access denied")
    return None
