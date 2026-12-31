"""A provider for trying out sign-in with another account, without Google or LINE.

It asks nobody for a password: whoever opens it can be anyone. It only runs with DURISENSE_SOCIAL_SIMULATED=true, which
an installation in production refuses. It speaks the same protocol as a real provider, so everything else is tested too.
"""

import base64
from datetime import timedelta
from html import escape
from urllib.parse import parse_qsl, urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.core.config import get_settings
from app.core.security import random_token
from app.domains.identity.service import now_utc
from app.domains.identity.social import (
    SIMULATED_CLIENT,
    SIMULATED_ISSUER,
    SIMULATED_PATH,
    SIMULATED_SECRET,
    callback_url,
    challenge_of,
)

router = APIRouter(prefix=SIMULATED_PATH, include_in_schema=False)
private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
given_codes: dict[str, dict] = {}

PAGE = """<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>บัญชีจำลอง</title><style>body{{font:18px sans-serif;max-width:26rem;margin:2rem auto;padding:0 1rem}}
label{{display:block;margin:1rem 0}}input:not([type=checkbox]){{display:block;width:100%;font:inherit;padding:.5rem;box-sizing:border-box}}
button{{font:inherit;padding:.6rem 1rem;margin-right:.5rem}}</style>
<h1>บัญชีจำลอง</h1><p>หน้านี้ใช้ทดสอบเท่านั้น แทนหน้าของ Google หรือ LINE</p>
<form action="approve">{hidden}
<label>รหัสผู้ใช้ของผู้ให้บริการ<input name="subject" value="person-1" required></label>
<label>ชื่อ<input name="name" value="สมชาย ใจดี"></label>
<label>อีเมล (เว้นว่างได้)<input name="email" type="email" value="somchai@example.com"></label>
<label><input type="checkbox" name="email_verified" value="true" checked> ผู้ให้บริการยืนยันอีเมลแล้ว</label>
<button name="answer" value="yes">อนุญาต</button><button name="answer" value="no" formnovalidate>ยกเลิก</button></form></html>"""


@router.get("/authorize")
async def authorize(
    client_id: str, redirect_uri: str, state: str, nonce: str, code_challenge: str,
    response_type: str = Query(pattern="^code$"), code_challenge_method: str = Query(pattern="^S256$"),
):
    if client_id != SIMULATED_CLIENT or redirect_uri != callback_url("simulated", get_settings()):
        return HTMLResponse("unknown application", status_code=400)
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'
        for name, value in (("state", state), ("nonce", nonce), ("code_challenge", code_challenge))
    )
    return HTMLResponse(PAGE.format(hidden=hidden))


@router.get("/approve")
async def approve(
    state: str, nonce: str, code_challenge: str, subject: str, answer: str,
    name: str = "", email: str = "", email_verified: bool = False,
):
    back = callback_url("simulated", get_settings())
    if answer != "yes":
        return RedirectResponse(f"{back}?{urlencode({'error': 'access_denied', 'state': state})}", status_code=303)
    code = random_token()
    claims = {"sub": subject, "name": name, "nonce": nonce}
    if email:
        claims |= {"email": email, "email_verified": email_verified}
    given_codes[code] = {"challenge": code_challenge, "claims": claims}
    return RedirectResponse(f"{back}?{urlencode({'code': code, 'state': state})}", status_code=303)


@router.post("/token")
async def token(request: Request):
    form = dict(parse_qsl((await request.body()).decode()))
    given = given_codes.pop(form.get("code"), None)
    expected = {"client_id": SIMULATED_CLIENT, "client_secret": SIMULATED_SECRET, "redirect_uri": callback_url("simulated", get_settings())}
    if (
        given is None or any(form.get(name) != value for name, value in expected.items())
        or challenge_of(form.get("code_verifier", "")) != given["challenge"]
    ):
        return JSONResponse({"error": "invalid_grant"}, status_code=400)
    return {"token_type": "Bearer", "id_token": sign(given["claims"])}


def sign(claims: dict, key: rsa.RSAPrivateKey = private_key) -> str:
    now = now_utc()
    return jwt.encode(
        {"iss": SIMULATED_ISSUER, "aud": SIMULATED_CLIENT, "iat": now, "exp": now + timedelta(minutes=5), **claims},
        key, algorithm="RS256", headers={"kid": "simulated"},
    )


@router.get("/keys")
async def keys():
    numbers = private_key.public_key().public_numbers()

    def text(number: int) -> str:
        return base64.urlsafe_b64encode(number.to_bytes((number.bit_length() + 7) // 8, "big")).rstrip(b"=").decode()

    return {"keys": [{"kty": "RSA", "use": "sig", "alg": "RS256", "kid": "simulated", "n": text(numbers.n), "e": text(numbers.e)}]}
