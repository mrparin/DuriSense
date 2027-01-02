import asyncio
import json
import logging
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from urllib.parse import quote

from sqlalchemy import or_, select, update

from app.core.config import Settings
from app.core.security import decrypt_secret
from app.db.session import SessionLocal
from app.domains.alerts.emails import notify_by_email
from app.domains.identity.models import EmailOutbox
from app.domains.identity.service import now_utc
from app.domains.identity.social_accounts import forget_expired
from app.services.backup_watch import watch_backups

logger = logging.getLogger("durisense-email")

# After this long an e-mail is not sent any more: "your password was changed" months later only causes alarm.
GIVE_UP_AFTER = timedelta(days=3)

# The last message to somebody whose account is gone.
FAREWELL = "deletion_completed"


def render_email(item: EmailOutbox, settings: Settings) -> tuple[str, str]:
    payload = json.loads(decrypt_secret(item.payload["encrypted"], settings.secret_key))
    app_url = settings.public_app_url.rstrip("/")
    match item.template:
        case "verify_email":
            provider = payload.get("provider")
            # Whoever confirms this lets that account in, so it has to say so.
            warning = f"\nมีการสมัครด้วยบัญชี {provider} และกรอกอีเมลนี้ไว้ ถ้าคุณไม่ได้สมัคร อย่ากดลิงก์นี้" if provider else ""
            return "ยืนยันอีเมล DuriSense", f"ยืนยันอีเมลเพื่อเปิดใช้งานบัญชี: {app_url}/verify-email?token={quote(payload['token'])}{warning}"
        case "reset_password":
            return "ตั้งรหัสผ่าน DuriSense ใหม่", f"ตั้งรหัสผ่านใหม่ภายในเวลาที่กำหนด: {app_url}/reset-password?token={quote(payload['token'])}"
        case "account_activated":
            return "บัญชี DuriSense พร้อมใช้งาน", "บัญชีของคุณได้รับการเปิดใช้งานแล้ว สามารถเข้าสู่ระบบได้"
        case "account_rejected":
            return "ผลการตรวจสอบบัญชี DuriSense", f"บัญชียังไม่ได้รับการอนุมัติ เหตุผล: {payload.get('reason') or 'กรุณาติดต่อผู้ดูแลระบบ'}"
        case "registration_status":
            return "สถานะการสมัคร DuriSense", f"สถานะบัญชีปัจจุบัน: {payload.get('status', 'ไม่ทราบสถานะ')}"
        case "password_changed":
            providers = " และ ".join(payload.get("providers", []))
            also = f"\nบัญชีนี้ยังเข้าสู่ระบบด้วย {providers} ได้ ถ้าไม่ใช่บัญชีของคุณ ให้ยกเลิกที่หน้าโปรไฟล์: {app_url}/profile" if providers else ""
            return "รหัสผ่าน DuriSense ถูกเปลี่ยน", f"รหัสผ่านบัญชีของคุณถูกเปลี่ยนแล้ว หากไม่ได้ดำเนินการ กรุณาติดต่อผู้ดูแลระบบ{also}"
        case "sign_in_method_added":
            return "เพิ่มวิธีเข้าสู่ระบบ DuriSense แล้ว", (
                f"ตอนนี้คุณเข้าสู่ระบบด้วยบัญชี {payload['provider']} ได้แล้ว\n"
                f"ถ้าคุณไม่ได้ทำ ให้ยกเลิกการผูกที่หน้าโปรไฟล์ แล้วตั้งรหัสผ่านใหม่: {app_url}/profile"
            )
        case "sign_in_method_removed":
            return "ยกเลิกวิธีเข้าสู่ระบบ DuriSense แล้ว", (
                f"บัญชี {payload['provider']} เข้าสู่ระบบ DuriSense ของคุณไม่ได้แล้ว\n"
                f"เข้าด้วยอีเมลและรหัสผ่านได้ตามเดิม ถ้ายังไม่มีรหัสผ่านหรือจำไม่ได้ ตั้งใหม่ได้ที่: {app_url}/forgot-password"
            )
        case "email_changed":
            return "เปลี่ยนอีเมลของบัญชี DuriSense แล้ว", (
                "บัญชีผู้ดูแลระบบ DuriSense ใช้อีเมลนี้เข้าสู่ระบบแล้ว รหัสผ่านและรหัส 6 หลักยังเป็นของเดิม\n"
                f"เข้าสู่ระบบ: {app_url}/login"
            )
        case "deletion_requested":
            return "ได้รับคำขอลบบัญชี DuriSense แล้ว", (
                "เราได้รับคำขอลบบัญชีของคุณแล้ว ผู้ดูแลระบบจะตรวจและลบให้ ระหว่างนี้คุณยังใช้งานได้ตามปกติ\n"
                f"ถ้าเปลี่ยนใจ หรือคุณไม่ได้เป็นคนขอ ให้ยกเลิกคำขอที่หน้าบัญชีของฉัน: {app_url}/profile"
            )
        case "deletion_cancelled":
            return "ยกเลิกคำขอลบบัญชี DuriSense แล้ว", "คำขอลบบัญชีของคุณถูกยกเลิกแล้ว บัญชียังใช้งานได้ตามเดิม"
        case "deletion_completed":
            return "ลบบัญชี DuriSense แล้ว", (
                "บัญชีของคุณถูกลบแล้วตามที่ขอ ชื่อ อีเมล และเบอร์โทรของคุณไม่อยู่ในระบบแล้ว และเข้าสู่ระบบด้วยบัญชีนี้ไม่ได้อีก\n"
                "ขอบคุณที่ใช้ DuriSense"
            )
        case "deletion_to_review":
            return "มีคำขอลบบัญชีรอตรวจ", f"มีสมาชิกขอลบบัญชี กรุณาตรวจและดำเนินการ: {app_url}/admin/users"
        case "alerts":
            return payload["subject"], (
                f"{payload['body']}\n\n"
                f"ดูรายละเอียดและรับเรื่อง: {app_url}/alerts\n"
                f"เลือกเรื่องและเวลาที่จะรับอีเมล หรือปิดอีเมลแจ้งเตือน: {app_url}/alerts?tab=settings"
            )
        case "operations":
            return payload["subject"], f"{payload['body']}\n\nดูสถานะ: {app_url}/admin/telemetry"
    return "ข้อความจาก DuriSense", "มีการอัปเดตข้อมูลบัญชี DuriSense ของคุณ"


