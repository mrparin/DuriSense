"""Signing up and in with the account of a provider. The simulated provider speaks the real protocol."""

import json
import logging
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from httpx import ASGITransport, AsyncClient, MockTransport, Request, Response
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update

from app.core.config import Settings, get_settings
from app.core.logs import HideSignInCodes
from app.db.session import SessionLocal
from app.domains.identity import simulated_provider, social
from app.domains.identity.models import (
    AccountStatus,
    AuditLog,
    EmailOutbox,
    LoginHistory,
    RequestThrottle,
    SocialLoginAttempt,
    TermsAcceptance,
    User,
    UserIdentity,
)
from app.domains.identity.registration import TERMS_VERSION
from app.domains.identity.service import now_utc
from app.domains.identity.social_accounts import forget_expired
from app.main import app
from app.services.email_delivery import deliver_pending_emails

from .test_auth import REGISTRATION, login, register_and_activate
from .test_research import ADMIN, OWNER, as_user, set_up

AUTH = "/api/v1/auth"
SOCIAL = f"{AUTH}/social"
SIGN_UP = {
    "full_name": "สมชาย ใจดี", "farm_name": "สวนสมชาย", "email": "somchai@example.com", "accept_terms": True, "terms_version": TERMS_VERSION,
}
PASSWORD = {"password": "StrongPass123"}


@pytest.fixture(autouse=True)
def provider_inside(monkeypatch):
    """The API calls the provider without a network."""
    monkeypatch.setattr(social, "http_client", lambda: AsyncClient(transport=ASGITransport(app=app)))


def local(address: str) -> str:
    parts = urlsplit(address)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path


async def approve(client, address: str, **person) -> str:
    """Answers at the page of the provider. Gives the address that the browser is sent back to."""
    asked = {name: value for name, [value] in parse_qs(urlsplit(address).query).items()}
    answer = await client.get(f"{social.SIMULATED_PATH}/approve", params={
        **{name: asked[name] for name in ("state", "nonce", "code_challenge")}, "subject": "person-1", "name": "สมชาย ใจดี",
        "email": "somchai@example.com", "email_verified": "true", "answer": "yes", **person,
    })
    assert answer.status_code == 303, answer.text
    return local(answer.headers["location"])


async def begin(client) -> str:
    started = await client.get(f"{SOCIAL}/simulated/start")
    assert started.status_code == 303
    return started.headers["location"]


async def visit(client, **person) -> str:
    """From the button to the page of the web site where it ends."""
    back = await client.get(await approve(client, await begin(client), **person))
    assert (back.status_code, back.headers["cache-control"]) == (303, "no-store")
    return local(back.headers["location"])


async def sign_up(client, **changes):
    assert await visit(client, **{key: value for key, value in changes.items() if key in ("subject", "email", "email_verified")}) == "/register/complete"
    return await client.post(f"{SOCIAL}/complete", json=SIGN_UP | {key: value for key, value in changes.items() if key in SIGN_UP and value})


def csrf(client) -> dict:
    return {"X-CSRF-Token": client.cookies["durisense_csrf"]}


async def count(model) -> int:
    async with SessionLocal() as db:
        return await db.scalar(select(func.count()).select_from(model))


