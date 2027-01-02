"""Talks to the providers whose accounts people can sign in with (OpenID Connect, authorization code with PKCE).

Only the server talks to a provider. Its tokens are read once and never stored.
"""

import base64
import hashlib
import hmac
import logging
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx
import jwt

from app.core.config import Settings

logger = logging.getLogger("durisense-social")

# Also of providers that are switched off: accounts can still be linked to them.
NAMES = {"simulated": "บัญชีจำลอง", "google": "Google", "line": "LINE", "facebook": "Facebook"}

# This API itself plays the provider for tests, see simulated_provider.py.
SIMULATED_ISSUER = "https://simulated.invalid"
SIMULATED_CLIENT = "durisense"
SIMULATED_SECRET = "not-a-secret"
SIMULATED_PATH = "/api/v1/simulated-provider"


class SocialError(Exception):
    """The provider did not give a proof of who this is."""


@dataclass(frozen=True)
class Provider:
    code: str
    issuers: tuple[str, ...]
    authorize_url: str
    token_url: str
    keys_url: str
    client_id: str
    client_secret: str
    scope: str = "openid profile email"
    # How it may sign its tokens. HS256 is done with our secret, the others with the keys at keys_url.
    algorithms: tuple[str, ...] = ("RS256",)
    # What this provider alone wants to be asked with.
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return NAMES[self.code]


@dataclass(frozen=True)
class ExternalPerson:
    subject: str
    name: str
    email: str | None
    email_verified: bool


def active_providers(settings: Settings) -> dict[str, Provider]:
    providers = []
    if settings.social_simulated:
        inside = f"http://127.0.0.1:8000{SIMULATED_PATH}"
        providers.append(Provider(
            "simulated", (SIMULATED_ISSUER,), f"{settings.public_app_url.rstrip('/')}{SIMULATED_PATH}/authorize",
            f"{inside}/token", f"{inside}/keys", SIMULATED_CLIENT, SIMULATED_SECRET,
        ))
    if settings.line_channel_id and settings.line_channel_secret:
        providers.append(Provider(
            "line", ("https://access.line.me",), "https://access.line.me/oauth2/v2.1/authorize",
            "https://api.line.me/oauth2/v2.1/token", "https://api.line.me/oauth2/v2.1/certs",
            settings.line_channel_id, settings.line_channel_secret,
            # No "email": LINE does not say whether it was confirmed, so people have to confirm one with DuriSense anyway,
            # and it would need a permission that LINE gives on request only.
            scope="openid profile",
            # Its guide says HS256 for web pages, its discovery document says ES256.
            algorithms=("HS256", "ES256"),
        ))
    if settings.google_client_id and settings.google_client_secret:
        providers.append(Provider(
            # Google's documents allow both ways of writing its name.
            "google", ("https://accounts.google.com", "accounts.google.com"), "https://accounts.google.com/o/oauth2/v2/auth",
            "https://oauth2.googleapis.com/token", "https://www.googleapis.com/oauth2/v3/certs",
            settings.google_client_id, settings.google_client_secret,
            # Several people may share a phone: never go on with the last account without asking.
            extra={"prompt": "select_account"},
        ))
    return {provider.code: provider for provider in providers}


def callback_url(provider: str, settings: Settings) -> str:
    return f"{settings.public_app_url.rstrip('/')}/api/v1/auth/social/{provider}/callback"


def challenge_of(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def authorize_url(provider: Provider, state: str, nonce: str, verifier: str, settings: Settings) -> str:
    return f"{provider.authorize_url}?" + urlencode({
        "response_type": "code", "client_id": provider.client_id, "redirect_uri": callback_url(provider.code, settings),
        "scope": provider.scope, "state": state, "nonce": nonce,
        "code_challenge": challenge_of(verifier), "code_challenge_method": "S256", **provider.extra,
    })


def http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10)


async def fetch_person(provider: Provider, code: str, nonce: str, verifier: str, settings: Settings) -> ExternalPerson:
    try:
        async with http_client() as http:
            answer = await http.post(provider.token_url, data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": callback_url(provider.code, settings),
                "client_id": provider.client_id, "client_secret": provider.client_secret, "code_verifier": verifier,
            })
            answer.raise_for_status()
            token = answer.json()["id_token"]
            header = jwt.get_unverified_header(token)
            if header["alg"] not in provider.algorithms:
                raise SocialError("algorithm")
            if header["alg"] == "HS256":
                key = provider.client_secret
            else:
                keys = await http.get(provider.keys_url)
                keys.raise_for_status()
                key = jwt.PyJWKSet.from_dict(keys.json())[header["kid"]]
        claims = jwt.decode(
            token, key, algorithms=[header["alg"]], audience=provider.client_id, issuer=provider.issuers, leeway=60,
            options={"require": ["exp", "iat", "iss", "aud", "sub"], "strict_aud": True},
        )
        if not hmac.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
            raise SocialError("nonce")
        subject = claims["sub"]
        if not isinstance(subject, str) or not 0 < len(subject) <= 255:
            raise SocialError("subject")
    except (httpx.HTTPError, httpx.InvalidURL, jwt.PyJWTError, KeyError, TypeError, ValueError, AttributeError, SocialError) as error:
        # The kind of error only: its text may contain what the provider sent.
        logger.warning("Sign-in with %s failed: %s", provider.code, type(error).__name__)
        raise SocialError from error
    email = claims.get("email")
    return ExternalPerson(
        subject=subject, name=str(claims.get("name") or "").strip()[:200],
        email=email if isinstance(email, str) and email else None,
        # Anything but a clear yes means that people have to confirm the address with DuriSense.
        email_verified=claims.get("email_verified") is True,
    )
