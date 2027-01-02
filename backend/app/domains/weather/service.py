"""Keeps the forecasts of the places that have a farm, and gives a farm its own."""

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import httpx
from sqlalchemy import delete, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.domains.identity.models import User
from app.domains.registry.access import check_farm_access
from app.domains.registry.models import Farm, FarmStatus

from .models import ForecastPlace, HourlyForecast, Source, WeatherForecast
from .places import Place, find_place
from .schemas import ForecastDay, ForecastHour, NextHours, RainPeriod, WeatherForecastResponse
from .sources import BANGKOK, SourceError, ask, ask_days, ask_hours

logger = logging.getLogger("durisense-weather")

RENEW_AFTER = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=30)
# An older forecast is not shown: the other source knows better by then.
TOO_OLD = timedelta(hours=24)
DAYS_SHOWN = 7
HOURS_SHOWN = 24
# An hour counts as rainy from either of these on. Less rain than this hardly wets the leaves.
RAINY_MM = 0.2
RAINY_CHANCE_PCT = 50
# TMD once announced 42 degrees for a day in January, where Open-Meteo said 31.
DOUBTFUL_DIFFERENCE_C = 5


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


async def _places_of_farms(db: AsyncSession) -> list[ForecastPlace]:
    addresses = await db.execute(
        select(Farm.province, Farm.district, Farm.subdistrict).where(Farm.status == FarmStatus.ACTIVE, Farm.district.is_not(None)).distinct()
    )
    rows = []
    for place in sorted({place for address in addresses if (place := find_place(*address))}):
        row = await row_of(db, place)
        if row is None:
            row = ForecastPlace(**place._asdict())
            db.add(row)
        rows.append(row)
    await db.commit()
    return rows


async def refresh_forecasts(
    db: AsyncSession, settings: Settings, now: datetime, retry_at: dict[tuple, datetime],
    client: Callable[[], httpx.AsyncClient],
) -> int:
    """Asks for every forecast that is due. `retry_at` remembers between the rounds what failed."""
    sources = [Source.TMD, Source.OPEN_METEO] if settings.tmd_token else [Source.OPEN_METEO]
    places = await _places_of_farms(db)
    newest = {
        (kind, place_id, source): utc(fetched_at)
        for kind, table, recent in (
            (ask_days, WeatherForecast, WeatherForecast.issued_on >= day_in_thailand(now) - timedelta(days=1)), (ask_hours, HourlyForecast, true()),
        )
        for place_id, source, fetched_at in await db.execute(
            select(table.place_id, table.source, func.max(table.fetched_at)).where(recent).group_by(table.place_id, table.source)
        )
    }
    due = [
        (kind, place, source) for place in places for source in sources for kind in (ask_days, ask_hours)
        if newest.get((kind, place.id, source.value), datetime.min.replace(tzinfo=timezone.utc)) <= now - RENEW_AFTER
        and retry_at.get((kind, place.id, source), now) <= now
    ]
    if not due:
        return 0
    today = day_in_thailand(now)
    renewed = 0
    async with client() as web:
        for kind, place, source in due:
            try:
                items = await ask(kind, source, web, place.latitude, place.longitude, now, settings.tmd_token)
            except SourceError as exc:
                retry_at[kind, place.id, source] = now + RETRY_AFTER
                logger.warning("No forecast by the %s from %s: %s", "day" if kind is ask_days else "hour", source.value, exc)
                continue
            retry_at.pop((kind, place.id, source), None)
            of = {"place_id": place.id, "source": source.value}
            if kind is ask_days:
                await db.execute(delete(WeatherForecast).filter_by(**of, issued_on=today))
                db.add_all(
                    WeatherForecast(**of, issued_on=today, fetched_at=now, **item._asdict())
                    for item in {item.day: item for item in items}.values()
                )
            else:
                await db.execute(delete(HourlyForecast).filter_by(**of))
                db.add_all(
                    HourlyForecast(**of, fetched_at=now, **item._asdict()) for item in {item.starts_at: item for item in items}.values()
                )
            await db.commit()
            renewed += 1
    return renewed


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


def _far_apart(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) > DOUBTFUL_DIFFERENCE_C


def _temperature_from(item: WeatherForecast, other: WeatherForecast) -> WeatherForecast:
    """The highest and lowest temperature always come from the same source."""
    return other if _far_apart(item.temp_max_c, other.temp_max_c) or _far_apart(item.temp_min_c, other.temp_min_c) else item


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


async def _next_hours(db: AsyncSession, place_id: UUID, now: datetime) -> NextHours | None:
    start = full_hour(now)
    found = await hours_by_source(db, place_id, now, start + timedelta(hours=HOURS_SHOWN))
    source = next((source for source in Source if start in found.get(source.value, {})), None)
    if source is None:
        return None
    # As for the days: the chance of rain and the wind are those of Open-Meteo.
    second = found.get(Source.OPEN_METEO.value, {}) if source is Source.TMD else {}
    hours = []
    for at, item in sorted(found[source.value].items()):
        other = second.get(at, item)
        warmth = other if _far_apart(item.temp_c, other.temp_c) else item
        hours.append(ForecastHour(
            starts_at=at, condition=item.condition, temp_c=warmth.temp_c, temp_source=warmth.source, rain_mm=item.rain_mm,
            rain_chance_pct=other.rain_chance_pct, wind_kmh=item.wind_kmh if other.wind_kmh is None else other.wind_kmh,
        ))
    return NextHours(
        source=source, second_source=Source.OPEN_METEO if second else None, fetched_at=utc(found[source.value][start].fetched_at),
        rain=rain_periods(hours), hours=hours,
    )


async def get_weather_forecast(
    db: AsyncSession, farm_id: UUID, user: User, settings: Settings, now: datetime,
) -> WeatherForecastResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if farm is None:
        return None
    if not settings.weather_forecast or farm.status != FarmStatus.ACTIVE:
        return WeatherForecastResponse(status="OFF")
    place = find_place(farm.province, farm.district, farm.subdistrict)
    if place is None:
        return WeatherForecastResponse(status="NO_ADDRESS")
    where = {"province": place.province, "district": place.district, "subdistrict": place.subdistrict}

    row = await row_of(db, place)
    today = day_in_thailand(now)
    found = await days_by_source(db, row.id, now, DAYS_SHOWN) if row else {}
    source = next((source for source in Source if today in found.get(source.value, {})), None)
    if source is None:
        return WeatherForecastResponse(status="PREPARING", **where)
    days = found[source.value]
    # TMD gives no chance of rain for a whole day, and its wind is too strong: on 1 January 2027, 1.7 times what seven
    # airports measured, where Open-Meteo was right. See docs/phase-3/05-phase-3b-weather-forecast.md.
    second = found.get(Source.OPEN_METEO.value, {}) if source is Source.TMD else {}
    return WeatherForecastResponse(
        status="READY", **where, source=source, second_source=Source.OPEN_METEO if second else None, fetched_at=utc(days[today].fetched_at),
        days=[
            ForecastDay(
                day=day, condition=item.condition, temp_max_c=warmth.temp_max_c, temp_min_c=warmth.temp_min_c, temp_source=warmth.source,
                rain_mm=item.rain_mm,
                rain_chance_pct=other.rain_chance_pct, wind_max_kmh=item.wind_max_kmh if other.wind_max_kmh is None else other.wind_max_kmh,
                gust_max_kmh=other.gust_max_kmh,
            )
            for day, item in sorted(days.items()) for other in [second.get(day, item)] for warmth in [_temperature_from(item, other)]
        ],
        next_hours=await _next_hours(db, row.id, now),
    )
