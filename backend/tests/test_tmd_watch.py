"""People are told before the token of the Thai Meteorological Department ends, and when it no longer works."""

import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.domains.identity.models import EmailOutbox
from app.domains.weather.models import TmdStatus
from app.domains.weather.tmd_status import REFUSED_ERROR, STATUS_ROW, TmdState, expiry_of, tmd_state
from app.main import app
from app.services.email_delivery import render_email
from app.services.tmd_watch import watch_tmd

from .test_research import ADMIN, as_user, set_up
from .test_weather_forecast import ADDRESS, farm_at, now, refresh, services  # noqa: F401

NOW = datetime(2026, 6, 10, 5, 0, tzinfo=timezone.utc)  # 12:00 in Thailand
HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def token_until(moment) -> str:
    """In the form of TMD: a time with digits after the point."""
    body = json.dumps({"aud": "1", "exp": moment.timestamp() + 0.25, "scopes": []}).encode()
    return f"head.{base64.urlsafe_b64encode(body).decode().rstrip('=')}.signature"


def settings_with(token):
    return get_settings().model_copy(update={"weather_forecast": True, "tmd_token": token, "operations_email": "operator@example.com"})


GOOD = settings_with(token_until(NOW + 365 * DAY))


async def mails(now, settings=GOOD):
    """What one round of the forecast worker adds: subject and body."""
    async with SessionLocal() as db:
        await db.execute(delete(EmailOutbox))
        await db.commit()
        await watch_tmd(db, settings, now)
        items = list(await db.scalars(select(EmailOutbox)))
        assert {item.recipient for item in items} <= {"operator@example.com"}
        sent = [render_email(item, settings) for item in items]
    assert not any(settings.tmd_token and settings.tmd_token in body for _, body in sent)
    return sent


async def status() -> TmdStatus | None:
    async with SessionLocal() as db:
        return await db.get(TmdStatus, STATUS_ROW)


async def failing(since, error=REFUSED_ERROR):
    async with SessionLocal() as db:
        row = await db.get(TmdStatus, STATUS_ROW) or TmdStatus(id=STATUS_ROW)
        row.failing_since, row.last_error = since, error if since else None
        db.add(row)
        await db.commit()


def test_expiry():
    assert expiry_of(token_until(NOW)) == NOW + timedelta(seconds=0.25)
    for other in ("", "plain", "a.b.c", "a.e30.c", "a.W10.c", f"a.{base64.b64encode(b'{"exp": "soon"}').decode()}.c",
                  f"a.{base64.b64encode(b'{"exp": 1e99}').decode()}.c"):
        assert expiry_of(other) is None, other


@pytest.mark.parametrize(("left", "failing_for", "error", "state"), [
    (31 * DAY, None, None, "OK"), (30 * DAY - HOUR, None, None, "EXPIRING"), (-HOUR, None, None, "EXPIRED"),
    (-HOUR, 2 * DAY, REFUSED_ERROR, "EXPIRED"),
    (90 * DAY, timedelta(minutes=59), REFUSED_ERROR, "OK"), (90 * DAY, HOUR, REFUSED_ERROR, "REFUSED"),
    (90 * DAY, 23 * HOUR, "answer 500", "OK"), (90 * DAY, DAY, "answer 500", "FAILING"), (20 * DAY, DAY, "answer 500", "FAILING"),
])
def test_state(left, failing_for, error, state):
    row = TmdStatus(id=STATUS_ROW, failing_since=failing_for and NOW - failing_for, last_error=error)
    assert tmd_state(row, settings_with(token_until(NOW + left)), NOW) is TmdState(state)


def test_nothing_to_watch():
    assert tmd_state(None, settings_with(""), NOW) is TmdState.OFF
    assert tmd_state(None, GOOD.model_copy(update={"weather_forecast": False}), NOW) is TmdState.OFF
    assert tmd_state(None, settings_with("without-a-date"), NOW) is TmdState.OK


