from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    AuthContext,
    csrf_protected,
    current_auth,
    require_admin,
    require_admin_mutation,
    require_researcher,
    require_researcher_mutation,
)
from app.api.errors import APIError
from app.db.session import get_db
from app.domains.identity.schemas import GenericResponse
from app.domains.research import service
from app.domains.research.models import ResearchDatasetStatus
from app.domains.research.schemas import (
    AdminResearchDatasetResponse,
    AdminResearchOverview,
    ApproveDatasetRequest,
    CloseDatasetRequest,
    ResearchConsentResponse,
    ResearchConsentWrite,
    ResearchDatasetCreate,
    ResearchDatasetResponse,
    ResearcherAdd,
    ResearcherResponse,
    ResearchOptions,
)

router = APIRouter(tags=["Research Data"])


def found(value, code: str = "RESEARCH_DATASET_NOT_FOUND"):
    if not value:
        raise APIError(404, code, "Resource was not found")
    return value


# ---------- Farm owner ----------

@router.get("/farms/{farm_id}/research-consent", response_model=ResearchConsentResponse)
async def get_research_consent(farm_id: UUID, db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(current_auth)):
    return found(await service.get_consent(db, farm_id, auth.user), "FARM_NOT_FOUND")


@router.post("/farms/{farm_id}/research-consent", response_model=ResearchConsentResponse)
async def give_research_consent(
    farm_id: UUID, req: ResearchConsentWrite, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(csrf_protected),
):
    return found(await service.give_consent(db, farm_id, req, auth.user, request.state.request_id), "FARM_NOT_FOUND")


@router.delete("/farms/{farm_id}/research-consent", response_model=ResearchConsentResponse)
async def withdraw_research_consent(
    farm_id: UUID, request: Request, db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(csrf_protected),
):
    return found(await service.withdraw_consent(db, farm_id, auth.user, request.state.request_id), "FARM_NOT_FOUND")


# ---------- Researcher ----------

@router.get("/research/options", response_model=ResearchOptions)
async def get_research_options(_: AuthContext = Depends(require_researcher)):
    return service.options()


@router.get("/research/datasets", response_model=list[ResearchDatasetResponse])
async def list_research_datasets(db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_researcher)):
    return await service.list_own_datasets(db, auth.user)


@router.post("/research/datasets", response_model=ResearchDatasetResponse, status_code=201)
async def request_research_dataset(
    req: ResearchDatasetCreate, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_researcher_mutation),
):
    return await service.request_dataset(db, req, auth.user, request.state.request_id)


@router.delete("/research/datasets/{dataset_id}", status_code=204)
async def cancel_research_dataset(
    dataset_id: UUID, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_researcher_mutation),
):
    found(await service.cancel_request(db, dataset_id, auth.user, request.state.request_id))


@router.get("/research/datasets/{dataset_id}/download")
async def download_research_dataset(
    dataset_id: UUID, request: Request, file_format: Literal["XLSX", "CSV"] = Query(default="XLSX"),
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_researcher),
):
    payload, file_name, media_type = found(
        await service.download_dataset(db, dataset_id, file_format, auth.user, request.state.request_id)
    )
    return Response(content=payload, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{file_name}"', "Cache-Control": "no-store",
    })


# ---------- Administrator ----------

@router.get("/admin/research", response_model=AdminResearchOverview)
async def get_admin_research(db: AsyncSession = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return await service.admin_overview(db)


@router.post("/admin/research/datasets/{dataset_id}/approve", response_model=AdminResearchDatasetResponse)
async def approve_research_dataset(
    dataset_id: UUID, req: ApproveDatasetRequest, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_admin_mutation),
):
    return found(await service.approve_dataset(db, dataset_id, req, auth.user, request.state.request_id))


async def close_dataset(target: ResearchDatasetStatus, dataset_id: UUID, req: CloseDatasetRequest, request: Request, db: AsyncSession, auth: AuthContext):
    return found(await service.decide_dataset(db, dataset_id, target, auth.user, request.state.request_id, note=req.reason))


@router.post("/admin/research/datasets/{dataset_id}/reject", response_model=AdminResearchDatasetResponse)
async def reject_research_dataset(
    dataset_id: UUID, req: CloseDatasetRequest, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_admin_mutation),
):
    return await close_dataset(ResearchDatasetStatus.REJECTED, dataset_id, req, request, db, auth)


@router.post("/admin/research/datasets/{dataset_id}/revoke", response_model=AdminResearchDatasetResponse)
async def revoke_research_dataset(
    dataset_id: UUID, req: CloseDatasetRequest, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_admin_mutation),
):
    return await close_dataset(ResearchDatasetStatus.REVOKED, dataset_id, req, request, db, auth)


@router.get("/admin/research/researchers", response_model=list[ResearcherResponse])
async def list_researchers(db: AsyncSession = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return await service.list_researchers(db)


@router.post("/admin/research/researchers", response_model=ResearcherResponse)
async def add_researcher(
    req: ResearcherAdd, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_admin_mutation),
):
    return await service.add_researcher(db, req.email, auth.user, request.state.request_id)


@router.delete("/admin/research/researchers/{user_id}", response_model=GenericResponse)
async def remove_researcher(
    user_id: UUID, request: Request,
    db: AsyncSession = Depends(get_db), auth: AuthContext = Depends(require_admin_mutation),
):
    found(await service.remove_researcher(db, user_id, auth.user, request.state.request_id), "RESOURCE_NOT_FOUND")
    return GenericResponse(message="Researcher removed")