async def test_sign_up_and_come_back(client):
    options = (await client.get(f"{AUTH}/options")).json()
    assert options == {"providers": [{"code": "simulated", "name": "บัญชีจำลอง"}], "contact_email": None}
    address = await begin(client)
    asked = parse_qs(urlsplit(address).query)
    assert (asked["code_challenge_method"], asked["scope"]) == (["S256"], ["openid profile email"])
    page = await client.get(local(address))
    assert page.status_code == 200 and asked["state"][0] in page.text
    assert await visit(client) == "/register/complete"
    # Nothing exists yet for somebody who leaves here.
    assert (await count(User), await count(UserIdentity)) == (0, 0)
    waiting = (await client.get(f"{SOCIAL}/pending")).json()
    assert waiting == {
        "provider": {"code": "simulated", "name": "บัญชีจำลอง"}, "full_name": "สมชาย ใจดี", "email": "somchai@example.com",
        "email_verified": True, "account_exists": False,
    }
    for refused in ({"accept_terms": False}, {"farm_name": ""}, {"email": "nothing"}):
        assert (await client.post(f"{SOCIAL}/complete", json=SIGN_UP | refused)).status_code == 422
    old = await client.post(f"{SOCIAL}/complete", json=SIGN_UP | {"terms_version": "2020-01"})
    assert (old.status_code, old.json()["code"]) == (409, "TERMS_CHANGED")

    done = await client.post(f"{SOCIAL}/complete", json=SIGN_UP)
    assert (done.status_code, done.json()["status"]) == (201, "ACTIVE"), done.text
    me = (await client.get(f"{AUTH}/session")).json()
    assert (me["email"], me["activation_method"], me["roles"], len(me["tenants"])) == ("somchai@example.com", "SOCIAL_LOGIN", ["FARMER"], 1)
    assert [farm["name"] for farm in (await client.get("/api/v1/farms")).json()] == ["สวนสมชาย"]
    assert await count(SocialLoginAttempt) == 1  # the first one, that never came back
    assert (await client.post(f"{SOCIAL}/complete", json=SIGN_UP)).json()["code"] == "SOCIAL_EXPIRED"
    async with SessionLocal() as db:
        assert [item.version for item in await db.scalars(select(TermsAcceptance))] == [TERMS_VERSION]
        assert (await db.scalar(select(User))).password_hash is None

    client.cookies.clear()
    assert await visit(client, email="", name="") == "/login"  # known by the id, whatever else the provider says
    assert (await client.get(f"{AUTH}/session")).json()["id"] == me["id"]
    assert "durisense_social" not in client.cookies
    async with SessionLocal() as db:
        assert [entry.success for entry in await db.scalars(select(LoginHistory))] == [True, True]
        details = [entry.detail for entry in await db.scalars(select(AuditLog).where(AuditLog.action == "identity.login"))]
        assert details == [{"method": "simulated"}] * 2


@pytest.mark.parametrize("told", [{"email": ""}, {"email_verified": "false"}, {"email": "other@example.com"}])
async def test_an_address_that_the_provider_did_not_confirm(client, told):
    done = await sign_up(client, **told) if told.get("email") != "other@example.com" else None
    if done is None:  # confirmed by the provider, but the member types another one
        await visit(client, **told)
        done = await client.post(f"{SOCIAL}/complete", json=SIGN_UP)
    assert (done.status_code, done.json()["status"]) == (201, "PENDING_VERIFICATION"), done.text
    assert "durisense_session" not in client.cookies
    assert await visit(client, **told) == "/login?state=social-pending"
    sent = []
    await deliver_pending_emails(get_settings(), sender=lambda to, subject, body, _: sent.append((to, body)))
    assert sent[0][0] == "somchai@example.com" and "บัญชีจำลอง" in sent[0][1] and "อย่ากดลิงก์นี้" in sent[0][1]
    again = await client.post(f"{AUTH}/resend-verification", json={"email": "somchai@example.com"})
    assert (await client.post(f"{AUTH}/verify-email", json={"token": again.json()["development_token"]})).status_code == 200
    assert await visit(client, **told) == "/login"
    assert (await client.get(f"{AUTH}/session")).status_code == 200


