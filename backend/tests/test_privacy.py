"""A copy of one's own data, and the deletion of an account."""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.domains.identity.models import AuditLog, EmailOutbox, LoginHistory, Membership, Session, Tenant, User
from app.domains.operations.models import ActivityType, FarmActivity
from app.domains.registry.models import CalibrationRecord, Device, DeviceCredential, Farm, FarmMembership, Plot, SensorAssignment
from app.domains.research.models import ResearchConsent
from app.domains.research.service import TERMS_VERSION
from app.domains.telemetry.models import SensorReading
from app.services.email_delivery import deliver_pending_emails

from .test_auth import login
from .test_registry import mutation_headers
from .test_research import ADMIN, OWNER, SCIENTIST, as_user, measure, set_up, thai

ME = "/api/v1/users/me"
PASSWORD = {"password": "StrongPass123"}


async def ask(client, headers, **body):
    return await client.post(f"{ME}/deletion-request", json={**PASSWORD, **body}, headers=headers)


async def complete(client, headers):
    waiting = (await client.get("/api/v1/admin/account-deletions")).json()
    return await client.post(f"/api/v1/admin/account-deletions/{waiting[0]['id']}/complete", headers=headers)


async def test_copy_of_my_data(client):
    farm_id = await set_up(client)
    await measure(farm_id, [(thai(1, 8), "air_temperature", 30.0, "valid")], province="จันทบุรี")
    headers = await as_user(client, OWNER)
    await client.post(f"/api/v1/farms/{farm_id}/memberships", json={"email": SCIENTIST, "role": "MEMBER"}, headers=headers)
    wrong = await client.post(f"{ME}/data-export", json={"password": "nope"}, headers=headers)
    assert (wrong.status_code, wrong.json()["code"]) == (403, "PASSWORD_INCORRECT")
    assert (await client.post(f"{ME}/data-export", json=PASSWORD)).json()["code"] == "CSRF_INVALID"
    copy = await client.post(f"{ME}/data-export", json=PASSWORD, headers=headers)
    assert copy.status_code == 200, copy.text
    assert copy.headers["cache-control"] == "no-store"
    data = copy.json()
    assert (data["account"]["email"], data["account"]["phone"]) == (OWNER, "0812345678")
    assert (data["farms"][0]["my_role"], len(data["farms"][0]["plots"]), len(data["farms"][0]["devices"])) == ("OWNER", 1, 2)
    assert data["sign_ins"] and data["my_actions"]
    # Neither secrets nor anything about somebody else.
    for hidden in ("password_hash", "mfa_secret", "email_hash", "ip_hash", "$argon2", "secret_hash", SCIENTIST, ADMIN):
        assert hidden not in copy.text, hidden

    # Of a farm that belongs to somebody else, a member only gets the fact that they are a member.
    headers = await as_user(client, SCIENTIST)
    data = (await client.post(f"{ME}/data-export", json=PASSWORD, headers=headers)).json()
    foreign = next(farm for farm in data["farms"] if farm["id"] == farm_id)
    assert foreign["my_role"] == "MEMBER" and "plots" not in foreign and "province" not in foreign
    assert OWNER not in str(data)


async def test_the_password_cannot_be_guessed_here(client):
    await set_up(client)
    headers = await as_user(client, OWNER)
    answers = [(await client.post(f"{ME}/data-export", json={"password": "x"}, headers=headers)).status_code for _ in range(6)]
    assert answers == [403] * 5 + [429]
    assert (await ask(client, headers)).status_code == 429  # one count for everything that asks for the password


