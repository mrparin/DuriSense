"""Who waters a plot: people, or the system by ordering the pump. The orders themselves are in telemetry/auto_watering.py."""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.timezones import resolve_tz
from app.domains.alerts.models import AlertEvent
from app.domains.identity.models import User
from app.domains.operations.models import AutoRunState, AutoWatering, RelayChannel, RelayCommand, RelaySchedule
from app.domains.operations.relay_reports import ensure_utc
from app.domains.operations.relay_stops import run_end
from app.domains.operations.schemas import (
    StageWatering, WateringMode, WateringModeItem, WateringModesResponse, WateringModeWrite,
)
from app.domains.registry.access import can_control_relays, check_farm_access
from app.domains.registry.models import Device, DeviceKind, DeviceStatus, Farm, GrowthStage, Plot
from app.domains.registry.station_credentials import only_simulated
from app.domains.telemetry.auto_watering import IN_PROGRESS, RUN_NOTICE, STOP_NOTICE, UNRESOLVED, close_alerts
from app.domains.telemetry.watering import plan_watering


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


async def _plots_with_sensor(db: AsyncSession, farm_id: UUID) -> set[UUID]:
    return set(await db.scalars(select(Device.plot_id).where(
        Device.farm_id == farm_id, Device.kind == DeviceKind.SOIL_SENSOR, Device.status == DeviceStatus.ACTIVE,
        Device.plot_id.is_not(None),
    )))


def _missing(plot: Plot, has_sensor: bool) -> list[str]:
    """What the system must know before it can water the plot."""
    known = {
        "SOIL_SENSOR": has_sensor,
        "EMITTERS": plot.emitters_per_tree and plot.emitter_lph,
        "CANOPY_WIDTH": plot.canopy_width_m,
        "WATERING_INTERVAL": plot.watering_every_days,
        "WATER_LIMIT": plot.water_below_pct,
    }
    return [name for name, value in known.items() if not value]


def _by_stage(plot: Plot, today: date) -> list[StageWatering]:
    result = []
    for stage in GrowthStage:
        plan = plan_watering(
            today, plot.canopy_width_m, plot.emitters_per_tree, plot.emitter_lph, None, plot.watering_every_days, stage,
        )
        if stage is GrowthStage.FLOWER_INDUCTION:
            result.append(StageWatering(stage=stage.value, minutes_low=0, minutes_high=0, litres_low=0, litres_high=0))
        elif plan.first_minutes_low is not None:
            result.append(StageWatering(
                stage=stage.value, minutes_low=plan.first_minutes_low, minutes_high=plan.first_minutes_high,
                litres_low=plan.first_litres_low, litres_high=plan.first_litres_high,
            ))
        elif plan.should_take_minutes is not None:
            litres = plan.give_litres_a_day * plan.every_days
            result.append(StageWatering(
                stage=stage.value, minutes_low=plan.should_take_minutes, minutes_high=plan.should_take_minutes,
                litres_low=litres, litres_high=litres,
            ))
    return result


async def get_watering_modes(db: AsyncSession, farm_id: UUID, user: User) -> WateringModesResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None
    today = now_utc().astimezone(resolve_tz(farm.timezone)).date()
    with_sensor = await _plots_with_sensor(db, farm_id)
    autos = {auto.plot_id: auto for auto in await db.scalars(select(AutoWatering).where(AutoWatering.farm_id == farm_id))}
    items = []
    for plot in await db.scalars(select(Plot).where(Plot.farm_id == farm_id, Plot.active.is_(True)).order_by(Plot.name)):
        plan = plan_watering(
            today, plot.canopy_width_m, plot.emitters_per_tree, plot.emitter_lph, plot.watering_minutes,
            plot.watering_every_days, plot.growth_stage,
        )
        item = WateringModeItem(
            plot_id=plot.id, plot_name=plot.name, mode=WateringMode.MANUAL,
            growth_stage=plot.growth_stage.value if plot.growth_stage else None,
            missing=_missing(plot, plot.id in with_sensor), minutes_now=plan.should_take_minutes or None,
            every_days=plot.watering_every_days, stages=_by_stage(plot, today),
        )
        if auto := autos.get(plot.id):
            item.mode = WateringMode.AUTO if auto.enabled else WateringMode.MANUAL
            item.channel_id, item.max_minutes = auto.channel_id, auto.max_minutes
            item.stop_reason = auto.stop_reason
            item.stopped_at = ensure_utc(auto.stopped_at) if auto.stopped_at else None
            item.last_run_at = ensure_utc(auto.last_run_at) if auto.last_run_at else None
            item.last_run_state, item.last_run_minutes = auto.last_run_state, auto.last_run_minutes
            item.last_run_from_pct, item.last_run_to_pct = auto.last_run_from_pct, auto.last_run_to_pct
        items.append(item)
    return WateringModesResponse(
        auto_available=await only_simulated(db, farm_id), can_control=await can_control_relays(db, farm_id, user), plots=items,
    )


