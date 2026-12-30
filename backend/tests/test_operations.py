from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.domains.identity.models import AuditLog
from app.domains.operations.models import ActivityType, RelayChannel, RelayCommand, RelayCommandEvent, RelayCommandState
from app.domains.operations.relay_reports import apply_relay_ack, apply_relay_state
from app.domains.operations.schemas import DispatchRelayCommandRequest, FarmActivityCreate
from app.domains.registry.models import Device
from app.domains.telemetry.models import DeviceHealthHistory
from packages.contracts.relay import RelayCommandMessage

from .test_auth import login, register_and_activate
from .test_registry import mutation_headers, register_tenant_colleague


async def test_operations_schemas_and_enums():
    req = DispatchRelayCommandRequest(target_state="ON", duration_seconds=900)
    assert req.target_state == "ON"
    assert req.duration_seconds == 900

    activity_req = FarmActivityCreate(
        activity_type=ActivityType.IRRIGATION,
        title="ให้น้ำแปลง ZoneA 30 นาที",
        description="เปิดสปริงเกลอร์รดน้ำรอบเช้า",
        volume_liters=1500.0,
    )
    assert activity_req.activity_type == ActivityType.IRRIGATION
    assert activity_req.title == "ให้น้ำแปลง ZoneA 30 นาที"
    assert activity_req.volume_liters == 1500.0
    assert RelayCommandState.ACKNOWLEDGED.value == "ACKNOWLEDGED"


async def set_up_station(client, code="WS-ZONEA-01"):
    """Register the default farmer with one plot and station. Returns (farm_id, headers, relay channels)."""
    await register_and_activate(client)
    headers = mutation_headers((await login(client)).json()["csrf_token"])
    farm_id = (await client.get("/api/v1/farms")).json()[0]["id"]
    plot = await client.post(
        f"/api/v1/farms/{farm_id}/plots",
        json={"name": "ZoneA", "area_rai": 5.0, "crop_variety": "หมอนทอง"},
        headers=headers,
    )
    station = await client.post("/api/v1/weather-stations", json={
        "farm_id": farm_id, "plot_id": plot.json()["id"], "device_code": code,
        "display_name": "สถานี ZoneA", "model": "DuriSense WS",
    }, headers=headers)
    assert station.status_code == 201
    channels = (await client.get(f"/api/v1/farms/{farm_id}/relays")).json()
    assert len(channels) == 4
    await station_reports(channels[0]["station_id"], at=datetime.now(timezone.utc) - timedelta(minutes=10))
    return farm_id, headers, channels


async def station_reports(station_id, state="OFF", at=None):
    """The snapshot a station sends when it starts."""
    async with SessionLocal() as db:
        await apply_relay_state(
            db, station_id=UUID(station_id), states=dict.fromkeys(range(1, 5), state),
            received_at=at or datetime.now(timezone.utc),
        )
        await db.commit()


async def send(client, farm_id, channel, headers, state="ON", duration=None):
    return await client.post(
        f"/api/v1/farms/{farm_id}/relays/{channel['id']}/command",
        json={"target_state": state, "duration_seconds": duration},
        headers=headers,
    )


async def relay(client, farm_id, channel):
    items = (await client.get(f"/api/v1/farms/{farm_id}/relays")).json()
    return next(item for item in items if item["id"] == channel["id"])


async def device_ack(channel, command_id, *, accepted=True, reported="ON", at=None, **extra):
    async with SessionLocal() as db:
        rejection = await apply_relay_ack(
            db, station_id=UUID(channel["station_id"]), command_id=UUID(command_id),
            relay_channel=extra.pop("relay_channel", channel["channel_number"]), accepted=accepted,
            reported_state=reported, error_code=extra.get("error_code"), message=extra.get("message"),
            received_at=at or datetime.now(timezone.utc),
        )
        await db.commit()
        return rejection


async def age_command(command_id, seconds):
    async with SessionLocal() as db:
        command = await db.get(RelayCommand, UUID(command_id))
        command.created_at -= timedelta(seconds=seconds)
        if command.acknowledged_at:
            command.acknowledged_at -= timedelta(seconds=seconds)
        await db.commit()


async def event_types(command_id):
    async with SessionLocal() as db:
        events = await db.scalars(
            select(RelayCommandEvent.event_type).where(RelayCommandEvent.command_id == UUID(command_id))
        )
        return set(events)


