from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, csrf_protected, current_auth
from app.api.errors import APIError
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.domains.alerts.defaults import silent_station_rule
from app.domains.identity.models import AccountStatus, Membership, User
from app.domains.identity.schemas import GenericResponse
from app.domains.identity.service import audit, now_utc
from app.domains.registry.models import (
    CalibrationRecord,
    Device,
    DeviceCredential,
    DeviceKind,
    DeviceStatus,
    Farm,
    FarmMembership,
    FarmRole,
    FarmStatus,
    Plot,
    SensorAssignment,
    SoilSensor,
    WeatherStation,
)
from app.domains.registry.access import check_farm_access
from app.domains.registry.decommission import refuse_while_running, retire_device
from app.domains.registry.schemas import (
    AssignmentCreate,
    AssignmentResponse,
    CalibrationCreate,
    CalibrationResponse,
    CredentialResponse,
    DecommissionRequest,
    DeviceResponse,
    DeviceUpdate,
    FarmCreate,
    FarmMembershipCreate,
    FarmMembershipResponse,
    FarmMembershipUpdate,
    FarmResponse,
    FarmUpdate,
    PlotCreate,
    PlotResponse,
    PlotUpdate,
    SoilSensorCreate,
    WeatherStationCreate,
)
from app.domains.registry.station_credentials import issue_station_credential, lock_station, revoke_station_credential

router = APIRouter(tags=["Farm and Device Registry"])
MANAGER_ROLES = {FarmRole.OWNER, FarmRole.MANAGER}
DELEGATABLE_ROLES = {FarmRole.MANAGER, FarmRole.MEMBER, FarmRole.TECHNICIAN}
MANAGER_DELEGATABLE_ROLES = {FarmRole.MEMBER, FarmRole.TECHNICIAN}


def clean(value: str | None) -> str | None:
    return value.strip() if value and value.strip() else None


def as_utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


async def tenant_access(tenant_id: UUID, user_id: UUID, db: AsyncSession) -> Membership:
    item = await db.scalar(select(Membership).where(
        Membership.tenant_id == tenant_id,
        Membership.user_id == user_id,
        Membership.active.is_(True),
    ))
    if item is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    return item


async def farm_access(farm_id: UUID, user_id: UUID, db: AsyncSession, *, manage: bool = False) -> tuple[Farm, FarmMembership]:
    row = (await db.execute(
        select(Farm, FarmMembership)
        .join(FarmMembership, FarmMembership.farm_id == Farm.id)
        .where(Farm.id == farm_id, FarmMembership.user_id == user_id, FarmMembership.active.is_(True))
    )).first()
    if row is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    farm, membership = row
    if manage and membership.role not in MANAGER_ROLES:
        raise APIError(403, "FARM_MANAGER_REQUIRED", "Farm manager permission is required")
    return farm, membership


async def plot_in_farm(plot_id: UUID | None, farm: Farm, db: AsyncSession) -> Plot | None:
    if plot_id is None:
        return None
    plot = await db.scalar(select(Plot).where(Plot.id == plot_id, Plot.farm_id == farm.id, Plot.active.is_(True)))
    if plot is None:
        raise APIError(404, "PLOT_NOT_FOUND", "Plot was not found")
    return plot


async def device_access(device_id: UUID, user_id: UUID, db: AsyncSession, *, manage: bool = False) -> tuple[Device, Farm]:
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if device is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    farm, _ = await farm_access(device.farm_id, user_id, db, manage=manage)
    return device, farm


async def simulated_farms(farm_ids: list[UUID], db: AsyncSession) -> set[UUID]:
    """Farms with a station whose password the simulator made for itself."""
    return set(await db.scalars(
        select(Device.farm_id).join(DeviceCredential, DeviceCredential.device_id == Device.id).where(
            Device.farm_id.in_(farm_ids), Device.status == DeviceStatus.ACTIVE,
            DeviceCredential.revoked_at.is_(None), DeviceCredential.issued_by.is_(None),
        )
    ))