async def test_an_address_that_has_an_account(client):
    await register_and_activate(client, REGISTRATION | {"email": "somchai@example.com"})
    # Somebody else may have put this address at the provider: nothing is told, nothing is joined.
    await visit(client, email_verified="false")
    assert (await client.get(f"{SOCIAL}/pending")).json()["account_exists"] is False
    await visit(client)
    assert (await client.get(f"{SOCIAL}/pending")).json()["account_exists"] is True
    refused = await client.post(f"{SOCIAL}/complete", json=SIGN_UP)
    assert (refused.status_code, refused.json()["code"]) == (409, "REGISTRATION_UNAVAILABLE")
    assert (await count(User), await count(UserIdentity)) == (1, 0)
    assert "durisense_session" not in client.cookies

    existing = {"email": "Somchai@example.com", "password": "wrong"}
    assert (await client.post(f"{SOCIAL}/link-existing", json=existing)).json()["code"] == "INVALID_CREDENTIALS"
    foreign = await client.post(f"{SOCIAL}/link-existing", json=existing | PASSWORD, headers={"Origin": "https://elsewhere.example"})
    assert foreign.json()["code"] == "ORIGIN_REJECTED"
    linked = await client.post(f"{SOCIAL}/link-existing", json=existing | PASSWORD)
    assert (linked.status_code, linked.json()["user"]["email"]) == (200, "somchai@example.com"), linked.text
    assert (await client.get(f"{AUTH}/session")).status_code == 200
    client.cookies.clear()
    assert await visit(client) == "/login"
    assert (await login(client, "somchai@example.com")).status_code == 200  # the password still works
    async with SessionLocal() as db:
        assert await db.scalar(select(EmailOutbox.id).where(EmailOutbox.template == "sign_in_method_added"))


async def test_link_and_unlink_in_the_profile(client):
    await register_and_activate(client)
    await register_and_activate(client, REGISTRATION | {"email": "two@example.com"})
    await login(client)
    methods = (await client.get(f"{AUTH}/sign-in-methods")).json()
    assert methods == {"has_password": True, "linked": [], "available": [{"code": "simulated", "name": "บัญชีจำลอง"}]}
    link = f"{SOCIAL}/simulated/link"
    assert (await client.post(link, json=PASSWORD)).json()["code"] == "CSRF_INVALID"
    assert (await client.post(link, json={"password": "no"}, headers=csrf(client))).json()["code"] == "PASSWORD_INCORRECT"
    assert (await client.post(f"{SOCIAL}/google/link", json=PASSWORD, headers=csrf(client))).json()["code"] == "SOCIAL_UNAVAILABLE"

    async def link_as(**person):
        asked = await client.post(link, json=PASSWORD, headers=csrf(client))
        assert asked.status_code == 200, asked.text
        return local((await client.get(await approve(client, asked.json()["url"], **person))).headers["location"])

    assert await link_as() == "/profile?social=linked"
    assert await link_as() == "/profile?social=linked"  # the same one again is no problem
    assert await link_as(subject="person-2") == "/profile?social=taken"  # one account of each provider
    assert await count(UserIdentity) == 1
    methods = (await client.get(f"{AUTH}/sign-in-methods")).json()
    assert (methods["linked"][0]["code"], methods["available"]) == ("simulated", [])

    await login(client, "two@example.com")
    assert await link_as() == "/profile?social=taken"  # belongs to the first member
    assert await link_as(answer="no") == "/profile?social=cancelled"
    # Somebody else signed in before the browser came back.
    asked = (await client.post(link, json=PASSWORD, headers=csrf(client))).json()["url"]
    await login(client)
    back = await client.get(await approve(client, asked, subject="person-3"))
    assert local(back.headers["location"]) == "/profile?social=failed"
    assert await count(UserIdentity) == 1

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as thief:
        assert await visit(thief) == "/login"
        async with SessionLocal() as db:  # the password was asked for more often than people do in an hour
            await db.execute(delete(RequestThrottle).where(RequestThrottle.action == "confirm_password"))
            await db.commit()
        unlink = f"{SOCIAL}/simulated/unlink"
        assert (await client.post(unlink, json={"password": "no"}, headers=csrf(client))).status_code == 403
        assert (await client.post(unlink, json=PASSWORD, headers=csrf(client))).status_code == 200
        assert (await client.post(unlink, json=PASSWORD, headers=csrf(client))).json()["code"] == "SOCIAL_NOT_LINKED"
        assert (await thief.get(f"{AUTH}/session")).status_code == 401
        assert (await client.get(f"{AUTH}/session")).status_code == 200
        assert await visit(thief) == "/register/complete"


