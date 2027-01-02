"""Who is told about an alert, by which channel, and when."""

from datetime import datetime, timedelta, timezone
import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.db.session import SessionLocal
from app.domains.alerts import emails
from app.domains.alerts.models import AlertEmail, AlertEvent, AlertSeverity, AlertState
from app.domains.identity.models import AccountStatus, EmailOutbox, User
from app.domains.identity.service import queue_email
from app.domains.registry.models import Device, Farm, FarmMembership, FarmStatus
from app.services.email_delivery import deliver_pending_emails, email_worker, render_email

from .test_auth import REGISTRATION
from .test_ingestor import add_station, create_rule, ingestor, publish, report_moisture, set_up_farm  # noqa: F401

NOON = datetime.now(timezone.utc).replace(hour=5, minute=0, second=0, microsecond=0)  # 12:00 in Bangkok


@pytest.fixture
def clock(monkeypatch):
    moment = {"now": NOON}
    monkeypatch.setattr(emails, "now_utc", lambda: moment["now"])
    return moment


async def raise_alert(farm, title, severity=AlertSeverity.CRITICAL, at=NOON):
    async with SessionLocal() as db:
        event = AlertEvent(
            tenant_id=UUID(farm["tenant_id"]),
            farm_id=UUID(farm["id"]),
            severity=severity, state=AlertState.OPEN, title=title, message=f"ข้อความของ {title}", created_at=at,
        )
        db.add(event)
        await db.commit()
        return event.id


async def send_round() -> list[tuple[str, str, str]]:
    """What one round of the mail worker puts in people's inboxes: recipient, subject, body."""
    sent = []
    async with SessionLocal() as db:
        await emails.notify_by_email(db, get_settings())
    await deliver_pending_emails(get_settings(), sender=lambda to, subject, body, _: sent.append((to, subject, body)))
    return sent


async def save_settings(client, headers, **values):
    response = await client.put("/api/v1/notifications/preferences", json=values, headers=headers)
    assert response.status_code == 200, response.text


async def test_alert_is_sent_once_to_active_members_only(client, clock):
    farm, _ = await set_up_farm(client)
    await send_round()  # the account e-mails from registration
    other_farm, _ = await set_up_farm(client, {**REGISTRATION, "email": "other@example.com", "tenant_name": "Other", "farm_name": "Other"})
    await send_round()

    await raise_alert(farm, "ปั๊มหลัก เปิดตามเวลาไม่สำเร็จ")
    [(recipient, subject, body)] = await send_round()
    assert recipient == REGISTRATION["email"]
    assert subject == f"ปั๊มหลัก เปิดตามเวลาไม่สำเร็จ ({farm['name']})"
    assert "[เร่งด่วน]" in body and "ข้อความของ ปั๊มหลัก" in body and "12:00 น." in body and "/alerts" in body
    assert await send_round() == []

    await raise_alert(farm, "เรื่องแรก")
    await raise_alert(farm, "เรื่องที่สอง", at=NOON + timedelta(seconds=1))
    [(_, subject, body)] = await send_round()  # one e-mail, oldest first
    assert subject == f"เรื่องแรก และอีก 1 เรื่อง ({farm['name']})"
    assert body.index("เรื่องแรก") < body.index("เรื่องที่สอง")

    async with SessionLocal() as db:  # someone who left the orchard, and someone whose account is suspended
        await db.execute(update(FarmMembership).where(FarmMembership.farm_id == UUID(farm["id"])).values(active=False))
        await db.execute(update(User).where(User.email == "other@example.com").values(status=AccountStatus.SUSPENDED))
        await db.commit()
    await raise_alert(farm, "หลังออกจากสวน")
    await raise_alert(other_farm, "บัญชีถูกระงับ")
    assert await send_round() == []


