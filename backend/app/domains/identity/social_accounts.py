"""Sign-ins with another account that are under way, and the accounts that are linked to a member."""

import json
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.config import Settings
from app.core.security import decrypt_secret, encrypt_secret, random_token, token_hash
from app.domains.identity.models import Session, SocialLoginAttempt, User, UserIdentity
from app.domains.identity.service import audit, now_utc, queue_email
from app.domains.identity.social import NAMES, ExternalPerson, Provider, authorize_url

AT_PROVIDER = timedelta(minutes=10)
FILLING_IN = timedelta(minutes=30)


def pack(values: dict, settings: Settings) -> str:
    return encrypt_secret(json.dumps(values), settings.secret_key)


def unpack(attempt: SocialLoginAttempt, settings: Settings) -> dict:
    return json.loads(decrypt_secret(attempt.data_encrypted, settings.secret_key))


async def begin(db: AsyncSession, provider: Provider, settings: Settings, user: User | None = None) -> tuple[str, str]:
    """Where to send the browser, and the secret that shows later that it is the same browser."""
    state, browser, nonce, verifier = (random_token() for _ in range(4))
    now = now_utc()
    db.add(SocialLoginAttempt(
        provider=provider.code, user_id=user.id if user else None,
        state_hash=token_hash(state, settings.secret_key), browser_hash=token_hash(browser, settings.secret_key),
        data_encrypted=pack({"nonce": nonce, "verifier": verifier}, settings), created_at=now, expires_at=now + AT_PROVIDER,
    ))
    return authorize_url(provider, state, nonce, verifier, settings), browser


async def take(db: AsyncSession, provider: str, state: str, browser: str, settings: Settings) -> SocialLoginAttempt | None:
    """The attempt that comes back from the provider. Works once, also for two requests at the same moment."""
    now = now_utc()
    attempt_id = await db.scalar(
        update(SocialLoginAttempt).where(
            SocialLoginAttempt.provider == provider,
            SocialLoginAttempt.state_hash == token_hash(state, settings.secret_key),
            SocialLoginAttempt.browser_hash == token_hash(browser, settings.secret_key),
            SocialLoginAttempt.returned_at.is_(None), SocialLoginAttempt.expires_at > now,
        ).values(returned_at=now).returning(SocialLoginAttempt.id).execution_options(synchronize_session=False)
    )
    attempt = await db.get(SocialLoginAttempt, attempt_id) if attempt_id else None
    await db.commit()
    return attempt


def keep_person(attempt: SocialLoginAttempt, person: ExternalPerson, settings: Settings) -> None:
    """Nobody has this account yet: remember who it is while they fill in the rest."""
    attempt.data_encrypted = pack({
        "subject": person.subject, "name": person.name, "email": person.email, "email_verified": person.email_verified,
    }, settings)
    attempt.expires_at = now_utc() + FILLING_IN


async def waiting(db: AsyncSession, browser: str | None, settings: Settings) -> tuple[SocialLoginAttempt, ExternalPerson]:
    attempt = await db.scalar(select(SocialLoginAttempt).where(
        SocialLoginAttempt.browser_hash == token_hash(browser, settings.secret_key), SocialLoginAttempt.user_id.is_(None),
        SocialLoginAttempt.returned_at.is_not(None), SocialLoginAttempt.expires_at > now_utc(),
    ).with_for_update()) if browser else None
    values = unpack(attempt, settings) if attempt else {}
    if "subject" not in values:
        raise APIError(410, "SOCIAL_EXPIRED", "Start again with the button of the provider")
    return attempt, ExternalPerson(**values)


async def forget_expired(db: AsyncSession, now: datetime) -> None:
    """The name and address of somebody who left half way do not stay behind."""
    await db.execute(delete(SocialLoginAttempt).where(SocialLoginAttempt.expires_at <= now))
    await db.commit()


async def identities_of(db: AsyncSession, user: User) -> list[UserIdentity]:
    return list(await db.scalars(select(UserIdentity).where(UserIdentity.user_id == user.id).order_by(UserIdentity.linked_at)))


async def names_of(db: AsyncSession, user: User) -> list[str]:
    return [NAMES.get(identity.provider, identity.provider) for identity in await identities_of(db, user)]


async def link(
    db: AsyncSession, user: User, provider: str, subject: str, request_id: str, settings: Settings, *, tell: bool = True,
) -> None:
    """Raises 409 when the account belongs to another member, or this member has another one of the same provider."""
    now = now_utc()
    try:
        async with db.begin_nested():
            db.add(UserIdentity(user_id=user.id, provider=provider, subject=subject, linked_at=now, last_used_at=now))
    except IntegrityError:
        same = await db.scalar(select(UserIdentity).where(
            UserIdentity.user_id == user.id, UserIdentity.provider == provider, UserIdentity.subject == subject,
        ))
        if same:
            return
        raise APIError(409, "SOCIAL_IN_USE", "This account is linked already") from None
    if tell:
        await queue_email(db, user.email, "sign_in_method_added", {"provider": NAMES[provider]}, settings)
        await audit(db, request_id, "identity.sign_in_method_added", "user", user.id, actor_id=user.id, detail={"method": provider})


async def unlink(
    db: AsyncSession, user: User, provider: str, request_id: str, settings: Settings, *,
    keep: Session | None = None, admin: User | None = None, reason: str | None = None,
) -> None:
    """Also ends the sessions, because somebody else may have come in with that account."""
    removed = await db.scalar(
        delete(UserIdentity).where(UserIdentity.user_id == user.id, UserIdentity.provider == provider).returning(UserIdentity.id)
    )
    if removed is None:
        raise APIError(404, "SOCIAL_NOT_LINKED", "This provider is not linked")
    others = [Session.user_id == user.id, Session.revoked_at.is_(None)] + ([Session.id != keep.id] if keep else [])
    await db.execute(update(Session).where(*others).values(revoked_at=now_utc()))
    await queue_email(db, user.email, "sign_in_method_removed", {"provider": NAMES.get(provider, provider)}, settings)
    await audit(
        db, request_id, "admin.sign_in_method_removed" if admin else "identity.sign_in_method_removed", "user", user.id,
        actor_id=(admin or user).id, detail={"method": provider, **({"reason": reason} if reason else {})},
    )