async def test_without_a_password(client):
    """No password opens such an account, and the last way to sign in cannot be taken away."""
    await sign_up(client)
    for attempt in ("", "!", "None"):
        assert (await login(client, "somchai@example.com", attempt)).status_code in (401, 422)
    for url in (f"{SOCIAL}/simulated/unlink", "/api/v1/users/me/data-export", "/api/v1/users/me/deletion-request"):
        assert (await client.post(url, json=PASSWORD, headers=csrf(client))).json()["code"] == "PASSWORD_NOT_SET", url
    forgot = await client.post(f"{AUTH}/password/forgot", json={"email": "somchai@example.com"})
    new = {"password": "StrongPass123", "password_confirmation": "StrongPass123", "token": forgot.json()["development_token"]}
    assert (await client.post(f"{AUTH}/password/reset", json=new)).status_code == 200
    sent = []
    await deliver_pending_emails(get_settings(), sender=lambda to, subject, body, _: sent.append(body))
    assert any("ยังเข้าสู่ระบบด้วย บัญชีจำลอง ได้" in body for body in sent)
    assert (await login(client, "somchai@example.com")).status_code == 200
    copy = await client.post("/api/v1/users/me/data-export", json=PASSWORD, headers=csrf(client))
    assert copy.json()["sign_in_providers"][0]["subject"] == "person-1"
    assert copy.json()["accepted_terms"][0]["version"] == TERMS_VERSION
    assert (await client.post(f"{SOCIAL}/simulated/unlink", json=PASSWORD, headers=csrf(client))).status_code == 200


async def test_ways_back_that_are_refused(client):
    failed = "/login?state=social-failed"

    async def ending(address):
        answer = await client.get(address)
        assert answer.status_code == 303 and "durisense_session" not in client.cookies
        return local(answer.headers["location"])

    assert await ending(f"{SOCIAL}/google/start") == failed
    assert await ending(f"{SOCIAL}/simulated/callback") == failed
    address = await approve(client, await begin(client))
    assert await ending(address.replace("state=", "state=x")) == failed
    assert await ending(address.replace("/simulated/", "/google/")) == failed
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as other_browser:
        assert local((await other_browser.get(address)).headers["location"]) == failed
        await begin(other_browser)
        assert local((await other_browser.get(address)).headers["location"]) == failed
    assert await ending(address) == "/register/complete"  # none of that used it up
    assert await ending(address) == failed

    assert await visit(client, answer="no") == "/login?state=social-cancelled"
    assert (await client.get(f"{SOCIAL}/pending")).json()["code"] == "SOCIAL_EXPIRED"
    late = await approve(client, await begin(client))
    async with SessionLocal() as db:
        await db.execute(update(SocialLoginAttempt).values(expires_at=now_utc() - timedelta(seconds=1)))
        await db.commit()
    assert await ending(late) == failed
    async with SessionLocal() as db:
        await forget_expired(db, now_utc())
    assert await count(SocialLoginAttempt) == 0

    wrong_code = await approve(client, await begin(client))
    assert await ending(wrong_code.replace("code=", "code=x")) == failed
    # The code of one sign-in does not fit another one: the verifier is different.
    first = await approve(client, await begin(client))
    second = await approve(client, await begin(client))
    code = parse_qs(urlsplit(first).query)["code"][0]
    state = parse_qs(urlsplit(second).query)["state"][0]
    assert await ending(f"{SOCIAL}/simulated/callback?code={code}&state={state}") == failed
    assert await count(UserIdentity) == 0


