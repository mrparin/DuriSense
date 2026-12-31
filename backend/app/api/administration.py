from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, require_admin, require_admin_mutation
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.domains.administration import service
from app.domains.administration.schemas import (
    AdminDevicePage,
    AdminFarmPage,
    AuditGroup,
    AuditPage,
    LoginPage,
    ReasonRequest,
    RestoredFarmResponse,
)
from app.domains.identity.schemas import GenericResponse
from app.domains.privacy import service as privacy
from app.domains.privacy.schemas import AdminDeletionRequest
from app.domains.registry.models import DeviceKind, DeviceStatus, FarmStatus

router = APIRouter(prefix="/admin", tags=["Administration"])

Search = Query(default=None, min_length=1, max_length=200)
Limit = Query(default=50, ge=1, le=100)
Offset = Query(default=0, ge=0)


@router.get("/audit-logs", response_model=AuditPage)
async def list_audit_logs(
    group: AuditGroup | None = None, search: str | None = Search, start_date: date | None = None, end_date: date | None = None,
    limit: int = Limit, offset: int = Offset,
    _: AuthContext = Depends(require_admin), db: AsyncSession = Depends(get_db),
):
    return await service.list_audit_logs(db, group=group, search=search, first=start_date, last=end_date, limit=limit, offset=offset)


@router.get("/login-history", response_model=LoginPage)
async def list_logins(
    failed_only: bool = False, search: str | None = Search, start_date: date | None = None, end_date: date | None = None,
    limit: int = Limit, offset: int = Offset,
    _: AuthContext = Depends(require_admin), db: AsyncSession = Depends(get_db),
):
    return await service.list_logins(db, failed_only=failed_only, search=search, first=start_date, last=end_date, limit=limit, offset=offset)


@router.get("/farms", response_model=AdminFarmPage)
async def list_farms(
    status: FarmStatus | None = None, farm_id: UUID | None = None, search: str | None = Search, limit: int = Limit, offset: int = Offset,
    _: AuthContext = Depends(require_admin), db: AsyncSession = Depends(get_db),
):
    return await service.list_farms(db, status=status, farm_id=farm_id, search=search, limit=limit, offset=offset)


@router.post("/farms/{farm_id}/archive", response_model=GenericResponse)
async def archive_farm(
    farm_id: UUID, payload: ReasonRequest, request: Request,
    auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db),
):
    await service.archive_farm(db, farm_id, payload.reason, auth.user, request.state.request_id)
    return GenericResponse(message="Farm archived")


@router.post("/farms/{farm_id}/restore", response_model=RestoredFarmResponse)
async def restore_farm(
    farm_id: UUID, payload: ReasonRequest, request: Request,
    auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db),
):
    return await service.restore_farm(db, farm_id, payload.reason, auth.user, request.state.request_id)


@router.get("/devices", response_model=AdminDevicePage)
async def list_devices(
    status: DeviceStatus | None = None, kind: DeviceKind | None = None, farm_id: UUID | None = None, search: str | None = Search,
    limit: int = Limit, offset: int = Offset,
    _: AuthContext = Depends(require_admin), db: AsyncSession = Depends(get_db),
):
    return await service.list_devices(db, status=status, kind=kind, farm_id=farm_id, search=search, limit=limit, offset=offset)


@router.post("/devices/{device_id}/decommission", response_model=GenericResponse)
async def decommission_device(
    device_id: UUID, payload: ReasonRequest, request: Request,
    auth: AuthContext = Depends(require_admin_mutation), db: AsyncSession = Depends(get_db),
):
    await service.decommission_device(db, device_id, payload.reason, auth.user, request.state.request_id)
    return GenericResponse(message="Device decommissioned")


@router.get("/account-deletions", response_model=list[AdminDeletionRequest])
async def list_deletion_requests(_: AuthContext = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await privacy.list_requests(db)


@router.post("/account-deletions/{deletion_id}/complete", response_model=GenericResponse)
async def delete_account(
    deletion_id: UUID, request: Request, auth: AuthContext = Depends(require_admin_mutation),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    await privacy.delete_account(db, deletion_id, auth.user, request.state.request_id, settings)
    return GenericResponse(message="Account deleted")