def farm_response(farm: Farm, membership: FarmMembership, simulated: bool = False) -> FarmResponse:
    return FarmResponse(
        id=farm.id, tenant_id=farm.tenant_id, name=farm.name, timezone=farm.timezone,
        province=farm.province, district=farm.district, subdistrict=farm.subdistrict,
        status=farm.status, membership_role=membership.role, simulated=simulated, created_at=farm.created_at,
    )


def farm_membership_response(membership: FarmMembership, user: User) -> FarmMembershipResponse:
    return FarmMembershipResponse(
        id=membership.id,
        farm_id=membership.farm_id,
        user_id=membership.user_id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        active=membership.active,
        created_at=membership.created_at,
    )


def ensure_membership_change_allowed(
    actor: FarmMembership,
    target: FarmMembership | None,
    role: FarmRole | None,
    actor_user_id: UUID,
) -> None:
    if target is not None and target.user_id == actor_user_id:
        raise APIError(409, "MEMBERSHIP_SELF_CHANGE_FORBIDDEN", "You cannot change your own farm membership")
    if target is not None and target.role == FarmRole.OWNER:
        raise APIError(409, "FARM_OWNER_IMMUTABLE", "Farm ownership cannot be changed by membership management")
    if role == FarmRole.OWNER:
        raise APIError(422, "OWNER_TRANSFER_REQUIRED", "Use a dedicated ownership transfer workflow")
    if role is not None and role not in DELEGATABLE_ROLES:
        raise APIError(422, "FARM_ROLE_INVALID", "The requested farm role is not supported")
    if actor.role == FarmRole.MANAGER:
        if target is not None and target.role not in MANAGER_DELEGATABLE_ROLES:
            raise APIError(403, "FARM_OWNER_REQUIRED", "Only a farm owner can manage this membership")
        if role is not None and role not in MANAGER_DELEGATABLE_ROLES:
            raise APIError(403, "FARM_OWNER_REQUIRED", "Only a farm owner can grant this role")


async def credential_dates(device_ids: list[UUID], db: AsyncSession) -> dict[UUID, datetime]:
    """When the password now in use was created. The simulator's own passwords are not counted."""
    return dict((await db.execute(
        select(DeviceCredential.device_id, DeviceCredential.created_at).where(
            DeviceCredential.device_id.in_(device_ids),
            DeviceCredential.revoked_at.is_(None),
            DeviceCredential.issued_by.is_not(None),
        )
    )).all())


async def calibration_due_dates(sensor_ids: list[UUID], db: AsyncSession) -> dict[UUID, date]:
    """When the first calibration in use is due again. A later calibration of the same value replaces the earlier one."""
    latest: dict[tuple[UUID, str], CalibrationRecord] = {}
    for record in await db.scalars(
        select(CalibrationRecord).where(CalibrationRecord.sensor_id.in_(sensor_ids)).order_by(CalibrationRecord.calibrated_at)
    ):
        latest.update({(record.sensor_id, key): record for key in record.metric_keys})
    due: dict[UUID, date] = {}
    for (sensor_id, _), record in latest.items():
        if record.next_due_on:
            due[sensor_id] = min(record.next_due_on, due.get(sensor_id, record.next_due_on))
    return due


async def sensors_on_station(station_id: UUID, db: AsyncSession, *, besides: UUID | None = None) -> int:
    query = select(func.count(func.distinct(SensorAssignment.sensor_id))).where(
        SensorAssignment.station_id == station_id, SensorAssignment.valid_to.is_(None)
    )
    return await db.scalar(query.where(SensorAssignment.sensor_id != besides) if besides else query) or 0


def device_response(device: Device, credential_created_at: datetime | None = None, calibration_due_on: date | None = None) -> DeviceResponse:
    station = device.weather_station if device.kind == DeviceKind.WEATHER_STATION else None
    sensor = device.soil_sensor if device.kind == DeviceKind.SOIL_SENSOR else None
    return DeviceResponse(
        id=device.id, tenant_id=device.tenant_id, farm_id=device.farm_id, plot_id=device.plot_id,
        device_code=device.device_code, display_name=device.display_name, kind=device.kind,
        status=device.status, firmware_version=device.firmware_version,
        sensor_type=sensor.sensor_type if sensor else None,
        modbus_address=sensor.modbus_address if sensor else None,
        model=station.model if station else None,
        serial_number=station.serial_number if station else None,
        max_soil_sensors=station.max_soil_sensors if station else None,
        calibration_due_on=calibration_due_on,
        credential_created_at=credential_created_at,
        created_at=device.created_at,
    )


