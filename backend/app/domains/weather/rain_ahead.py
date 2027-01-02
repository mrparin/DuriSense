"""Whether the rain of the next 24 hours may take the place of a watering. It only informs: people decide."""

import enum
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from .models import HourlyForecast, Source
from .places import BANGKOK, find_place
from .stored import RAINY_CHANCE_PCT, day_in_thailand, full_hour, hours_by_source, rain_periods, row_of

HOURS = 24
# From here on rain may do for a watering. Our own choice, no published limit was found: see
# docs/phase-3/03-phase-3b-soil-moisture-forecast.md. 10 mm are also the most that TMD calls light rain.
ENOUGH_MM = 10
# Less than this over a day is as good as nothing.
SOME_MM = 1


class Rain(str, enum.Enum):
    ENOUGH = "ENOUGH"
    UNSURE = "UNSURE"  # enough, but only by one source or with a low chance
    TOO_LITTLE = "TOO_LITTLE"
    NONE = "NONE"


class RainOutlook(NamedTuple):
    rain: Rain
    lowest_mm: float
    highest_mm: float
    chance_pct: float | None
    # Around the main rain of every source. Empty without rain.
    starts_at: datetime | None
    ends_at: datetime | None


def judge(by_source: dict[str, list[HourlyForecast]]) -> RainOutlook | None:
    """Each source with all of its hours, in order."""
    if not by_source:
        return None
    amounts = [sum(hour.rain_mm for hour in hours) for hours in by_source.values()]
    main = {
        source: max(periods, key=lambda period: period.rain_mm)
        for source, hours in by_source.items() if (periods := rain_periods(hours))
    }
    # Only Open-Meteo gives a chance of rain.
    told = main.get(Source.OPEN_METEO.value)
    chance = told.rain_chance_pct if told else None
    if max(amounts) < SOME_MM:
        rain = Rain.NONE
    elif max(amounts) < ENOUGH_MM:
        rain = Rain.TOO_LITTLE
    elif min(amounts) >= ENOUGH_MM and (chance or 0) >= RAINY_CHANCE_PCT:
        rain = Rain.ENOUGH
    else:
        rain = Rain.UNSURE
    wet = [period for period in main.values() if period.rain_mm >= SOME_MM]
    return RainOutlook(
        rain, min(amounts), max(amounts), chance,
        min((period.starts_at for period in wet), default=None), max((period.ends_at for period in wet), default=None),
    )


async def rain_ahead(db: AsyncSession, address: tuple[str | None, str | None, str | None], now: datetime) -> RainOutlook | None:
    """None when there is no forecast for this province, district and sub-district."""
    place = find_place(*address)
    row = await row_of(db, place) if place else None
    if row is None:
        return None
    found = await hours_by_source(db, row.id, now, full_hour(now) + timedelta(hours=HOURS))
    return judge({
        source: [hour for _, hour in sorted(hours.items())] for source, hours in found.items()
        if len(hours) == HOURS and all(hour.rain_mm is not None for hour in hours.values())
    })


def _amount(outlook: RainOutlook) -> str:
    low, high = round(outlook.lowest_mm), round(outlook.highest_mm)
    return f"ราว {high} มม." if low == high else f"ราว {low}-{high} มม."


def _period(outlook: RainOutlook, now: datetime) -> str:
    (first, start), (last, end) = (
        ("วันนี้" if at.date() == day_in_thailand(now) else "พรุ่งนี้", f"{at:%H:%M}")
        for at in (outlook.starts_at.astimezone(BANGKOK), outlook.ends_at.astimezone(BANGKOK))
    )
    return f"{first} {start}-{end} น." if first == last else f"{first} {start} น. ถึง{last} {end} น."


def explain(outlook: RainOutlook, dry_for_long: bool, now: datetime) -> str:
    """What the rain means for a plot that needs water. `dry_for_long`: too long to wait for rain that may not come."""
    if outlook.rain is Rain.NONE:
        return "พยากรณ์ 24 ชั่วโมงข้างหน้าแทบไม่มีฝน"
    if outlook.rain is Rain.TOO_LITTLE:
        most = max(1, round(outlook.highest_mm))
        return f"พยากรณ์ 24 ชั่วโมงข้างหน้ามีฝนไม่เกินราว {most} มม. น้อยเกินกว่าจะแทนการให้น้ำได้ ไม่ต้องรอฝน"
    if outlook.rain is Rain.UNSURE:
        if outlook.lowest_mm < ENOUGH_MM:
            return f"พยากรณ์ 24 ชั่วโมงข้างหน้าอาจมีฝน แต่สองแหล่งคาดต่างกัน ({_amount(outlook)}) จึงยังไม่ควรรอฝน"
        chance = "ยังไม่รู้โอกาสฝน" if outlook.chance_pct is None else f"โอกาสฝนมีแค่ {outlook.chance_pct:.0f}%"
        return f"พยากรณ์ 24 ชั่วโมงข้างหน้าอาจมีฝน{_amount(outlook)} แต่{chance} จึงยังไม่ควรรอฝน"
    said = (
        f"พยากรณ์คาดว่าจะมีฝน{_amount(outlook)} {_period(outlook, now)} "
        f"(โอกาสฝน {outlook.chance_pct:.0f}%)"
    )
    if dry_for_long:
        return f"{said} แต่ดินแห้งกว่าเกณฑ์มาเกิน 2 วันแล้ว จึงไม่ควรรอฝน"
    return f"{said} รอดูฝนก่อนได้ ถ้าเลยช่วงนี้แล้วฝนไม่ตกหรือดินยังแห้ง ให้น้ำตามปกติ"
