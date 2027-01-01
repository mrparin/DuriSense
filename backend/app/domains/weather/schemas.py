from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from .models import Source
from .sources import Condition


class ForecastDay(BaseModel):
    day: date
    condition: Condition | None
    temp_max_c: float | None
    temp_min_c: float | None
    temp_source: Source
    rain_mm: float | None
    rain_chance_pct: float | None
    wind_max_kmh: float | None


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
