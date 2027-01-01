"""Asks the Thai Meteorological Department (TMD) and Open-Meteo for the weather of the coming days."""

import enum
import math
from datetime import date, datetime
from typing import NamedTuple

import httpx

from .models import Source

TMD_URL = "https://data.tmd.go.th/nwpapi/v1/forecast/location/daily/at"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
# One more than is shown, so that there are still seven after midnight.
DAYS = 8


class SourceError(Exception):
    """No usable answer. The text is for the log, and never holds the token."""


class Condition(str, enum.Enum):
    CLEAR = "CLEAR"
    PARTLY_CLOUDY = "PARTLY_CLOUDY"
    MOSTLY_CLOUDY = "MOSTLY_CLOUDY"
    OVERCAST = "OVERCAST"
    FOG = "FOG"
    LIGHT_RAIN = "LIGHT_RAIN"
    RAIN = "RAIN"
    HEAVY_RAIN = "HEAVY_RAIN"
    THUNDERSTORM = "THUNDERSTORM"
    VERY_COLD = "VERY_COLD"
    COLD = "COLD"
    COOL = "COOL"
    VERY_HOT = "VERY_HOT"


TMD_CONDITIONS = dict(enumerate((
    Condition.CLEAR, Condition.PARTLY_CLOUDY, Condition.MOSTLY_CLOUDY, Condition.OVERCAST, Condition.LIGHT_RAIN, Condition.RAIN,
    Condition.HEAVY_RAIN, Condition.THUNDERSTORM, Condition.VERY_COLD, Condition.COLD, Condition.COOL, Condition.VERY_HOT,
), start=1))
# The WMO codes that Open-Meteo uses, without those for snow.
WMO_CONDITIONS = {
    **dict.fromkeys((0, 1), Condition.CLEAR), 2: Condition.PARTLY_CLOUDY, 3: Condition.OVERCAST,
    **dict.fromkeys((45, 48), Condition.FOG),
    **dict.fromkeys((51, 53, 55, 56, 57, 61, 66, 80), Condition.LIGHT_RAIN),
    **dict.fromkeys((63, 81), Condition.RAIN), **dict.fromkeys((65, 67, 82), Condition.HEAVY_RAIN),
    **dict.fromkeys((95, 96, 99), Condition.THUNDERSTORM),
}


class DayForecast(NamedTuple):
    day: date
    condition: Condition | None
    temp_max_c: float | None
    temp_min_c: float | None
    rain_mm: float | None
    rain_chance_pct: float | None
    wind_max_kmh: float | None


def http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20)


def _number(value: object, low: float, high: float) -> float | None:
    """What cannot be true is left out, as if the source had said nothing."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value) if low <= value <= high else None


def _usable(days: list[DayForecast]) -> list[DayForecast]:
    days = [item for item in days if item.temp_max_c is not None or item.rain_mm is not None]
    if not days:
        raise SourceError("the answer holds no forecast")
    return days


async def _ask(client: httpx.AsyncClient, url: str, **request) -> dict:
    try:
        answer = await client.get(url, **request)
    except httpx.HTTPError as exc:
        raise SourceError(f"no connection ({type(exc).__name__})") from None
    if answer.status_code != 200:
        raise SourceError("the token is refused (401)" if answer.status_code == 401 else f"answer {answer.status_code}")
    try:
        return answer.json()
    except ValueError:
        raise SourceError("the answer is not JSON") from None


async def ask_tmd(client: httpx.AsyncClient, latitude: float, longitude: float, today: date, token: str) -> list[DayForecast]:
    answer = await _ask(
        client, TMD_URL,
        params={
            "lat": latitude, "lon": longitude, "fields": "tc_max,tc_min,rain,ws10m,cond", "date": today.isoformat(), "duration": DAYS,
        },
        headers={"authorization": f"Bearer {token}", "accept": "application/json"},
    )
    try:
        # The first form is what TMD sends, the second what its manual promises.
        locations = answer["WeatherForecasts"] if "WeatherForecasts" in answer else answer["weather_forecast"]["locations"]
        items = [(datetime.fromisoformat(item["time"]).date(), item["data"]) for item in locations[0]["forecasts"]]
        # Metres per second there.
        winds = [_number(data.get("ws10m"), 0, 100) for _, data in items]
        return _usable([
            DayForecast(
                day=day, condition=TMD_CONDITIONS.get(data.get("cond")), temp_max_c=_number(data.get("tc_max"), -20, 60),
                temp_min_c=_number(data.get("tc_min"), -20, 60), rain_mm=_number(data.get("rain"), 0, 2000), rain_chance_pct=None,
                wind_max_kmh=None if wind is None else wind * 3.6,
            )
            for (day, data), wind in zip(items, winds)
        ])
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise SourceError("the answer has another form than expected") from None


async def ask_open_meteo(client: httpx.AsyncClient, latitude: float, longitude: float) -> list[DayForecast]:
    names = (
        "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "precipitation_probability_max",
        "wind_speed_10m_max",
    )
    answer = await _ask(client, OPEN_METEO_URL, params={
        "latitude": latitude, "longitude": longitude, "daily": ",".join(names), "timezone": "Asia/Bangkok", "forecast_days": DAYS,
    })
    try:
        daily = answer["daily"]
        rows = list(zip(daily["time"], *(daily[name] for name in names), strict=True))
        return _usable([
            DayForecast(
                day=date.fromisoformat(day), condition=WMO_CONDITIONS.get(code), temp_max_c=_number(high, -20, 60),
                temp_min_c=_number(low, -20, 60), rain_mm=_number(rain, 0, 2000), rain_chance_pct=_number(chance, 0, 100),
                wind_max_kmh=_number(wind, 0, 360),
            )
            for day, code, high, low, rain, chance, wind in rows
        ])
    except (KeyError, TypeError, ValueError):
        raise SourceError("the answer has another form than expected") from None


async def ask(source: Source, client: httpx.AsyncClient, latitude: float, longitude: float, today: date, token: str | None):
    if source is Source.TMD:
        return await ask_tmd(client, latitude, longitude, today, token or "")
    return await ask_open_meteo(client, latitude, longitude)
