"""Signing up and in with the account of a provider, and linking such accounts to a member.

The provider sends the browser back with a plain link, so whatever goes wrong there must end on a page of the web site.
"""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import check_password, client_ip, open_session, set_auth_cookies
from app.api.dependencies import AuthContext, csrf_protected, current_auth
from app.api.errors import APIError
from app.core.config import Settings, get_settings
from app.core.security import normalize_email
from app.db.session import get_db
from app.domains.identity import social_accounts as accounts
from app.domains.identity.models import AccountStatus, ActivationMethod, SocialLoginAttempt, User, UserIdentity
from app.domains.identity.registration import add_farmer, check_terms, send_verification
from app.domains.identity.schemas import (
    AuthResponse,
    CurrentPasswordRequest,
    GenericResponse,
    LinkExistingRequest,
    LinkedProvider,
    ProviderInfo,
    RedirectTo,
    RegistrationResponse,
    SignInMethods,
    SignInOptions,
    SocialPending,
    SocialSignUpRequest,
)
from app.domains.identity.service import change_status, check_throttle, now_utc, queue_email, record_login, serialize_user
from app.domains.identity.social import NAMES, ExternalPerson, Provider, SocialError, active_providers, fetch_person
from app.domains.privacy.service import confirm_password
from app.domains.registry.access import is_admin

router = APIRouter(prefix="/auth", tags=["Authentication"])

BROWSER_COOKIE = "durisense_social"


def page(path: str, settings: Settings) -> RedirectResponse:
    """Only to pages of this web site: the address never comes from the request."""
    return RedirectResponse(settings.public_app_url.rstrip("/") + path, status_code=303, headers={"Cache-Control": "no-store"})


def remember_browser(response: Response, browser: str, settings: Settings) -> None:
    response.set_cookie(
        BROWSER_COOKIE, browser, httponly=True, secure=settings.cookie_secure, samesite="lax",
        max_age=int((accounts.AT_PROVIDER + accounts.FILLING_IN).total_seconds()), path=settings.cookie_path,
    )


def forget_browser(response: Response, settings: Settings) -> None:
    response.delete_cookie(BROWSER_COOKIE, path=settings.cookie_path)


def info(code: str) -> ProviderInfo:
    return ProviderInfo(code=code, name=NAMES.get(code, code))


def provider_or_404(code: str, settings: Settings) -> Provider:
    if (provider := active_providers(settings).get(code)) is None:
        raise APIError(404, "SOCIAL_UNAVAILABLE", "This way to sign in is not available")
    return provider


def refuse_admin(user: User) -> None:
    if is_admin(user):
        raise APIError(403, "SOCIAL_ADMIN_FORBIDDEN", "Administrators sign in with their password and a 6-digit code only")


@router.get("/options", response_model=SignInOptions)
async def sign_in_options(settings: Settings = Depends(get_settings)):
    return SignInOptions(providers=[info(code) for code in active_providers(settings)], contact_email=settings.contact_email or None)


# ---------- To the provider and back ----------

@router.get("/social/{provider}/start")
async def start(provider: str, request: Request, db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings)):
    if (known := active_providers(settings).get(provider)) is None:
        return page("/login?state=social-failed", settings)
    allowed = await check_throttle(db, "social_start", client_ip(request), 30, 15, settings)
    if not allowed:
        return page("/login?state=rate-limited", settings)
    url, browser = await accounts.begin(db, known, settings)
    await db.commit()
    response = RedirectResponse(url, status_code=303, headers={"Cache-Control": "no-store"})
    remember_browser(response, browser, settings)
    return response


