"""Alerts about heavy rain, strong wind and a week without rain, for the people of a farm. Nothing is switched from here."""

import enum
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.operations.relay_reports import THAI_MONTHS
from app.domains.registry.models import Farm, FarmStatus

from .dry_spell import DAYS, RAIN_IS_BACK_MM, DrySpell, dry_spell_ahead, rain_was_expected
from .models import HourlyForecast, Source
from .places import BANGKOK, find_place
from .schemas import WeatherWarning
from .stored import day_in_thailand, days_by_source, hours_by_source, rain_periods, row_of, utc

# Today, tomorrow and the day after. Further ahead the amount of rain is little more than a guess.
DAYS_AHEAD = 2
# Nobody prepares an orchard at night, and the forecast will still be there in the morning.
FROM_HOUR, UNTIL_HOUR = 5, 21
# The classes of the Thai Meteorological Department, in millimetres a day.
HEAVY_MM, VERY_HEAVY_MM = 35.1, 90.1
# Force 7 on the Beaufort scale, where whole trees are in motion. Here it is the gusts that have to reach it.
STRONG_GUST_KMH = 50
# A forecast that swings around the limit must not open and close the alert all the time.
RAIN_CLEAR_MM, GUST_CLEAR_KMH = 30, 45

# A person who closed an alert is not told again. Alerts that ended for these reasons may come back.
WEAKER = "พยากรณ์ล่าสุดเบาลง"
SWITCHED_OFF = "ปิดการเตือนเรื่องนี้ของสวนแล้ว"
OUR_REASONS = (WEAKER, SWITCHED_OFF)

# With the spaces that Thai puts around a foreign word.
SOURCE_NAMES = {Source.TMD.value: "กรมอุตุนิยมวิทยา", Source.OPEN_METEO.value: " Open-Meteo "}
WEEKDAYS = ("จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์")


class WeatherNotice(str, enum.Enum):
    HEAVY_RAIN = "HEAVY_RAIN"
    STRONG_WIND = "STRONG_WIND"
    # About a whole week, so it goes its own way: see _warn_of_dry_spell.
    DRY_SPELL = "DRY_SPELL"


OF_ONE_DAY = (WeatherNotice.HEAVY_RAIN, WeatherNotice.STRONG_WIND)


class Outlook(NamedTuple):
    """What is said about one day, by source."""

    whole_day: dict[str, float]
    # Of today only what has not fallen or blown yet.
    ahead: dict[str, float]
    hours: dict[str, list[HourlyForecast]]


def severity_of(notice: WeatherNotice, said: Iterable[float]) -> AlertSeverity | None:
    said = list(said)
    if notice is WeatherNotice.STRONG_WIND:
        return AlertSeverity.WARNING if max(said, default=0) >= STRONG_GUST_KMH else None
    if max(said, default=0) < HEAVY_MM:
        return None
    if min(said) < HEAVY_MM:
        return AlertSeverity.INFO  # The sources do not agree.
    return AlertSeverity.CRITICAL if len(said) > 1 and min(said) >= VERY_HEAVY_MM else AlertSeverity.WARNING


def _is_weaker(notice: WeatherNotice, said: Iterable[float]) -> bool:
    return max(said) < (RAIN_CLEAR_MM if notice is WeatherNotice.HEAVY_RAIN else GUST_CLEAR_KMH)


def midnight_after(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), datetime.min.time(), BANGKOK)