async def test_command_stays_pending_until_the_device_acks(client, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)

    issued = await send(client, farm_id, ch1, headers, duration=300)
    assert issued.status_code == 202
    command = issued.json()
    assert command["state"] == "PENDING"

    topic, payload = sent_relay_messages[0]
    assert topic.endswith("/WS-ZONEA-01/relay/command")
    message = RelayCommandMessage.model_validate(payload)
    assert str(message.command_id) == command["id"]
    assert (message.relay_channel, message.desired_state, message.duration_seconds) == (1, "ON", 300)
    assert message.expires_at - message.issued_at == timedelta(seconds=15)

    waiting = await relay(client, farm_id, ch1)
    assert (waiting["reported_state"], waiting["command_state"]) == ("OFF", "PENDING")
    assert waiting["remaining_seconds"] is None

    repeated = await send(client, farm_id, ch1, headers)
    assert repeated.status_code == 409
    assert repeated.json()["code"] == "RELAY_COMMAND_PENDING"
    assert len(sent_relay_messages) == 1

    assert await device_ack(ch1, command["id"]) is None
    on = await relay(client, farm_id, ch1)
    assert (on["reported_state"], on["command_state"], on["state_confirmed"]) == ("ON", "ACKNOWLEDGED", True)
    assert on["active_duration_seconds"] == 300
    assert 290 <= on["remaining_seconds"] <= 300

    async with SessionLocal() as db:
        audited = await db.scalar(select(AuditLog).where(AuditLog.action == "operations.relay_command_issued"))
        assert audited.resource_id == command["id"]


async def test_renaming_a_channel_only_changes_its_labels(client, sent_relay_messages):
    farm_id, headers, (ch1, ch2, *_) = await set_up_station(client)
    url = f"/api/v1/farms/{farm_id}/relays/{ch1['id']}"

    renamed = await client.patch(
        url, json={"display_name": "  ปั๊มบ่อหลังบ้าน  ", "description": " สูบน้ำเข้าถังพัก "}, headers=headers
    )
    assert renamed.status_code == 200
    assert (renamed.json()["display_name"], renamed.json()["description"]) == ("ปั๊มบ่อหลังบ้าน", "สูบน้ำเข้าถังพัก")
    assert await relay(client, farm_id, ch1) == renamed.json()
    assert (await relay(client, farm_id, ch2))["display_name"] == ch2["display_name"]
    assert sent_relay_messages == []

    async with SessionLocal() as db:
        audited = await db.scalar(select(AuditLog).where(AuditLog.action == "operations.relay_channel_renamed"))
        assert audited.resource_id == ch1["id"]
        assert audited.detail["previous_name"] == ch1["display_name"]
        assert audited.detail["display_name"] == "ปั๊มบ่อหลังบ้าน"

    # The device is still addressed by channel number, and the name survives a command.
    assert (await send(client, farm_id, ch1, headers, duration=45 * 60)).status_code == 202
    assert (sent_relay_messages[0][1]["relay_channel"], sent_relay_messages[0][1]["duration_seconds"]) == (1, 2700)
    assert (await relay(client, farm_id, ch1))["display_name"] == "ปั๊มบ่อหลังบ้าน"

    kept = await client.patch(url, json={"display_name": "ปั๊มใหญ่"}, headers=headers)
    assert kept.json()["description"] == "สูบน้ำเข้าถังพัก"
    cleared = await client.patch(url, json={"display_name": "ปั๊มใหญ่", "description": "   "}, headers=headers)
    assert cleared.json()["description"] is None

    for bad in ({"display_name": "   "}, {"display_name": "ก" * 101}, {"display_name": None}, {"description": "x"},
                {"display_name": "ปั๊ม", "description": "ก" * 256}):
        assert (await client.patch(url, json=bad, headers=headers)).status_code == 422, bad
    missing = await client.patch(
        f"/api/v1/farms/{farm_id}/relays/{uuid4()}", json={"display_name": "ปั๊ม"}, headers=headers
    )
    assert (missing.status_code, missing.json()["code"]) == (404, "RELAY_CHANNEL_NOT_FOUND")


async def test_pulse_end_is_only_shown_once_the_device_reports_it(client):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    command = (await send(client, farm_id, ch1, headers, duration=300)).json()
    await device_ack(ch1, command["id"])
    await age_command(command["id"], 400)

    overdue = await relay(client, farm_id, ch1)
    assert (overdue["reported_state"], overdue["state_confirmed"], overdue["remaining_seconds"]) == ("ON", False, 0)

    async with SessionLocal() as db:
        await apply_relay_state(
            db, station_id=UUID(ch1["station_id"]), states={1: "OFF"}, received_at=datetime.now(timezone.utc)
        )
        await db.commit()
    off = await relay(client, farm_id, ch1)
    assert (off["reported_state"], off["state_confirmed"], off["auto_off_at"]) == ("OFF", True, None)
    assert "AUTO_SHUTOFF" in await event_types(command["id"])