@router.get("/social/{provider}/callback")
async def callback(
    provider: str, request: Request, state: str = "", code: str = "", error: str = "",
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    known = active_providers(settings).get(provider)
    browser = request.cookies.get(BROWSER_COOKIE, "")
    attempt = await accounts.take(db, provider, state, browser, settings) if known and state and browser else None
    if attempt is None:
        return page("/login?state=social-failed", settings)
    linking = attempt.user_id is not None

    async def stop(outcome: str) -> RedirectResponse:
        await db.delete(attempt)
        await db.commit()
        response = page(f"/profile?social={outcome}" if linking else f"/login?state=social-{outcome}", settings)
        forget_browser(response, settings)
        return response

    if error or not code:
        return await stop("cancelled" if error.lower() == "access_denied" else "failed")
    try:
        person = await fetch_person(known, code, **accounts.unpack(attempt, settings), settings=settings)
    except SocialError:
        return await stop("failed")
    if linking:
        return await stop(await finish_link(db, request, attempt, person, settings))

    identity = await db.scalar(select(UserIdentity).where(UserIdentity.provider == provider, UserIdentity.subject == person.subject))
    if identity is None:
        accounts.keep_person(attempt, person, settings)
        await db.commit()
        return page("/register/complete", settings)

    user = await db.scalar(select(User).where(User.id == identity.user_id))
    refused = "ADMIN_SOCIAL" if is_admin(user) else user.status.value if user.status != AccountStatus.ACTIVE else None
    if refused:
        await record_login(db, user, user.email, False, refused, client_ip(request), settings)
        return await stop({"ADMIN_SOCIAL": "admin", "SUSPENDED": "suspended"}.get(refused, "pending"))
    identity.last_used_at = now_utc()
    await db.delete(attempt)
    session_token, csrf_token = await open_session(db, user, request, settings, method=provider)
    await db.commit()
    # The sign-in page sees the session and opens the right first page for this member.
    response = page("/login", settings)
    set_auth_cookies(response, session_token, csrf_token, settings)
    forget_browser(response, settings)
    return response


async def finish_link(
    db: AsyncSession, request: Request, attempt: SocialLoginAttempt, person: ExternalPerson, settings: Settings,
) -> str:
    """Whoever asked for it must still be the one who is signed in here."""
    try:
        auth = await current_auth(request, db, settings)
        if auth.user.id != attempt.user_id:
            return "failed"
        refuse_admin(auth.user)
        await accounts.link(db, auth.user, attempt.provider, person.subject, request.state.request_id, settings)
    except APIError as problem:
        return "taken" if problem.code == "SOCIAL_IN_USE" else "failed"
    return "linked"


# ---------- Somebody the system does not know yet ----------

async def known_person(
    request: Request, db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
) -> tuple[SocialLoginAttempt, ExternalPerson]:
    origin = request.headers.get("Origin")
    if origin and origin not in settings.allowed_origins:
        raise APIError(403, "ORIGIN_REJECTED", "Request origin is not allowed")
    attempt, person = await accounts.waiting(db, request.cookies.get(BROWSER_COOKIE), settings)
    provider_or_404(attempt.provider, settings)
    return attempt, person


@router.get("/social/pending", response_model=SocialPending)
async def read_pending(found=Depends(known_person), db: AsyncSession = Depends(get_db)):
    attempt, person = found
    # Only the owner of an address learns that it has an account here.
    exists = person.email_verified and person.email and await db.scalar(select(User.id).where(User.email == normalize_email(person.email)))
    return SocialPending(
        provider=info(attempt.provider), full_name=person.name, email=person.email, email_verified=person.email_verified,
        account_exists=bool(exists),
    )


@router.post("/social/complete", response_model=RegistrationResponse, status_code=201)
async def complete(
    payload: SocialSignUpRequest, request: Request, response: Response, found=Depends(known_person),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    attempt, person = found
    check_terms(payload.terms_version)
    email = normalize_email(str(payload.email))
    if not await check_throttle(db, "register", f"{email}:{client_ip(request)}", 3, 60, settings):
        raise APIError(429, "RATE_LIMITED", "Too many registration attempts")
    verified = person.email_verified and person.email is not None and normalize_email(person.email) == email
    try:
        user = await add_farmer(
            db, request.state.request_id, email=email, full_name=payload.full_name, phone=payload.phone,
            farm_name=payload.farm_name, password_hash=None, method=attempt.provider,
        )
        await accounts.link(db, user, attempt.provider, person.subject, request.state.request_id, settings, tell=False)
    except (IntegrityError, APIError):
        # The address has an account, or this person finished the same form in another tab.
        await db.rollback()
        raise APIError(409, "REGISTRATION_UNAVAILABLE", "Registration cannot be completed with these details") from None
    await db.delete(attempt)
    if not verified:
        token = await send_verification(db, user, settings, NAMES[attempt.provider])
        await db.commit()
        forget_browser(response, settings)
        return RegistrationResponse(
            status=user.status, message="Registration received", verification_token=token if settings.expose_dev_tokens else None,
        )
    user.email_verified_at = now_utc()
    await change_status(db, user, AccountStatus.ACTIVE, user.id, "email verified by the provider", ActivationMethod.SOCIAL_LOGIN)
    await queue_email(db, user.email, "account_activated", {"method": ActivationMethod.SOCIAL_LOGIN.value}, settings)
    session_token, csrf_token = await open_session(db, user, request, settings, method=attempt.provider)
    await db.commit()
    set_auth_cookies(response, session_token, csrf_token, settings)
    forget_browser(response, settings)
    return RegistrationResponse(status=user.status, message="Registration completed")


@router.post("/social/link-existing", response_model=AuthResponse)
async def link_existing(
    payload: LinkExistingRequest, request: Request, response: Response, found=Depends(known_person),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    """For somebody who has an account already: the password shows that it is theirs."""
    attempt, person = found
    attempt_id, provider = attempt.id, attempt.provider
    user = await check_password(db, normalize_email(str(payload.email)), payload.password, client_ip(request), settings)
    refuse_admin(user)
    await accounts.link(db, user, provider, person.subject, request.state.request_id, settings)
    if attempt := await db.get(SocialLoginAttempt, attempt_id):
        await db.delete(attempt)
    session_token, csrf_token = await open_session(db, user, request, settings, method=provider)
    await db.commit()
    await db.refresh(user)
    set_auth_cookies(response, session_token, csrf_token, settings)
    forget_browser(response, settings)
    return AuthResponse(user=serialize_user(user), csrf_token=csrf_token)


# ---------- The ways a member signs in ----------

@router.get("/sign-in-methods", response_model=SignInMethods)
async def read_methods(
    auth: AuthContext = Depends(current_auth), db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    linked = await accounts.identities_of(db, auth.user)
    taken = {identity.provider for identity in linked}
    return SignInMethods(
        has_password=bool(auth.user.password_hash),
        linked=[
            LinkedProvider(**info(item.provider).model_dump(), linked_at=item.linked_at, last_used_at=item.last_used_at) for item in linked
        ],
        available=[] if is_admin(auth.user) else [info(code) for code in active_providers(settings) if code not in taken],
    )


@router.post("/social/{provider}/link", response_model=RedirectTo)
async def link_provider(
    provider: str, payload: CurrentPasswordRequest, response: Response, auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    refuse_admin(auth.user)
    known = provider_or_404(provider, settings)
    await confirm_password(db, auth.user, payload.password, settings)
    url, browser = await accounts.begin(db, known, settings, auth.user)
    await db.commit()
    remember_browser(response, browser, settings)
    return RedirectTo(url=url)


@router.post("/social/{provider}/unlink", response_model=GenericResponse)
async def unlink_provider(
    provider: str, payload: CurrentPasswordRequest, request: Request, auth: AuthContext = Depends(csrf_protected),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
):
    # Asking for the password also makes sure that there is a way left to sign in.
    await confirm_password(db, auth.user, payload.password, settings)
    await accounts.unlink(db, auth.user, provider, request.state.request_id, settings, keep=auth.session)
    await db.commit()
    return GenericResponse(message="Provider unlinked")