async def device_with_dates(device: Device, db: AsyncSession) -> DeviceResponse:
    return device_response(
        device, (await credential_dates([device.id], db)).get(device.id), (await calibration_due_dates([device.id], db)).get(device.id)
    )


@router.get("/farms", response_model=list[FarmResponse])
async def list_farms(auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Farm, FarmMembership)
        .join(FarmMembership, FarmMembership.farm_id == Farm.id)
        .where(FarmMembership.user_id == auth.user.id, FarmMembership.active.is_(True), Farm.status == FarmStatus.ACTIVE)
        .order_by(Farm.name)
    )).all()
    simulated = await simulated_farms([farm.id for farm, _ in rows], db)
    return [farm_response(farm, membership, farm.id in simulated) for farm, membership in rows]


@router.post("/farms", response_model=FarmResponse, status_code=201)
async def create_farm(payload: FarmCreate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    await tenant_access(payload.tenant_id, auth.user.id, db)
    name = payload.name.strip()
    if await db.scalar(select(Farm.id).where(Farm.tenant_id == payload.tenant_id, Farm.name == name)):
        raise APIError(409, "FARM_NAME_EXISTS", "A farm with this name already exists")
    farm = Farm(
        tenant_id=payload.tenant_id, name=name, timezone=payload.timezone,
        province=clean(payload.province), district=clean(payload.district), subdistrict=clean(payload.subdistrict),
    )
    db.add(farm)
    await db.flush()
    membership = FarmMembership(tenant_id=farm.tenant_id, farm_id=farm.id, user_id=auth.user.id, role=FarmRole.OWNER)
    db.add(membership)
    db.add(silent_station_rule(farm, auth.user.id))
    await audit(db, request.state.request_id, "registry.farm_created", "farm", farm.id, actor_id=auth.user.id, tenant_id=farm.tenant_id)
    await db.commit()
    return farm_response(farm, membership)


@router.get("/farms/{farm_id}", response_model=FarmResponse)
async def read_farm(farm_id: UUID, auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db)):
    farm, membership = await farm_access(farm_id, auth.user.id, db)
    return farm_response(farm, membership, farm.id in await simulated_farms([farm.id], db))


@router.get("/farms/{farm_id}/memberships", response_model=list[FarmMembershipResponse])
async def list_farm_memberships(
    farm_id: UUID,
    include_inactive: bool = False,
    auth: AuthContext = Depends(current_auth),
    db: AsyncSession = Depends(get_db),
):
    await farm_access(farm_id, auth.user.id, db)
    query = (
        select(FarmMembership, User)
        .join(User, User.id == FarmMembership.user_id)
        .where(FarmMembership.farm_id == farm_id)
        .order_by(FarmMembership.active.desc(), User.full_name, User.email)
    )
    if not include_inactive:
        query = query.where(FarmMembership.active.is_(True))
    rows = (await db.execute(query)).all()
    return [farm_membership_response(membership, user) for membership, user in rows]


