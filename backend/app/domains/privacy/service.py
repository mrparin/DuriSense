"""A person's right to a copy of their data, and to have their account deleted.

The measurements of a farm are kept after a deletion, without anything that tells whose farm it was. Its owner's
consent to research ends, so the values do not go into new research data.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.config import Settings
from app.core.security import hash_password, random_token, verify_password
from app.domains.alerts.models import AlertEvent, AlertRule, NotificationPreference
from app.domains.identity.models import (
    AccountDeletionRequest,
    AccountStatus,
    AuditLog,
    EmailOutbox,
    LoginHistory,
    Membership,
    MfaEnrollment,
    MfaRecoveryCode,
    OneTimeToken,
    Role,
    RoleCode,
    Session,
    SocialLoginAttempt,
    Tenant,
    TermsAcceptance,
    User,
    UserIdentity,
)
from app.domains.identity.service import audit, change_status, check_throttle, now_utc, queue_email
from app.domains.operations.models import FarmActivity, RelayChannel
from app.domains.privacy.schemas import AdminDeletionRequest, DeletionRequestResponse
from app.domains.registry.access import is_admin
from app.domains.registry.decommission import refuse_while_running, retire_device, stop_automatic_watering
from app.domains.registry.models import (
    CalibrationRecord,
    Device,
    DeviceStatus,
    Farm,
    FarmMembership,
    FarmRole,
    FarmStatus,
    Plot,
    SensorAssignment,
)
from app.domains.reports.models import ExportJob
from app.domains.research.models import ResearchConsent, ResearchDataset, ResearchDatasetStatus
from app.domains.research.service import close_consent

DELETED_NAME = "ผู้ใช้ที่ลบบัญชีแล้ว"
OPEN = (AccountDeletionRequest.cancelled_at.is_(None), AccountDeletionRequest.completed_at.is_(None))


async def confirm_password(db: AsyncSession, user: User, password: str, settings: Settings) -> None:
    """A browser that somebody left signed in must not be enough for this."""
    allowed = await check_throttle(db, "confirm_password", str(user.id), 5, 60, settings)
    await db.commit()
    if not allowed:
        raise APIError(429, "RATE_LIMITED", "Too many requests")
    if not user.password_hash:
        raise APIError(409, "PASSWORD_NOT_SET", "This account has no password yet, set one with a link by e-mail first")
    if not verify_password(user.password_hash, password):
        raise APIError(403, "PASSWORD_INCORRECT", "The password is incorrect")


# ---------- A copy of the data ----------

def values_of(row, *hidden: str) -> dict:
    """The columns of a row by name. FastAPI turns dates and ids into text."""
    return {column.key: getattr(row, column.key) for column in inspect(row).mapper.column_attrs if column.key not in hidden}


async def rows_of(db: AsyncSession, query, *hidden: str) -> list[dict]:
    return [values_of(row, *hidden) for row in (await db.scalars(query)).unique()]


async def copy_of_data(db: AsyncSession, user: User, request_id: str) -> dict:
    farms = []
    for farm, membership in (await db.execute(
        select(Farm, FarmMembership).join(FarmMembership, FarmMembership.farm_id == Farm.id)
        .where(FarmMembership.user_id == user.id).order_by(Farm.name)
    )).all():
        entry = {
            "id": farm.id, "name": farm.name, "my_role": membership.role, "membership_active": membership.active,
            "member_since": membership.created_at,
        }
        # Of somebody else's farm only the membership is about this person.
        if membership.active and membership.role == FarmRole.OWNER:
            entry |= {
                "province": farm.province, "district": farm.district, "subdistrict": farm.subdistrict, "status": farm.status,
                "plots": await rows_of(db, select(Plot).where(Plot.farm_id == farm.id).order_by(Plot.name), "tenant_id", "farm_id"),
                "devices": await rows_of(
                    db, select(Device).where(Device.farm_id == farm.id).order_by(Device.device_code), "tenant_id", "farm_id"
                ),
                "alert_rules": await rows_of(db, select(AlertRule).where(AlertRule.farm_id == farm.id), "tenant_id", "farm_id", "created_by_id"),
            }
        farms.append(entry)

    copy = {
        "about": {
            "system": "DuriSense", "created_at": now_utc(),
            "note": "ไฟล์นี้มีข้อมูลเกี่ยวกับตัวคุณและสวนที่คุณเป็นเจ้าของ ค่าที่เซนเซอร์วัดได้ดาวน์โหลดได้จากหน้ารายงานของแต่ละสวน",
        },
        "account": values_of(user, "password_hash", "mfa_secret", "admin_approved_by", "failed_login_count", "locked_until")
        | {"roles": [role.code for role in user.roles]},
        "sign_in_providers": await rows_of(
            db, select(UserIdentity).where(UserIdentity.user_id == user.id).order_by(UserIdentity.linked_at), "user_id"
        ),
        "accepted_terms": await rows_of(
            db, select(TermsAcceptance).where(TermsAcceptance.user_id == user.id).order_by(TermsAcceptance.accepted_at), "user_id"
        ),
        "organizations": [
            {"name": item.tenant.name, "role": item.role, "active": item.active, "since": item.created_at} for item in user.memberships
        ],
        "farms": farms,
        "notification_preferences": await rows_of(
            db, select(NotificationPreference).where(NotificationPreference.user_id == user.id), "user_id"
        ),
        "farm_diary_written_by_me": await rows_of(
            db, select(FarmActivity).where(FarmActivity.recorded_by_id == user.id).order_by(FarmActivity.performed_at), "tenant_id", "recorded_by_id"
        ),
        "research_consents": await rows_of(
            db, select(ResearchConsent).where(ResearchConsent.granted_by_id == user.id).order_by(ResearchConsent.granted_at),
            "tenant_id", "granted_by_id", "revoked_by_id",
        ),
        "research_requests": await rows_of(
            db, select(ResearchDataset).where(ResearchDataset.requested_by_id == user.id).order_by(ResearchDataset.created_at),
            "requested_by_id", "decided_by_id", "pseudonym_key",
        ),
        "report_files": await rows_of(
            db, select(ExportJob).where(ExportJob.requested_by_id == user.id).order_by(ExportJob.created_at), "tenant_id", "requested_by_id"
        ),
        "sign_ins": await rows_of(
            db, select(LoginHistory).where(LoginHistory.user_id == user.id).order_by(LoginHistory.attempted_at), "user_id", "email_hash", "ip_hash"
        ),
        "my_actions": await rows_of(
            db, select(AuditLog).where(AuditLog.actor_id == user.id, AuditLog.action != "identity.session_rotated").order_by(AuditLog.created_at),
            "actor_id", "tenant_id", "request_id",
        ),
        "deletion_requests": await rows_of(
            db, select(AccountDeletionRequest).where(AccountDeletionRequest.user_id == user.id), "user_id", "completed_by_id"
        ),
    }
    await audit(db, request_id, "identity.data_copied", "user", user.id, actor_id=user.id)
    await db.commit()
    return copy


# ---------- Deleting an account ----------

async def farms_that_close(db: AsyncSession, user_id: UUID) -> tuple[list[Farm], list[Farm]]:
    """Farms without another owner, and those of them that other members still use."""
    closing, shared = [], []
    for farm in await db.scalars(
        select(Farm).join(FarmMembership, FarmMembership.farm_id == Farm.id).where(
            FarmMembership.user_id == user_id, FarmMembership.active.is_(True), FarmMembership.role == FarmRole.OWNER
        ).order_by(Farm.name)
    ):
        others = list(await db.scalars(
            select(FarmMembership.role).join(User, User.id == FarmMembership.user_id).where(
                FarmMembership.farm_id == farm.id, FarmMembership.user_id != user_id, FarmMembership.active.is_(True),
                User.status == AccountStatus.ACTIVE,
            )
        ))
        if FarmRole.OWNER not in others:
            closing.append(farm)
            if others and farm.status == FarmStatus.ACTIVE:
                shared.append(farm)
    return closing, shared


async def open_request(db: AsyncSession, user_id: UUID) -> AccountDeletionRequest | None:
    return await db.scalar(select(AccountDeletionRequest).where(AccountDeletionRequest.user_id == user_id, *OPEN))


async def deletion_response(db: AsyncSession, user: User) -> DeletionRequestResponse:
    item = await open_request(db, user.id)
    closing, shared = await farms_that_close(db, user.id)
    return DeletionRequestResponse(
        request_id=item.id if item else None, requested_at=item.requested_at if item else None,
        closing_farms=[farm.name for farm in closing], shared_farms=[farm.name for farm in shared],
    )


async def request_deletion(db: AsyncSession, user: User, reason: str | None, request_id: str, settings: Settings) -> DeletionRequestResponse:
    if is_admin(user):
        raise APIError(409, "ADMIN_DELETION_FORBIDDEN", "Another administrator has to take the administrator role away first")
    # Two presses at the same moment make one request.
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    if await open_request(db, user.id):
        raise APIError(409, "DELETION_ALREADY_REQUESTED", "The deletion of this account was requested already")
    item = AccountDeletionRequest(id=uuid4(), user_id=user.id, requested_at=now_utc(), reason=(reason or "").strip() or None)
    db.add(item)
    await queue_email(db, user.email, "deletion_requested", {}, settings)
    for address in await db.scalars(
        select(User.email).where(User.status == AccountStatus.ACTIVE, User.roles.any(Role.code == RoleCode.ADMIN))
    ):
        await queue_email(db, address, "deletion_to_review", {}, settings)
    await audit(db, request_id, "identity.deletion_requested", "user", user.id, actor_id=user.id)
    await db.commit()
    return await deletion_response(db, user)


async def cancel_deletion(db: AsyncSession, user: User, request_id: str, settings: Settings) -> DeletionRequestResponse:
    # The lock keeps this from crossing with the administrator who carries it out.
    item = await db.scalar(select(AccountDeletionRequest).where(AccountDeletionRequest.user_id == user.id, *OPEN).with_for_update())
    if item is None:
        raise APIError(404, "DELETION_NOT_REQUESTED", "There is no open request")
    item.cancelled_at = now_utc()
    await queue_email(db, user.email, "deletion_cancelled", {}, settings)
    await audit(db, request_id, "identity.deletion_cancelled", "user", user.id, actor_id=user.id)
    await db.commit()
    return await deletion_response(db, user)


async def list_requests(db: AsyncSession) -> list[AdminDeletionRequest]:
    rows = (await db.execute(
        select(AccountDeletionRequest, User).join(User, User.id == AccountDeletionRequest.user_id)
        .where(*OPEN).order_by(AccountDeletionRequest.requested_at)
    )).unique().all()
    items = []
    for item, user in rows:
        closing, shared = await farms_that_close(db, user.id)
        items.append(AdminDeletionRequest(
            id=item.id, user_id=user.id, full_name=user.full_name, email=user.email, reason=item.reason, requested_at=item.requested_at,
            closing_farms=[farm.name for farm in closing], shared_farms=[farm.name for farm in shared],
        ))
    return items


async def close_farm(db: AsyncSession, farm: Farm, user: User, admin: User, now: datetime) -> None:
    """The farm of a deleted account. Its measurements stay, everything people wrote about it goes."""
    await refuse_while_running(db, farm_id=farm.id)
    await close_consent(db, farm, user, now)
    await stop_automatic_watering(db, farm.id)
    for device in (await db.scalars(select(Device).where(Device.farm_id == farm.id))).unique().all():
        if device.status == DeviceStatus.ACTIVE:
            await retire_device(db, device, admin.id, "ลบบัญชีเจ้าของสวน")
        device.display_name = device.device_code
    for number, plot in enumerate(await db.scalars(select(Plot).where(Plot.farm_id == farm.id).order_by(Plot.created_at, Plot.id)), start=1):
        plot.name, plot.notes, plot.active = f"แปลงที่ {number} ({str(plot.id)[:8]})", None, False
    for channel in await db.scalars(select(RelayChannel).where(RelayChannel.farm_id == farm.id)):
        channel.display_name, channel.description = f"ช่อง {channel.channel_number}", None
    await db.execute(update(SensorAssignment).where(SensorAssignment.farm_id == farm.id).values(note=None))
    await db.execute(update(CalibrationRecord).where(CalibrationRecord.farm_id == farm.id).values(notes=None))
    for model in (AlertEvent, AlertRule, FarmActivity, ExportJob):
        await db.execute(delete(model).where(model.farm_id == farm.id))
    await db.execute(update(FarmMembership).where(FarmMembership.farm_id == farm.id).values(active=False))
    farm.name = f"สวนที่ปิดแล้ว {str(farm.id)[:8]}"
    farm.province = farm.district = farm.subdistrict = None
    farm.status = FarmStatus.ARCHIVED


async def delete_account(db: AsyncSession, deletion_id: UUID, admin: User, request_id: str, settings: Settings) -> None:
    item = await db.scalar(select(AccountDeletionRequest).where(AccountDeletionRequest.id == deletion_id, *OPEN).with_for_update())
    if item is None:
        raise APIError(404, "DELETION_NOT_REQUESTED", "There is no open request")
    user = await db.scalar(select(User).where(User.id == item.user_id).with_for_update())
    if is_admin(user):
        raise APIError(409, "ADMIN_DELETION_FORBIDDEN", "Take the administrator role away first")
    closing, shared = await farms_that_close(db, user.id)
    if shared:
        raise APIError(409, "DELETION_FARM_IN_USE", "Other members still use a farm of this account")

    now, address = now_utc(), user.email
    for farm in closing:
        await close_farm(db, farm, user, admin, now)
    tenant_ids = [membership.tenant_id for membership in user.memberships]
    for membership in user.memberships:
        membership.active = False
    await db.execute(update(FarmMembership).where(FarmMembership.user_id == user.id).values(active=False))
    await db.flush()
    # An organization of nobody carries the name the person gave it.
    in_use = select(Membership.tenant_id).where(Membership.active.is_(True))
    await db.execute(
        update(Tenant).where(Tenant.id.in_(tenant_ids), Tenant.id.not_in(in_use)).values(name="องค์กรที่ปิดแล้ว")
        .execution_options(synchronize_session=False)
    )

    for model in (Session, OneTimeToken, MfaEnrollment, MfaRecoveryCode, NotificationPreference, UserIdentity, SocialLoginAttempt):
        await db.execute(delete(model).where(model.user_id == user.id))
    await db.execute(delete(ExportJob).where(ExportJob.requested_by_id == user.id))
    await db.execute(delete(EmailOutbox).where(EmailOutbox.recipient == address))
    await db.execute(update(LoginHistory).where(LoginHistory.user_id == user.id).values(user_id=None, email_hash="", ip_hash=None))
    # Data that was approved for this person is not theirs to fetch any more. What they asked for stays on record.
    await db.execute(update(ResearchDataset).where(
        ResearchDataset.requested_by_id == user.id, ResearchDataset.status.in_([ResearchDatasetStatus.PENDING, ResearchDatasetStatus.APPROVED]),
    ).values(status=ResearchDatasetStatus.REVOKED, decided_by_id=admin.id, decided_at=now))

    await queue_email(db, address, "deletion_completed", {}, settings)
    await change_status(db, user, AccountStatus.DELETED, admin.id, "deletion requested by the member")
    user.roles = []
    # A name that no real address can have, because the column must stay unique.
    user.email = f"{user.id}@account.deleted"
    user.full_name = DELETED_NAME
    user.phone = user.mfa_secret = None
    user.password_hash = hash_password(random_token())
    item.completed_at, item.completed_by_id, item.reason = now, admin.id, None
    await audit(
        db, request_id, "admin.account_deleted", "user", user.id, actor_id=admin.id, detail={"closed_farms": len(closing)},
    )
    await db.commit()