def send_smtp(recipient: str, subject: str, body: str, settings: Settings) -> None:
    if not settings.smtp_host or not settings.smtp_from_email:
        raise RuntimeError("SMTP is not configured")
    message = EmailMessage()
    # Without a name people see a bare address, and take it for spam.
    name, address = parseaddr(settings.smtp_from_email)
    message["From"] = formataddr((name or "DuriSense", address))
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2])
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_starttls:
            # Checks the certificate and the name of the server, before it gets the password and the mails.
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password or "")
        smtp.send_message(message)


async def deliver_pending_emails(settings: Settings, sender=send_smtp, batch_size: int = 20) -> int:
    delivered = 0
    async with SessionLocal() as db:
        due = (await db.scalars(select(EmailOutbox).where(
            EmailOutbox.sent_at.is_(None),
            EmailOutbox.created_at > now_utc() - GIVE_UP_AFTER,
            or_(EmailOutbox.next_attempt_at.is_(None), EmailOutbox.next_attempt_at <= now_utc()),
        ).order_by(EmailOutbox.created_at).limit(batch_size))).all()
        for item in due:
            if "encrypted" not in item.payload:
                item.payload = {"retired": True}
                item.sent_at = now_utc()
                item.last_error = "Legacy plaintext payload retired"
                continue
            try:
                subject, body = render_email(item, settings)
                await asyncio.to_thread(sender, item.recipient, subject, body, settings)
                item.sent_at = now_utc()
                item.last_error = None
                if item.template == FAREWELL:
                    item.recipient = ""
                delivered += 1
            except Exception as exc:
                item.attempt_count += 1
                item.last_error = str(exc)[:500]
                delay_minutes = min(60, 2 ** min(item.attempt_count, 6))
                item.next_attempt_at = now_utc() + timedelta(minutes=delay_minutes)
        # The address of a deleted account must not stay behind, also when the last message could not be sent.
        await db.execute(update(EmailOutbox).where(
            EmailOutbox.template == FAREWELL, EmailOutbox.recipient != "", EmailOutbox.created_at <= now_utc() - GIVE_UP_AFTER,
        ).values(recipient=""))
        await db.commit()
    return delivered


async def email_worker(settings: Settings) -> None:
    while True:
        try:
            async with SessionLocal() as db:
                await notify_by_email(db, settings)
            await deliver_pending_emails(settings)
            async with SessionLocal() as db:
                await forget_expired(db, now_utc())
                await watch_backups(db, settings, now_utc())
        except Exception:
            # One failed round, such as a database restart, must not end all e-mail until the next deployment.
            logger.exception("E-mail round failed")
        await asyncio.sleep(settings.email_poll_seconds)
