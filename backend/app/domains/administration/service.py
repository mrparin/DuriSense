"""What an administrator sees and changes across all farms."""

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.timezones import resolve_tz
from app.domains.administration.schemas import (
    AdminDevicePage,
    AdminDeviceResponse,
    AdminFarmPage,
    AdminFarmResponse,
    AuditEntryResponse,
    AuditGroup,
    AuditPage,
    LoginEntryResponse,
    LoginPage,
    PersonResponse,
    RestoredFarmResponse,
)
from app.domains.identity.models import AuditLog, LoginHistory, User
from app.domains.identity.service import audit
from app.domains.operations.models import RelayChannel
from app.domains.registry.decommission import refuse_while_running, retire_device, stop_automatic_watering
from app.domains.registry.models import (
    Device,
    DeviceCredential,
    DeviceKind,
    DeviceStatus,
    Farm,
    FarmMembership,
    FarmRole,
    FarmStatus,
    Plot,
)
from app.domains.telemetry.queries import last_heard_times

ADMIN_TZ = resolve_tz("Asia/Bangkok")

# Written every time a browser renews its session: thousands of rows that tell nothing about what a person did.
NOISE = "identity.session_rotated"

GROUPS = {
    AuditGroup.ACCOUNT: AuditLog.action.startswith("identity.", autoescape=True),
    AuditGroup.ADMIN: AuditLog.action.startswith("admin.", autoescape=True),
    AuditGroup.REGISTRY: AuditLog.action.startswith("registry.", autoescape=True),
    AuditGroup.RELAY: AuditLog.action.startswith("operations.", autoescape=True),
    AuditGroup.RESEARCH: AuditLog.action.startswith("research.", autoescape=True),
    AuditGroup.EXPORT: AuditLog.action.in_(["REPORT_EXPORT_CREATED", "REPORT_EXPORT_DOWNLOADED", "DIRECT_DATA_EXPORTED"]),
}

# Where the name of a thing in the log is found.
NAMED = {"farm": Farm.name, "plot": Plot.name, "device": Device.display_name, "relay_channel": RelayChannel.display_name}
DETAIL_IDS = {"channel_id": "relay_channel", "sensor_id": "device", "plot_id": "plot", "device_id": "device"}


def person_matches(search: str):
    return or_(User.full_name.icontains(search, autoescape=True), User.email.icontains(search, autoescape=True))


def in_days(column, first: date | None, last: date | None) -> list:
    """The last day is included."""
    conditions = []
    if first:
        conditions.append(column >= datetime.combine(first, time.min, ADMIN_TZ).astimezone(timezone.utc))
    if last:
        conditions.append(column < datetime.combine(last + timedelta(days=1), time.min, ADMIN_TZ).astimezone(timezone.utc))
    return conditions


def as_uuid(value) -> UUID | None:
    try:
        return UUID(str(value))
    except ValueError:
        return None


async def people(db: AsyncSession, ids: Iterable[UUID | None]) -> dict[UUID, PersonResponse]:
    wanted = {item for item in ids if item}
    if not wanted:
        return {}
    rows = await db.execute(select(User.id, User.full_name, User.email).where(User.id.in_(wanted)))
    return {row.id: PersonResponse.model_validate(row) for row in rows}


async def list_audit_logs(
    db: AsyncSession, *, group: AuditGroup | None, search: str | None, first: date | None, last: date | None, limit: int, offset: int,
) -> AuditPage:
    query = select(AuditLog).where(AuditLog.action != NOISE, *in_days(AuditLog.created_at, first, last))
    if group:
        query = query.where(GROUPS[group])
    if search:
        # What the person did, and what others did to their account.
        ids = list(await db.scalars(select(User.id).where(person_matches(search)).limit(200)))
        query = query.where(or_(
            AuditLog.actor_id.in_(ids),
            (AuditLog.resource_type == "user") & AuditLog.resource_id.in_([str(item) for item in ids]),
        ))
    rows = (await db.scalars(query.order_by(AuditLog.created_at.desc(), AuditLog.id).limit(limit + 1).offset(offset))).all()
    entries = rows[:limit]

    found: dict[UUID, tuple[str, UUID] | None] = {}  # what an entry is about, when it is something with a name
    farm_ids: dict[UUID, UUID | None] = {}
    person_ids: dict[UUID, UUID | None] = {}
    for entry in entries:
        detail = entry.detail or {}
        own = as_uuid(entry.resource_id)
        found[entry.id] = (entry.resource_type, own) if own and entry.resource_type in NAMED else next(
            ((kind, item) for key, kind in DETAIL_IDS.items() if (item := as_uuid(detail.get(key)))), None
        )
        farm_ids[entry.id] = as_uuid(detail.get("farm_id"))
        person_ids[entry.id] = own if entry.resource_type == "user" else as_uuid(detail.get("user_id"))

    names: dict[tuple[str, UUID], str] = {}
    for kind, column in NAMED.items():
        ids = {item[1] for item in found.values() if item and item[0] == kind}
        if kind == "farm":
            ids |= {item for item in farm_ids.values() if item}
        if ids:
            rows_named = await db.execute(select(column.class_.id, column).where(column.class_.id.in_(ids)))
            names.update({(kind, item_id): name for item_id, name in rows_named})
    persons = await people(db, [*(entry.actor_id for entry in entries), *person_ids.values()])

    return AuditPage(has_more=len(rows) > limit, items=[
        AuditEntryResponse(
            id=entry.id, created_at=entry.created_at, action=entry.action, actor=persons.get(entry.actor_id),
            resource_type=entry.resource_type, resource_name=names.get(found[entry.id]),
            farm_name=names.get(("farm", farm_ids[entry.id])), person=persons.get(person_ids[entry.id]), detail=entry.detail,
        ) for entry in entries
    ])


