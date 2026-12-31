"""Farm-scoped authorization shared by every domain service."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.identity.models import RoleCode, User
from app.domains.registry.models import Farm, FarmMembership, FarmRole

# MEMBER and TECHNICIAN can see relay state but cannot switch pumps or valves. The same goes for administrators, who
# can see every farm: only the people who look after a farm know whether its pump may run.
RELAY_CONTROL_ROLES = frozenset({FarmRole.OWNER, FarmRole.MANAGER})


def is_admin(user: User) -> bool:
    return any(role.code == RoleCode.ADMIN for role in user.roles)


async def active_farm_role(db: AsyncSession, farm_id: UUID, user: User) -> FarmRole | None:
    """Role of a current member. Revoked memberships are kept as rows with active = False."""
    return await db.scalar(
        select(FarmMembership.role).where(
            FarmMembership.farm_id == farm_id,
            FarmMembership.user_id == user.id,
            FarmMembership.active.is_(True),
        )
    )


async def check_farm_access(db: AsyncSession, farm_id: UUID, user: User) -> Farm | None:
    if not is_admin(user) and await active_farm_role(db, farm_id, user) is None:
        return None
    return await db.scalar(select(Farm).where(Farm.id == farm_id))


async def can_control_relays(db: AsyncSession, farm_id: UUID, user: User) -> bool:
    return await active_farm_role(db, farm_id, user) in RELAY_CONTROL_ROLES