async def test_ask_and_change_ones_mind(client):
    await set_up(client)
    headers = await as_user(client, OWNER)
    before = (await client.get(f"{ME}/deletion-request")).json()
    assert before == {"request_id": None, "requested_at": None, "closing_farms": ["Orchard One"], "shared_farms": []}
    assert (await client.delete(f"{ME}/deletion-request", headers=headers)).json()["code"] == "DELETION_NOT_REQUESTED"
    assert (await client.post(f"{ME}/deletion-request", json={"password": "x"}, headers=headers)).status_code == 403
    assert (await ask(client, headers, reason=" เลิกทำสวน ")).status_code == 201
    assert (await ask(client, headers)).json()["code"] == "DELETION_ALREADY_REQUESTED"

    await as_user(client, ADMIN)
    waiting = (await client.get("/api/v1/admin/account-deletions")).json()
    assert [(item["email"], item["reason"], item["closing_farms"]) for item in waiting] == [(OWNER, "เลิกทำสวน", ["Orchard One"])]

    headers = await as_user(client, OWNER)
    assert (await client.delete(f"{ME}/deletion-request", headers=headers)).json()["request_id"] is None
    assert (await ask(client, headers)).status_code == 201  # and again
    async with SessionLocal() as db:
        mails = [(mail.recipient, mail.template) for mail in await db.scalars(select(EmailOutbox).where(EmailOutbox.template.startswith("deletion")))]
    assert sorted(mails) == sorted([
        (OWNER, "deletion_requested"), (ADMIN, "deletion_to_review"), (OWNER, "deletion_cancelled"),
        (OWNER, "deletion_requested"), (ADMIN, "deletion_to_review"),
    ])


async def test_an_administrator_has_to_give_up_the_role_first(client):
    await set_up(client)
    headers = await as_user(client, ADMIN)
    refused = await client.post(f"{ME}/deletion-request", json={"password": "AdminStrong123"}, headers=headers)
    assert (refused.status_code, refused.json()["code"]) == (409, "ADMIN_DELETION_FORBIDDEN")


async def test_a_farm_that_others_use_is_not_closed(client):
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    member = await client.post(f"/api/v1/farms/{farm_id}/memberships", json={"email": SCIENTIST, "role": "MANAGER"}, headers=headers)
    assert (await ask(client, headers)).json()["shared_farms"] == ["Orchard One"]
    admin = await as_user(client, ADMIN)
    refused = await complete(client, admin)
    assert (refused.status_code, refused.json()["code"]) == (409, "DELETION_FARM_IN_USE")
    headers = await as_user(client, OWNER)
    await client.delete(f"/api/v1/farms/{farm_id}/memberships/{member.json()['id']}", headers=headers)
    assert (await complete(client, await as_user(client, ADMIN))).status_code == 200


