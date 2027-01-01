from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, current_auth
from app.api.errors import APIError
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.domains.identity.service import now_utc
from app.domains.weather.schemas import WeatherForecastResponse
from app.domains.weather.service import get_weather_forecast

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
