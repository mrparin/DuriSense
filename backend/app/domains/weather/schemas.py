from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.domains.alerts.models import AlertSeverity, AlertState

from .models import Condition, Source


class ForecastDay(BaseModel):
    day: date
    condition: Condition | None
    temp_max_c: float | None
    temp_min_c: float | None
    temp_source: Source
    rain_mm: float | None
    rain_chance_pct: float | None
    wind_max_kmh: float | None
    gust_max_kmh: float | None


class ForecastHour(BaseModel):
    starts_at: datetime
    condition: Condition | None
    temp_c: float | None
    temp_source: Source
    rain_mm: float | None
    rain_chance_pct: float | None
    wind_kmh: float | None


class RainPeriod(BaseModel):
    starts_at: datetime
    ends_at: datetime
    rain_mm: float
    rain_chance_pct: float | None
    # Both the amount and the chance speak for rain.
    likely: bool


class NextHours(BaseModel):
    source: Source
    second_source: Source | None
    fetched_at: datetime
    rain: list[RainPeriod]
    hours: list[ForecastHour]


class WeatherWarnings(BaseModel):
    """Which warnings of the forecast the people of a farm get."""

    heavy_rain: bool
    strong_wind: bool
    # A page that was open before this existed does not send it, and then it stays as it is.
    dry_spell: bool | None = None


class WeatherWarning(BaseModel):
    """An alert that is not closed yet, about today or a day to come."""

    id: UUID
    kind: Literal["HEAVY_RAIN", "STRONG_WIND", "DRY_SPELL"]
    # For DRY_SPELL the last of its days.
    day: date
    severity: AlertSeverity
    state: AlertState
    title: str
    message: str


class WeatherWarningsResponse(WeatherWarnings):
    dry_spell: bool
    # OFF: this system has no forecast. NO_ADDRESS: the district of the farm is not known.
    status: Literal["OFF", "NO_ADDRESS", "READY"]
    can_change: bool
    # The nearest day first.
    ahead: list[WeatherWarning] = []


class WeatherForecastResponse(BaseModel):
    # PREPARING: no forecast has come in yet, or none for a day. NO_ADDRESS: the district of the farm is not known.
    status: Literal["OFF", "NO_ADDRESS", "PREPARING", "READY"]
    province: str | None = None
    district: str | None = None
    # Empty while the forecast is for the centre of the district.
    subdistrict: str | None = None
    source: Source | None = None
    # Where the chance of rain and the wind come from, when that is another source.
    second_source: Source | None = None
    fetched_at: datetime | None = None
    days: list[ForecastDay] = []
    # The next 24 hours.
    next_hours: NextHours | None = None
