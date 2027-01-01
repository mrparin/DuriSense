"""Keeps the forecasts of the places that have a farm, and gives a farm its own."""

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.domains.identity.models import User
from app.domains.registry.access import check_farm_access
from app.domains.registry.models import Farm, FarmStatus

from .models import ForecastPlace, Source, WeatherForecast
from .places import Place, find_place
from .schemas import ForecastDay, WeatherForecastResponse
from .sources import SourceError, ask

logger = logging.getLogger("durisense-weather")

# The days of both sources are those of Thailand.
BANGKOK = ZoneInfo("Asia/Bangkok")
RENEW_AFTER = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=30)
# An older forecast is not shown: the other source knows better by then.
TOO_OLD = timedelta(hours=24)
DAYS_SHOWN = 7
# TMD once announced 42 degrees for a day in January, where Open-Meteo said 31.
DOUBTFUL_DIFFERENCE_C = 5


def utc(moment: datetime) -> datetime:
    """SQLite forgets the time zone."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def day_in_thailand(now: datetime) -> date:
    return now.astimezone(BANGKOK).date()


async def _row_of(db: AsyncSession, place: Place) -> ForecastPlace | None:
    return await db.scalar(select(ForecastPlace).where(
        ForecastPlace.province == place.province, ForecastPlace.district == place.district, ForecastPlace.subdistrict == place.subdistrict,
    ))


async def _places_of_farms(db: AsyncSession) -> list[ForecastPlace]:
    addresses = await db.execute(
        select(Farm.province, Farm.district, Farm.subdistrict).where(Farm.status == FarmStatus.ACTIVE, Farm.district.is_not(None)).distinct()
    )
    rows = []
    for place in sorted({place for address in addresses if (place := find_place(*address))}):
        row = await _row_of(db, place)
        if row is None:
            row = ForecastPlace(**place._asdict())
            db.add(row)
        rows.append(row)
    await db.commit()
    return rows


async def refresh_forecasts(
    db: AsyncSession, settings: Settings, now: datetime, retry_at: dict[tuple[UUID, Source], datetime],
    client: Callable[[], httpx.AsyncClient],
) -> int:
    """Asks for every forecast that is due. `retry_at` remembers between the rounds what failed."""
    sources = [Source.TMD, Source.OPEN_METEO] if settings.tmd_token else [Source.OPEN_METEO]
    places = await _places_of_farms(db)
    newest = {
        (place_id, source): utc(fetched_at) for place_id, source, fetched_at in await db.execute(
            select(WeatherForecast.place_id, WeatherForecast.source, func.max(WeatherForecast.fetched_at))
            .where(WeatherForecast.issued_on >= day_in_thailand(now) - timedelta(days=1))
            .group_by(WeatherForecast.place_id, WeatherForecast.source)
        )
    }
    due = [
        (place, source) for place in places for source in sources
        if newest.get((place.id, source.value), datetime.min.replace(tzinfo=timezone.utc)) <= now - RENEW_AFTER
        and retry_at.get((place.id, source), now) <= now
    ]
    if not due:
        return 0
    today = day_in_thailand(now)
    renewed = 0
    async with client() as web:
        for place, source in due:
            try:
                days = await ask(source, web, place.latitude, place.longitude, today, settings.tmd_token)
            except SourceError as exc:
                retry_at[place.id, source] = now + RETRY_AFTER
                logger.warning("No forecast from %s: %s", source.value, exc)
                continue
            retry_at.pop((place.id, source), None)
            await db.execute(delete(WeatherForecast).where(
                WeatherForecast.place_id == place.id, WeatherForecast.source == source.value, WeatherForecast.issued_on == today,
            ))
            db.add_all(
                WeatherForecast(place_id=place.id, source=source.value, issued_on=today, fetched_at=now, **item._asdict())
                for item in {item.day: item for item in days}.values()
            )
            await db.commit()
            renewed += 1
    return renewed


def _temperature_from(item: WeatherForecast, other: WeatherForecast) -> WeatherForecast:
    """The highest and lowest temperature always come from the same source."""
    pairs = ((item.temp_max_c, other.temp_max_c), (item.temp_min_c, other.temp_min_c))
    doubtful = any(a is not None and b is not None and abs(a - b) > DOUBTFUL_DIFFERENCE_C for a, b in pairs)
    return other if doubtful else item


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

    row = await _row_of(db, place)
    today = day_in_thailand(now)
    # By source, the newest answer about every day.
    found: dict[str, dict[date, WeatherForecast]] = {}
    if row is not None:
        for item in await db.scalars(
            select(WeatherForecast).where(
                WeatherForecast.place_id == row.id, WeatherForecast.fetched_at > now - TOO_OLD,
                WeatherForecast.day >= today, WeatherForecast.day < today + timedelta(days=DAYS_SHOWN),
            ).order_by(WeatherForecast.issued_on)
        ):
            found.setdefault(item.source, {})[item.day] = item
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
            )
            for day, item in sorted(days.items()) for other in [second.get(day, item)] for warmth in [_temperature_from(item, other)]
        ],
    )
