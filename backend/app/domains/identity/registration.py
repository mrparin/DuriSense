"""What every new member gets, whichever way they sign up."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.config import Settings
from app.domains.alerts.defaults import silent_station_rule
from app.domains.identity.models import AccountStatus, Membership, RoleCode, Tenant, TermsAcceptance, User
from app.domains.identity.service import audit, change_status, ensure_roles, issue_token, now_utc, queue_email
from app.domains.registry.models import Farm, FarmMembership, FarmRole

# Change this together with the texts in frontend/components/legal, where it is TERMS_VERSION in frontend/lib/terms.ts.
# Otherwise people would be on record as having accepted a text they never saw.
TERMS_VERSION = "2026-12-draft"


def check_terms(version: str) -> None:
    if version != TERMS_VERSION:
        raise APIError(409, "TERMS_CHANGED", "The terms have changed, reload the page and read them again")


async def add_farmer(
    db: AsyncSession, request_id: str, *, email: str, full_name: str, phone: str | None, farm_name: str,
    password_hash: str | None, method: str | None = None,
) -> User:
    """An account that is not verified yet, with its first farm. The caller has checked the terms."""
    roles = await ensure_roles(db)
    user = User(email=email, full_name=full_name.strip(), phone=phone, password_hash=password_hash, roles=[roles[RoleCode.FARMER]])
    tenant = Tenant(name=farm_name.strip())
    db.add_all([user, tenant])
    await db.flush()
    db.add(Membership(tenant_id=tenant.id, user_id=user.id, role=RoleCode.FARMER))
    db.add(TermsAcceptance(user_id=user.id, version=TERMS_VERSION, accepted_at=now_utc()))
    farm = Farm(tenant_id=tenant.id, name=farm_name.strip(), timezone=user.timezone)
    db.add(farm)
    await db.flush()
    db.add(FarmMembership(tenant_id=tenant.id, farm_id=farm.id, user_id=user.id, role=FarmRole.OWNER))
    db.add(silent_station_rule(farm, user.id))
    await change_status(db, user, AccountStatus.PENDING_VERIFICATION, None, "registration")
    await audit(
        db, request_id, "identity.registered", "user", user.id, tenant_id=tenant.id,
        detail={"farm_id": str(farm.id), **({"method": method} if method else {})},
    )
    return user


async def send_verification(db: AsyncSession, user: User, settings: Settings, provider_name: str | None = None) -> str:
    token = await issue_token(db, user, "VERIFY_EMAIL", settings.verification_minutes, settings)
    await queue_email(db, user.email, "verify_email", {"token": token, "provider": provider_name}, settings)
    return token
