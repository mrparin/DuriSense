"""Alerts about heavy rain and strong wind in the forecast. Both weather services are played by the test."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from app.api import weather
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.domains.alerts import emails
from app.domains.alerts.models import AlertEvent, AlertSeverity
from app.domains.identity.models import AuditLog, User
from app.domains.registry.models import FarmMembership, FarmRole, FarmStatus
from app.domains.weather.warnings import WeatherNotice, severity_of, warn_farms
from app.services import weather_forecast as worker
from app.services.email_delivery import deliver_pending_emails

from .test_research import ADMIN, OWNER, as_user, set_up
from .test_weather_forecast import ADDRESS, Services, farm_at, move, refresh, services, settings  # noqa: F401

RAIN, WIND = WeatherNotice.HEAVY_RAIN, WeatherNotice.STRONG_WIND


@pytest.fixture
def now():
    """Noon in Thailand."""
    return datetime.now(timezone.utc).replace(hour=5, minute=0, second=0, microsecond=0)


@pytest.fixture
def calm(services):  # noqa: F811
    rain_by_day(services, [0] * 8)
    return services


def rain_by_day(services, amounts):  # noqa: F811
    """With a little rain on the seventh day, so that it is not a dry spell: that is in test_dry_spell.py."""
    services.tmd_days = [
        {"tc_max": 31, "tc_min": 23, "rain": amount or (2 if i == 6 else 0), "cond": 6} for i, amount in enumerate(amounts)
    ]


async def a_round(settings, services, now) -> int:  # noqa: F811
    """What the worker does, with a new answer from both services."""
    services.today = (now + timedelta(hours=7)).date()
    await refresh(settings, services, now)
    return await warn(now)


async def warn(now) -> int:
    async with SessionLocal() as db:
        return await warn_farms(db, now)


async def alerts() -> list[AlertEvent]:
    async with SessionLocal() as db:
        return list(await db.scalars(select(AlertEvent).order_by(AlertEvent.created_at, AlertEvent.notice_day)))


async def states() -> list[tuple[str, str]]:
    return [(event.severity.value, event.state.value) for event in await alerts()]


async def test_both_sources_say_heavy_rain_tomorrow(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    rain_by_day(calm, [0, 48.4, 0, 60, 0, 0, 0, 0])
    calm.open_meteo_rain = [0, 41, 0, 60, 0, 0, 0, 0]
    # Noon and 26 hours: tomorrow at 14:00.
    calm.tmd_rain = {20: 2, 26: 20, 27: 15, 28: 11.4}
    assert await a_round(settings, calm, now) == 1

    (event,) = await alerts()
    tomorrow = calm.today + timedelta(days=1)
    assert (event.weather_notice, event.notice_day, event.severity, event.triggered_value) == ("HEAVY_RAIN", tomorrow, AlertSeverity.WARNING, 48.4)
    assert event.title.startswith("คาดว่าจะมีฝนหนัก วัน") and f"ที่ {tomorrow.day} " in event.title
    assert event.message.startswith("กรมอุตุนิยมวิทยาคาดว่าจะมีฝนราว 48 มม. และ Open-Meteo คาดไว้ราว 41 มม. ฝนส่วนใหญ่น่าจะตกช่วง 14:00-17:00 น. ")
    # The heavy rain in three days is still too far away.
    assert await warn(now + timedelta(minutes=2)) == 0


async def test_strong_wind(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    calm.gusts = [20, 49.9, 61.6, 90, 0, 0, 0, 0]
    assert await a_round(settings, calm, now) == 1
    (event,) = await alerts()
    assert (event.weather_notice, event.notice_day, event.triggered_value) == ("STRONG_WIND", calm.today + timedelta(days=2), 61.6)
    assert event.message.startswith("Open-Meteo คาดว่าลมจะกระโชกราว 62 กม./ชม. ลมระดับนี้")


async def test_the_hour_of_the_strongest_gust(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    calm.gusts = [20, 55, 0, 0, 0, 0, 0, 0]
    calm.hour_gusts = {27: 55, 28: 40}
    await a_round(settings, calm, now)
    assert "ราว 55 กม./ชม. แรงที่สุดช่วง 15:00-16:00 น. " in (await alerts())[0].message


async def test_the_wind_of_tmd_warns_nobody(client, settings, calm, now):  # noqa: F811
    """What it says is far more than what airports measure."""
    await farm_at(client, **ADDRESS)
    calm.open_meteo = 503
    calm.tmd_days = [{"tc_max": 31, "rain": 2, "ws10m": 25}] * 8
    assert await a_round(settings, calm, now) == 0


@pytest.mark.parametrize(("notice", "said", "expected"), [
    (RAIN, [], None), (RAIN, [35, 0], None), (RAIN, [35.1], "WARNING"), (RAIN, [5, 35.1], "INFO"), (RAIN, [200, 35], "INFO"),
    (RAIN, [36, 95], "WARNING"), (RAIN, [90.1, 120], "CRITICAL"), (RAIN, [120], "WARNING"), (WIND, [49.9], None), (WIND, [50], "WARNING"),
])
def test_severity(notice, said, expected):
    severity = severity_of(notice, said)
    assert (severity and severity.value) == expected


async def test_one_source_alone_is_only_a_hint(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    calm.open_meteo_rain = [0, 52, 0, 0, 0, 0, 0, 0]
    await a_round(settings, calm, now)
    (event,) = await alerts()
    assert event.severity is AlertSeverity.INFO and event.title.startswith("อาจมีฝนหนัก วัน")
    assert event.message.startswith("Open-Meteo คาดว่าจะมีฝนราว 52 มม. แต่กรมอุตุนิยมวิทยาคาดว่าแทบไม่มีฝน จึงยังไม่แน่นอน ")


async def test_the_forecast_changes(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    settings.tmd_token = ""

    async def says(amount, at):
        calm.open_meteo_rain = [0, 0, amount, 0, 0, 0, 0, 0]
        return await a_round(settings, calm, at)

    assert await says(40, now - timedelta(hours=6)) == 1
    # Still heavy, with another amount: the text follows, without a new alert.
    assert await says(70, now) == 0
    (event,) = await alerts()
    assert "ราว 70 มม." in event.message and event.triggered_value == 70
    # Close to the limit changes nothing, clearly less does.
    assert await says(33, now + timedelta(hours=6)) == 0
    assert await states() == [("WARNING", "OPEN")]
    # Midnight: the day after tomorrow is tomorrow now.
    calm.open_meteo_rain = [0, 12, 0, 0, 0, 0, 0, 0]
    assert await a_round(settings, calm, now + timedelta(hours=12)) == 0
    (event,) = await alerts()
    assert event.state.value == "RESOLVED" and event.resolve_reason == "พยากรณ์ล่าสุดเบาลง ฝนราว 12 มม."
    # And back again: people have to hear of that.
    calm.open_meteo_rain = [0, 55, 0, 0, 0, 0, 0, 0]
    assert await a_round(settings, calm, now + timedelta(hours=18)) == 1
    assert await states() == [("WARNING", "RESOLVED"), ("WARNING", "OPEN")]


async def test_a_surer_forecast_is_a_new_alert(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    rain_by_day(calm, [0, 0, 95, 0, 0, 0, 0, 0])
    assert await a_round(settings, calm, now - timedelta(hours=6)) == 1
    calm.open_meteo_rain = [0, 0, 92, 0, 0, 0, 0, 0]
    assert await a_round(settings, calm, now) == 1
    first, second = await alerts()
    assert (first.severity.value, first.state.value, second.severity.value, second.state.value) == ("INFO", "RESOLVED", "CRITICAL", "OPEN")
    assert second.title.startswith("คาดว่าจะมีฝนหนักมาก วัน")
    # Less sure again: the alert stays what it was.
    calm.open_meteo_rain = [0] * 8
    assert await a_round(settings, calm, now + timedelta(hours=6)) == 0
    assert (await states())[1:] == [("CRITICAL", "OPEN")]


async def test_closed_by_a_person(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    rain_by_day(calm, [0, 50, 0, 0, 0, 0, 0, 0])
    await a_round(settings, calm, now)
    async with SessionLocal() as db:
        await db.execute(update(AlertEvent).values(state="RESOLVED", resolve_reason="รู้แล้ว"))
        await db.commit()
    assert await warn(now + timedelta(minutes=2)) == 0
    calm.open_meteo_rain = [0, 50, 0, 0, 0, 0, 0, 0]
    assert await a_round(settings, calm, now + timedelta(hours=6)) == 1


async def test_the_day_is_over(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    calm.gusts = [0, 70, 0, 0, 0, 0, 0, 0]
    await a_round(settings, calm, now)
    # Nothing has been heard from the services since: the day ends all the same.
    await warn(now + timedelta(days=1, hours=11, minutes=59))
    assert await states() == [("WARNING", "OPEN")]
    await warn(now + timedelta(days=1, hours=12))
    (event,) = await alerts()
    assert (event.state.value, event.resolve_reason) == ("RESOLVED", "พ้นวันที่คาดไว้แล้ว")


async def test_of_today_only_what_is_still_to_come_counts(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    rain_by_day(calm, [80, 0, 0, 0, 0, 0, 0, 0])  # It fell in the morning.
    calm.open_meteo_rain = [80, 0, 0, 0, 0, 0, 0, 0]
    calm.gusts = [66, 0, 0, 0, 0, 0, 0, 0]
    # At noon there are twelve hours left: number 12 is tomorrow's first.
    calm.tmd_rain = {1: 20, 11: 15, 12: 30}
    assert await a_round(settings, calm, now) == 0
    calm.tmd_rain = {1: 20, 11: 15.1}
    calm.hour_gusts = {4: 52}
    await refresh(settings, calm, now + timedelta(hours=6))
    assert await warn(now) == 2
    texts = {event.weather_notice: event.message for event in await alerts()}
    assert texts["HEAVY_RAIN"].startswith("ตั้งแต่ตอนนี้ถึงเที่ยงคืน กรมอุตุนิยมวิทยาคาดว่าจะมีฝนราว 35 มม. แต่ Open-Meteo คาดไว้ราว 2 มม.")
    assert "ราว 52 กม./ชม. แรงที่สุดช่วง 16:00-17:00 น." in texts["STRONG_WIND"]


async def test_days_and_hours_that_do_not_agree_open_nothing(client, settings, calm, now):  # noqa: F811
    """The hours can be older than the days, when a service answered only one of the two questions."""
    await farm_at(client, **ADDRESS)
    calm.open_meteo_rain = [10] * 8
    calm.tmd_rain = {2: 60}
    calm.hour_gusts = {4: 70}
    assert await a_round(settings, calm, now) == 0


async def test_nobody_is_told_at_night(client, settings, calm, now):  # noqa: F811
    await farm_at(client, **ADDRESS)
    rain_by_day(calm, [0, 0, 50, 0, 0, 0, 0, 0])
    assert await a_round(settings, calm, now + timedelta(hours=9)) == 0  # 21:00
    assert await warn(now + timedelta(hours=16, minutes=59)) == 0
    assert await warn(now + timedelta(hours=17)) == 1  # 5:00


async def test_switches_of_a_farm(client, settings, calm, now):  # noqa: F811
    farm_id = await set_up(client)
    await move(farm_id, **ADDRESS)
    path = f"/api/v1/farms/{farm_id}/weather-warnings"
    rain_by_day(calm, [0, 50, 0, 0, 0, 0, 0, 0])
    calm.gusts = [0, 70, 0, 0, 0, 0, 0, 0]
    headers = await as_user(client, OWNER)
    assert (await client.get(path)).json() == {"status": "READY", "can_change": True, "heavy_rain": True, "strong_wind": True, "dry_spell": True, "ahead": []}
    changed = await client.put(path, json={"heavy_rain": True, "strong_wind": False}, headers=headers)
    assert changed.json() == {"status": "READY", "can_change": True, "heavy_rain": True, "strong_wind": False, "dry_spell": True, "ahead": []}
    assert await a_round(settings, calm, now) == 1
    await client.put(path, json={"heavy_rain": False, "strong_wind": False}, headers=headers)
    await warn(now + timedelta(minutes=2))
    (event,) = await alerts()
    assert event.resolve_reason == "ปิดการเตือนเรื่องนี้ของสวนแล้ว"
    # On again brings back what is still to come.
    await client.put(path, json={"heavy_rain": True, "strong_wind": True}, headers=headers)
    assert await warn(now + timedelta(minutes=4)) == 2
    async with SessionLocal() as db:
        assert len(list(await db.scalars(select(AuditLog).where(AuditLog.action == "weather.warnings_changed")))) == 3


async def test_who_may_switch(client, settings, now):  # noqa: F811
    farm_id = await set_up(client)
    path, body = f"/api/v1/farms/{farm_id}/weather-warnings", {"heavy_rain": False, "strong_wind": False}
    client.cookies.clear()
    assert (await client.get(path)).status_code == 401
    headers = await as_user(client, "scientist@example.com")
    assert (await client.get(path)).status_code == (await client.put(path, json=body, headers=headers)).status_code == 404
    # An administrator sees every farm, and changes none.
    headers = await as_user(client, ADMIN)
    assert (await client.get(path)).json()["can_change"] is False
    assert (await client.put(path, json=body, headers=headers)).status_code == 404
    async with SessionLocal() as db:
        owner = await db.scalar(select(User.id).where(User.email == OWNER))
        await db.execute(update(FarmMembership).where(FarmMembership.user_id == owner).values(role=FarmRole.MEMBER))
        await db.commit()
    headers = await as_user(client, OWNER)
    assert (await client.get(path)).json() == {"status": "NO_ADDRESS", "can_change": False, "heavy_rain": True, "strong_wind": True, "dry_spell": True, "ahead": []}
    assert (await client.put(path, json=body)).status_code == 403
    assert (await client.put(path, json=body, headers=headers)).json()["code"] == "FARM_MANAGER_REQUIRED"
    settings.weather_forecast = False
    assert (await client.get(path)).json()["status"] == "OFF"


async def test_what_the_page_shows(client, settings, calm, now, monkeypatch):  # noqa: F811
    farm_id = await set_up(client)
    await move(farm_id, **ADDRESS)
    clock = [now]
    monkeypatch.setattr(weather, "now_utc", lambda: clock[0])
    rain_by_day(calm, [0, 0, 50, 0, 0, 0, 0, 0])
    calm.gusts = [0, 70, 0, 0, 0, 0, 0, 0]
    assert await a_round(settings, calm, now) == 2

    async def shown() -> list[dict]:
        return (await client.get(f"/api/v1/farms/{farm_id}/weather-warnings")).json()["ahead"]

    headers = await as_user(client, OWNER)
    wind, rain = await shown()
    assert (wind["kind"], wind["day"], wind["severity"], wind["state"]) == ("STRONG_WIND", str(calm.today + timedelta(days=1)), "WARNING", "OPEN")
    assert (rain["kind"], rain["day"], rain["severity"]) == ("HEAVY_RAIN", str(calm.today + timedelta(days=2)), "INFO")
    assert wind["title"].startswith("คาดว่าจะมีลมกระโชกแรง") and "70 กม./ชม." in wind["message"]
    event = f"/api/v1/farms/{farm_id}/alerts/events/{{}}"
    # Seen is not over: it still comes.
    assert (await client.post(f"{event.format(wind['id'])}/acknowledge", json={}, headers=headers)).status_code == 200
    assert [item["state"] for item in await shown()] == ["ACKNOWLEDGED", "OPEN"]
    await client.post(f"{event.format(rain['id'])}/resolve", json={}, headers=headers)
    assert [item["id"] for item in await shown()] == [wind["id"]]
    await as_user(client, ADMIN)
    assert len(await shown()) == 1
    # Over at midnight, also before the worker has closed it.
    clock[0] = now + timedelta(days=2)
    assert await shown() == []
    clock[0] = now
    settings.weather_forecast = False
    assert await shown() == []


async def test_closed_farms_and_farms_without_an_address(client, settings, calm, now):  # noqa: F811
    farm_id = await farm_at(client, **ADDRESS)
    rain_by_day(calm, [0, 50, 0, 0, 0, 0, 0, 0])
    await refresh(settings, calm, now)
    await move(farm_id, status=FarmStatus.ARCHIVED)
    assert await warn(now) == 0
    await move(farm_id, status=FarmStatus.ACTIVE, district=None)
    assert await warn(now) == 0


async def test_the_owner_gets_it_by_mail_and_at_the_bell(client, settings, calm, now, monkeypatch):  # noqa: F811
    await farm_at(client, **ADDRESS)
    rain_by_day(calm, [0, 50, 0, 0, 0, 0, 0, 0])
    calm.open_meteo_rain = [0, 50, 0, 0, 0, 0, 0, 0]
    calm.gusts = [0, 70, 0, 0, 0, 0, 0, 0]
    await a_round(settings, calm, now)
    monkeypatch.setattr(emails, "now_utc", lambda: now)
    sent = []
    async with SessionLocal() as db:
        await emails.notify_by_email(db, get_settings())
    await deliver_pending_emails(get_settings(), sender=lambda to, subject, body, _: sent.append((to, body)))
    warnings = [body for to, body in sent if "ฝนหนัก" in body]
    assert len(warnings) == 1 and "ลมกระโชกแรง" in warnings[0]
    inbox = (await client.get("/api/v1/notifications/inbox")).json()
    assert {item["title"].split(" ")[0] for item in inbox} == {"คาดว่าจะมีฝนหนัก", "คาดว่าจะมีลมกระโชกแรง"}


async def test_the_worker_warns_after_every_round(client, settings, calm, now, monkeypatch):  # noqa: F811
    await farm_at(client, **ADDRESS)
    rain_by_day(calm, [0, 50, 0, 0, 0, 0, 0, 0])
    monkeypatch.setattr(worker, "now_utc", lambda: now)
    monkeypatch.setattr(worker.sources, "http_client", calm.client)

    class Enough(Exception):
        pass

    async def stop(_):
        raise Enough

    monkeypatch.setattr(worker.asyncio, "sleep", stop)
    with pytest.raises(Enough):
        await worker.weather_worker(settings)
    assert await states() == [("INFO", "OPEN")]