@router.post("/farms/{farm_id}/memberships", response_model=FarmMembershipResponse, status_code=201)
async def add_farm_membership(
    farm_id: UUID,
    payload: FarmMembershipCreate,
    request: Request,
    auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db),
):
    farm, actor = await farm_access(farm_id, auth.user.id, db, manage=True)
    ensure_membership_change_allowed(actor, None, payload.role, auth.user.id)
    user = await db.scalar(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(
            func.lower(User.email) == payload.email.lower(),
            User.status == AccountStatus.ACTIVE,
            Membership.tenant_id == farm.tenant_id,
            Membership.active.is_(True),
        )
    )
    if user is None:
        raise APIError(404, "ELIGIBLE_USER_NOT_FOUND", "No active organization member was found for this email")
    existing = await db.scalar(
        select(FarmMembership).where(FarmMembership.farm_id == farm.id, FarmMembership.user_id == user.id)
    )
    if existing and existing.active:
        raise APIError(409, "FARM_MEMBERSHIP_EXISTS", "This user already has access to the farm")
    membership = existing or FarmMembership(
        tenant_id=farm.tenant_id,
        farm_id=farm.id,
        user_id=user.id,
    )
    ensure_membership_change_allowed(actor, membership if existing else None, payload.role, auth.user.id)
    membership.role = payload.role
    membership.active = True
    db.add(membership)
    await db.flush()
    await audit(
        db,
        request.state.request_id,
        "registry.farm_membership_added",
        "farm_membership",
        membership.id,
        actor_id=auth.user.id,
        tenant_id=farm.tenant_id,
        detail={"farm_id": str(farm.id), "user_id": str(user.id), "role": payload.role.value},
    )
    await db.commit()
    return farm_membership_response(membership, user)


@router.patch("/farms/{farm_id}/memberships/{membership_id}", response_model=FarmMembershipResponse)
async def update_farm_membership(
    farm_id: UUID,
    membership_id: UUID,
    payload: FarmMembershipUpdate,
    request: Request,
    auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db),
):
    farm, actor = await farm_access(farm_id, auth.user.id, db, manage=True)
    row = (await db.execute(
        select(FarmMembership, User)
        .join(User, User.id == FarmMembership.user_id)
        .where(FarmMembership.id == membership_id, FarmMembership.farm_id == farm.id, FarmMembership.active.is_(True))
    )).first()
    if row is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    membership, user = row
    ensure_membership_change_allowed(actor, membership, payload.role, auth.user.id)
    previous_role = membership.role
    membership.role = payload.role
    await audit(
        db,
        request.state.request_id,
        "registry.farm_membership_role_changed",
        "farm_membership",
        membership.id,
        actor_id=auth.user.id,
        tenant_id=farm.tenant_id,
        detail={"farm_id": str(farm.id), "user_id": str(user.id), "from_role": previous_role.value, "to_role": payload.role.value},
    )
    await db.commit()
    return farm_membership_response(membership, user)


@router.delete("/farms/{farm_id}/memberships/{membership_id}", response_model=GenericResponse)
async def revoke_farm_membership(
    farm_id: UUID,
    membership_id: UUID,
    request: Request,
    auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db),
):
    farm, actor = await farm_access(farm_id, auth.user.id, db, manage=True)
    membership = await db.scalar(
        select(FarmMembership).where(
            FarmMembership.id == membership_id,
            FarmMembership.farm_id == farm.id,
            FarmMembership.active.is_(True),
        )
    )
    if membership is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    ensure_membership_change_allowed(actor, membership, None, auth.user.id)
    membership.active = False
    await audit(
        db,
        request.state.request_id,
        "registry.farm_membership_revoked",
        "farm_membership",
        membership.id,
        actor_id=auth.user.id,
        tenant_id=farm.tenant_id,
        detail={"farm_id": str(farm.id), "user_id": str(membership.user_id), "role": membership.role.value},
    )
    await db.commit()
    return GenericResponse(message="Farm membership revoked")


@router.patch("/farms/{farm_id}", response_model=FarmResponse)
async def update_farm(farm_id: UUID, payload: FarmUpdate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    farm, membership = await farm_access(farm_id, auth.user.id, db, manage=True)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        changes["name"] = payload.name.strip()
        duplicate = await db.scalar(select(Farm.id).where(Farm.tenant_id == farm.tenant_id, Farm.name == changes["name"], Farm.id != farm.id))
        if duplicate:
            raise APIError(409, "FARM_NAME_EXISTS", "A farm with this name already exists")
    for field in ("province", "district", "subdistrict"):
        if field in changes:
            changes[field] = clean(changes[field])
    for field, value in changes.items():
        setattr(farm, field, value)
    await audit(db, request.state.request_id, "registry.farm_updated", "farm", farm.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"fields": list(changes)})
    await db.commit()
    return farm_response(farm, membership, farm.id in await simulated_farms([farm.id], db))