async def _outlooks(db: AsyncSession, place_id: UUID, now: datetime) -> dict[tuple[WeatherNotice, date], Outlook]:
    today = day_in_thailand(now)
    days = await days_by_source(db, place_id, now, DAYS_AHEAD + 1)
    hours = await hours_by_source(db, place_id, now, midnight_after(today + timedelta(days=DAYS_AHEAD)))
    found = {}
    for day in (today + timedelta(days=i) for i in range(DAYS_AHEAD + 1)):
        of_day = {
            source: items for source, by_time in hours.items()
            # A day of which the hours are known only in part says nothing about when.
            if (items := [item for at, item in sorted(by_time.items()) if at.astimezone(BANGKOK).date() == day])
            and max(by_time).astimezone(BANGKOK) >= midnight_after(day) - timedelta(hours=1) and (day == today or len(items) == 24)
        }
        for notice in OF_ONE_DAY:
            is_rain = notice is WeatherNotice.HEAVY_RAIN
            # The wind of TMD is too strong, and it gives no gusts: see docs/phase-3/05-phase-3b-weather-forecast.md.
            whole = {
                source: value for source, items in days.items() if day in items
                and (value := items[day].rain_mm if is_rain else items[day].gust_max_kmh) is not None
            }
            ahead = whole
            if day == today:
                values = {source: [item.rain_mm if is_rain else item.gust_kmh for item in items] for source, items in of_day.items()}
                ahead = {
                    source: (sum if is_rain else max)(known) for source, those in values.items()
                    if (known := [value for value in those if value is not None])
                }
            found[notice, day] = Outlook(whole, ahead, of_day)
    return found


def _when(notice: WeatherNotice, hours: list[HourlyForecast]) -> str:
    """The part of the day that matters most, or nothing."""
    if notice is WeatherNotice.HEAVY_RAIN:
        if not (periods := rain_periods(hours)):
            return ""
        main = max(periods, key=lambda period: period.rain_mm)
        if main.ends_at - main.starts_at >= timedelta(hours=20):
            return " ฝนน่าจะตกเกือบทั้งวัน"
        return f" ฝนส่วนใหญ่น่าจะตกช่วง {main.starts_at.astimezone(BANGKOK):%H:%M}-{main.ends_at.astimezone(BANGKOK):%H:%M} น."
    windy = [item for item in hours if item.gust_kmh is not None]
    if not windy:
        return ""
    at = utc(max(windy, key=lambda item: item.gust_kmh).starts_at).astimezone(BANGKOK)
    return f" แรงที่สุดช่วง {at:%H:%M}-{at + timedelta(hours=1):%H:%M} น."


def _write(notice: WeatherNotice, day: date, outlook: Outlook, severity: AlertSeverity, today: date) -> tuple[str, str]:
    on = f"วัน{WEEKDAYS[day.weekday()]}ที่ {day.day} {THAI_MONTHS[day.month - 1]}"
    (source, most), *others = sorted(outlook.ahead.items(), key=lambda item: item[1], reverse=True)
    when = _when(notice, outlook.hours.get(source, []))
    if notice is WeatherNotice.STRONG_WIND:
        return f"คาดว่าจะมีลมกระโชกแรง {on}", (
            f"{SOURCE_NAMES[source].strip()} คาดว่าลมจะกระโชกราว {most:.0f} กม./ชม.{when} ลมระดับนี้ทำให้ต้นไม้ไหวทั้งต้น "
            "ควรตรวจไม้ค้ำและเชือกโยงกิ่ง โดยเฉพาะต้นที่มีผล และเก็บของที่ปลิวได้ ลมในสวนจริงอาจต่างจากพยากรณ์"
        )
    rain = "ฝนหนักมาก" if severity is AlertSeverity.CRITICAL or (not others and most >= VERY_HEAVY_MM) else "ฝนหนัก"
    left = "ตั้งแต่ตอนนี้ถึงเที่ยงคืน " if day == today else ""
    text = f"{left}{SOURCE_NAMES[source].lstrip()}คาดว่าจะมีฝนราว {most:.0f} มม."
    for other, amount in others:
        said = f"คาดไว้ราว {amount:.0f} มม." if amount >= 1 else "คาดว่าแทบไม่มีฝน"
        text += f" แต่{SOURCE_NAMES[other]}{said} จึงยังไม่แน่นอน" if severity is AlertSeverity.INFO else f" และ{SOURCE_NAMES[other]}{said}"
    return f"{'อาจมี' if severity is AlertSeverity.INFO else 'คาดว่าจะมี'}{rain} {on}", (
        f"{text}{when} ควรตรวจทางระบายน้ำไม่ให้น้ำขังที่โคนต้น และเลื่อนการพ่นยากับใส่ปุ๋ยออกไปก่อน ฝนในสวนจริงอาจต่างจากพยากรณ์"
    )