STRANGER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize("wrong", [
    {"key": STRANGER}, {"aud": "another-app"}, {"aud": ["durisense", "another-app"]}, {"iss": "https://elsewhere.example"},
    {"exp": now_utc() - timedelta(hours=1)}, {"nonce": "another"}, {"sub": ""}, {"unsigned": True}, {"kid": "unknown"}, {"broken": True},
], ids=lambda wrong: next(iter(wrong)))
async def test_a_token_that_proves_nothing(client, monkeypatch, wrong):
    sign = simulated_provider.sign

    def bad(claims):
        if "broken" in wrong:
            return "not.a.token"
        if "unsigned" in wrong:
            good = jwt.decode(sign(claims), options={"verify_signature": False})
            return jwt.encode(good, None, algorithm="none", headers={"kid": "simulated"})
        if "kid" in wrong:
            good = jwt.decode(sign(claims), options={"verify_signature": False})
            return jwt.encode(good, simulated_provider.private_key, algorithm="RS256", headers={"kid": "unknown"})
        if "key" in wrong:
            return sign(claims, STRANGER)
        return sign(claims | wrong)

    monkeypatch.setattr(simulated_provider, "sign", bad)
    assert await visit(client) == "/login?state=social-failed"
    assert await count(SocialLoginAttempt) == 0


GOOGLE = {"google_client_id": "1-abc.apps.googleusercontent.com", "google_client_secret": "only-for-this-test"}


@pytest.fixture
def google(monkeypatch):
    """Switches Google on. It answers as its documents say, with keys of this test. Gives what it was asked, and what it tells."""
    settings = get_settings()
    for name, value in GOOGLE.items():
        monkeypatch.setattr(settings, name, value)
    asked, claims = [], {}

    async def answer(request: Request) -> Response:
        asked.append(request)
        if str(request.url) == "https://www.googleapis.com/oauth2/v3/certs":
            return Response(200, json=await simulated_provider.keys())
        assert (request.method, str(request.url)) == ("POST", "https://oauth2.googleapis.com/token")
        now = now_utc()
        told = {
            "iss": "https://accounts.google.com", "aud": GOOGLE["google_client_id"], "azp": GOOGLE["google_client_id"], "sub": "1102938",
            "iat": now, "exp": now + timedelta(hours=1), "email": "somchai@example.com", "email_verified": True, "name": "สมชาย ใจดี",
        }
        return Response(200, json={"id_token": simulated_provider.sign(told | claims), "access_token": "not-used", "expires_in": 3599})

    monkeypatch.setattr(social, "http_client", lambda: AsyncClient(transport=MockTransport(answer)))
    return asked, claims


async def visit_google(client, claims) -> str:
    started = await client.get(f"{SOCIAL}/google/start")
    query = {name: value for name, [value] in parse_qs(urlsplit(started.headers["location"]).query).items()}
    claims.setdefault("nonce", query["nonce"])
    back = await client.get(f"{SOCIAL}/google/callback", params={"state": query["state"], "code": "4/abc", "scope": "openid", "prompt": "none"})
    claims.pop("nonce")
    return local(back.headers["location"])


@pytest.mark.parametrize("issuer", ["https://accounts.google.com", "accounts.google.com"])
async def test_google(client, google, issuer):
    asked, claims = google
    claims["iss"] = issuer
    providers = (await client.get(f"{AUTH}/options")).json()["providers"]
    assert {"code": "google", "name": "Google"} in providers
    address = urlsplit((await client.get(f"{SOCIAL}/google/start")).headers["location"])
    assert f"{address.scheme}://{address.netloc}{address.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    query = parse_qs(address.query)
    callback = f"{get_settings().public_app_url}/api/v1/auth/social/google/callback"
    assert (query["client_id"], query["redirect_uri"], query["prompt"]) == ([GOOGLE["google_client_id"]], [callback], ["select_account"])
    assert GOOGLE["google_client_secret"] not in address.query

    assert await visit_google(client, claims) == "/register/complete"
    sent = parse_qs(asked[0].content.decode())
    assert (sent["client_secret"], sent["code"], sent["redirect_uri"]) == ([GOOGLE["google_client_secret"]], ["4/abc"], [callback])
    assert (await client.post(f"{SOCIAL}/complete", json=SIGN_UP)).json()["status"] == "ACTIVE"
    client.cookies.clear()
    claims["email"] = "moved@example.com"  # the id decides, not the address
    assert await visit_google(client, claims) == "/login"
    assert (await client.get(f"{AUTH}/session")).json()["email"] == "somchai@example.com"