async def test_missing_ack_times_out_and_a_late_ack_restores_the_state(client):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    command = (await send(client, farm_id, ch1, headers)).json()
    await age_command(command["id"], 60)

    unknown = await relay(client, farm_id, ch1)
    assert (unknown["command_state"], unknown["state_confirmed"]) == ("TIMEOUT", False)
    assert unknown["reported_state"] == "OFF"

    await device_ack(ch1, command["id"])
    late = await relay(client, farm_id, ch1)
    assert (late["command_state"], late["reported_state"], late["state_confirmed"]) == ("TIMEOUT", "ON", True)
    assert {"TIMEOUT", "LATE_ACK"} <= await event_types(command["id"])


async def test_unreachable_broker_is_reported_as_a_failure(client, monkeypatch):
    farm_id, headers, (ch1, *_) = await set_up_station(client)

    async def refuse(topic, payload):
        raise ConnectionRefusedError

    monkeypatch.setattr("app.domains.operations.relay_dispatch.publish_relay_message", refuse)
    failed = await send(client, farm_id, ch1, headers)
    assert failed.status_code == 503
    assert failed.json()["code"] == "RELAY_DISPATCH_FAILED"
    state = await relay(client, farm_id, ch1)
    assert (state["command_state"], state["reported_state"]) == ("FAILED", "OFF")


async def test_rejected_mismatched_and_foreign_acks(client):
    farm_id, headers, (ch1, ch2, *_) = await set_up_station(client)

    rejected = (await send(client, farm_id, ch1, headers)).json()
    await device_ack(ch1, rejected["id"], accepted=False, reported="OFF", error_code="INTERLOCK_ACTIVE", message="ถังน้ำแห้ง")
    state = await relay(client, farm_id, ch1)
    assert (state["command_state"], state["failure_reason"], state["reported_state"]) == ("FAILED", "ถังน้ำแห้ง", "OFF")

    mismatched = (await send(client, farm_id, ch1, headers)).json()
    await device_ack(ch1, mismatched["id"], reported="OFF")
    assert (await relay(client, farm_id, ch1))["command_state"] == "STATE_MISMATCH"

    pending = (await send(client, farm_id, ch2, headers)).json()
    assert await device_ack(ch2, pending["id"], relay_channel=3) is not None
    assert await device_ack({**ch2, "station_id": str(uuid4())}, pending["id"]) is not None
    assert await device_ack(ch2, str(uuid4())) is not None
    assert (await relay(client, farm_id, ch2))["command_state"] == "PENDING"


async def test_redelivered_ack_does_not_overwrite_a_newer_state(client):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    on = (await send(client, farm_id, ch1, headers)).json()
    await device_ack(ch1, on["id"])
    off = (await send(client, farm_id, ch1, headers, state="OFF")).json()
    await device_ack(ch1, off["id"], reported="OFF")
    await device_ack(ch1, on["id"])
    assert (await relay(client, farm_id, ch1))["reported_state"] == "OFF"


async def test_only_farm_managers_control_relays_and_revocation_removes_access(client):
    farm_id, owner_headers, (ch1, *_) = await set_up_station(client)
    tenant_id = (await client.get(f"/api/v1/farms/{farm_id}")).json()["tenant_id"]
    client.cookies.clear()
    worker = await register_tenant_colleague(
        client, tenant_id, email="worker@example.com", name="Worker", farm_name="Worker Farm"
    )

    async def as_owner():
        client.cookies.clear()
        return mutation_headers((await login(client)).json()["csrf_token"])

    async def as_worker():
        client.cookies.clear()
        return mutation_headers((await login(client, email=worker["email"])).json()["csrf_token"])

    owner_headers = await as_owner()
    membership = await client.post(
        f"/api/v1/farms/{farm_id}/memberships",
        json={"email": worker["email"], "role": "MEMBER"}, headers=owner_headers,
    )
    assert membership.status_code == 201
    membership_id = membership.json()["id"]

    for role, allowed in (("MEMBER", False), ("TECHNICIAN", False), ("MANAGER", True)):
        owner_headers = await as_owner()
        await client.patch(
            f"/api/v1/farms/{farm_id}/memberships/{membership_id}", json={"role": role}, headers=owner_headers
        )
        worker_headers = await as_worker()
        assert (await relay(client, farm_id, ch1))["can_control"] is allowed
        response = await send(client, farm_id, ch1, worker_headers)
        assert response.status_code == (202 if allowed else 403), role
        if not allowed:
            assert response.json()["code"] == "RELAY_CONTROL_FORBIDDEN"
        renamed = await client.patch(
            f"/api/v1/farms/{farm_id}/relays/{ch1['id']}", json={"display_name": f"ชื่อจาก {role}"}, headers=worker_headers
        )
        assert renamed.status_code == (200 if allowed else 403), role

    owner_headers = await as_owner()
    revoked = await client.delete(f"/api/v1/farms/{farm_id}/memberships/{membership_id}", headers=owner_headers)
    assert revoked.status_code == 200

    worker_headers = await as_worker()
    assert (await send(client, farm_id, ch1, worker_headers, state="OFF")).status_code == 404
    renamed = await client.patch(
        f"/api/v1/farms/{farm_id}/relays/{ch1['id']}", json={"display_name": "ชื่อใหม่"}, headers=worker_headers
    )
    assert renamed.status_code == 404
    for path in (
        "relays", "activities", "alerts/rules", "alerts/events", "alerts/summary",
        "telemetry/latest", "health/summary", "reports/summary",
    ):
        response = await client.get(f"/api/v1/farms/{farm_id}/{path}")
        assert response.status_code == 404, path


