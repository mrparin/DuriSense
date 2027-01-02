from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, csrf_protected, current_auth
from app.api.errors import APIError
from app.api.registry import MANAGER_ROLES, farm_access
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.domains.identity.service import audit, now_utc
from app.domains.registry.access import active_farm_role, check_farm_access
from app.domains.registry.models import Farm, FarmStatus
from app.domains.weather.places import find_place
from app.domains.weather.schemas import WeatherForecastResponse, WeatherWarnings, WeatherWarningsResponse
from app.domains.weather.service import get_weather_forecast
from app.domains.weather.warnings import warnings_ahead

router = APIRouter(tags=["weather"])


@router.get("/farms/{farm_id}/weather-forecast", response_model=WeatherForecastResponse)
async def weather_forecast(
    farm_id: UUID,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(get_settings),
):
    result = await get_weather_forecast(db, farm_id, auth.user, settings, now_utc())
    if not result:
        raise APIError(404, "FARM_NOT_FOUND", "Farm not found or access denied")
    return result


async def _warnings_of(db: AsyncSession, farm: Farm, can_change: bool, settings: Settings) -> WeatherWarningsResponse:
    status = "READY" if find_place(farm.province, farm.district, farm.subdistrict) else "NO_ADDRESS"
    if not settings.weather_forecast or farm.status != FarmStatus.ACTIVE:
        status = "OFF"
    return WeatherWarningsResponse(
        status=status, can_change=can_change, heavy_rain=farm.warn_heavy_rain, strong_wind=farm.warn_strong_wind,
        dry_spell=farm.warn_dry_spell,
        ahead=await warnings_ahead(db, farm.id, now_utc()) if status == "READY" else [],
    )


@router.get("/farms/{farm_id}/weather-warnings", response_model=WeatherWarningsResponse)
async def weather_warnings(
    farm_id: UUID,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
    settings: Settings = Depends(get_settings),
):
    farm = await check_farm_access(db, farm_id, auth.user)
    if farm is None:
        raise APIError(404, "FARM_NOT_FOUND", "Farm not found or access denied")
    return await _warnings_of(db, farm, await active_farm_role(db, farm_id, auth.user) in MANAGER_ROLES, settings)


@router.put("/farms/{farm_id}/weather-warnings", response_model=WeatherWarningsResponse)
async def change_weather_warnings(
    farm_id: UUID,
    payload: WeatherWarnings,
    request: Request,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
    settings: Settings = Depends(get_settings),
):
    """Takes effect within some minutes, in the next round of the forecast worker."""
    farm, _ = await farm_access(farm_id, auth.user.id, db, manage=True)
    farm.warn_heavy_rain, farm.warn_strong_wind = payload.heavy_rain, payload.strong_wind
    if payload.dry_spell is not None:
        farm.warn_dry_spell = payload.dry_spell
    await audit(
        db, request.state.request_id, "weather.warnings_changed", "farm", farm.id, actor_id=auth.user.id, tenant_id=farm.tenant_id,
        detail=payload.model_dump(exclude_none=True),
    )
    await db.commit()
    return await _warnings_of(db, farm, True, settings)