@pytest.mark.parametrize(("wrong", "reason"), [
    ({"iss": social.SIMULATED_ISSUER}, "InvalidIssuerError"), ({"aud": "another-app"}, "InvalidAudienceError"), ({"nonce": "another"}, "SocialError"),
], ids=["issuer", "audience", "nonce"])
async def test_google_tokens_for_somebody_else(client, google, caplog, monkeypatch, wrong, reason):
    # The migrations, which run before the tests on PostgreSQL, switch other loggers off.
    monkeypatch.setattr(social.logger, "disabled", False)
    google[1].update(wrong)
    assert await visit_google(client, google[1]) == "/login?state=social-failed"
    assert caplog.messages == [f"Sign-in with google failed: {reason}"]


@pytest.mark.parametrize("missing", GOOGLE)
async def test_google_is_off_until_both_settings_are_filled_in(client, monkeypatch, missing):
    for name, value in GOOGLE.items():
        monkeypatch.setattr(get_settings(), name, "" if name == missing else value)
    assert "google" not in [item["code"] for item in (await client.get(f"{AUTH}/options")).json()["providers"]]
    assert local((await client.get(f"{SOCIAL}/google/start")).headers["location"]) == "/login?state=social-failed"


LINE = {"line_channel_id": "1234567890", "line_channel_secret": "0123456789abcdef0123456789abcdef"}
LINE_KEY = ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def line(monkeypatch):
    """Switches LINE on, as its documents describe it. `way` says how the token is signed; the secret is that of the channel."""
    for name, value in LINE.items():
        monkeypatch.setattr(get_settings(), name, value)
    asked, claims, way = [], {}, {"algorithm": "HS256", "key": LINE["line_channel_secret"]}

    def answer(request: Request) -> Response:
        asked.append(request)
        if str(request.url) == "https://api.line.me/oauth2/v2.1/certs":
            return Response(200, json={"keys": [json.loads(jwt.algorithms.ECAlgorithm.to_jwk(LINE_KEY.public_key())) | {"kid": "line-1", "alg": "ES256"}]})
        assert (request.method, str(request.url)) == ("POST", "https://api.line.me/oauth2/v2.1/token")
        now = now_utc()
        told = {
            "iss": "https://access.line.me", "aud": LINE["line_channel_id"], "sub": "U1234567890abcdef1234567890abcdef", "iat": now,
            "exp": now + timedelta(hours=1), "amr": ["linesso"], "name": "สมชาย", "picture": "https://profile.example/p",
        }
        headers = {} if way["algorithm"] == "HS256" else {"kid": "line-1"}
        return Response(200, json={"id_token": jwt.encode(told | claims, **way, headers=headers), "access_token": "not-used"})

    monkeypatch.setattr(social, "http_client", lambda: AsyncClient(transport=MockTransport(answer)))
    return asked, claims, way


async def visit_line(client, claims, **back) -> str:
    started = await client.get(f"{SOCIAL}/line/start")
    query = {name: value for name, [value] in parse_qs(urlsplit(started.headers["location"]).query).items()}
    claims["nonce"] = query["nonce"]
    answer = await client.get(f"{SOCIAL}/line/callback", params={"state": query["state"], **(back or {"code": "abcd"})})
    return local(answer.headers["location"])