@pytest.mark.parametrize("method, path", [
    ("POST", "/farms/{farm}/relays/{other}/command"),
    ("PATCH", "/farms/{farm}/relays/{other}"),
    ("POST", "/farms/{farm}/activities"),
    ("DELETE", "/farms/{farm}/activities/{other}"),
    ("POST", "/farms/{farm}/alerts/rules"),
    ("PUT", "/farms/{farm}/alerts/rules/{other}"),
    ("DELETE", "/farms/{farm}/alerts/rules/{other}"),
    ("POST", "/farms/{farm}/alerts/events/{other}/acknowledge"),
    ("POST", "/farms/{farm}/alerts/events/{other}/resolve"),
    ("PUT", "/notifications/preferences"),
    ("POST", "/farms/{farm}/health/check-offline"),
])
async def test_field_operation_mutations_require_csrf(client, method, path):
    await register_and_activate(client)
    await login(client)
    response = await client.request(method, "/api/v1" + path.format(farm=uuid4(), other=uuid4()), json={})
    assert response.status_code == 403
    assert response.json()["code"] == "CSRF_INVALID"


async def test_a_silent_station_is_not_switched_on_but_may_be_switched_off(client, sent_relay_messages):
    farm_id, headers, channels = await set_up_station(client)
    ch1, station_id = channels[0], channels[0]["station_id"]

    async def heard(ago):
        async with SessionLocal() as db:
            await db.execute(update(RelayChannel).values(last_ack_at=ago and datetime.now(timezone.utc) - ago))
            await db.commit()
        shown = await relay(client, farm_id, ch1)
        return shown["station_online"], shown["station_last_heard_at"] is not None

    assert await heard(timedelta(minutes=59)) == (True, True)
    assert await heard(timedelta(minutes=61)) == (False, True)
    assert await heard(None) == (False, False)  # never heard from
    refused = await send(client, farm_id, ch1, headers)
    assert (refused.status_code, refused.json()["code"]) == (409, "STATION_OFFLINE")
    assert sent_relay_messages == []
    assert (await relay(client, farm_id, ch1))["command_id"] is None

    off = await send(client, farm_id, ch1, headers, state="OFF")
    assert off.status_code == 202 and len(sent_relay_messages) == 1

    async with SessionLocal() as db:  # a battery report alone shows that the station is there
        station = await db.get(Device, UUID(station_id))
        db.add(DeviceHealthHistory(
            tenant_id=station.tenant_id, station_id=station.id, status="ONLINE", recorded_at=datetime.now(timezone.utc),
        ))
        await db.commit()
    # But not that it has a control box, or whether the pump is off.
    shown = await relay(client, farm_id, channels[1])
    assert (shown["station_online"], shown["last_ack_at"], shown["state_confirmed"]) == (True, None, False)
    refused = await send(client, farm_id, channels[1], headers)
    assert (refused.status_code, refused.json()["code"]) == (409, "RELAY_NEVER_REPORTED")
    assert (await send(client, farm_id, channels[1], headers, state="OFF")).status_code == 202
    await station_reports(station_id)
    assert (await relay(client, farm_id, channels[2]))["state_confirmed"] is True
    assert (await send(client, farm_id, channels[2], headers)).status_code == 202


async def test_what_the_simulator_said_does_not_count_for_a_real_board(client, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)  # the last report is ten minutes old
    assert (await relay(client, farm_id, ch1))["state_confirmed"] is True
    made = await client.post(f"/api/v1/weather-stations/{ch1['station_id']}/credentials", headers=headers)
    assert made.status_code == 201, made.text

    # The simulator may still say something while it leaves.
    await station_reports(ch1["station_id"])
    shown = await relay(client, farm_id, ch1)
    assert (shown["station_online"], shown["last_ack_at"], shown["state_confirmed"]) == (True, None, False)
    refused = await send(client, farm_id, ch1, headers)
    assert (refused.status_code, refused.json()["code"]) == (409, "RELAY_NEVER_REPORTED")

    await station_reports(ch1["station_id"], at=datetime.now(timezone.utc) + timedelta(minutes=2))
    assert (await relay(client, farm_id, ch1))["state_confirmed"] is True
    assert (await send(client, farm_id, ch1, headers)).status_code == 202
