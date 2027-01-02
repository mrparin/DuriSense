"""Tell the people who run the system by e-mail when the token of the weather service ends or no longer works."""

from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.timezones import resolve_tz
from app.domains.identity.service import queue_email
from app.domains.operations.relay_reports import THAI_MONTHS, ensure_utc, thai_moment
from app.domains.weather.models import TmdStatus
from app.domains.weather.tmd_status import STATUS_ROW, TmdState, expiry_of, tmd_state
from app.services.backup_watch import recipients

REMIND_EVERY = timedelta(days=7)

RENEW = (
    "วิธีแก้:\n"
    "1. ขอ token ใหม่ที่ https://data.tmd.go.th/nwpapi/doc/\n"
    "2. บน server เปิดโฟลเดอร์ infrastructure/server แล้วสั่ง ./setup.sh tmd และใส่ token ใหม่\n"
    "3. สั่ง docker compose up -d"
)
MEANWHILE = "ระหว่างนี้ใช้พยากรณ์ของ Open-Meteo แทน การ์ดพยากรณ์และการเตือนล่วงหน้ายังทำงาน"


def compose(state: TmdState, status: TmdStatus, settings: Settings, now: datetime) -> dict[str, str]:
    tz = resolve_tz("Asia/Bangkok")
    expires_at = expiry_of(settings.tmd_token or "")
    local = expires_at and expires_at.astimezone(tz)
    until = f"{local.day} {THAI_MONTHS[local.month - 1]} {local.year} เวลา {local:%H:%M} น." if local else ""
    if state is TmdState.OK:
        return {
            "subject": "ใช้พยากรณ์ของกรมอุตุนิยมวิทยาได้ตามปกติแล้ว",
            "body": "ระบบได้รับพยากรณ์จากกรมอุตุนิยมวิทยาตามปกติแล้ว" + (f"\ntoken ใช้ได้ถึง {until}" if until else ""),
        }
    if state is TmdState.EXPIRING:
        days = (expires_at - now).days
        return {
            "subject": "token ของกรมอุตุนิยมวิทยาใกล้หมดอายุ",
            "body": (
                f"token ที่ใช้ขอพยากรณ์อากาศใช้ได้ถึง {until} ({f'อีก {days} วัน' if days else 'อีกไม่ถึง 1 วัน'})\n"
                f"หลังจากนั้นระบบจะใช้พยากรณ์ของ Open-Meteo แทน\n\n{RENEW}"
            ),
        }
    since = thai_moment(ensure_utc(status.failing_since), tz) if status.failing_since else ""
    if state is TmdState.FAILING:
        return {
            "subject": "ขอพยากรณ์จากกรมอุตุนิยมวิทยาไม่ได้",
            "body": (
                f"ระบบขอพยากรณ์จากกรมอุตุนิยมวิทยาไม่ได้ตั้งแต่ {since} และกำลังลองใหม่ทุก 30 นาที\n"
                f"ข้อความจากระบบ: {status.last_error}\n{MEANWHILE}\n\n"
                "บริการของกรมอุตุนิยมวิทยาหรืออินเทอร์เน็ตของ server อาจมีปัญหา "
                "วิธีตรวจอยู่ในคู่มือ docs/operations/weather-forecast.md ข้อ 4"
            ),
        }
    if state is TmdState.EXPIRED:
        subject, what = "token ของกรมอุตุนิยมวิทยาหมดอายุแล้ว", f"token ที่ใช้ขอพยากรณ์อากาศหมดอายุเมื่อ {until}"
    else:
        subject, what = "กรมอุตุนิยมวิทยาไม่รับ token ของระบบ", f"กรมอุตุนิยมวิทยาไม่รับ token ของระบบตั้งแต่ {since} token อาจถูกยกเลิก"
    return {"subject": subject, "body": f"{what}\n{MEANWHILE}\n\n{RENEW}"}


async def watch_tmd(db: AsyncSession, settings: Settings, now: datetime) -> bool:
    """One e-mail for every new trouble, one more every week while it lasts, and one when all is well again."""
    status = await db.get(TmdStatus, STATUS_ROW, with_for_update=True)
    state = tmd_state(status, settings, now)
    alerted = status.alerted_state if status else None
    if state is TmdState.OFF or (state is TmdState.OK and alerted is None):
        return False
    if state.value == alerted and now - ensure_utc(status.alerted_at) < REMIND_EVERY:
        return False
    if status is None:
        status = TmdStatus(id=STATUS_ROW)
        db.add(status)
    status.alerted_state, status.alerted_at = (None, None) if state is TmdState.OK else (state.value, now)
    for address in await recipients(db, settings):
        await queue_email(db, address, "operations", compose(state, status, settings, now), settings)
    await db.commit()
    return True
