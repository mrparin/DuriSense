"""The alert about a week with hardly any rain. Both weather services are played by the test."""

from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import update

from app.db.session import SessionLocal
from app.domains.alerts.models import AlertEvent
from app.domains.registry.models import Farm

from .test_research import OWNER, as_user, set_up
from .test_weather_forecast import ADDRESS, farm_at, move, services, settings  # noqa: F401
from .test_weather_warnings import a_round, alerts, now, warn  # noqa: F401

DRY, DAY, HOUR = [0.0] * 8, timedelta(days=1), timedelta(hours=1)


@pytest.fixture
def dry(services):  # noqa: F811
    says(services, DRY)
    return services


def says(services, rain, open_meteo=None):  # noqa: F811
    services.tmd_days = [{"tc_max": 31, "tc_min": 23, "rain": amount, "cond": 1} for amount in rain]
    services.open_meteo_rain = rain if open_meteo is None else open_meteo


async def test_the_alert(client, settings, dry, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    says(dry, [0.9] * 7 + [50])  # The eighth day is not looked at.
    assert await a_round(settings, dry, now) == 1
    (event,) = await alerts()
    until = dry.today + 6 * DAY
    assert (event.weather_notice, event.notice_day, event.severity.value, event.triggered_value) == ("DRY_SPELL", until, "INFO", None)
    assert event.title.startswith(f"คาดว่าแทบไม่มีฝน 7 วัน ({dry.today.day}") and f"-{until.day} " in event.title
    assert event.message.startswith("กรมอุตุนิยมวิทยาและ Open-Meteo คาดว่าจะมีฝนไม่ถึงวันละ 1 มม. ตลอด 7 วันนี้ ")
    assert await warn(now + HOUR) == 0


@pytest.mark.parametrize(("tmd", "open_meteo"), [
    ([0, 0, 0, 0, 0, 0, 1, 0], DRY), (DRY, [0, 1, 0, 0, 0, 0, 0, 0]), ([0] * 6, [0] * 5 + [None] * 3),
])
async def test_rain_or_not_known(client, settings, dry, now, tmd, open_meteo):  # noqa: F811
    await farm_at(client, **ADDRESS)
    says(dry, tmd, open_meteo)
    assert await a_round(settings, dry, now) == 0


async def test_one_source_that_knows_the_week_is_enough(client, settings, dry, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    says(dry, [0] * 5, DRY)
    assert await a_round(settings, dry, now) == 1
    assert (await alerts())[0].message.startswith("Open-Meteo คาดว่า")


async def test_once_in_a_dry_spell(client, settings, dry, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    assert await a_round(settings, dry, now) == 1
    for days in (6, 7, 8, 20):
        assert await a_round(settings, dry, now + days * DAY) == 0
    (event,) = await alerts()
    assert (event.state.value, event.resolve_reason) == ("RESOLVED", "พ้นวันที่คาดไว้แล้ว")
    # Only one source sees rain: that is not enough to begin anew.
    says(dry, [0, 30, 0, 0, 0, 0, 0, 0], DRY)
    await a_round(settings, dry, now + 21 * DAY)
    says(dry, DRY)
    assert await a_round(settings, dry, now + 22 * DAY) == 0
    # Rain, and then the next dry spell.
    says(dry, [0, 6, 4, 0, 0, 0, 0, 0])
    assert await a_round(settings, dry, now + 23 * DAY) == 0
    says(dry, DRY)
    assert await a_round(settings, dry, now + 27 * DAY) == 1


async def test_rain_comes_into_sight(client, settings, dry, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    await a_round(settings, dry, now)
    # Rain after the days that it speaks of, a little rain, or rain by one source: it stays open.
    for rain in ([0, 0, 0, 0, 0, 0, 20, 20], [0, 0, 5, 4.9, 0, 0, 0, 0]):
        says(dry, rain)
        await a_round(settings, dry, now + DAY)
        assert (await alerts())[0].state.value == "OPEN"
    says(dry, [0, 0, 25, 0, 0, 0, 0, 0], DRY)
    await a_round(settings, dry, now + DAY + 6 * HOUR)
    assert (await alerts())[0].state.value == "OPEN"
    says(dry, [0, 0, 25, 0, 0, 0, 0, 0])
    await a_round(settings, dry, now + 2 * DAY)
    (event,) = await alerts()
    assert (event.state.value, event.resolve_reason) == ("RESOLVED", "พยากรณ์ล่าสุดคาดว่าจะมีฝนแล้ว")
    # The rain is gone from the forecast again. That is told, but not before a week has passed.
    says(dry, DRY)
    assert await a_round(settings, dry, now + 3 * DAY) == 0
    assert await a_round(settings, dry, now + 7 * DAY) == 1


async def test_closed_by_a_person(client, settings, dry, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    await a_round(settings, dry, now)
    async with SessionLocal() as db:
        await db.execute(update(AlertEvent).values(state="RESOLVED", resolve_reason="รู้แล้ว"))
        await db.commit()
    for days in (1, 8, 40):
        assert await a_round(settings, dry, now + days * DAY) == 0


async def test_at_night_and_with_old_answers(client, settings, dry, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    assert await a_round(settings, dry, now + 9 * HOUR) == 0  # 21:00
    assert await warn(now + 17 * HOUR) == 1  # 5:00
    async with SessionLocal() as db:
        await db.execute(update(AlertEvent).values(state="RESOLVED", resolve_reason="ปิดการเตือนเรื่องนี้ของสวนแล้ว"))
        await db.commit()
    # No service has answered for a day.
    assert await warn(now + 34 * HOUR) == 0


async def test_the_switch(client, settings, dry, now):  # noqa: F811
    farm_id = await set_up(client)
    await move(farm_id, **ADDRESS)
    path = f"/api/v1/farms/{farm_id}/weather-warnings"
    headers = await as_user(client, OWNER)
    rest = {"heavy_rain": True, "strong_wind": True}
    assert await a_round(settings, dry, now) == 1
    (ahead,) = (await client.get(path)).json()["ahead"]
    assert ahead["kind"] == "DRY_SPELL"
    assert (await client.put(path, json={**rest, "dry_spell": False}, headers=headers)).json()["dry_spell"] is False
    # A page from before this alert does not know the switch.
    assert (await client.put(path, json=rest, headers=headers)).json()["dry_spell"] is False
    assert await warn(now + HOUR) == 0
    (event,) = await alerts()
    assert event.resolve_reason == "ปิดการเตือนเรื่องนี้ของสวนแล้ว"
    assert (await client.put(path, json={**rest, "dry_spell": True}, headers=headers)).json()["dry_spell"] is True
    assert await warn(now + 2 * HOUR) == 1


async def test_two_farms_of_one_place(client, settings, dry, now):  # noqa: F811
    """One closes its alert, and the other keeps its own."""
    farm_id = await farm_at(client, **ADDRESS)
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        db.add(Farm(tenant_id=farm.tenant_id, name="สวนที่สอง", **ADDRESS))
        await db.commit()
    assert await a_round(settings, dry, now) == 2