@pytest.mark.parametrize("way", [{}, {"algorithm": "ES256", "key": LINE_KEY}], ids=["HS256", "ES256"])
async def test_line(client, line, way):
    asked, claims, signing = line
    signing.update(way)
    assert {"code": "line", "name": "LINE"} in (await client.get(f"{AUTH}/options")).json()["providers"]
    address = urlsplit((await client.get(f"{SOCIAL}/line/start")).headers["location"])
    assert f"{address.scheme}://{address.netloc}{address.path}" == "https://access.line.me/oauth2/v2.1/authorize"
    query = parse_qs(address.query)
    callback = f"{get_settings().public_app_url}/api/v1/auth/social/line/callback"
    # Asking for the address would fail as long as LINE has not allowed it.
    assert (query["client_id"], query["redirect_uri"], query["scope"]) == ([LINE["line_channel_id"]], [callback], ["openid profile"])
    assert LINE["line_channel_secret"] not in address.query

    assert await visit_line(client, claims) == "/register/complete"
    sent = parse_qs(asked[0].content.decode())
    assert (sent["client_secret"], sent["code"], sent["redirect_uri"]) == ([LINE["line_channel_secret"]], ["abcd"], [callback])
    pending = (await client.get(f"{SOCIAL}/pending")).json()
    assert (pending["full_name"], pending["email"], pending["email_verified"]) == ("สมชาย", None, False)
    # The address is typed, so it has to be confirmed before anybody gets in.
    done = (await client.post(f"{SOCIAL}/complete", json=SIGN_UP)).json()
    assert done["status"] == "PENDING_VERIFICATION"
    assert await visit_line(client, claims) == "/login?state=social-pending"
    assert (await client.post(f"{AUTH}/verify-email", json={"token": done["verification_token"]})).status_code == 200
    assert await visit_line(client, claims) == "/login"
    assert (await client.get(f"{AUTH}/session")).json()["email"] == "somchai@example.com"


async def test_line_says_cancelled_in_capitals(client, line):
    assert await visit_line(client, {}, error="ACCESS_DENIED", error_description="denied") == "/login?state=social-cancelled"
    assert await visit_line(client, {}, error="SERVER_ERROR") == "/login?state=social-failed"


PUBLIC_KEY = LINE_KEY.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo).hex()


@pytest.mark.parametrize(("way", "claims"), [
    ({"key": "another-secret-another-secret-123"}, {}), ({"algorithm": "none", "key": None}, {}),
    ({"key": PUBLIC_KEY}, {}), ({"algorithm": "ES256", "key": ec.generate_private_key(ec.SECP256R1())}, {}),
    ({"algorithm": "RS256", "key": STRANGER}, {}), ({}, {"aud": "9999999999"}), ({}, {"iss": "https://line.example"}),
    ({}, {"exp": now_utc() - timedelta(minutes=5)}),
], ids=["secret", "unsigned", "public key as secret", "key", "other algorithm", "channel", "issuer", "old"])
async def test_line_tokens_that_prove_nothing(client, line, way, claims):
    line[2].update(way)
    line[1].update(claims)
    assert await visit_line(client, line[1]) == "/login?state=social-failed"
    assert await count(UserIdentity) == 0 and "durisense_session" not in client.cookies


@pytest.mark.parametrize("missing", LINE)
async def test_line_is_off_until_both_settings_are_filled_in(client, monkeypatch, missing):
    for name, value in LINE.items():
        monkeypatch.setattr(get_settings(), name, "" if name == missing else value)
    assert "line" not in [item["code"] for item in (await client.get(f"{AUTH}/options")).json()["providers"]]


