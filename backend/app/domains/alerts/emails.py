"""Send alerts by e-mail to the people who look after an orchard.

Runs in the API next to the mail worker. Every new alert is first given its recipients. Then it waits until its
person may get a mail, and goes out together with all others that wait:

- urgent: at once, but the same matter not again within MAIL_EVERY;
- to be careful about: in the daytime, with MAIL_EVERY between two mails;
- for information: only for people who chose so, and then like the ones above.

Too many mails look like spam, and then nobody reads the urgent ones. The bell shows everything at once. What is over
before its mail was written is not mailed at all.
"""

from collections import defaultdict
from datetime import datetime, time, timedelta
from itertools import groupby
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.timezones import resolve_tz
from app.domains.alerts.models import AlertEmail, AlertEvent, AlertRule, AlertSeverity, AlertState, NotificationPreference
from app.domains.alerts.service import now_utc, severities_from
from app.domains.identity.models import AccountStatus, User
from app.domains.identity.service import queue_email
from app.domains.registry.models import Farm, FarmMembership, FarmStatus

# If mail was switched off for a while, old news is not sent afterwards.
OLDEST_ALERT = timedelta(hours=24)
BATCH = 200
MAIL_EVERY = timedelta(hours=6)
# Local time of the person.
DAY_FROM, DAY_UNTIL = time(5), time(21)
SEVERITY_LABELS = {
    AlertSeverity.CRITICAL: "เร่งด่วน", AlertSeverity.WARNING: "ควรระวัง", AlertSeverity.INFO: "แจ้งให้ทราบ",
}
STATE_LABELS = {
    AlertState.OPEN: "ยังไม่มีใครรับเรื่อง",
    AlertState.ACKNOWLEDGED: "มีคนรับเรื่องแล้ว",
}


def in_quiet_hours(preference: NotificationPreference | None, local_time: time) -> bool:
    if preference is None or not preference.quiet_hours_start or not preference.quiet_hours_end:
        return False
    start, end = time.fromisoformat(preference.quiet_hours_start), time.fromisoformat(preference.quiet_hours_end)
    if start <= end:
        return start <= local_time < end
    return local_time >= start or local_time < end  # over midnight


async def assign_recipients(db: AsyncSession, now: datetime) -> None:
    """Decide once per alert who has to hear about it."""
    rows = (await db.execute(
        select(AlertEvent, AlertRule.notify_channels)
        .outerjoin(AlertRule, AlertRule.id == AlertEvent.rule_id)
        .where(AlertEvent.recipients_assigned_at.is_(None))
        .order_by(AlertEvent.created_at).limit(BATCH)
        .with_for_update(of=AlertEvent, skip_locked=True)
    )).all()
    for event, channels in rows:
        event.recipients_assigned_at = now
        # Alerts without a rule (a pump that did not start or stop as planned, advice on watering) have no channels to choose, so they are always sent.
        if channels is not None and "EMAIL" not in channels:
            continue
        people = await db.execute(
            select(User.id, NotificationPreference.min_severity, NotificationPreference.email_info)
            .join(FarmMembership, FarmMembership.user_id == User.id)
            .outerjoin(NotificationPreference, NotificationPreference.user_id == User.id)
            .where(FarmMembership.farm_id == event.farm_id, FarmMembership.active.is_(True))
        )
        for user_id, min_severity, email_info in people:
            if event.severity == AlertSeverity.INFO and not email_info:
                continue
            if min_severity is None or event.severity in severities_from(min_severity):
                db.add(AlertEmail(event_id=event.id, user_id=user_id))
    await db.flush()