async def list_logins(
    db: AsyncSession, *, failed_only: bool, search: str | None, first: date | None, last: date | None, limit: int, offset: int,
) -> LoginPage:
    query = select(LoginHistory).where(*in_days(LoginHistory.attempted_at, first, last))
    if failed_only:
        query = query.where(LoginHistory.success.is_(False))
    if search:
        query = query.where(LoginHistory.user_id.in_(select(User.id).where(person_matches(search))))
    rows = (await db.scalars(query.order_by(LoginHistory.attempted_at.desc(), LoginHistory.id).limit(limit + 1).offset(offset))).all()
    persons = await people(db, [item.user_id for item in rows])
    return LoginPage(has_more=len(rows) > limit, items=[
        LoginEntryResponse(
            id=item.id, attempted_at=item.attempted_at, success=item.success, reason=item.reason, person=persons.get(item.user_id),
        ) for item in rows[:limit]
    ])


async def stations_in_use(db: AsyncSession, device_ids: list[UUID]) -> dict[UUID, DeviceCredential]:
    credentials = await db.scalars(
        select(DeviceCredential).where(DeviceCredential.device_id.in_(device_ids), DeviceCredential.revoked_at.is_(None))
    )
    return {item.device_id: item for item in credentials}


async def list_farms(
    db: AsyncSession, *, status: FarmStatus | None, farm_id: UUID | None, search: str | None, limit: int, offset: int,
) -> AdminFarmPage:
    query = select(Farm)
    if farm_id:
        query = query.where(Farm.id == farm_id)
    if status:
        query = query.where(Farm.status == status)
    if search:
        owned = select(FarmMembership.farm_id).join(User, User.id == FarmMembership.user_id).where(
            FarmMembership.active.is_(True), FarmMembership.role == FarmRole.OWNER, person_matches(search)
        )
        query = query.where(or_(Farm.name.icontains(search, autoescape=True), Farm.id.in_(owned)))
    farms = (await db.scalars(query.order_by(Farm.name, Farm.id).limit(limit + 1).offset(offset))).all()
    ids = [farm.id for farm in farms[:limit]]

    owners: dict[UUID, list[PersonResponse]] = {}
    members: dict[UUID, int] = {}
    for membership, user in (await db.execute(
        select(FarmMembership, User).join(User, User.id == FarmMembership.user_id)
        .where(FarmMembership.farm_id.in_(ids), FarmMembership.active.is_(True)).order_by(User.full_name)
    )).unique():
        members[membership.farm_id] = members.get(membership.farm_id, 0) + 1
        if membership.role == FarmRole.OWNER:
            owners.setdefault(membership.farm_id, []).append(PersonResponse.model_validate(user))

    devices = (await db.scalars(select(Device).where(Device.farm_id.in_(ids), Device.status == DeviceStatus.ACTIVE))).unique().all()
    credentials = await stations_in_use(db, [device.id for device in devices])
    simulated = {device.farm_id for device in devices if device.id in credentials and credentials[device.id].issued_by is None}
    heard = await last_heard_times(db, [device.id for device in devices])
    counts: dict[tuple[UUID, DeviceKind], int] = {}
    seen: dict[UUID, datetime] = {}
    for device in devices:
        counts[device.farm_id, device.kind] = counts.get((device.farm_id, device.kind), 0) + 1
        if at := heard.get(device.id):
            seen[device.farm_id] = max(at, seen.get(device.farm_id, at))

    return AdminFarmPage(has_more=len(farms) > limit, items=[
        AdminFarmResponse(
            id=farm.id, name=farm.name, province=farm.province, district=farm.district, status=farm.status,
            simulated=farm.id in simulated, owners=owners.get(farm.id, []), member_count=members.get(farm.id, 0),
            plot_count=sum(plot.active for plot in farm.plots),
            station_count=counts.get((farm.id, DeviceKind.WEATHER_STATION), 0),
            sensor_count=counts.get((farm.id, DeviceKind.SOIL_SENSOR), 0),
            last_seen_at=seen.get(farm.id), created_at=farm.created_at,
        ) for farm in farms[:limit]
    ])


