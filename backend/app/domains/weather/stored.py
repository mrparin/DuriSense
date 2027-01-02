"""Reads the forecasts that are kept. The MQTT ingestor uses this too, so nothing here may ask a weather service."""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import ForecastPlace, HourlyForecast, WeatherForecast
from .places import BANGKOK, Place
from .schemas import ForecastHour, RainPeriod

# An older forecast is not shown: the other source knows better by then.
TOO_OLD = timedelta(hours=24)
# An hour counts as rainy from either of these on. Less rain than this hardly wets the leaves.
RAINY_MM = 0.2
RAINY_CHANCE_PCT = 50


def utc(moment: datetime) -> datetime:
    """SQLite forgets the time zone."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def full_hour(now: datetime) -> datetime:
    return now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def day_in_thailand(now: datetime) -> date:
    return now.astimezone(BANGKOK).date()


async def row_of(db: AsyncSession, place: Place) -> ForecastPlace | None:
    return await db.scalar(select(ForecastPlace).where(
        ForecastPlace.province == place.province, ForecastPlace.district == place.district, ForecastPlace.subdistrict == place.subdistrict,
    ))


async def days_by_source(db: AsyncSession, place_id: UUID, now: datetime, count: int) -> dict[str, dict[date, WeatherForecast]]:
    """By source, the newest answer about today and the days after it."""
    today = day_in_thailand(now)
    found: dict[str, dict[date, WeatherForecast]] = {}
    for item in await db.scalars(
        select(WeatherForecast).where(
            WeatherForecast.place_id == place_id, WeatherForecast.fetched_at > now - TOO_OLD,
            WeatherForecast.day >= today, WeatherForecast.day < today + timedelta(days=count),
        ).order_by(WeatherForecast.issued_on)
    ):
        found.setdefault(item.source, {})[item.day] = item
    return found


async def hours_by_source(db: AsyncSession, place_id: UUID, now: datetime, until: datetime) -> dict[str, dict[datetime, HourlyForecast]]:
    """By source, the hours from the one that is running now."""
    found: dict[str, dict[datetime, HourlyForecast]] = {}
    for item in await db.scalars(select(HourlyForecast).where(
        HourlyForecast.place_id == place_id, HourlyForecast.fetched_at > now - TOO_OLD,
        HourlyForecast.starts_at >= full_hour(now), HourlyForecast.starts_at < until.astimezone(timezone.utc),
    )):
        found.setdefault(item.source, {})[utc(item.starts_at)] = item
    return found


def rain_periods(hours: list[ForecastHour] | list[HourlyForecast]) -> list[RainPeriod]:
    """When rain is to be expected. One dry hour does not end a period."""
    rainy = [
        hour for hour in hours if (hour.rain_mm or 0) >= RAINY_MM or (hour.rain_chance_pct or 0) >= RAINY_CHANCE_PCT
    ]
    groups: list[list[ForecastHour]] = []
    for hour in rainy:
        if groups and hour.starts_at - groups[-1][-1].starts_at <= timedelta(hours=2):
            groups[-1].append(hour)
        else:
            groups.append([hour])
    periods = []
    for group in groups:
        start, end = utc(group[0].starts_at), utc(group[-1].starts_at) + timedelta(hours=1)
        amount = sum(hour.rain_mm or 0 for hour in hours if start <= utc(hour.starts_at) < end)
        chance = max((hour.rain_chance_pct for hour in group if hour.rain_chance_pct is not None), default=None)
        periods.append(RainPeriod(
            starts_at=start, ends_at=end, rain_mm=amount, rain_chance_pct=chance,
            likely=amount >= RAINY_MM and (chance or 0) >= RAINY_CHANCE_PCT,
        ))
    return periods
