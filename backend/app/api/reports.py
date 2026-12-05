from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, csrf_protected, current_auth
from app.api.errors import APIError
from app.db.session import get_db
from app.domains.reports import service
from app.domains.reports.models import ExportDatasetType, ExportFileFormat, ExportJobStatus
from app.domains.reports.schemas import (
    ExportJobCreateRequest,
    ExportJobResponse,
    FarmSummaryReportResponse,
)

router = APIRouter(tags=["Reports and Exports"])


def _attachment_response(payload_bytes: bytes, file_name: str, media_type: str) -> Response:
    return Response(
        content=payload_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/farms/{farm_id}/reports/summary", response_model=FarmSummaryReportResponse)
async def get_farm_summary_report(
    farm_id: UUID,
    period: str = Query(default="daily", pattern="^(daily|weekly|monthly|custom)$"),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    plot_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    report = await service.get_farm_summary_report(
        db=db,
        farm_id=farm_id,
        user=auth.user,
        period=period,
        start_date=start_date,
        end_date=end_date,
        plot_id=plot_id,
    )
    if not report:
        raise APIError(404, "FARM_NOT_FOUND", "ไม่พบสวนที่ระบุหรือไม่มีสิทธิ์เข้าถึง")
    return report


@router.post("/farms/{farm_id}/exports", response_model=ExportJobResponse, status_code=201)
async def create_farm_export_job(
    farm_id: UUID,
    payload: ExportJobCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(csrf_protected),
):
    request_id = getattr(request.state, "request_id", "unknown")
    job = await service.create_export_job(
        db=db,
        farm_id=farm_id,
        req=payload,
        user=auth.user,
        request_id=request_id,
    )
    if not job:
        raise APIError(404, "FARM_NOT_FOUND", "ไม่พบสวนที่ระบุหรือไม่มีสิทธิ์เข้าถึง")
    return job


@router.get("/farms/{farm_id}/exports", response_model=list[ExportJobResponse])
async def list_farm_export_jobs(
    farm_id: UUID,
    dataset_type: ExportDatasetType | None = Query(default=None),
    status: ExportJobStatus | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    items = await service.list_export_jobs(
        db=db,
        farm_id=farm_id,
        user=auth.user,
        dataset_type=dataset_type,
        status=status,
        limit=limit,
    )
    if items is None:
        raise APIError(404, "FARM_NOT_FOUND", "ไม่พบสวนที่ระบุหรือไม่มีสิทธิ์เข้าถึง")
    return items


@router.get("/exports/{export_id}/download")
async def download_export_job(
    export_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    request_id = getattr(request.state, "request_id", "unknown")
    result = await service.download_export_job(
        db=db,
        export_id=export_id,
        user=auth.user,
        request_id=request_id,
    )
    if not result:
        raise APIError(404, "EXPORT_NOT_FOUND", "ไม่พบไฟล์ส่งออกหรือไม่มีสิทธิ์เข้าถึง")
    payload_bytes, file_name, media_type = result
    return _attachment_response(payload_bytes, file_name, media_type)


@router.get("/farms/{farm_id}/telemetry/export")
async def export_farm_telemetry_direct(
    farm_id: UUID,
    request: Request,
    file_format: ExportFileFormat = Query(default=ExportFileFormat.XLSX),
    dataset_type: ExportDatasetType = Query(default=ExportDatasetType.TELEMETRY),
    period: str | None = Query(default=None, pattern="^(daily|weekly|monthly|custom)$"),
    plot_id: UUID | None = Query(default=None),
    device_id: UUID | None = Query(default=None),
    interval: str = Query(default="raw", pattern="^(raw|5m|15m|1h|1d)$"),
    metric_keys: list[str] | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    request_id = getattr(request.state, "request_id", "unknown")
    result = await service.export_direct_download(
        db=db,
        farm_id=farm_id,
        user=auth.user,
        request_id=request_id,
        dataset_type=dataset_type,
        file_format=file_format,
        period_type=period,
        start_date=start_date,
        end_date=end_date,
        plot_id=plot_id,
        device_id=device_id,
        interval_bucket=interval,
        metric_keys=metric_keys,
    )
    if not result:
        raise APIError(404, "FARM_NOT_FOUND", "ไม่พบสวนที่ระบุหรือไม่มีสิทธิ์เข้าถึง")
    payload_bytes, file_name, media_type = result
    return _attachment_response(payload_bytes, file_name, media_type)


@router.get("/telemetry/export")
async def export_telemetry_contract_endpoint(
    request: Request,
    farm_id: UUID = Query(...),
    file_format: ExportFileFormat = Query(default=ExportFileFormat.CSV),
    plot_id: UUID | None = Query(default=None),
    device_id: UUID | None = Query(default=None),
    interval: str = Query(default="raw", pattern="^(raw|5m|15m|1h|1d)$"),
    metric_keys: list[str] | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(current_auth),
):
    request_id = getattr(request.state, "request_id", "unknown")
    result = await service.export_direct_download(
        db=db,
        farm_id=farm_id,
        user=auth.user,
        request_id=request_id,
        dataset_type=ExportDatasetType.TELEMETRY,
        file_format=file_format,
        start_date=start_date,
        end_date=end_date,
        plot_id=plot_id,
        device_id=device_id,
        interval_bucket=interval,
        metric_keys=metric_keys,
    )
    if not result:
        raise APIError(404, "FARM_NOT_FOUND", "ไม่พบสวนที่ระบุหรือไม่มีสิทธิ์เข้าถึง")
    payload_bytes, file_name, media_type = result
    return _attachment_response(payload_bytes, file_name, media_type)
