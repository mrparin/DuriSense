from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthContext, csrf_protected, current_auth
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.domains.privacy import service
from app.domains.privacy.schemas import DeletionRequestCreate, DeletionRequestResponse, PasswordConfirmation

router = APIRouter(prefix="/users/me", tags=["Privacy"])


@router.post("/data-export")
async def copy_my_data(
    payload: PasswordConfirmation, request: Request, auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    await service.confirm_password(db, auth.user, payload.password, settings)
    copy = await service.copy_of_data(db, auth.user, request.state.request_id)
    return JSONResponse(jsonable_encoder(copy), headers={"Cache-Control": "no-store"})


@router.get("/deletion-request", response_model=DeletionRequestResponse)
async def read_deletion_request(auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db)):
    return await service.deletion_response(db, auth.user)


@router.post("/deletion-request", response_model=DeletionRequestResponse, status_code=201)
async def request_deletion(
    payload: DeletionRequestCreate, request: Request, auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    await service.confirm_password(db, auth.user, payload.password, settings)
    return await service.request_deletion(db, auth.user, payload.reason, request.state.request_id, settings)


@router.delete("/deletion-request", response_model=DeletionRequestResponse)
async def cancel_deletion(
    request: Request, auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    return await service.cancel_deletion(db, auth.user, request.state.request_id, settings)