async def test_nothing_tells_who_a_deleted_person_was_but_the_measurements_stay(client):
    farm_id = await set_up(client)
    await measure(farm_id, [(thai(1, 8), "air_temperature", 30.0, "valid")], province="จันทบุรี")
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        farm.district = "ท่าใหม่"
        user = await db.scalar(select(User).where(User.email == OWNER))
        user_id, tenant_id = user.id, farm.tenant_id
        station = await db.scalar(select(Device).where(Device.kind == "WEATHER_STATION"))
        now = datetime.now(timezone.utc)
        db.add_all([
            DeviceCredential(device_id=station.id, secret_hash="hash", issued_by=user.id, created_at=now),
            FarmActivity(
                tenant_id=farm.tenant_id, farm_id=farm.id, recorded_by_id=user.id, activity_type=ActivityType.OTHER, title="ลุงสมชายใส่ปุ๋ย", performed_at=now,
            ),
            ResearchConsent(
                tenant_id=farm.tenant_id, farm_id=farm.id, granted_by_id=user.id, granted_at=now, terms_version=TERMS_VERSION, data_from=date(2027, 1, 1),
            ),
        ])
        # The researcher shares the organization, which therefore keeps its name.
        colleague = await db.scalar(select(Membership).join(User, User.id == Membership.user_id).where(User.email == SCIENTIST))
        assert colleague.tenant_id == tenant_id
        await db.commit()

    assert (await ask(client, await as_user(client, OWNER), reason="เหตุผลส่วนตัว")).status_code == 201
    old_session = dict(client.cookies)
    admin = await as_user(client, ADMIN)
    assert (await complete(client, admin)).status_code == 200
    assert (await client.get("/api/v1/admin/account-deletions")).json() == []
    assert OWNER not in (await client.get("/api/v1/admin/users", params={"limit": 100})).text
    gone = (await client.get("/api/v1/admin/users", params={"status": "DELETED"})).json()
    assert [(item["id"], item["phone"], item["roles"]) for item in gone] == [(str(user_id), None, [])]
    # The log still tells that something was done, by somebody whose name is gone.
    assert "Farmer One" not in (await client.get("/api/v1/admin/audit-logs", params={"limit": 100})).text
    assert (await client.post(f"/api/v1/admin/users/{user_id}/approve", json={"reason": "x"}, headers=admin)).status_code == 409

    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        assert (user.full_name, user.email, user.phone) == ("ผู้ใช้ที่ลบบัญชีแล้ว", f"{user_id}@account.deleted", None)
        farm = await db.get(Farm, UUID(farm_id))
        assert (farm.status.value, farm.province, farm.district) == ("ARCHIVED", None, None)
        assert farm.name.startswith("สวนที่ปิดแล้ว")
        plot = await db.scalar(select(Plot).where(Plot.farm_id == farm.id))
        assert (plot.name[:9], plot.notes, plot.active) == ("แปลงที่ 1", None, False)
        assert {(device.status.value, device.display_name == device.device_code) for device in (await db.scalars(select(Device))).unique()} == {("DECOMMISSIONED", True)}
        assert (await db.scalar(select(DeviceCredential))).revoked_at is not None
        assert (await db.scalar(select(ResearchConsent))).revoked_at is not None
        assert {item.notes for item in await db.scalars(select(CalibrationRecord))} == {None}
        assert (await db.scalar(select(SensorAssignment))).note is None
        assert await db.scalar(select(FarmActivity)) is None
        assert await db.scalar(select(Session).where(Session.user_id == user_id)) is None
        assert await db.scalar(select(LoginHistory).where(LoginHistory.user_id == user_id)) is None
        assert not any((await db.scalars(select(FarmMembership.active).where(FarmMembership.user_id == user_id))).all())
        assert (await db.scalar(select(SensorReading))).normalized_value == 30.0
        assert (await db.get(Tenant, tenant_id)).name == "Orchard One"
        log = await db.scalar(select(AuditLog).where(AuditLog.action == "admin.account_deleted"))
        assert (log.resource_id, log.detail) == (str(user_id), {"closed_farms": 1})
        mails = (await db.scalars(select(EmailOutbox).where(EmailOutbox.recipient == OWNER))).all()
        assert [mail.template for mail in mails] == ["deletion_completed"]

    client.cookies.clear()
    for name, value in old_session.items():
        client.cookies.set(name, value)
    assert (await client.get("/api/v1/auth/session")).status_code == 401
    client.cookies.clear()
    assert (await login(client)).status_code == 401

    # The last message goes out, and then its address is gone too.
    sent = []
    await deliver_pending_emails(get_settings(), sender=lambda recipient, *_: sent.append(recipient), batch_size=100)
    assert sent.count(OWNER) == 1
    async with SessionLocal() as db:
        assert await db.scalar(select(EmailOutbox).where(EmailOutbox.recipient == OWNER)) is None
    # The address can be used for a new account.
    from .test_auth import REGISTRATION
    assert (await client.post("/api/v1/auth/register", json=REGISTRATION)).status_code == 201


async def test_the_address_goes_also_when_the_last_message_cannot_be_sent(client):
    async with SessionLocal() as db:
        db.add_all([
            EmailOutbox(recipient=OWNER, template=template, payload={"encrypted": "x"}, created_at=datetime.now(timezone.utc) - timedelta(days=age))
            for template, age in (("deletion_completed", 4), ("password_changed", 4))
        ])
        await db.commit()
    await deliver_pending_emails(get_settings(), sender=lambda *_: None)
    async with SessionLocal() as db:
        assert set((await db.execute(select(EmailOutbox.template, EmailOutbox.recipient))).tuples()) == {("deletion_completed", ""), ("password_changed", OWNER)}


@pytest.mark.parametrize("heard, status", [(timedelta(minutes=1), 409), (timedelta(days=1), 200)])
async def test_a_running_pump_is_switched_off_first(client, heard, status):
    from .test_administration import running_pump, station
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    await running_pump(farm_id, await station(client, headers, farm_id), heard=heard)
    await ask(client, headers)
    assert (await complete(client, await as_user(client, ADMIN))).status_code == status