async def test_a_farm_that_is_no_longer_in_use_is_silent(client, clock, ingestor):  # noqa: F811
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "Plot", "A")
    await create_rule(client, headers, farm)
    await create_rule(
        client, headers, farm, name="offline", metric_type="OFFLINE_TIMEOUT",
        operator="OFFLINE_TIMEOUT", threshold_min=None, duration_seconds=300,
    )
    await send_round()
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        (await db.get(Device, UUID(site["station"]["id"]))).created_at = now - timedelta(days=1)
        await db.commit()
    await raise_alert(farm, "ก่อนเลิกใช้สวน")
    assert (await client.delete(f"/api/v1/farms/{farm['id']}", headers=headers)).status_code == 200

    async def alerts(minutes_ago):
        """After a dry value and a low battery from a station that then fell silent."""
        at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        await report_moisture(ingestor, site, 5.0, at)
        await publish(ingestor, f"{site['topic']}/status", {
            "schema_version": "2.0", "message_id": uuid4().hex, "station_id": site["station"]["device_code"],
            "observed_at": at.isoformat(), "battery_pct": 5,
        })
        await ingestor.run_maintenance_once(now - timedelta(hours=1))
        return len((await client.get(f"/api/v1/farms/{farm['id']}/alerts/events")).json())

    assert await alerts(20) == 1  # only the one from before
    assert (await client.get("/api/v1/notifications/inbox")).json() == []
    assert await send_round() == []

    async with SessionLocal() as db:  # back in use
        await db.execute(update(Farm).where(Farm.id == UUID(farm["id"])).values(status=FarmStatus.ACTIVE))
        await db.commit()
    assert await alerts(10) == 4
    assert len((await client.get("/api/v1/notifications/inbox")).json()) == 4


async def test_settings_decide_what_is_sent_and_shown(client, clock):
    farm, headers = await set_up_farm(client)
    await send_round()

    async def bell():
        return [item["title"] for item in (await client.get("/api/v1/notifications/inbox")).json()]

    await save_settings(client, headers, min_severity="WARNING")
    await raise_alert(farm, "เล็กน้อย", AlertSeverity.INFO)
    await raise_alert(farm, "ควรระวัง", AlertSeverity.WARNING)
    assert [subject for _, subject, _ in await send_round()] == [f"ควรระวัง ({farm['name']})"]
    assert await bell() == ["ควรระวัง"]

    await save_settings(client, headers, email_enabled=False, in_app_enabled=False)
    await raise_alert(farm, "ปิดรับแล้ว")
    assert await send_round() == [] and await bell() == []
    assert len((await client.get(f"/api/v1/farms/{farm['id']}/alerts/events")).json()) == 3  # the alerts page shows all


async def test_quiet_hours_hold_everything_back_for_one_morning_email(client, clock):
    farm, headers = await set_up_farm(client)
    await send_round()
    await save_settings(client, headers, quiet_hours_start="22:00", quiet_hours_end="06:00")

    evening = NOON.replace(hour=14, minute=59)  # 21:59 in Bangkok
    clock["now"] = evening
    await raise_alert(farm, "ก่อนนอน", at=evening)
    assert len(await send_round()) == 1

    night = evening + timedelta(hours=2)
    clock["now"] = night
    first = await raise_alert(farm, "ตอนดึก", at=night)
    assert await send_round() == []
    clock["now"] = night + timedelta(hours=5)
    await raise_alert(farm, "ก่อนสว่าง", at=clock["now"])
    assert await send_round() == []
    async with SessionLocal() as db:
        await db.execute(update(AlertEvent).where(AlertEvent.id == first).values(state=AlertState.RESOLVED))
        await db.commit()

    clock["now"] = evening + timedelta(hours=8, minutes=1)  # 06:00
    [(_, subject, body)] = await send_round()
    # What was over by then is not in it.
    assert subject == f"ก่อนสว่าง ({farm['name']})"
    assert "ตอนดึก" not in body and "ยังไม่มีใครรับเรื่อง" in body