@router.delete("/farms/{farm_id}", response_model=GenericResponse)
async def archive_farm(farm_id: UUID, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    farm, _ = await farm_access(farm_id, auth.user.id, db, manage=True)
    await refuse_while_running(db, farm_id=farm.id)
    farm.status = FarmStatus.ARCHIVED
    await audit(db, request.state.request_id, "registry.farm_archived", "farm", farm.id, actor_id=auth.user.id, tenant_id=farm.tenant_id)
    await db.commit()
    return GenericResponse(message="Farm archived")


@router.get("/farms/{farm_id}/plots", response_model=list[PlotResponse])
async def list_plots(farm_id: UUID, include_inactive: bool = False, auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db)):
    if await check_farm_access(db, farm_id, auth.user) is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    query = select(Plot).where(Plot.farm_id == farm_id).order_by(Plot.name)
    if not include_inactive:
        query = query.where(Plot.active.is_(True))
    return (await db.scalars(query)).all()


@router.post("/farms/{farm_id}/plots", response_model=PlotResponse, status_code=201)
async def create_plot(farm_id: UUID, payload: PlotCreate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    farm, _ = await farm_access(farm_id, auth.user.id, db, manage=True)
    name = payload.name.strip()
    if await db.scalar(select(Plot.id).where(Plot.farm_id == farm.id, Plot.name == name)):
        raise APIError(409, "PLOT_NAME_EXISTS", "A plot with this name already exists")
    details = payload.model_dump(exclude={"name", "crop_variety", "notes"})
    plot = Plot(tenant_id=farm.tenant_id, farm_id=farm.id, name=name, crop_variety=clean(payload.crop_variety), notes=clean(payload.notes), **details)
    plot.growth_stage_since = datetime.now(timezone.utc) if plot.growth_stage else None
    db.add(plot)
    await db.flush()
    await audit(db, request.state.request_id, "registry.plot_created", "plot", plot.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"farm_id": str(farm.id)})
    await db.commit()
    return plot


@router.patch("/plots/{plot_id}", response_model=PlotResponse)
async def update_plot(plot_id: UUID, payload: PlotUpdate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    plot = await db.scalar(select(Plot).where(Plot.id == plot_id))
    if plot is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    farm, _ = await farm_access(plot.farm_id, auth.user.id, db, manage=True)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        changes["name"] = payload.name.strip()
    for field in ("crop_variety", "notes"):
        if field in changes:
            changes[field] = clean(changes[field])
    since = changes.pop("growth_stage_since", None)
    if "growth_stage" in changes and changes["growth_stage"] != plot.growth_stage:
        now = datetime.now(timezone.utc)
        plot.growth_stage_since = min(since or now, now) if changes["growth_stage"] else None
    for field, value in changes.items():
        setattr(plot, field, value)
    await audit(db, request.state.request_id, "registry.plot_updated", "plot", plot.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"fields": list(changes)})
    await db.commit()
    return plot


@router.delete("/plots/{plot_id}", response_model=GenericResponse)
async def archive_plot(plot_id: UUID, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    plot = await db.scalar(select(Plot).where(Plot.id == plot_id))
    if plot is None:
        raise APIError(404, "RESOURCE_NOT_FOUND", "Resource was not found")
    farm, _ = await farm_access(plot.farm_id, auth.user.id, db, manage=True)
    plot.active = False
    await audit(db, request.state.request_id, "registry.plot_archived", "plot", plot.id, actor_id=auth.user.id, tenant_id=farm.tenant_id)
    await db.commit()
    return GenericResponse(message="Plot archived")


async def ensure_device_code(farm: Farm, code: str, db: AsyncSession) -> str:
    normalized = code.strip()
    if await db.scalar(select(Device.id).where(Device.tenant_id == farm.tenant_id, Device.device_code == normalized)):
        raise APIError(409, "DEVICE_CODE_EXISTS", "Device code already exists")
    return normalized


@router.get("/devices", response_model=list[DeviceResponse])
async def list_devices(farm_id: UUID, kind: DeviceKind | None = None, include_decommissioned: bool = False, auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db)):
    await farm_access(farm_id, auth.user.id, db)
    query = select(Device).where(Device.farm_id == farm_id).order_by(Device.kind, Device.display_name)
    if kind:
        query = query.where(Device.kind == kind)
    if not include_decommissioned:
        query = query.where(Device.status == DeviceStatus.ACTIVE)
    devices = (await db.scalars(query)).unique().all()
    created = await credential_dates([item.id for item in devices], db)
    due = await calibration_due_dates([item.id for item in devices if item.kind == DeviceKind.SOIL_SENSOR], db)
    return [device_response(item, created.get(item.id), due.get(item.id)) for item in devices]


