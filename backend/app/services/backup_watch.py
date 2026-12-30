"""Tell the people who run the system by e-mail when the backups stop working.

The mail worker of the API does this, because a backup service that does not run cannot say so itself.
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.timezones import resolve_tz
from app.domains.identity.models import AccountStatus, Role, RoleCode, User
from app.domains.identity.service import queue_email
from app.domains.operations.backups import STARTED_AT, STATUS_ROW, BackupState, backup_state
from app.domains.operations.models import BackupStatus
from app.domains.operations.relay_reports import ensure_utc, thai_moment

REMIND_EVERY = timedelta(days=1)


def compose(state: BackupState, status: BackupStatus) -> dict[str, str]:
    tz = resolve_tz("Asia/Bangkok")
    newest = (
        f"ข้อมูลสำรองชุดล่าสุด: {thai_moment(ensure_utc(status.last_backup_at), tz)}" if status.last_backup_at
        else "ยังไม่มีข้อมูลสำรองที่ใช้ได้"
    )
    if state == BackupState.OK:
        return {"subject": "สำรองข้อมูลได้ตามปกติแล้ว", "body": f"ระบบกลับมาสำรองข้อมูลได้แล้ว\n{newest}"}
    if state == BackupState.SILENT:
        what = "บริการสำรองข้อมูลไม่ทำงาน (db-backup)"
        advice = "ตรวจว่าดิสก์ที่เก็บข้อมูลสำรองยังต่ออยู่ แล้วสั่ง docker compose up -d db-backup"
    else:
        what = (
            f"สำรองข้อมูลไม่สำเร็จตั้งแต่ {thai_moment(ensure_utc(status.failing_since), tz)} ระบบกำลังลองใหม่ทุก 5 นาที\n"
            f"ข้อความจากระบบ: {status.last_error or '-'}"
        )
        advice = "ตรวจว่าดิสก์ที่เก็บข้อมูลสำรองยังต่ออยู่และมีที่ว่าง ดูรายละเอียดด้วยคำสั่ง docker compose logs db-backup"
    return {
        "subject": "สำรองข้อมูลไม่สำเร็จ",
        "body": f"{what}\n{newest}\n{advice}\nระหว่างนี้ระบบยังรับข้อมูลตามปกติ แต่ถ้าดิสก์เสีย ข้อมูลหลังชุดล่าสุดจะหาย",
    }


async def recipients(db: AsyncSession, settings: Settings) -> list[str]:
    if settings.operations_email:
        return [settings.operations_email]
    return list(await db.scalars(
        select(User.email).join(User.roles).where(Role.code == RoleCode.ADMIN, User.status == AccountStatus.ACTIVE)
    ))


async def watch_backups(db: AsyncSession, settings: Settings, now: datetime, running_since: datetime = STARTED_AT) -> bool:
    """One e-mail when the backups stop working, one more every day until they work, and one when they do."""
    status = await db.get(BackupStatus, STATUS_ROW, with_for_update=True)
    state = backup_state(status, now, running_since)
    alerted_at = status.alerted_at if status else None
    if state == BackupState.WAITING or (state == BackupState.OK and alerted_at is None):
        return False
    if state != BackupState.OK and alerted_at and now - ensure_utc(alerted_at) < REMIND_EVERY:
        return False
    if status is None:
        status = BackupStatus(id=STATUS_ROW)
        db.add(status)
    status.alerted_at = None if state == BackupState.OK else now
    for address in await recipients(db, settings):
        await queue_email(db, address, "operations", compose(state, status), settings)
    await db.commit()
    return True