async def test_other_matters_wait_for_one_mail_every_six_hours(client, clock):
    farm, _ = await set_up_farm(client)
    await send_round()
    name = farm["name"]

    async def after(**time):
        clock["now"] = NOON + timedelta(**time)
        return [(subject, body) for _, subject, body in await send_round()]

    await raise_alert(farm, "ลมแรง", AlertSeverity.WARNING)
    assert [subject for subject, _ in await after()] == [f"ลมแรง ({name})"]
    gone = await raise_alert(farm, "สถานีเงียบ", AlertSeverity.WARNING)
    await raise_alert(farm, "แบตอ่อน", AlertSeverity.WARNING)
    await raise_alert(farm, "ถึงเวลาให้น้ำ", AlertSeverity.WARNING, at=NOON + timedelta(minutes=8))
    assert await after(hours=5, minutes=59) == []
    async with SessionLocal() as db:
        await db.execute(update(AlertEvent).where(AlertEvent.id == gone).values(state=AlertState.RESOLVED))
        await db.commit()
    [(subject, body)] = await after(hours=6)
    assert subject == f"แบตอ่อน และอีก 1 เรื่อง ({name})" and "ถึงเวลาให้น้ำ" in body and "สถานีเงียบ" not in body

    # Something urgent does not wait, comes first, and takes along what would have waited.
    await raise_alert(farm, "รอรวม", AlertSeverity.WARNING, at=NOON + timedelta(hours=6))
    await raise_alert(farm, "ปั๊มไม่ปิด", at=NOON + timedelta(hours=7))
    [(subject, body)] = await after(hours=7)
    assert subject == f"ปั๊มไม่ปิด และอีก 1 เรื่อง ({name})" and body.index("ปั๊มไม่ปิด") < body.index("รอรวม")
    await raise_alert(farm, "เรื่องหลังจากนั้น", AlertSeverity.WARNING, at=NOON + timedelta(hours=7))
    # 20:59 is too early after the last mail, and after 21:00 it is night.
    for hours in (8.9, 13, 16.9):
        assert await after(hours=hours) == []
    assert [subject for subject, _ in await after(hours=17)] == [f"เรื่องหลังจากนั้น ({name})"]  # 5:00


async def test_the_same_urgent_matter_is_not_repeated_at_once(client, clock):
    farm, _ = await set_up_farm(client)
    await send_round()

    async def again(minutes, title="สถานีขาดการติดต่อ"):
        """It was over, and begins anew."""
        clock["now"] = NOON + timedelta(minutes=minutes)
        async with SessionLocal() as db:
            await db.execute(update(AlertEvent).values(state=AlertState.RESOLVED))
            await db.commit()
        await raise_alert(farm, title, at=clock["now"])
        return [subject for _, subject, _ in await send_round()]

    assert await again(0) == [f"สถานีขาดการติดต่อ ({farm['name']})"]
    for minutes in (40, 80, 200):
        assert await again(minutes) == []
    assert await again(210, "ปั๊มไม่เปิด") == [f"ปั๊มไม่เปิด ({farm['name']})"]
    # Still going on after six hours.
    assert await again(355) == []
    clock["now"] = NOON + timedelta(minutes=360)
    assert len(await send_round()) == 1


async def test_matters_for_information_come_by_mail_only_on_request(client, clock):
    farm, headers = await set_up_farm(client)
    await send_round()
    await raise_alert(farm, "ไม่มีฝน", AlertSeverity.INFO)
    assert await send_round() == []
    assert [item["title"] for item in (await client.get("/api/v1/notifications/inbox")).json()] == ["ไม่มีฝน"]
    assert (await client.get("/api/v1/notifications/preferences")).json()["email_info"] is False
    await save_settings(client, headers, email_info=True)
    assert (await client.get("/api/v1/notifications/preferences")).json()["email_info"] is True
    await raise_alert(farm, "ดูใบ", AlertSeverity.INFO)
    [(_, subject, body)] = await send_round()
    assert subject == f"ดูใบ ({farm['name']})" and "/alerts?tab=settings" in body


