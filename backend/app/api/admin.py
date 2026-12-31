from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, require_admin, require_admin_mutation
from app.api.errors import APIError
from app.db.session import get_db
from app.core.config import Settings, get_settings
from app.domains.administration.service import person_matches
from app.domains.identity.models import AccountStatus, ActivationMethod, LoginHistory, RoleCode, Session, User, UserIdentity
from app.domains.identity.schemas import AdminDecisionRequest, AdminUserResponse, GenericResponse, PendingUserResponse, ProviderInfo, RoleAssignmentRequest
from app.domains.identity.service import audit, change_status, ensure_roles, now_utc, queue_email
from app.domains.identity.social import NAMES
from app.domains.identity.social_accounts import unlink

router = APIRouter(prefix="/admin/users", tags=["Administration"])


@router.get("/pending", response_model=list[PendingUserResponse])
async def list_pending(
    _: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    users = (await db.scalars(select(User).where(User.status == AccountStatus.PENDING_VERIFICATION).order_by(User.created_at).limit(limit).offset(offset))).all()
    return users


@router.get("", response_model=list[AdminUserResponse])
async def list_users(
    _: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    status: AccountStatus | None = None,
    search: str | None = Query(default=None, min_length=1, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    query = select(User).order_by(User.created_at, User.id).limit(limit).offset(offset)
    # A deleted account tells nothing any more, so it only shows when asked for.
    query = query.where(User.status == status if status else User.status != AccountStatus.DELETED)
    if search:
        query = query.where(person_matches(search))
    users = (await db.scalars(query)).all()
    last_logins = dict((await db.execute(
        select(LoginHistory.user_id, func.max(LoginHistory.attempted_at))
        .where(LoginHistory.user_id.in_([user.id for user in users]), LoginHistory.success.is_(True)).group_by(LoginHistory.user_id)
    )).all())
    linked: dict[UUID, list[ProviderInfo]] = {}
    for identity in await db.scalars(select(UserIdentity).where(UserIdentity.user_id.in_([user.id for user in users])).order_by(UserIdentity.linked_at)):
        linked.setdefault(identity.user_id, []).append(ProviderInfo(code=identity.provider, name=NAMES.get(identity.provider, identity.provider)))
    return [
        AdminUserResponse(
            id=user.id, email=user.email, full_name=user.full_name, phone=user.phone, status=user.status,
            email_verified_at=user.email_verified_at, created_at=user.created_at,
            roles=[role.code for role in user.roles], last_login_at=last_logins.get(user.id),
            has_password=bool(user.password_hash), linked=linked.get(user.id, []),
        ) for user in users
    ]


async def get_target(user_id: UUID, db: AsyncSession) -> User:
    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise APIError(404, "USER_NOT_FOUND", "User was not found")
    return user


@router.post("/{user_id}/approve", response_model=GenericResponse)
async def approve_user(user_id: UUID, payload: AdminDecisionRequest, request: Request, auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings)):
    user = await get_target(user_id, db)
    await change_status(db, user, AccountStatus.ACTIVE, auth.user.id, payload.reason, ActivationMethod.ADMIN_APPROVAL)
    user.admin_approved_at = now_utc()
    user.admin_approved_by = auth.user.id
    await queue_email(db, user.email, "account_activated", {"method": ActivationMethod.ADMIN_APPROVAL.value}, settings)
    await audit(db, request.state.request_id, "admin.user_approved", "user", user.id, actor_id=auth.user.id, detail={"reason": payload.reason})
    await db.commit()
    return GenericResponse(message="User approved")


@router.post("/{user_id}/reject", response_model=GenericResponse)
async def reject_user(user_id: UUID, payload: AdminDecisionRequest, request: Request, auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings)):
    user = await get_target(user_id, db)
    if not payload.reason:
        raise APIError(422, "REASON_REQUIRED", "A rejection reason is required")
    await change_status(db, user, AccountStatus.REJECTED, auth.user.id, payload.reason)
    await db.execute(update(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None)).values(revoked_at=now_utc()))
    await queue_email(db, user.email, "account_rejected", {"reason": payload.reason}, settings)
    await audit(db, request.state.request_id, "admin.user_rejected", "user", user.id, actor_id=auth.user.id, detail={"reason": payload.reason})
    await db.commit()
    return GenericResponse(message="User rejected")


@router.post("/{user_id}/suspend", response_model=GenericResponse)
async def suspend_user(user_id: UUID, payload: AdminDecisionRequest, request: Request, auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db)):
    user = await get_target(user_id, db)
    if user.id == auth.user.id:
        raise APIError(409, "SELF_SUSPEND_FORBIDDEN", "Administrators cannot suspend their own active account")
    if not payload.reason:
        raise APIError(422, "REASON_REQUIRED", "A suspension reason is required")
    await change_status(db, user, AccountStatus.SUSPENDED, auth.user.id, payload.reason)
    await db.execute(update(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None)).values(revoked_at=now_utc()))
    await audit(db, request.state.request_id, "admin.user_suspended", "user", user.id, actor_id=auth.user.id, detail={"reason": payload.reason})
    await db.commit()
    return GenericResponse(message="User suspended")


@router.post("/{user_id}/sign-in-methods/{provider}/remove", response_model=GenericResponse)
async def remove_sign_in_method(user_id: UUID, provider: str, payload: AdminDecisionRequest, request: Request, auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings)):
    """For somebody who lost the account at the provider to someone else."""
    user = await get_target(user_id, db)
    if not payload.reason:
        raise APIError(422, "REASON_REQUIRED", "A reason is required")
    await unlink(db, user, provider, request.state.request_id, settings, admin=auth.user, reason=payload.reason)
    await db.commit()
    return GenericResponse(message="Provider unlinked")


@router.put("/{user_id}/roles", response_model=GenericResponse)
async def assign_roles(user_id: UUID, payload: RoleAssignmentRequest, request: Request, auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db)):
    user = await get_target(user_id, db)
    if user.id == auth.user.id:
        raise APIError(409, "SELF_ROLE_CHANGE_FORBIDDEN", "Administrators cannot change their own roles")
    roles = await ensure_roles(db)
    user.roles = [roles[code] for code in set(payload.roles)]
    await db.execute(update(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None)).values(revoked_at=now_utc()))
    await audit(db, request.state.request_id, "admin.user_roles_changed", "user", user.id, actor_id=auth.user.id, detail={"roles": [code.value for code in payload.roles], "reason": payload.reason})
    await db.commit()
    return GenericResponse(message="User roles updated")