async def test_suspended_members_and_administrators(client):
    await set_up(client)
    async with SessionLocal() as db:
        for number, address in enumerate((ADMIN, OWNER)):
            user = await db.scalar(select(User).where(User.email == address))
            db.add(UserIdentity(user_id=user.id, provider="simulated", subject=f"person-{number}", linked_at=now_utc(), last_used_at=now_utc()))
        await db.commit()
    client.cookies.clear()
    # An administrator would get past the 6-digit code.
    assert await visit(client, subject="person-0") == "/login?state=social-admin"
    assert "durisense_session" not in client.cookies
    headers = await as_user(client, ADMIN)
    assert (await client.get(f"{AUTH}/sign-in-methods")).json()["available"] == []
    assert (await client.post(f"{SOCIAL}/simulated/link", json=PASSWORD, headers=headers)).json()["code"] == "SOCIAL_ADMIN_FORBIDDEN"
    await visit(client, subject="person-9")
    refused = await client.post(f"{SOCIAL}/link-existing", json={"email": ADMIN, "password": "AdminStrong123"})
    assert (refused.status_code, refused.json()["code"]) == (403, "SOCIAL_ADMIN_FORBIDDEN")

    headers = await as_user(client, ADMIN)
    members = {member["email"]: member for member in (await client.get("/api/v1/admin/users")).json()}
    owner = members[OWNER]
    assert (owner["has_password"], owner["linked"]) == (True, [{"code": "simulated", "name": "บัญชีจำลอง"}])
    remove = f"/api/v1/admin/users/{owner['id']}/sign-in-methods/simulated/remove"
    assert (await client.post(remove, json={}, headers=headers)).status_code == 422
    assert (await client.post(remove, json={"reason": "บัญชีถูกขโมย"}, headers=headers)).status_code == 200
    async with SessionLocal() as db:
        db.add(UserIdentity(user_id=(await db.scalar(select(User.id).where(User.email == OWNER))), provider="simulated", subject="person-1", linked_at=now_utc(), last_used_at=now_utc()))
        await db.commit()
    await client.post(f"/api/v1/admin/users/{owner['id']}/suspend", json={"reason": "ตรวจสอบ"}, headers=headers)
    client.cookies.clear()
    assert await visit(client, subject="person-1") == "/login?state=social-suspended"
    async with SessionLocal() as db:
        reasons = set(await db.scalars(select(LoginHistory.reason).where(LoginHistory.success.is_(False))))
        assert {"ADMIN_SOCIAL", "SUSPENDED"} <= reasons


async def test_deleting_the_account_forgets_the_provider(client):
    await set_up(client)
    headers = await as_user(client, OWNER)
    asked = (await client.post(f"{SOCIAL}/simulated/link", json=PASSWORD, headers=headers)).json()["url"]
    await client.get(await approve(client, asked))
    assert (await client.post("/api/v1/users/me/deletion-request", json=PASSWORD, headers=headers)).status_code == 201
    headers = await as_user(client, ADMIN)
    [waiting] = (await client.get("/api/v1/admin/account-deletions")).json()
    assert (await client.post(f"/api/v1/admin/account-deletions/{waiting['id']}/complete", headers=headers)).status_code == 200
    assert await count(UserIdentity) == 0
    client.cookies.clear()
    assert await visit(client) == "/register/complete"


async def test_terms_of_an_ordinary_registration(client):
    old = await client.post(f"{AUTH}/register", json=REGISTRATION | {"terms_version": "2020-01"})
    assert (old.status_code, old.json()["code"]) == (409, "TERMS_CHANGED")
    await register_and_activate(client)
    async with SessionLocal() as db:
        accepted = (await db.scalars(select(TermsAcceptance))).one()
        user = await db.scalar(select(User).where(User.status == AccountStatus.ACTIVE))
        assert (accepted.user_id, accepted.version) == (user.id, TERMS_VERSION)


def test_never_in_production():
    production = {
        "environment": "production", "secret_key": "x" * 40, "smtp_host": "mail", "smtp_from_email": "a@example.com",
        "mqtt_username": "a", "mqtt_password_file": "a", "mqtt_ca_file": "a", "expose_dev_tokens": False,
    }
    assert Settings(**production, social_simulated=False)
    with pytest.raises(ValidationError, match="simulated"):
        Settings(**production, social_simulated=True)


def test_codes_stay_out_of_the_log():
    def line(path):
        record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4", "GET", path, "1.1", 303), None)
        assert HideSignInCodes().filter(record)
        return record.getMessage()

    assert line("/api/v1/auth/social/google/callback?code=secret&state=secret") == '1.2.3.4 - "GET /api/v1/auth/social/google/callback HTTP/1.1" 303'
    assert "search=a" in line("/api/v1/admin/users?search=a")
