"""Who may use farm data for research, and which data.

A file only ever contains farms whose owner gave consent for the current terms, and only a researcher with a
valid approval can build one. Consent is read again for every download, so withdrawing it takes effect at once.
"""

import asyncio
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
import secrets
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.config import get_settings
from app.core.security import normalize_email
from app.domains.identity.models import AccountStatus, Role, RoleCode, User
from app.domains.identity.service import audit, ensure_roles
from app.domains.registry.access import active_farm_role, check_farm_access
from app.domains.registry.models import Farm, FarmRole, FarmStatus
from app.domains.research.builder import (
    INTERVAL_SECONDS,
    MAX_ROWS,
    MIN_PROVINCE_FARMS,
    RESEARCH_METRICS,
    SCHEMA_VERSION,
    DatasetTooLargeError,
    build_content,
    build_file,
    shared_period,
)
from app.domains.research.models import (
    ResearchConsent,
    ResearchDataset,
    ResearchDatasetStatus,
    ResearchDownload,
    ResearchDownloadFarm,
)
from app.domains.research.schemas import (
    ActiveConsent,
    AdminResearchDatasetResponse,
    AdminResearchOverview,
    ApproveDatasetRequest,
    ResearchConsentResponse,
    ResearchConsentWrite,
    ResearchDatasetCreate,
    ResearchDatasetResponse,
    ResearcherResponse,
    ResearchMetric,
    ResearchOptions,
    ResearchUse,
)