async def test_rule_decides_whether_its_alerts_are_sent(client, ingestor, clock):  # noqa: F811
    farm, headers = await set_up_farm(client)
    await send_round()
    site = await add_station(client, headers, farm, "Dry", "A")
    await create_rule(client, headers, farm, name="กระดิ่งเท่านั้น", notify_channels=["IN_APP"])
    await create_rule(client, headers, farm, name="ทางอีเมลด้วย", notify_channels=["IN_APP", "EMAIL"])
    await report_moisture(ingestor, site, 20.0)
    assert [subject for _, subject, _ in await send_round()] == [f"ทางอีเมลด้วย ({farm['name']})"]


async def test_old_alerts_are_not_sent_after_mail_was_off(client, clock):
    farm, _ = await set_up_farm(client)
    await send_round()
    await raise_alert(farm, "เมื่อวานซืน", at=NOON - timedelta(hours=30))
    assert await send_round() == []
    async with SessionLocal() as db:
        assert await db.scalar(select(AlertEvent.recipients_assigned_at)) is not None
        assert await db.scalar(select(AlertEmail)) is None or await db.scalar(select(AlertEmail.queued_at)) is None


async def test_every_account_email_can_be_written():
    settings = get_settings()
    expected = {
        "verify_email": ({"token": "a+b"}, "/verify-email?token=a%2Bb"),
        "reset_password": ({"token": "x"}, "/reset-password?token=x"),
        "account_activated": ({"method": "ADMIN_APPROVAL"}, "สามารถเข้าสู่ระบบได้"),
        "account_rejected": ({"reason": "ข้อมูลไม่ครบ"}, "ข้อมูลไม่ครบ"),
        "registration_status": ({"status": "ACTIVE"}, "ACTIVE"),
        "password_changed": ({}, "ถูกเปลี่ยนแล้ว"),
        "email_changed": ({}, "/login"),
        "deletion_requested": ({}, "/profile"),
        "deletion_cancelled": ({}, "ยังใช้งานได้ตามเดิม"),
        "deletion_completed": ({}, "บัญชีของคุณถูกลบแล้ว"),
        "deletion_to_review": ({}, "/admin/users"),
    }
    async with SessionLocal() as db:
        for template, (payload, _) in expected.items():
            await queue_email(db, "a@example.com", template, payload, settings)
        await db.commit()
        for item in await db.scalars(select(EmailOutbox)):
            assert json.loads(decrypt_secret(item.payload["encrypted"], settings.secret_key)) == expected[item.template][0]
            assert expected[item.template][1] in render_email(item, settings)[1]


async def test_mail_worker_survives_a_failed_round(monkeypatch):
    rounds = []

    async def failing(*_):
        rounds.append(1)
        raise ConnectionError("database restarted")

    async def stop_after_two(_):
        if len(rounds) == 2:
            raise StopAsyncIteration

    monkeypatch.setattr("app.services.email_delivery.notify_by_email", failing)
    monkeypatch.setattr("app.services.email_delivery.asyncio.sleep", stop_after_two)
    with pytest.raises((StopAsyncIteration, RuntimeError)):
        await email_worker(get_settings())
    assert len(rounds) == 2


async def test_old_unsent_mail_is_not_sent_any_more(client):
    async with SessionLocal() as db:
        for days in (2, 4):
            await queue_email(db, f"waited{days}@example.com", "password_changed", {}, get_settings())
        await db.flush()
        for days in (2, 4):
            await db.execute(update(EmailOutbox).where(EmailOutbox.recipient == f"waited{days}@example.com").values(
                created_at=datetime.now(timezone.utc) - timedelta(days=days),
            ))
        await db.commit()
    sent = []
    await deliver_pending_emails(get_settings(), sender=lambda to, *_: sent.append(to))
    assert sent == ["waited2@example.com"]