def _close(event: AlertEvent, reason: str, now: datetime) -> None:
    event.state = AlertState.RESOLVED
    event.resolved_at = event.updated_at = now
    event.resolve_reason = reason


async def warnings_ahead(db: AsyncSession, farm_id: UUID, now: datetime) -> list[WeatherWarning]:
    return [
        WeatherWarning(
            id=event.id, kind=event.weather_notice, day=event.notice_day, severity=event.severity, state=event.state,
            title=event.title, message=event.message,
        )
        for event in await db.scalars(
            select(AlertEvent).where(
                AlertEvent.farm_id == farm_id, AlertEvent.weather_notice.is_not(None), AlertEvent.state != AlertState.RESOLVED,
                AlertEvent.notice_day >= day_in_thailand(now),
            ).order_by(AlertEvent.notice_day, AlertEvent.weather_notice)
        )
    ]


async def _warn_of_dry_spell(db: AsyncSession, farm: Farm, place_id: UUID, spell: DrySpell, now: datetime, daytime: bool) -> int:
    """People are told at the beginning. They hear of it again only after rain was in sight."""
    last = await db.scalar(
        select(AlertEvent).where(AlertEvent.farm_id == farm.id, AlertEvent.weather_notice == WeatherNotice.DRY_SPELL.value)
        .order_by(AlertEvent.created_at.desc()).limit(1)
    )
    if last and last.state != AlertState.RESOLVED:
        if (spell.least_rain(last.notice_day) or 0) >= RAIN_IS_BACK_MM:
            _close(last, "พยากรณ์ล่าสุดคาดว่าจะมีฝนแล้ว", now)
        return 0
    if not spell.sources or not daytime:
        return 0
    if last and last.resolve_reason != SWITCHED_OFF:
        told_at = utc(last.created_at)
        if now - told_at < timedelta(days=DAYS) or not await rain_was_expected(db, place_id, day_in_thailand(told_at)):
            return 0
    today = day_in_thailand(now)
    until = today + timedelta(days=DAYS - 1)
    first = f"{today.day}" if today.month == until.month else f"{today.day} {THAI_MONTHS[today.month - 1]}"
    # The names keep their spaces only where another Thai word follows.
    names = "และ".join(SOURCE_NAMES[source] for source in spell.sources).lstrip()
    db.add(AlertEvent(
        tenant_id=farm.tenant_id, farm_id=farm.id, weather_notice=WeatherNotice.DRY_SPELL.value, notice_day=until,
        severity=AlertSeverity.INFO, state=AlertState.OPEN, created_at=now,
        title=f"คาดว่าแทบไม่มีฝน 7 วัน ({first}-{until.day} {THAI_MONTHS[until.month - 1]})",
        message=(
            f"{names}คาดว่าจะมีฝนไม่ถึงวันละ 1 มม. ตลอด 7 วันนี้ ควรตรวจน้ำในบ่อ ปั๊ม และหัวจ่ายน้ำให้พร้อม "
            "และดูความชื้นในดินประกอบการให้น้ำ แปลงที่ตั้งใจงดน้ำเพื่อชักนำดอกให้ทำตามแผนเดิม ฝนในสวนจริงอาจต่างจากพยากรณ์"
        ),
    ))
    return 1


