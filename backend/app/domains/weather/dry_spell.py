"""An alert when hardly any rain is expected for a week, once in every dry spell."""

from datetime import date, datetime, timedelta
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Source, WeatherForecast
from .stored import day_in_thailand, days_by_source

DAYS = 7
# The Thai Meteorological Department counts a day with less than this as one without rain.
DRY_BELOW_MM = 1
# So much in a week, by every source, ends a dry spell. Our own choice, the same as a day of rain in rain_ahead.py.
RAIN_IS_BACK_MM = 10


class DrySpell(NamedTuple):
    """`sources` is empty when the week is not dry, or not known."""

    sources: list[str]
    rain: dict[str, dict[date, float]]

    def least_rain(self, until: date) -> float | None:
        """What even the driest source expects up to that day. Nothing while no source knows all those days."""
        sums = [sum(mm for day, mm in days.items() if day <= until) for days in self.rain.values() if until in days]
        return min(sums, default=None)


async def dry_spell_ahead(db: AsyncSession, place_id: UUID, now: datetime) -> DrySpell:
    today = day_in_thailand(now)
    week = {today + timedelta(days=i) for i in range(DAYS)}
    rain = {
        source: known for source, items in (await days_by_source(db, place_id, now, DAYS)).items()
        if (known := {day: item.rain_mm for day, item in items.items() if item.rain_mm is not None})
    }
    is_dry = all(mm < DRY_BELOW_MM for days in rain.values() for mm in days.values())
    return DrySpell([source.value for source in Source if is_dry and rain.get(source.value, {}).keys() == week], rain)


async def rain_was_expected(db: AsyncSession, place_id: UUID, since: date) -> bool:
    """Whether, on any day since then, every source that answered expected rain within a week."""
    sums: dict[date, dict[str, float]] = {}
    for item in await db.scalars(
        select(WeatherForecast).where(WeatherForecast.place_id == place_id, WeatherForecast.issued_on >= since)
    ):
        if item.day < item.issued_on + timedelta(days=DAYS):
            by_source = sums.setdefault(item.issued_on, {})
            by_source[item.source] = by_source.get(item.source, 0) + (item.rain_mm or 0)
    return any(min(by_source.values()) >= RAIN_IS_BACK_MM for by_source in sums.values())