async def lock_farm(db: AsyncSession, farm_id: UUID) -> Farm:
    farm = await db.scalar(select(Farm).where(Farm.id == farm_id).with_for_update())
    if farm is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    return farm


async def archive_farm(db: AsyncSession, farm_id: UUID, reason: str, admin: User, request_id: str) -> None:
    farm = await lock_farm(db, farm_id)
    if farm.status == FarmStatus.ARCHIVED:
        raise APIError(409, "FARM_ALREADY_ARCHIVED", "The farm is archived already")
    await refuse_while_running(db, farm_id=farm.id)
    farm.status = FarmStatus.ARCHIVED
    await audit(db, request_id, "admin.farm_archived", "farm", farm.id, actor_id=admin.id, tenant_id=farm.tenant_id, detail={"reason": reason})
    await db.commit()


async def restore_farm(db: AsyncSession, farm_id: UUID, reason: str, admin: User, request_id: str) -> RestoredFarmResponse:
    farm = await lock_farm(db, farm_id)
    if farm.status == FarmStatus.ACTIVE:
        raise APIError(409, "FARM_NOT_ARCHIVED", "The farm is not archived")
    # Pumps must not start by times that were set long ago. People switch those on again.
    stopped = await stop_automatic_watering(db, farm.id)
    farm.status = FarmStatus.ACTIVE
    await audit(
        db, request_id, "admin.farm_restored", "farm", farm.id, actor_id=admin.id, tenant_id=farm.tenant_id,
        detail={"reason": reason, "stopped_schedules": stopped},
    )
    await db.commit()
    return RestoredFarmResponse(message="Farm restored", stopped_schedules=stopped)


async def list_devices(
    db: AsyncSession, *, status: DeviceStatus | None, kind: DeviceKind | None, farm_id: UUID | None, search: str | None,
    limit: int, offset: int,
) -> AdminDevicePage:
    query = select(Device, Farm, Plot.name).join(Farm, Farm.id == Device.farm_id).outerjoin(Plot, Plot.id == Device.plot_id)
    if status:
        query = query.where(Device.status == status)
    if kind:
        query = query.where(Device.kind == kind)
    if farm_id:
        query = query.where(Device.farm_id == farm_id)
    if search:
        query = query.where(or_(
            Device.device_code.icontains(search, autoescape=True), Device.display_name.icontains(search, autoescape=True),
            Farm.name.icontains(search, autoescape=True),
        ))
    rows = (await db.execute(
        query.order_by(Farm.name, Device.kind.desc(), Device.device_code, Device.id).limit(limit + 1).offset(offset)
    )).unique().all()
    credentials = await stations_in_use(db, [device.id for device, _, _ in rows])
    heard = await last_heard_times(db, [device.id for device, _, _ in rows[:limit]])
    items = []
    for device, farm, plot_name in rows[:limit]:
        credential = credentials.get(device.id)
        items.append(AdminDeviceResponse(
            id=device.id, device_code=device.device_code, display_name=device.display_name, kind=device.kind, status=device.status,
            farm_id=farm.id, farm_name=farm.name, farm_status=farm.status, plot_name=plot_name,
            simulated=credential is not None and credential.issued_by is None,
            credential_created_at=credential.created_at if credential and credential.issued_by else None,
            firmware_version=device.firmware_version, last_seen_at=heard.get(device.id), created_at=device.created_at,
        ))
    return AdminDevicePage(items=items, has_more=len(rows) > limit)


async def decommission_device(db: AsyncSession, device_id: UUID, reason: str, admin: User, request_id: str) -> None:
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if device is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    if device.status == DeviceStatus.DECOMMISSIONED:
        raise APIError(409, "DEVICE_ALREADY_DECOMMISSIONED", "Device is already decommissioned")
    await refuse_while_running(db, station_id=device.id)
    await retire_device(db, device, admin.id, reason)
    await audit(
        db, request_id, "admin.device_decommissioned", "device", device.id, actor_id=admin.id, tenant_id=device.tenant_id,
        detail={"reason": reason, "farm_id": str(device.farm_id)},
    )
    await db.commit()
