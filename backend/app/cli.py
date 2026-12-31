import argparse
import asyncio
import getpass
import re
from uuid import uuid4

from cryptography.fernet import InvalidToken
import pyotp
from sqlalchemy import delete, select, update

from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, hash_password, normalize_email
from app.db.session import SessionLocal
from app.domains.identity.models import AccountStatus, ActivationMethod, MfaRecoveryCode, OneTimeToken, RoleCode, Session, User
from app.domains.identity.service import audit, ensure_roles, now_utc, queue_email, replace_recovery_codes


async def create_admin(email: str, full_name: str, password: str) -> None:
    settings = get_settings()
    normalized = normalize_email(email)
    async with SessionLocal() as db:
        if await db.scalar(select(User.id).where(User.email == normalized)):
            raise SystemExit("An account with this email already exists")
        roles = await ensure_roles(db)
        secret = pyotp.random_base32()
        admin = User(
            email=normalized,
            full_name=full_name,
            password_hash=hash_password(password),
            status=AccountStatus.ACTIVE,
            email_verified_at=now_utc(),
            admin_approved_at=now_utc(),
            activation_method=ActivationMethod.ADMIN_APPROVAL,
            mfa_secret=encrypt_secret(secret, settings.secret_key),
            roles=[roles[RoleCode.ADMIN]],
        )
        db.add(admin)
        await db.flush()
        recovery_codes = await replace_recovery_codes(db, admin, settings)
        await db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=normalized, issuer_name="DuriSense")
    print(f"Admin created: {normalized}")
    print(f"TOTP secret: {secret}")
    print(f"Provisioning URI: {uri}")
    print("Recovery codes (shown once):")
    print("\n".join(recovery_codes))


async def change_admin_email(old_email: str, new_email: str) -> None:
    """Give an administrator another address. Password, 6-digit codes and recovery codes stay as they are."""
    settings = get_settings()
    old, new = normalize_email(old_email), normalize_email(new_email)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]+", new) or len(new) > 320:
        raise SystemExit("Nothing was changed: the new address is not an e-mail address")
    if settings.admin_email and normalize_email(settings.admin_email) == old:
        # Otherwise the next start would make a second administrator with the old address.
        raise SystemExit("Nothing was changed: first put the new address in DURISENSE_ADMIN_EMAIL, or empty that setting")
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == old).with_for_update(of=User))
        if user is None or not any(role.code == RoleCode.ADMIN for role in user.roles):
            raise SystemExit("Nothing was changed: no administrator has the old address")
        if await db.scalar(select(User.id).where(User.email == new)):
            raise SystemExit("Nothing was changed: an account with the new address already exists")
        now = now_utc()
        user.email = new
        # Links that were sent to the old address must not open the account any more.
        await db.execute(update(OneTimeToken).where(OneTimeToken.user_id == user.id, OneTimeToken.used_at.is_(None)).values(used_at=now))
        await db.execute(update(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None)).values(revoked_at=now))
        await audit(db, f"cli-{uuid4()}", "identity.email_changed", "user", user.id)
        await queue_email(db, new, "email_changed", {}, settings)
        await db.commit()
    print(f"The administrator now signs in as {new}, with the same password and the same 6-digit codes.")
    print("Everyone who used this account has to sign in again. A message is on its way to the new address: check that it arrives.")


async def change_secret_key(old_key: str) -> None:
    """After data was moved to an installation with another DURISENSE_SECRET_KEY.

    Passwords do not depend on the key. Unsent e-mails do; they stay unsent, because the old installation sends them.
    """
    new_key = get_settings().secret_key
    async with SessionLocal() as db:
        users = (await db.scalars(select(User).where(User.mfa_secret.is_not(None)))).all()
        try:
            secrets = [decrypt_secret(user.mfa_secret, old_key) for user in users]
        except InvalidToken:
            raise SystemExit("Nothing was changed: this is not the key that the data was saved with") from None
        for user, secret in zip(users, secrets):
            user.mfa_secret = encrypt_secret(secret, new_key)
        await db.execute(delete(MfaRecoveryCode))
        await db.execute(delete(Session))
        await db.commit()
    print(f"The 6-digit codes of {len(users)} account(s) work with the new key.")
    print("Everyone has to sign in again. Old recovery codes no longer work; make new ones on the security page.")


def main() -> None:
    parser = argparse.ArgumentParser(description="DuriSense administration commands")
    subparsers = parser.add_subparsers(dest="command", required=True)
    command = subparsers.add_parser("create-admin", help="Provision an administrator with MFA")
    command.add_argument("--email", required=True)
    command.add_argument("--name", default="DuriSense Administrator")
    subparsers.add_parser("change-secret-key", help="Take over data from an installation with another secret key")
    command = subparsers.add_parser("change-admin-email", help="Give an administrator another e-mail address")
    command.add_argument("--from", dest="old", required=True)
    command.add_argument("--to", dest="new", required=True)
    args = parser.parse_args()
    if args.command == "change-admin-email":
        asyncio.run(change_admin_email(args.old, args.new))
        return
    if args.command == "change-secret-key":
        asyncio.run(change_secret_key(getpass.getpass("DURISENSE_SECRET_KEY of the old installation: ").strip()))
        return
    password = getpass.getpass("Admin password: ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation or len(password) < 12:
        raise SystemExit("Passwords must match and contain at least 12 characters")
    asyncio.run(create_admin(args.email, args.name, password))


if __name__ == "__main__":
    main()