@router.post("/weather-stations", response_model=DeviceResponse, status_code=201)
async def create_weather_station(payload: WeatherStationCreate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    farm, _ = await farm_access(payload.farm_id, auth.user.id, db, manage=True)
    await plot_in_farm(payload.plot_id, farm, db)
    device = Device(
        tenant_id=farm.tenant_id, farm_id=farm.id, plot_id=payload.plot_id,
        device_code=await ensure_device_code(farm, payload.device_code, db), display_name=payload.display_name.strip(),
        kind=DeviceKind.WEATHER_STATION, firmware_version=clean(payload.firmware_version),
    )
    device.weather_station = WeatherStation(
        model=clean(payload.model), serial_number=clean(payload.serial_number), max_soil_sensors=payload.max_soil_sensors,
    )
    db.add(device)
    await db.flush()
    await audit(db, request.state.request_id, "registry.weather_station_created", "device", device.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"farm_id": str(farm.id)})
    await db.commit()
    return device_response(device)


@router.post("/soil-sensors", response_model=DeviceResponse, status_code=201)
async def create_soil_sensor(payload: SoilSensorCreate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    farm, _ = await farm_access(payload.farm_id, auth.user.id, db, manage=True)
    await plot_in_farm(payload.plot_id, farm, db)
    device = Device(
        tenant_id=farm.tenant_id, farm_id=farm.id, plot_id=payload.plot_id,
        device_code=await ensure_device_code(farm, payload.device_code, db), display_name=payload.display_name.strip(),
        kind=DeviceKind.SOIL_SENSOR, firmware_version=clean(payload.firmware_version),
    )
    device.soil_sensor = SoilSensor(sensor_type=payload.sensor_type, modbus_address=payload.modbus_address)
    db.add(device)
    await db.flush()
    await audit(db, request.state.request_id, "registry.soil_sensor_created", "device", device.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"farm_id": str(farm.id), "sensor_type": payload.sensor_type.value})
    await db.commit()
    return device_response(device)


@router.get("/devices/{device_id}", response_model=DeviceResponse)
async def read_device(device_id: UUID, auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db)):
    device, _ = await device_access(device_id, auth.user.id, db)
    return await device_with_dates(device, db)


@router.patch("/devices/{device_id}", response_model=DeviceResponse)
async def update_device(device_id: UUID, payload: DeviceUpdate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    device, farm = await device_access(device_id, auth.user.id, db, manage=True)
    changes = payload.model_dump(exclude_unset=True)
    if "plot_id" in changes:
        await plot_in_farm(changes["plot_id"], farm, db)
    if "display_name" in changes:
        changes["display_name"] = payload.display_name.strip()
    if "firmware_version" in changes:
        changes["firmware_version"] = clean(changes["firmware_version"])
    if "max_soil_sensors" in changes:
        if device.weather_station is None:
            raise APIError(422, "STATION_REQUIRED", "Only a weather station has a number of soil sensors")
        await lock_station(db, device.id)
        limit = changes["max_soil_sensors"]
        if limit is not None and await sensors_on_station(device.id, db) > limit:
            raise APIError(409, "STATION_SENSOR_LIMIT_TOO_LOW", "More soil sensors are installed on this station already")
        device.weather_station.max_soil_sensors = limit
    for field, value in changes.items():
        if field != "max_soil_sensors":
            setattr(device, field, value)
    await audit(db, request.state.request_id, "registry.device_updated", "device", device.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"fields": list(changes)})
    await db.commit()
    return await device_with_dates(device, db)


