"""People are told when the daily backups stop working, also when nothing is left that could say so."""

from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.security import encrypt_secret, hash_password
from app.db.session import SessionLocal
from app.domains.identity.models import AccountStatus, EmailOutbox, RoleCode, User
from app.domains.identity.service import ensure_roles
from app.domains.operations.backups import STATUS_ROW, BackupState, backup_state
from app.domains.operations.models import BackupStatus
from app.services.backup_watch import watch_backups
from app.services.email_delivery import render_email

from .conftest import sessions_of
from .test_auth import login, register_and_activate

NOW = datetime(2026, 6, 10, 5, 0, tzinfo=timezone.utc)  # 12:00 in Bangkok
MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
LONG_AGO = NOW - 30 * DAY
SECRET = pyotp.random_base32()
backup_sessions = sessions_of("backup")
SETTINGS = get_settings().model_copy(update={"operations_email": "operator@example.com"})


async def report(checked_at, failing_since=None, error=None):
    """What backup.sh writes after a round."""
    async with backup_sessions() as db:
        status = await db.get(BackupStatus, STATUS_ROW) or BackupStatus(id=STATUS_ROW)
        status.checked_at, status.failing_since, status.last_error = checked_at, failing_since, error
        status.last_backup_at = NOW - 10 * HOUR
        db.add(status)
        await db.commit()


async def mails(now, settings=SETTINGS, running_since=LONG_AGO):
    """What one round of the mail worker adds: recipient, subject, body."""
    async with SessionLocal() as db:
        await db.execute(delete(EmailOutbox))
        await db.commit()
        await watch_backups(db, settings, now, running_since)
        return [(item.recipient, *render_email(item, settings)) for item in await db.scalars(select(EmailOutbox))]


async def add_admin(email, status=AccountStatus.ACTIVE):
    async with SessionLocal() as db:
        db.add(User(
            email=email, full_name="Admin", password_hash=hash_password("AdminStrong123"), status=status,
            mfa_secret=encrypt_secret(SECRET, get_settings().secret_key),
            roles=[(await ensure_roles(db))[RoleCode.ADMIN]],
        ))
        await db.commit()


@pytest.mark.parametrize("checked, failing, running, state", [
    (5 * MINUTE, None, 30 * DAY, "OK"),
    (5 * MINUTE, 10 * MINUTE, 30 * DAY, "OK"),  # may still work out by itself
    (5 * MINUTE, 15 * MINUTE, 30 * DAY, "FAILING"),
    (61 * MINUTE, None, 30 * DAY, "SILENT"),
    (61 * MINUTE, 3 * DAY, 30 * DAY, "SILENT"),
    (3 * DAY, None, 10 * MINUTE, "WAITING"),  # the computer was off
    (None, None, 10 * MINUTE, "WAITING"),
    (None, None, 61 * MINUTE, "SILENT"),
])
def test_state(checked, failing, running, state):
    status = checked and BackupStatus(id=STATUS_ROW, checked_at=NOW - checked, failing_since=failing and NOW - failing)
    assert backup_state(status, NOW, NOW - running) == BackupState(state)


async def test_failing_backups_are_mailed_once_a_day_until_they_work(client):
    await report(NOW)
    assert await mails(NOW) == []

    await report(NOW, NOW, "ERROR: No space left on device")
    assert await mails(NOW + MINUTE) == []
    await report(NOW + 15 * MINUTE, NOW, "ERROR: No space left on device")
    [(recipient, subject, body)] = await mails(NOW + 15 * MINUTE)
    assert (recipient, subject) == ("operator@example.com", "สำรองข้อมูลไม่สำเร็จ")
    assert "No space left on device" in body and "12:00 น." in body and "/admin/telemetry" in body
    assert await mails(NOW + 16 * MINUTE) == []

    later = NOW + 15 * MINUTE + DAY
    await report(later, NOW, "ERROR: No space left on device")
    assert len(await mails(later)) == 1

    await report(later + 5 * MINUTE)
    [(_, subject, _)] = await mails(later + 5 * MINUTE)
    assert subject == "สำรองข้อมูลได้ตามปกติแล้ว"
    assert await mails(later + 6 * MINUTE) == []


async def test_backup_service_that_never_reports(client):
    assert await mails(NOW, running_since=NOW - 59 * MINUTE) == []
    [(_, _, body)] = await mails(NOW, running_since=NOW - 2 * HOUR)
    assert "db-backup" in body and "ยังไม่มีข้อมูลสำรองที่ใช้ได้" in body
    assert await mails(NOW + HOUR, running_since=NOW - 2 * HOUR) == []
    # After the computer was off, nothing is known yet: neither a reminder nor good news.
    assert await mails(NOW + 3 * DAY, running_since=NOW + 3 * DAY - MINUTE) == []
    await report(NOW + 3 * DAY)
    assert len(await mails(NOW + 3 * DAY)) == 1


@pytest.mark.parametrize("not_set", [None, ""])
async def test_without_an_address_active_administrators_are_told(client, not_set):
    await register_and_activate(client)  # a farmer
    await add_admin("admin@example.com")
    await add_admin("former@example.com", AccountStatus.SUSPENDED)
    settings = SETTINGS.model_copy(update={"operations_email": not_set})
    assert [recipient for recipient, *_ in await mails(NOW, settings)] == ["admin@example.com"]


async def test_administrator_sees_the_backups(client):
    await add_admin("admin@example.com")
    assert (await login(client, "admin@example.com", "AdminStrong123", pyotp.TOTP(SECRET).now())).status_code == 200

    async def shown():
        response = await client.get("/api/v1/admin/telemetry/overview")
        assert response.status_code == 200, response.text
        return response.json()["backup"]

    assert (await shown())["last_backup_at"] is None
    now = datetime.now(timezone.utc)
    await report(now, now - HOUR, "ERROR: broken")
    backup = await shown()
    assert (backup["state"], backup["last_error"]) == ("FAILING", "ERROR: broken")
    assert backup["failing_since"] and backup["last_backup_at"]