def compose(user: User, alerts: list[tuple[AlertEvent, str]]) -> dict[str, str]:
    """The most urgent first, and of those the oldest."""
    tz = resolve_tz(user.timezone)
    alerts = sorted(alerts, key=lambda item: list(AlertSeverity).index(item[0].severity), reverse=True)
    paragraphs = []
    for event, farm_name in alerts:
        at = event.created_at.astimezone(tz)
        paragraphs.append(
            f"[{SEVERITY_LABELS[event.severity]}] {event.title}\n"
            f"สวน: {farm_name}\n"
            f"{event.message}\n"
            f"แจ้งเมื่อ {at:%H:%M} น. วันที่ {at.day}/{at.month}/{at.year + 543} · {STATE_LABELS[event.state]}"
        )
    event, farm_name = alerts[0]
    others = f" และอีก {len(alerts) - 1} เรื่อง" if len(alerts) > 1 else ""
    subject = f"{event.title}{others} ({farm_name})"
    return {"subject": " ".join(subject.split()), "body": "\n\n".join(paragraphs)}


def _matter(event: AlertEvent) -> tuple:
    """What an alert is about. The title holds the name of the rule, pump or valve."""
    return event.farm_id, event.title, event.source_device_id or event.station_id, event.plot_id


async def _mailed_lately(db: AsyncSession, users: set, now: datetime) -> dict[UUID, list[AlertEvent]]:
    found = defaultdict(list)
    for user_id, event in await db.execute(
        select(AlertEmail.user_id, AlertEvent).join(AlertEvent, AlertEvent.id == AlertEmail.event_id)
        .where(AlertEmail.user_id.in_(users), AlertEmail.queued_at > now - MAIL_EVERY)
    ):
        found[user_id].append(event)
    return found


def may_mail(waiting: list[AlertEvent], mailed: list[AlertEvent], local_time: time) -> bool:
    """`mailed` are the alerts in the mails that this person got within MAIL_EVERY."""
    told = {_matter(event) for event in mailed if event.severity == AlertSeverity.CRITICAL}
    if any(event.severity == AlertSeverity.CRITICAL and _matter(event) not in told for event in waiting):
        return True
    return (
        DAY_FROM <= local_time < DAY_UNTIL
        and any(event.severity != AlertSeverity.CRITICAL for event in waiting)
        and all(event.severity == AlertSeverity.CRITICAL for event in mailed)
    )


async def queue_waiting_alerts(db: AsyncSession, settings: Settings, now: datetime) -> int:
    """One e-mail per person who may get one now. Returns how many were queued."""
    rows = (await db.execute(
        select(AlertEmail, AlertEvent, Farm.name, User, NotificationPreference)
        .join(AlertEvent, AlertEvent.id == AlertEmail.event_id)
        .join(Farm, Farm.id == AlertEvent.farm_id)
        .join(User, User.id == AlertEmail.user_id)
        .outerjoin(NotificationPreference, NotificationPreference.user_id == User.id)
        .where(
            AlertEmail.queued_at.is_(None),
            AlertEvent.created_at > now - OLDEST_ALERT,
            AlertEvent.state != AlertState.RESOLVED,
            User.status == AccountStatus.ACTIVE,
            Farm.status == FarmStatus.ACTIVE,
            or_(NotificationPreference.id.is_(None), NotificationPreference.email_enabled.is_(True)),
        )
        .order_by(User.id, AlertEvent.created_at)
        .with_for_update(of=AlertEmail, skip_locked=True)
    )).all()
    if not rows:
        return 0
    mailed = await _mailed_lately(db, {row.User.id for row in rows}, now)
    queued = 0
    for _, group in groupby(rows, key=lambda row: row.User.id):
        waiting = list(group)
        user, preference = waiting[0].User, waiting[0].NotificationPreference
        local_time = now.astimezone(resolve_tz(user.timezone)).time()
        if in_quiet_hours(preference, local_time) or not may_mail([row.AlertEvent for row in waiting], mailed[user.id], local_time):
            continue
        alerts = [(row.AlertEvent, row.name) for row in waiting]
        await queue_email(db, user.email, "alerts", compose(user, alerts), settings)
        for row in waiting:
            row.AlertEmail.queued_at = now
        queued += 1
    return queued


async def notify_by_email(db: AsyncSession, settings: Settings) -> int:
    now = now_utc()
    await assign_recipients(db, now)
    queued = await queue_waiting_alerts(db, settings, now)
    await db.commit()
    return queued
