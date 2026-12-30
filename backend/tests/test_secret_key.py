"""What is different on a server: its own secret key, and a name that it may share with other web sites."""
from pydantic import ValidationError
import pyotp
import pytest

from app.cli import change_secret_key
from app.core.config import Settings, get_settings
from app.core.security import encrypt_secret, hash_password
from app.db.session import SessionLocal
from app.domains.identity.models import AccountStatus, ActivationMethod, RoleCode, User
from app.domains.identity.service import ensure_roles
from app.main import app
from tests.test_auth import login

OLD_KEY = "the-key-of-the-computer-at-home-0123456789"


async def add_admin(secret: str) -> None:
    async with SessionLocal() as db:
        roles = await ensure_roles(db)
        db.add(User(
            email="admin@example.com", full_name="Admin", password_hash=hash_password("AdminStrong123"),
            status=AccountStatus.ACTIVE, activation_method=ActivationMethod.ADMIN_APPROVAL,
            mfa_secret=encrypt_secret(secret, OLD_KEY), roles=[roles[RoleCode.ADMIN]],
        ))
        await db.commit()


async def test_codes_work_again_after_the_key_was_changed(client):
    secret = pyotp.random_base32()
    await add_admin(secret)
    await change_secret_key(OLD_KEY)
    signed_in = await login(client, "admin@example.com", "AdminStrong123", pyotp.TOTP(secret).now())
    assert signed_in.status_code == 200

    # Sessions of the old installation end, also when the command is only repeated with the new key.
    await change_secret_key(get_settings().secret_key)
    assert (await client.get("/api/v1/auth/session")).status_code == 401


async def test_a_wrong_old_key_changes_nothing(client):
    secret = pyotp.random_base32()
    await add_admin(secret)
    with pytest.raises(SystemExit, match="Nothing was changed"):
        await change_secret_key("some-other-key-that-was-never-in-use-at-all")
    await change_secret_key(OLD_KEY)
    assert (await login(client, "admin@example.com", "AdminStrong123", pyotp.TOTP(secret).now())).status_code == 200


@pytest.mark.parametrize("key", [
    "development-only-secret-change-before-production", "replace-with-at-least-32-random-characters",
])
def test_production_refuses_the_keys_that_are_public(key):
    with pytest.raises(ValidationError, match="unique secret key"):
        Settings(environment="production", secret_key=key, expose_dev_tokens=False, _env_file=None)


async def test_cookies_stay_under_the_path_of_the_web_page(client):
    async with SessionLocal() as db:
        db.add(User(
            email="farmer@example.com", full_name="Farmer", password_hash=hash_password("FarmerStrong123"),
            status=AccountStatus.ACTIVE, activation_method=ActivationMethod.ADMIN_APPROVAL,
        ))
        await db.commit()

    async def paths(url: str) -> set[str]:
        settings = get_settings().model_copy(update={"public_app_url": url})
        app.dependency_overrides[get_settings] = lambda: settings
        try:
            answer = await login(client, "farmer@example.com", "FarmerStrong123")
        finally:
            del app.dependency_overrides[get_settings]
        assert answer.status_code == 200
        return {part for cookie in answer.headers.get_list("set-cookie") for part in cookie.split("; ") if part.startswith("Path=")}

    assert await paths("https://farm.example.com") == {"Path=/"}
    assert await paths("https://farm.example.com/durisense") == {"Path=/durisense"}