@router.post("/sensor-assignments", response_model=AssignmentResponse, status_code=201)
async def assign_sensor(payload: AssignmentCreate, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    sensor, farm = await device_access(payload.sensor_id, auth.user.id, db, manage=True)
    station, station_farm = await device_access(payload.station_id, auth.user.id, db, manage=True)
    if sensor.kind != DeviceKind.SOIL_SENSOR or station.kind != DeviceKind.WEATHER_STATION or station_farm.id != farm.id:
        raise APIError(422, "ASSIGNMENT_INVALID", "Sensor and station must be active devices in the same farm")
    if sensor.status != DeviceStatus.ACTIVE or station.status != DeviceStatus.ACTIVE:
        raise APIError(409, "DEVICE_INACTIVE", "Decommissioned devices cannot be assigned")
    await plot_in_farm(payload.plot_id, farm, db)
    # The lock makes two sensors installed at the same moment count each other.
    await lock_station(db, station.id)
    limit = station.weather_station.max_soil_sensors
    if limit is not None and await sensors_on_station(station.id, db, besides=sensor.id) >= limit:
        raise APIError(409, "STATION_SENSORS_FULL", "The station already has as many soil sensors as it can read")
    start = as_utc(payload.valid_from)
    current = await db.scalar(select(SensorAssignment).where(SensorAssignment.sensor_id == sensor.id, SensorAssignment.valid_to.is_(None)))
    if current:
        if as_utc(current.valid_from) >= start:
            raise APIError(409, "ASSIGNMENT_OVERLAP", "Assignment start must be after the current assignment")
        current.valid_to = start
    assignment = SensorAssignment(
        tenant_id=farm.tenant_id, farm_id=farm.id, plot_id=payload.plot_id,
        sensor_id=sensor.id, station_id=station.id, valid_from=start,
        installation_depth_cm=payload.installation_depth_cm, installed_by=auth.user.id, note=clean(payload.note),
    )
    sensor.plot_id = payload.plot_id
    db.add(assignment)
    await db.flush()
    await audit(db, request.state.request_id, "registry.sensor_assigned", "sensor_assignment", assignment.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"sensor_id": str(sensor.id), "station_id": str(station.id), "plot_id": str(payload.plot_id)})
    await db.commit()
    return assignment


@router.get("/sensor-assignments", response_model=list[AssignmentResponse])
async def list_assignments(sensor_id: UUID, auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db)):
    sensor, _ = await device_access(sensor_id, auth.user.id, db)
    if sensor.kind != DeviceKind.SOIL_SENSOR:
        raise APIError(422, "SENSOR_REQUIRED", "A soil sensor is required")
    return (await db.scalars(select(SensorAssignment).where(SensorAssignment.sensor_id == sensor.id).order_by(SensorAssignment.valid_from.desc()))).all()


@router.post("/weather-stations/{device_id}/credentials", response_model=CredentialResponse, status_code=201)
async def rotate_station_credential(device_id: UUID, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings)):
    device, farm = await device_access(device_id, auth.user.id, db, manage=True)
    if device.kind != DeviceKind.WEATHER_STATION or device.status != DeviceStatus.ACTIVE:
        raise APIError(409, "CREDENTIAL_UNAVAILABLE", "Credential can only be issued to an active weather station")
    credential, secret = await issue_station_credential(db, device.id, issued_by=auth.user.id)
    await audit(db, request.state.request_id, "registry.device_credential_rotated", "device", device.id, actor_id=auth.user.id, tenant_id=farm.tenant_id)
    await db.commit()
    ca_file = settings.mqtt_ca_file
    return CredentialResponse(
        credential_id=credential.id,
        device_id=device.id,
        host=settings.mqtt_public_host,
        port=settings.mqtt_public_port,
        username=str(device.id),
        secret=secret,
        topic_prefix=f"durian/{device.tenant_id}/{device.farm_id}/{device.plot_id or 'unassigned'}/{device.device_code}",
        ca_certificate=ca_file.read_text() if ca_file and ca_file.exists() else None,
        created_at=credential.created_at,
        message="Copy this credential now; it will not be shown again",
    )