@dataclass
class SavedMode:
    farm: Farm
    auto: AutoWatering | None  # None when people water the plot and always did
    still_open: UUID | None = None  # the pump that the system opened and that should close now


async def save_watering_mode(
    db: AsyncSession, farm_id: UUID, plot_id: UUID, req: WateringModeWrite, user: User
) -> SavedMode | None:
    """The caller commits, and then switches off the pump that is still open."""
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None
    if not await can_control_relays(db, farm_id, user):
        raise APIError(403, "FARM_MANAGER_REQUIRED", "Farm owner or manager permission is required")
    plot = await db.scalar(select(Plot).where(Plot.id == plot_id, Plot.farm_id == farm_id, Plot.active.is_(True)))
    if not plot:
        raise APIError(404, "PLOT_NOT_FOUND", "Plot not found")
    now = now_utc()
    if req.mode is WateringMode.AUTO:
        # The runner and the schedules take the same lock first.
        channel = await db.scalar(
            select(RelayChannel).where(RelayChannel.id == req.channel_id, RelayChannel.farm_id == farm_id).with_for_update()
        )
        if not channel:
            raise APIError(404, "RELAY_CHANNEL_NOT_FOUND", "Relay channel not found")
        await _check_auto(db, plot, channel)
    auto = await db.scalar(select(AutoWatering).where(AutoWatering.plot_id == plot_id).with_for_update())
    if req.mode is WateringMode.MANUAL:
        return SavedMode(farm, auto, await _switch_off(db, auto, now) if auto else None)

    if auto is None:
        auto = AutoWatering(id=uuid4(), tenant_id=farm.tenant_id, farm_id=farm_id, plot_id=plot_id)
        db.add(auto)
    auto.channel_id, auto.max_minutes, auto.enabled = channel.id, req.max_minutes, True
    auto.stop_reason = auto.stopped_at = None
    auto.updated_by_id = user.id
    await close_alerts(db, plot_id, STOP_NOTICE, "เปิดให้ระบบสั่งปั๊มอีกครั้งแล้ว", now)
    return SavedMode(farm, auto)


async def _check_auto(db: AsyncSession, plot: Plot, channel: RelayChannel) -> None:
    if not await only_simulated(db, plot.farm_id, channel.station_id):
        raise APIError(409, "AUTO_WATERING_SIMULATED_ONLY", "Automatic watering has not been tried with a real relay board")
    if channel.contact_mode != "NO":
        raise APIError(409, "AUTO_WATERING_NEEDS_NO", "On a normally closed contact the pump would run while the relay is off")
    if _missing(plot, plot.id in await _plots_with_sensor(db, plot.farm_id)):
        raise APIError(409, "AUTO_WATERING_INCOMPLETE", "The plot lacks a soil sensor, its limit for watering or the figures of its emitters")
    if await db.scalar(select(AutoWatering.id).where(
        AutoWatering.channel_id == channel.id, AutoWatering.plot_id != plot.id, AutoWatering.enabled.is_(True),
    ).limit(1)):
        raise APIError(409, "AUTO_WATERING_CHANNEL_IN_USE", "The system already uses this channel for another plot")
    if await db.scalar(select(RelaySchedule.id).where(
        RelaySchedule.channel_id == channel.id, RelaySchedule.enabled.is_(True),
    ).limit(1)):
        raise APIError(409, "AUTO_WATERING_HAS_SCHEDULES", "The channel has times of its own")
    if await db.scalar(select(AlertEvent.id).where(AlertEvent.relay_channel_id == channel.id, UNRESOLVED).limit(1)):
        raise APIError(409, "AUTO_WATERING_PUMP_UNCONFIRMED", "The channel is not confirmed off")


async def _switch_off(db: AsyncSession, auto: AutoWatering, now: datetime) -> UUID | None:
    """A person takes over. Returns the channel that is still open because of the system."""
    auto.enabled = False
    auto.stop_reason = auto.stopped_at = None
    await close_alerts(db, auto.plot_id, STOP_NOTICE, "คนสั่งให้น้ำแปลงนี้เอง", now)
    if auto.last_run_state not in IN_PROGRESS:
        return None
    auto.last_run_state = AutoRunState.LEFT.value
    await close_alerts(db, auto.plot_id, RUN_NOTICE, "คนเปลี่ยนเป็นสั่งให้น้ำเอง", now)
    command = await db.get(RelayCommand, auto.last_run_command_id) if auto.last_run_command_id else None
    if command is None or now >= (run_end(command) or now):
        return None
    newer = await db.scalar(select(RelayCommand.id).where(
        RelayCommand.channel_id == command.channel_id, RelayCommand.created_at > command.created_at,
    ).limit(1))
    return None if newer else command.channel_id