# Change this together with the terms shown in the web pages. Consent for other terms is then no longer used.
TERMS_VERSION = "2026-12-draft"
MEDIA_TYPES = {
    "XLSX": ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "CSV": ("zip", "application/zip"),
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def check_terms(version: str) -> None:
    if version != TERMS_VERSION:
        raise APIError(409, "RESEARCH_TERMS_CHANGED", "The terms were updated; read them again")


def options() -> ResearchOptions:
    return ResearchOptions(
        terms_version=TERMS_VERSION,
        earliest_date=get_settings().research_data_from,
        metrics=[ResearchMetric(key=key, label=label, unit=unit) for key, (label, unit) in RESEARCH_METRICS.items()],
        intervals=list(INTERVAL_SECONDS),
    )


# ==================== Farm owner: consent ====================

async def consent_response(db: AsyncSession, farm: Farm, user: User) -> ResearchConsentResponse:
    row = (await db.execute(
        select(ResearchConsent, User.full_name).join(User, User.id == ResearchConsent.granted_by_id)
        .where(ResearchConsent.farm_id == farm.id, ResearchConsent.revoked_at.is_(None))
    )).first()
    consent = row[0] if row else None
    is_owner = await active_farm_role(db, farm.id, user) == FarmRole.OWNER

    uses = []
    if is_owner:
        uses = await db.execute(
            select(ResearchDataset.title, ResearchDataset.purpose, User.full_name, func.max(ResearchDownload.created_at))
            .join(ResearchDownload, ResearchDownload.dataset_id == ResearchDataset.id)
            .join(ResearchDownloadFarm, ResearchDownloadFarm.download_id == ResearchDownload.id)
            .join(User, User.id == ResearchDataset.requested_by_id)
            .where(ResearchDownloadFarm.farm_id == farm.id)
            .group_by(ResearchDataset.id, ResearchDataset.title, ResearchDataset.purpose, User.full_name)
            .order_by(func.max(ResearchDownload.created_at).desc())
        )
    return ResearchConsentResponse(
        farm_id=farm.id,
        can_manage=is_owner,
        terms_version=TERMS_VERSION,
        earliest_date=get_settings().research_data_from,
        consent=ActiveConsent(
            granted_at=ensure_utc(consent.granted_at),
            granted_by_name=row[1],
            terms_version=consent.terms_version,
            data_from=consent.data_from,
            include_province=consent.include_province,
        ) if consent else None,
        needs_renewal=consent is not None and consent.terms_version != TERMS_VERSION,
        uses=[
            ResearchUse(title=title, purpose=purpose, researcher_name=researcher, last_downloaded_at=ensure_utc(last))
            for title, purpose, researcher, last in uses
        ],
    )


async def get_consent(db: AsyncSession, farm_id: UUID, user: User) -> ResearchConsentResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    return await consent_response(db, farm, user) if farm else None


async def lock_owned_farm(db: AsyncSession, farm_id: UUID, user: User) -> Farm | None:
    """Only the owner decides. An administrator approves research, so they must not also give the consent."""
    if not await check_farm_access(db, farm_id, user):
        return None
    if await active_farm_role(db, farm_id, user) != FarmRole.OWNER:
        raise APIError(403, "FARM_OWNER_REQUIRED", "Only the farm owner can decide this")
    return await db.scalar(select(Farm).where(Farm.id == farm_id).with_for_update())


async def close_consent(db: AsyncSession, farm: Farm, user: User, now: datetime) -> ResearchConsent | None:
    consent = await db.scalar(
        select(ResearchConsent).where(ResearchConsent.farm_id == farm.id, ResearchConsent.revoked_at.is_(None))
    )
    if consent:
        consent.revoked_at, consent.revoked_by_id = now, user.id
        await db.flush()
    return consent


async def give_consent(
    db: AsyncSession, farm_id: UUID, req: ResearchConsentWrite, user: User, request_id: str
) -> ResearchConsentResponse | None:
    farm = await lock_owned_farm(db, farm_id, user)
    if not farm:
        return None
    if farm.status != FarmStatus.ACTIVE:
        raise APIError(409, "FARM_ARCHIVED", "An archived farm cannot share data")
    check_terms(req.terms_version)
    now = now_utc()
    await close_consent(db, farm, user, now)
    consent = ResearchConsent(
        id=uuid4(), tenant_id=farm.tenant_id, farm_id=farm.id, granted_by_id=user.id, granted_at=now,
        terms_version=req.terms_version, data_from=req.data_from, include_province=req.include_province,
    )
    db.add(consent)
    await audit(
        db, request_id, "research.consent_given", "research_consent", consent.id, actor_id=user.id, tenant_id=farm.tenant_id,
        detail={
            "farm_id": str(farm.id), "terms_version": req.terms_version,
            "data_from": req.data_from.isoformat(), "include_province": req.include_province,
        },
    )
    await db.commit()
    return await consent_response(db, farm, user)


async def withdraw_consent(db: AsyncSession, farm_id: UUID, user: User, request_id: str) -> ResearchConsentResponse | None:
    farm = await lock_owned_farm(db, farm_id, user)
    if not farm:
        return None
    consent = await close_consent(db, farm, user, now_utc())
    if consent:
        await audit(
            db, request_id, "research.consent_withdrawn", "research_consent", consent.id,
            actor_id=user.id, tenant_id=farm.tenant_id, detail={"farm_id": str(farm.id)},
        )
    await db.commit()
    return await consent_response(db, farm, user)


async def usable_consents(db: AsyncSession) -> list[tuple[ResearchConsent, Farm]]:
    return [tuple(row) for row in await db.execute(
        select(ResearchConsent, Farm).join(Farm, Farm.id == ResearchConsent.farm_id).where(
            ResearchConsent.revoked_at.is_(None),
            ResearchConsent.terms_version == TERMS_VERSION,
            Farm.status == FarmStatus.ACTIVE,
        )
    )]


def covered_farms(dataset: ResearchDataset, consents: Iterable[tuple[ResearchConsent, Farm]]):
    """(consent, farm, period) of the farms whose consent reaches into the dataset's period."""
    earliest = get_settings().research_data_from
    return [
        (consent, farm, period)
        for consent, farm in consents
        if (period := shared_period(dataset, consent, earliest))
    ]


# ==================== Researcher: requests and files ====================

async def dataset_responses(db: AsyncSession, datasets: list[ResearchDataset], model=ResearchDatasetResponse) -> list:
    consents = await usable_consents(db)
    ids = [dataset.id for dataset in datasets]
    downloads = {
        dataset_id: (count, last)
        for dataset_id, count, last in await db.execute(
            select(ResearchDownload.dataset_id, func.count(), func.max(ResearchDownload.created_at))
            .where(ResearchDownload.dataset_id.in_(ids)).group_by(ResearchDownload.dataset_id)
        )
    }
    people = {}
    if model is AdminResearchDatasetResponse:
        people = {user.id: user for user in await db.scalars(
            select(User).where(User.id.in_({dataset.requested_by_id for dataset in datasets}))
        )}

    responses = []
    for dataset in datasets:
        farms = len(covered_farms(dataset, consents))
        count, last = downloads.get(dataset.id, (0, None))
        expired = dataset.status == ResearchDatasetStatus.APPROVED and ensure_utc(dataset.access_until) <= now_utc()
        requester = people.get(dataset.requested_by_id)
        responses.append(model(
            id=dataset.id,
            title=dataset.title,
            purpose=dataset.purpose,
            metric_labels=[RESEARCH_METRICS[key][0] for key in dataset.metric_keys],
            interval_bucket=dataset.interval_bucket,
            start_date=dataset.start_date,
            end_date=dataset.end_date,
            status="EXPIRED" if expired else dataset.status.value,
            created_at=ensure_utc(dataset.created_at),
            decided_at=ensure_utc(dataset.decided_at) if dataset.decided_at else None,
            decision_note=dataset.decision_note,
            access_until=ensure_utc(dataset.access_until) if dataset.access_until else None,
            farm_count=farms,
            small_group=farms < MIN_PROVINCE_FARMS,
            download_count=count,
            last_downloaded_at=ensure_utc(last) if last else None,
            **({"requested_by_name": requester.full_name, "requested_by_email": requester.email} if requester else {}),
        ))
    return responses


async def list_own_datasets(db: AsyncSession, user: User) -> list[ResearchDatasetResponse]:
    datasets = (await db.scalars(
        select(ResearchDataset).where(ResearchDataset.requested_by_id == user.id)
        .order_by(ResearchDataset.created_at.desc()).limit(100)
    )).all()
    return await dataset_responses(db, list(datasets))


async def request_dataset(db: AsyncSession, req: ResearchDatasetCreate, user: User, request_id: str) -> ResearchDatasetResponse:
    check_terms(req.terms_version)
    if req.end_date < get_settings().research_data_from:
        raise APIError(422, "RESEARCH_PERIOD_TOO_EARLY", "Data before the first research date cannot be used")
    dataset = ResearchDataset(
        id=uuid4(), requested_by_id=user.id, title=req.title, purpose=req.purpose, metric_keys=req.metric_keys,
        interval_bucket=req.interval_bucket, start_date=req.start_date, end_date=req.end_date,
        terms_version=req.terms_version, status=ResearchDatasetStatus.PENDING, pseudonym_key=secrets.token_hex(32),
    )
    db.add(dataset)
    await audit(
        db, request_id, "research.dataset_requested", "research_dataset", dataset.id, actor_id=user.id,
        detail=req.model_dump(mode="json", exclude={"accept_terms", "purpose"}),
    )
    await db.commit()
    return (await dataset_responses(db, [dataset]))[0]


async def cancel_request(db: AsyncSession, dataset_id: UUID, user: User, request_id: str) -> bool:
    dataset = await db.scalar(select(ResearchDataset).where(
        ResearchDataset.id == dataset_id, ResearchDataset.requested_by_id == user.id
    ).with_for_update())
    if not dataset:
        return False
    if dataset.status != ResearchDatasetStatus.PENDING:
        raise APIError(409, "RESEARCH_DATASET_STATE_INVALID", "This request was already decided")
    await db.delete(dataset)
    await audit(db, request_id, "research.dataset_cancelled", "research_dataset", dataset.id, actor_id=user.id, detail={"title": dataset.title})
    await db.commit()
    return True


def check_access(dataset: ResearchDataset, now: datetime) -> None:
    if dataset.status != ResearchDatasetStatus.APPROVED:
        raise APIError(403, "RESEARCH_NOT_APPROVED", "This dataset is not approved")
    if ensure_utc(dataset.access_until) <= now:
        raise APIError(403, "RESEARCH_ACCESS_EXPIRED", "The approval for this dataset has expired")


async def download_dataset(
    db: AsyncSession, dataset_id: UUID, file_format: str, user: User, request_id: str
) -> tuple[bytes, str, str] | None:
    dataset = await db.scalar(select(ResearchDataset).where(
        ResearchDataset.id == dataset_id, ResearchDataset.requested_by_id == user.id
    ))
    if not dataset:
        return None
    now = now_utc()
    check_access(dataset, now)
    shared = covered_farms(dataset, await usable_consents(db))
    try:
        content = await build_content(db, dataset, shared, MAX_ROWS[file_format])
    except DatasetTooLargeError:
        if file_format == "XLSX":
            raise APIError(422, "RESEARCH_EXCEL_TOO_LARGE", "Too many rows for Excel; download the CSV file") from None
        raise APIError(422, "RESEARCH_DATASET_TOO_LARGE", "Choose a coarser interval, fewer metrics or a shorter period") from None
    if not content.rows:
        raise APIError(409, "RESEARCH_NO_DATA", "No consenting farm has data for this period yet")
    payload, checksum = await asyncio.to_thread(
        build_file, dataset, content, file_format, now, get_settings().environment != "production"
    )

    # Building takes time. A consent or an approval withdrawn meanwhile must still stop the file.
    await db.refresh(dataset, with_for_update=True)
    check_access(dataset, now_utc())
    used = {consent.id for consent, farm, _ in shared if farm.id in content.farm_ids}
    still_valid = set(await db.scalars(
        select(ResearchConsent.id).where(ResearchConsent.id.in_(used), ResearchConsent.revoked_at.is_(None)).with_for_update()
    ))
    if used != still_valid:
        raise APIError(409, "RESEARCH_CONSENT_CHANGED", "A farm just withdrew its consent; download again")

    download = ResearchDownload(
        id=uuid4(), dataset_id=dataset.id, downloaded_by_id=user.id, created_at=now, file_format=file_format,
        schema_version=SCHEMA_VERSION, row_count=len(content.rows), content_sha256=checksum,
    )
    db.add(download)
    await db.flush()
    db.add_all(ResearchDownloadFarm(download_id=download.id, farm_id=farm_id) for farm_id in content.farm_ids)
    await audit(
        db, request_id, "research.dataset_downloaded", "research_dataset", dataset.id, actor_id=user.id,
        detail={
            "file_format": file_format, "row_count": len(content.rows),
            "farm_count": len(content.farm_ids), "content_sha256": checksum,
        },
    )
    await db.commit()
    extension, media_type = MEDIA_TYPES[file_format]
    return payload, f"durisense-research-{dataset.id.hex[:8]}-{now:%Y%m%d}.{extension}", media_type


# ==================== Administrator: decisions and researchers ====================

async def admin_overview(db: AsyncSession) -> AdminResearchOverview:
    datasets = (await db.scalars(
        select(ResearchDataset).order_by(
            (ResearchDataset.status != ResearchDatasetStatus.PENDING), ResearchDataset.created_at.desc()
        ).limit(200)
    )).all()
    return AdminResearchOverview(
        consenting_farms=len(await usable_consents(db)),
        datasets=await dataset_responses(db, list(datasets), AdminResearchDatasetResponse),
    )


async def decide_dataset(
    db: AsyncSession, dataset_id: UUID, target: ResearchDatasetStatus, admin: User, request_id: str,
    *, note: str | None = None, access_days: int | None = None,
) -> AdminResearchDatasetResponse | None:
    dataset = await db.scalar(select(ResearchDataset).where(ResearchDataset.id == dataset_id).with_for_update())
    if not dataset:
        return None
    required = ResearchDatasetStatus.APPROVED if target == ResearchDatasetStatus.REVOKED else ResearchDatasetStatus.PENDING
    if dataset.status != required:
        raise APIError(409, "RESEARCH_DATASET_STATE_INVALID", "This request was already decided")
    if target == ResearchDatasetStatus.APPROVED and dataset.requested_by_id == admin.id:
        raise APIError(409, "RESEARCH_SELF_APPROVAL_FORBIDDEN", "Another administrator must approve your own request")
    now = now_utc()
    dataset.status = target
    dataset.decided_by_id, dataset.decided_at, dataset.decision_note = admin.id, now, note
    if target == ResearchDatasetStatus.APPROVED:
        dataset.access_until = now + timedelta(days=access_days)
    await audit(
        db, request_id, f"research.dataset_{target.value.lower()}", "research_dataset", dataset.id,
        actor_id=admin.id, detail={"note": note, "access_days": access_days},
    )
    await db.commit()
    return (await dataset_responses(db, [dataset], AdminResearchDatasetResponse))[0]


async def approve_dataset(
    db: AsyncSession, dataset_id: UUID, req: ApproveDatasetRequest, admin: User, request_id: str
) -> AdminResearchDatasetResponse | None:
    return await decide_dataset(
        db, dataset_id, ResearchDatasetStatus.APPROVED, admin, request_id, note=req.note, access_days=req.access_days
    )


async def list_researchers(db: AsyncSession) -> list[ResearcherResponse]:
    users = await db.scalars(
        select(User).where(User.roles.any(Role.code == RoleCode.RESEARCHER)).order_by(User.full_name).limit(200)
    )
    return [ResearcherResponse(id=user.id, email=user.email, full_name=user.full_name) for user in users]


async def add_researcher(db: AsyncSession, email: str, admin: User, request_id: str) -> ResearcherResponse:
    user = await db.scalar(select(User).where(User.email == normalize_email(email), User.status == AccountStatus.ACTIVE))
    if not user:
        raise APIError(404, "RESEARCHER_NOT_ELIGIBLE", "No active account uses this email")
    if all(role.code != RoleCode.RESEARCHER for role in user.roles):
        user.roles.append((await ensure_roles(db))[RoleCode.RESEARCHER])
        await audit(db, request_id, "research.researcher_added", "user", user.id, actor_id=admin.id)
    await db.commit()
    return ResearcherResponse(id=user.id, email=user.email, full_name=user.full_name)


async def remove_researcher(db: AsyncSession, user_id: UUID, admin: User, request_id: str) -> bool:
    user = await db.scalar(select(User).where(User.id == user_id))
    if not user or all(role.code != RoleCode.RESEARCHER for role in user.roles):
        return False
    user.roles = [role for role in user.roles if role.code != RoleCode.RESEARCHER]
    await audit(db, request_id, "research.researcher_removed", "user", user.id, actor_id=admin.id)
    await db.commit()
    return True