@router.delete("/weather-stations/{device_id}/credentials", response_model=GenericResponse)
async def revoke_credential(device_id: UUID, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    device, farm = await device_access(device_id, auth.user.id, db, manage=True)
    await lock_station(db, device.id)
    if not await credential_dates([device.id], db):
        raise APIError(409, "CREDENTIAL_NOT_FOUND", "This station has no credential in use")
    await revoke_station_credential(db, device.id)
    await audit(db, request.state.request_id, "registry.device_credential_revoked", "device", device.id, actor_id=auth.user.id, tenant_id=farm.tenant_id)
    await db.commit()
    return GenericResponse(message="Credential revoked")


@router.delete("/devices/{device_id}", response_model=GenericResponse)
async def decommission_device(device_id: UUID, payload: DecommissionRequest, request: Request, auth: AuthContext = Depends(csrf_protected), db: AsyncSession = Depends(get_db)):
    device, farm = await device_access(device_id, auth.user.id, db, manage=True)
    if device.status == DeviceStatus.DECOMMISSIONED:
        raise APIError(409, "DEVICE_ALREADY_DECOMMISSIONED", "Device is already decommissioned")
    await refuse_while_running(db, station_id=device.id)
    await retire_device(db, device, auth.user.id, payload.reason.strip())
    await audit(db, request.state.request_id, "registry.device_decommissioned", "device", device.id, actor_id=auth.user.id, tenant_id=farm.tenant_id, detail={"reason": payload.reason.strip()})
    await db.commit()
    return GenericResponse(message="Device decommissioned")


@router.post("/soil-sensors/{sensor_id}/calibrations", response_model=CalibrationResponse, status_code=201)
async def create_calibration(
    sensor_id: UUID,
    payload: CalibrationCreate,
    request: Request,
    auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db),
):
    device, farm = await device_access(sensor_id, auth.user.id, db, manage=True)
    if device.kind != DeviceKind.SOIL_SENSOR or device.status != DeviceStatus.ACTIVE:
        raise APIError(422, "CALIBRATION_INVALID", "Calibration can only be recorded for an active soil sensor")
    cal = CalibrationRecord(
        tenant_id=farm.tenant_id,
        farm_id=farm.id,
        sensor_id=device.id,
        operator_id=auth.user.id,
        calibrated_at=as_utc(payload.calibrated_at),
        metric_key=payload.metric_key.value,
        formula_type=clean(payload.formula_type) or "LINEAR",
        offset_value=payload.offset_value,
        scale_factor=payload.scale_factor,
        temperature_compensation=payload.temperature_compensation,
        next_due_on=payload.next_due_on,
        notes=clean(payload.notes),
    )
    db.add(cal)
    await db.flush()
    await audit(
        db,
        request.state.request_id,
        "registry.sensor_calibrated",
        "calibration_record",
        cal.id,
        actor_id=auth.user.id,
        tenant_id=farm.tenant_id,
        detail={"sensor_id": str(sensor_id), "metric_key": cal.metric_key, "formula_type": cal.formula_type, "offset": payload.offset_value, "scale": payload.scale_factor, "next_due_on": payload.next_due_on.isoformat() if payload.next_due_on else None},
    )
    await db.commit()
    return cal


@router.get("/soil-sensors/{sensor_id}/calibrations", response_model=list[CalibrationResponse])
async def list_calibrations(
    sensor_id: UUID,
    auth: AuthContext = Depends(current_auth),
    db: AsyncSession = Depends(get_db),
):
    device, _ = await device_access(sensor_id, auth.user.id, db)
    if device.kind != DeviceKind.SOIL_SENSOR:
        raise APIError(422, "SENSOR_REQUIRED", "A soil sensor is required")
    return (
        await db.scalars(
            select(CalibrationRecord)
            .where(CalibrationRecord.sensor_id == device.id)
            .order_by(CalibrationRecord.calibrated_at.desc())
        )
    ).all()