async def test_the_end_is_told_a_month_ahead_and_every_week(client):
    ends = NOW + 30 * DAY
    old = settings_with(token_until(ends))
    assert await mails(NOW - DAY, old) == []
    [(subject, body)] = await mails(NOW + HOUR, old)
    assert subject == "token ของกรมอุตุนิยมวิทยาใกล้หมดอายุ"
    assert "10 ก.ค. 2026 เวลา 12:00 น. (อีก 29 วัน)" in body and "./setup.sh tmd" in body and "/admin/telemetry" in body
    assert await mails(NOW + 7 * DAY, old) == []
    assert len(await mails(NOW + 7 * DAY + HOUR, old)) == 1
    assert "อีกไม่ถึง 1 วัน" in (await mails(ends - HOUR, old))[0][1]
    # The end itself does not wait for the next week.
    [(subject, body)] = await mails(ends + HOUR, old)
    assert subject == "token ของกรมอุตุนิยมวิทยาหมดอายุแล้ว" and "Open-Meteo" in body
    assert await mails(ends + 2 * HOUR, old) == []
    [(subject, body)] = await mails(ends + 3 * HOUR)
    assert subject == "ใช้พยากรณ์ของกรมอุตุนิยมวิทยาได้ตามปกติแล้ว" and "token ใช้ได้ถึง 10 มิ.ย. 2027" in body
    assert await mails(ends + 4 * HOUR) == []


async def test_a_refused_token(client):
    await failing(NOW)
    assert await mails(NOW + timedelta(minutes=30)) == []
    [(subject, body)] = await mails(NOW + HOUR)
    assert subject == "กรมอุตุนิยมวิทยาไม่รับ token ของระบบ"
    assert "12:00 น. วันที่ 10 มิ.ย." in body and "./setup.sh tmd" in body
    # Somebody took the token out: nothing more to say.
    assert await mails(NOW + 2 * HOUR, settings_with("")) == []


async def test_no_answer_for_a_day(client):
    await failing(NOW, "answer 503")
    [(subject, body)] = await mails(NOW + DAY)
    assert subject == "ขอพยากรณ์จากกรมอุตุนิยมวิทยาไม่ได้"
    assert "answer 503" in body and "setup.sh" not in body
    await failing(None)
    assert [subject for subject, _ in await mails(NOW + DAY + HOUR)] == ["ใช้พยากรณ์ของกรมอุตุนิยมวิทยาได้ตามปกติแล้ว"]


async def test_what_the_rounds_remember(client, services, now):  # noqa: F811
    # Without a token TMD is not asked, and nothing is remembered.
    await farm_at(client, **ADDRESS)
    await refresh(settings_with(""), services, now)
    assert await status() is None

    services.tmd = 401
    await refresh(GOOD, services, now)
    await refresh(GOOD, services, now + HOUR)
    row = await status()
    assert row.failing_since.replace(tzinfo=timezone.utc) == now and row.last_error == REFUSED_ERROR
    services.tmd = None
    await refresh(GOOD, services, now + 2 * HOUR)
    row = await status()
    assert (row.failing_since, row.last_error) == (None, None)


async def test_the_administrator_sees_it(client):
    await set_up(client)
    settings = settings_with(token_until(datetime.now(timezone.utc) + 10 * DAY))
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        await as_user(client, ADMIN)
        response = await client.get("/api/v1/admin/telemetry/overview")
        settings.tmd_token = ""
        off = (await client.get("/api/v1/admin/telemetry/overview")).json()["tmd"]
    finally:
        del app.dependency_overrides[get_settings]
    tmd = response.json()["tmd"]
    assert (tmd["state"], tmd["failing_since"], tmd["last_error"]) == ("EXPIRING", None, None) and tmd["expires_at"]
    assert "signature" not in response.text
    assert off == {"state": "OFF", "expires_at": None, "failing_since": None, "last_error": None}
