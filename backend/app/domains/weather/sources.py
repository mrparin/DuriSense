"""Asks the Thai Meteorological Department (TMD) and Open-Meteo for the weather of the coming days."""

import enum
import math
from datetime import date, datetime, timezone
from typing import NamedTuple
from zoneinfo import ZoneInfo

import httpx

from .models import Source

TMD_URL = "https://data.tmd.go.th/nwpapi/v1/forecast/location"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
# One more than is shown, so that there are still seven after midnight.
DAYS = 8
# Two days, the most that TMD gives at once: enough for the next 24 hours also when it does not answer for a while.
HOURS = 48
# The days and hours of both sources are those of Thailand.
BANGKOK = ZoneInfo("Asia/Bangkok")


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
    # Only Open-Meteo gives gusts.
    gust_max_kmh: float | None = None


class HourForecast(NamedTuple):
    starts_at: datetime
    condition: Condition | None
    temp_c: float | None
    rain_mm: float | None
    rain_chance_pct: float | None
    wind_kmh: float | None
    gust_kmh: float | None = None


def http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20)


def _number(value: object, low: float, high: float) -> float | None:
    """What cannot be true is left out, as if the source had said nothing."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value) if low <= value <= high else None


def _celsius(value: object) -> float | None:
    return _number(value, -20, 60)


def _millimetres(value: object) -> float | None:
    return _number(value, 0, 2000)


def _kmh_of(metres_per_second: object) -> float | None:
    wind = _number(metres_per_second, 0, 100)
    return None if wind is None else wind * 3.6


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


async def _ask_tmd(client: httpx.AsyncClient, period: str, token: str, **params) -> list[tuple[datetime, dict]]:
    answer = await _ask(
        client, f"{TMD_URL}/{period}/at", params=params, headers={"authorization": f"Bearer {token}", "accept": "application/json"},
    )
    # The first form is what TMD sends, the second what its manual promises.
    locations = answer["WeatherForecasts"] if "WeatherForecasts" in answer else answer["weather_forecast"]["locations"]
    return [(datetime.fromisoformat(item["time"]), item["data"]) for item in locations[0]["forecasts"]]


async def _ask_open_meteo(client: httpx.AsyncClient, period: str, names: tuple[str, ...], **params) -> list[tuple]:
    answer = await _ask(client, OPEN_METEO_URL, params={**params, period: ",".join(names), "timezone": "Asia/Bangkok"})
    return list(zip(answer[period]["time"], *(answer[period][name] for name in names), strict=True))


async def ask_days(
    source: Source, client: httpx.AsyncClient, latitude: float, longitude: float, now: datetime, token: str | None,
) -> list[DayForecast]:
    if source is Source.TMD:
        return [
            DayForecast(
                day=at.date(), condition=TMD_CONDITIONS.get(data.get("cond")), temp_max_c=_celsius(data.get("tc_max")),
                temp_min_c=_celsius(data.get("tc_min")), rain_mm=_millimetres(data.get("rain")), rain_chance_pct=None,
                wind_max_kmh=_kmh_of(data.get("ws10m")),
            )
            for at, data in await _ask_tmd(
                client, "daily", token or "", lat=latitude, lon=longitude, fields="tc_max,tc_min,rain,ws10m,cond",
                date=now.astimezone(BANGKOK).date().isoformat(), duration=DAYS,
            )
        ]
    names = (
        "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "precipitation_probability_max",
        "wind_speed_10m_max", "wind_gusts_10m_max",
    )
    return [
        DayForecast(
            day=date.fromisoformat(day), condition=WMO_CONDITIONS.get(code), temp_max_c=_celsius(high), temp_min_c=_celsius(low),
            rain_mm=_millimetres(rain), rain_chance_pct=_number(chance, 0, 100), wind_max_kmh=_number(wind, 0, 360),
            gust_max_kmh=_number(gust, 0, 500),
        )
        for day, code, high, low, rain, chance, wind, gust in await _ask_open_meteo(
            client, "daily", names, latitude=latitude, longitude=longitude, forecast_days=DAYS,
        )
    ]


async def ask_hours(
    source: Source, client: httpx.AsyncClient, latitude: float, longitude: float, now: datetime, token: str | None,
) -> list[HourForecast]:
    """Rain and gusts are those of the hour that begins at `starts_at`, whichever way the source counts."""
    if source is Source.TMD:
        # Its rain of a day is the sum of what it calls 00:00 to 23:00, so it names an hour after its beginning.
        here = now.astimezone(BANGKOK)
        return [
            HourForecast(
                starts_at=at.astimezone(timezone.utc), condition=TMD_CONDITIONS.get(data.get("cond")), temp_c=_celsius(data.get("tc")),
                rain_mm=_millimetres(data.get("rain")), rain_chance_pct=None, wind_kmh=_kmh_of(data.get("ws10m")),
            )
            for at, data in await _ask_tmd(
                client, "hourly", token or "", lat=latitude, lon=longitude, fields="tc,rain,ws10m,cond", date=here.date().isoformat(),
                hour=here.hour, duration=HOURS,
            )
        ]
    names = ("weather_code", "temperature_2m", "precipitation", "precipitation_probability", "wind_speed_10m", "wind_gusts_10m")
    rows = await _ask_open_meteo(client, "hourly", names, latitude=latitude, longitude=longitude, forecast_hours=HOURS + 1)
    # It gives the rain and the gusts of the hour before the time it names.
    return [
        HourForecast(
            starts_at=datetime.fromisoformat(at).replace(tzinfo=BANGKOK).astimezone(timezone.utc), condition=WMO_CONDITIONS.get(code),
            temp_c=_celsius(warmth), rain_mm=_millimetres(rain), rain_chance_pct=_number(chance, 0, 100), wind_kmh=_number(wind, 0, 360),
            gust_kmh=_number(gust, 0, 500),
        )
        for (at, code, warmth, _, _, wind, _), (_, _, _, rain, chance, _, gust) in zip(rows, rows[1:])
    ]


async def ask(kind, *request):
    """`kind` is ask_days or ask_hours. A forecast says at least something about rain or temperature."""
    try:
        items = await kind(*request)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise SourceError("the answer has another form than expected") from None
    items = [item for item in items if item.rain_mm is not None or (item.temp_max_c if kind is ask_days else item.temp_c) is not None]
    if not items:
        raise SourceError("the answer holds no forecast")
    return items