async def warn_farms(db: AsyncSession, now: datetime) -> int:
    """Opens, updates and closes the weather alerts, one for each farm, kind and day. Returns how many were opened.

    A week without rain is told once, see _warn_of_dry_spell.
    Callers must not run this concurrently, or one day could get two alerts.
    """
    today = day_in_thailand(now)
    daytime = FROM_HOUR <= now.astimezone(BANGKOK).hour < UNTIL_HOUR
    rank = list(AlertSeverity).index
    outlooks: dict[UUID, dict] = {}
    dry_spells: dict[UUID, DrySpell] = {}
    opened = 0
    for farm in list(await db.scalars(select(Farm).where(Farm.status == FarmStatus.ACTIVE))):
        newest: dict[tuple[WeatherNotice, date], AlertEvent] = {}
        for event in await db.scalars(
            select(AlertEvent).where(
                AlertEvent.farm_id == farm.id, AlertEvent.weather_notice.is_not(None),
                (AlertEvent.notice_day >= today) | (AlertEvent.state != AlertState.RESOLVED),
            ).order_by(AlertEvent.created_at)
        ):
            if event.notice_day < today:
                _close(event, "พ้นวันที่คาดไว้แล้ว", now)
            else:
                newest[WeatherNotice(event.weather_notice), event.notice_day] = event

        place = find_place(farm.province, farm.district, farm.subdistrict)
        row = place and await row_of(db, place)
        if row and row.id not in outlooks:
            outlooks[row.id] = await _outlooks(db, row.id, now)
            dry_spells[row.id] = await dry_spell_ahead(db, row.id, now)
        wanted = {
            WeatherNotice.HEAVY_RAIN: farm.warn_heavy_rain, WeatherNotice.STRONG_WIND: farm.warn_strong_wind,
            WeatherNotice.DRY_SPELL: farm.warn_dry_spell,
        }
        for (notice, _), event in newest.items():
            if not wanted[notice] and event.state != AlertState.RESOLVED:
                _close(event, SWITCHED_OFF, now)
        if row and farm.warn_dry_spell:
            opened += await _warn_of_dry_spell(db, farm, row.id, dry_spells[row.id], now, daytime)

        for (notice, day), outlook in (outlooks[row.id] if row else {}).items():
            if not wanted[notice]:
                continue
            last = newest.get((notice, day))
            severity = severity_of(notice, outlook.ahead.values())
            is_open = last is not None and last.state != AlertState.RESOLVED
            if outlook.whole_day and _is_weaker(notice, outlook.whole_day.values()):
                # Nor does such a day open an alert: older hours that say otherwise would bring it back in every round.
                if is_open:
                    unit = "ฝนราว {:.0f} มม." if notice is WeatherNotice.HEAVY_RAIN else "ลมกระโชกราว {:.0f} กม./ชม."
                    _close(last, f"{WEAKER} {unit.format(max(outlook.whole_day.values()))}", now)
                continue
            if severity is None:
                continue
            title, message = _write(notice, day, outlook, severity, today)
            if last is not None:
                is_stronger = rank(severity) > rank(last.severity)
                if is_open and not (is_stronger and daytime):
                    # The text of today stays as it was: what is left of the day gets less by itself.
                    if day > today and not is_stronger and last.message != message:
                        last.title, last.message, last.triggered_value, last.updated_at = title, message, max(outlook.ahead.values()), now
                    continue
                if not is_open and not is_stronger and not (last.resolve_reason or "").startswith(OUR_REASONS):
                    continue
            if not daytime:
                continue
            if is_open:
                _close(last, "มีการเตือนใหม่ที่แรงกว่าหรือแน่นอนกว่าแทนแล้ว", now)
            db.add(AlertEvent(
                tenant_id=farm.tenant_id, farm_id=farm.id, weather_notice=notice.value, notice_day=day, severity=severity,
                state=AlertState.OPEN, triggered_value=max(outlook.ahead.values()), title=title, message=message, created_at=now,
            ))
            opened += 1
    await db.commit()
    return opened
