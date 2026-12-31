"""What an administrator sees and changes across all farms."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.domains.identity.models import AuditLog, LoginHistory, User
from app.domains.operations.models import AutoWatering, RelayChannel, RelaySchedule
from app.domains.registry.models import DecommissionRecord, DeviceCredential, Farm
from app.domains.telemetry.models import DeviceHealthHistory, ReadingSummary, SensorReading

from .test_auth import login
from .test_registry import mutation_headers
from .test_research import ADMIN, OWNER, SCIENTIST, as_user, set_up

ALL = ("audit-logs", "login-history", "farms", "devices", "account-deletions")


async def station(client, headers, farm_id, code="WS-ADMIN", **more):
    made = await client.post("/api/v1/weather-stations", json={
        "farm_id": farm_id, "device_code": code, "display_name": f"สถานี {code}", **more,
    }, headers=headers)
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def hear(farm_id, device_id, at: datetime, *, by: str = "reading"):
    """The station sends something, the way the ingestor stores it."""
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        if by == "health":
            db.add(DeviceHealthHistory(tenant_id=farm.tenant_id, station_id=UUID(device_id), rssi_dbm=-60, recorded_at=at))
        else:
            db.add(SensorReading(
                tenant_id=farm.tenant_id, farm_id=farm.id, station_id=UUID(device_id), publisher_type="WEATHER_STATION",
                metric_key="air_temperature", unit="degC", quality="valid", raw_value=30, observed_at=at, received_at=at,
            ))
        await db.commit()


async def test_only_administrators_see_these_pages(client):
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    device_id = await station(client, headers, farm_id)
    for page in ALL:
        assert (await client.get(f"/api/v1/admin/{page}")).status_code == 403, page
    reason = {"reason": "ไม่มีสิทธิ์"}
    for path in (f"farms/{farm_id}/archive", f"farms/{farm_id}/restore", f"devices/{device_id}/decommission", f"account-deletions/{uuid4()}/complete"):
        refused = await client.post(f"/api/v1/admin/{path}", json=reason, headers=headers)
        assert (refused.status_code, refused.json()["code"]) == (403, "ADMIN_REQUIRED"), path

    headers = await as_user(client, ADMIN)
    for page in ALL:
        assert (await client.get(f"/api/v1/admin/{page}")).status_code == 200, page
    without_token = await client.post(f"/api/v1/admin/farms/{farm_id}/archive", json=reason)
    assert without_token.json()["code"] == "CSRF_INVALID"
    client.cookies.clear()
    for page in ALL:
        assert (await client.get(f"/api/v1/admin/{page}")).status_code == 401, page


async def test_the_audit_log_tells_who_did_what_to_which_farm(client):
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    device_id = await station(client, headers, farm_id)
    await client.request("DELETE", f"/api/v1/devices/{device_id}", json={"reason": "เปลี่ยนสถานีใหม่"}, headers=headers)
    added = await client.post(f"/api/v1/farms/{farm_id}/memberships", json={"email": SCIENTIST, "role": "MEMBER"}, headers=headers)
    assert added.status_code == 201
    await client.post("/api/v1/auth/session/refresh", headers=headers)
    await as_user(client, ADMIN)

    async def entries(**params):
        answer = await client.get("/api/v1/admin/audit-logs", params=params)
        assert answer.status_code == 200, answer.text
        return answer.json()["items"]

    everything = await entries(limit=100)
    assert [item["created_at"] for item in everything] == sorted((item["created_at"] for item in everything), reverse=True)
    actions = {item["action"]: item for item in everything}
    assert "identity.session_rotated" not in actions
    removed = actions["registry.device_decommissioned"]
    assert (removed["actor"]["email"], removed["resource_name"], removed["detail"]) == (OWNER, "สถานี WS-ADMIN", {"reason": "เปลี่ยนสถานีใหม่"})
    member = actions["registry.farm_membership_added"]
    assert (member["farm_name"], member["person"]["email"]) == ("Orchard One", SCIENTIST)
    assert actions["identity.registered"]["actor"] is None  # nobody is signed in while registering
    assert "password" not in str(everything).lower().replace("password_reset", "")

    assert {item["action"].split(".")[0] for item in await entries(group="REGISTRY")} == {"registry"}
    assert await entries(group="EXPORT") == []
    # A search finds what a person did and what was done to them.
    found = {item["action"] for item in await entries(search="นักวิจัย")}
    assert {"identity.login", "research.researcher_added", "identity.registered"} & found >= {"research.researcher_added", "identity.registered"}
    assert await entries(search="100%") == []

    first = (await client.get("/api/v1/admin/audit-logs", params={"limit": 2})).json()
    second = (await client.get("/api/v1/admin/audit-logs", params={"limit": 2, "offset": 2})).json()
    assert first["has_more"] and [item["id"] for item in first["items"] + second["items"]] == [item["id"] for item in everything[:4]]


async def test_audit_days_are_thai_days_and_the_last_one_is_included(client):
    await set_up(client)
    async with SessionLocal() as db:
        db.add_all([
            AuditLog(action=f"registry.test_{hour}", resource_type="farm", request_id="x", created_at=datetime(2025, 3, day, hour, tzinfo=timezone.utc))
            for day, hour in ((9, 16), (9, 17), (10, 16), (10, 17))  # Thai time is 7 hours ahead: 23:00, 00:00, 23:00, 00:00
        ])
        await db.commit()
    await as_user(client, ADMIN)
    answer = await client.get("/api/v1/admin/audit-logs", params={"start_date": "2025-03-10", "end_date": "2025-03-10"})
    assert [item["action"] for item in answer.json()["items"]] == ["registry.test_16", "registry.test_17"]


async def test_login_history_shows_failures_with_their_reason(client):
    await set_up(client)
    client.cookies.clear()
    assert (await login(client, OWNER, "WrongPassword1")).status_code == 401
    assert (await login(client, "nobody@example.com")).status_code == 401
    await as_user(client, ADMIN)
    failed = (await client.get("/api/v1/admin/login-history", params={"failed_only": True})).json()["items"]
    assert [(item["reason"], item["person"] and item["person"]["email"]) for item in failed] == [
        ("INVALID_CREDENTIALS", None), ("INVALID_CREDENTIALS", OWNER),
    ]
    own = (await client.get("/api/v1/admin/login-history", params={"search": "farmer1"})).json()["items"]
    assert own and all(item["person"]["email"] == OWNER for item in own)


async def test_list_of_farms(client):
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    device_id = await station(client, headers, farm_id)
    await client.post(f"/api/v1/farms/{farm_id}/plots", json={"name": "โซน 1"}, headers=headers)
    seen = datetime(2026, 12, 30, 5, tzinfo=timezone.utc)
    async with SessionLocal() as db:
        db.add(DeviceCredential(device_id=UUID(device_id), secret_hash="x", issued_by=None, created_at=seen))  # the simulator's
        await db.commit()
    await as_user(client, ADMIN)

    async def last_seen() -> list[datetime | None]:
        found = [
            (await client.get(f"/api/v1/admin/{page}", params={"search": search})).json()["items"][0]["last_seen_at"]
            for page, search in (("farms", "farmer1"), ("devices", "ws-admin"))
        ]
        return [at and datetime.fromisoformat(at) for at in found]

    assert await last_seen() == [None, None]
    await hear(farm_id, device_id, seen - timedelta(days=90))
    assert await last_seen() == [seen - timedelta(days=90)] * 2
    await hear(farm_id, device_id, seen, by="health")
    assert await last_seen() == [seen] * 2
    farm = (await client.get("/api/v1/admin/farms", params={"search": "farmer1"})).json()["items"]
    assert len(farm) == 1
    farm = farm[0]
    assert (farm["id"], [owner["email"] for owner in farm["owners"]]) == (farm_id, [OWNER])
    assert (farm["member_count"], farm["plot_count"], farm["station_count"], farm["sensor_count"]) == (1, 1, 1, 0)
    assert farm["simulated"]
    page = (await client.get("/api/v1/admin/farms", params={"limit": 1})).json()
    assert page["has_more"] and len(page["items"]) == 1
    device = (await client.get("/api/v1/admin/devices", params={"search": "ws-admin"})).json()["items"][0]
    assert (device["farm_name"], device["simulated"], device["credential_created_at"]) == ("Orchard One", True, None)


async def running_pump(farm_id, device_id, *, heard: timedelta, by: str = "reading"):
    at = datetime.now(timezone.utc) - heard
    if by != "relay":
        await hear(farm_id, device_id, at, by=by)
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        channel = RelayChannel(
            tenant_id=farm.tenant_id, farm_id=farm.id, station_id=UUID(device_id), channel_number=1, display_name="ปั๊มหลัก", reported_state="ON",
            last_ack_at=at if by == "relay" else None,
        )
        db.add(channel)
        await db.commit()
        return channel.id


async def test_an_administrator_sees_every_farm_but_orders_no_pump(client):
    farm_id = await set_up(client)
    owner = await as_user(client, OWNER)
    plot = (await client.post(f"/api/v1/farms/{farm_id}/plots", json={"name": "ZoneA"}, headers=owner)).json()
    await station(client, owner, farm_id, plot_id=plot["id"])
    farm = f"/api/v1/farms/{farm_id}"
    channel_id = (await client.get(f"{farm}/relays")).json()[0]["id"]
    channel = f"{farm}/relays/{channel_id}"
    times = {"start_time": "06:00", "end_time": "06:30", "days": [0], "enabled": True}
    schedule = await client.post(f"{channel}/schedules", json=times, headers=owner)
    assert schedule.status_code == 201, schedule.text
    planned = f"{channel}/schedules/{schedule.json()['id']}"

    admin = await as_user(client, ADMIN)
    for method, path, body in (
        ("POST", f"{channel}/command", {"target_state": "ON", "duration_seconds": 60}),
        ("POST", f"{channel}/command", {"target_state": "OFF"}),
        ("PATCH", channel, {"display_name": "ชื่อใหม่"}),
        ("POST", f"{channel}/schedules", {**times, "start_time": "07:00", "end_time": "07:30"}),
        ("PUT", planned, times),
        ("DELETE", planned, None),
        ("PUT", f"{farm}/plots/{plot['id']}/watering-mode", {"mode": "AUTO", "channel_id": channel_id, "max_minutes": 30}),
    ):
        refused = await client.request(method, path, json=body, headers=admin)
        assert refused.status_code == 403, (method, path, refused.text)
    assert not any(item["can_control"] for item in (await client.get(f"{farm}/relays")).json())
    for path in ("plots", "soil-moisture/forecast", "watering-modes", "telemetry/latest", "health/summary", "alerts/events", "activities", "reports/summary"):
        assert (await client.get(f"{farm}/{path}")).status_code == 200, path
    [only] = (await client.get("/api/v1/admin/farms", params={"farm_id": farm_id})).json()["items"]
    assert only["id"] == farm_id
    assert (await client.get("/api/v1/admin/farms", params={"farm_id": str(uuid4())})).json()["items"] == []
    # Somebody who neither runs the system nor belongs to the farm still sees nothing.
    await as_user(client, SCIENTIST)
    assert (await client.get(f"{farm}/plots")).status_code == 404


@pytest.mark.parametrize("by", ["reading", "health", "relay"])
async def test_a_farm_or_station_with_a_running_pump_stays_in_use(client, by):
    farm_id = await set_up(client)
    owner = await as_user(client, OWNER)
    device_id = await station(client, owner, farm_id)
    channel_id = await running_pump(farm_id, device_id, heard=timedelta(minutes=2), by=by)
    reason = {"reason": "เลิกใช้"}
    answers = [
        await client.delete(f"/api/v1/farms/{farm_id}", headers=owner),
        await client.request("DELETE", f"/api/v1/devices/{device_id}", json=reason, headers=owner),
    ]
    admin = await as_user(client, ADMIN)
    answers += [
        await client.post(f"/api/v1/admin/farms/{farm_id}/archive", json=reason, headers=admin),
        await client.post(f"/api/v1/admin/devices/{device_id}/decommission", json=reason, headers=admin),
    ]
    assert [(item.status_code, item.json()["code"]) for item in answers] == [(409, "PUMP_STILL_RUNNING")] * 4

    # A station that broke while its pump was on can never tell that it is off.
    async with SessionLocal() as db:
        await db.execute(delete(SensorReading))
        await db.execute(delete(ReadingSummary))
        await db.execute(delete(DeviceHealthHistory))
        channel = await db.get(RelayChannel, channel_id)
        channel.last_ack_at = datetime.now(timezone.utc) - timedelta(hours=1)
        await db.commit()
        assert channel.reported_state == "ON"
    done = await client.post(f"/api/v1/admin/devices/{device_id}/decommission", json=reason, headers=admin)
    assert done.status_code == 200


async def test_archive_and_restore_a_farm(client):
    farm_id = await set_up(client)
    owner = await as_user(client, OWNER)
    device_id = await station(client, owner, farm_id)
    channel_id = await running_pump(farm_id, device_id, heard=timedelta(hours=2))
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        user_id = await db.scalar(select(User.id).where(User.email == OWNER))
        db.add(RelaySchedule(
            tenant_id=farm.tenant_id, farm_id=farm.id, channel_id=channel_id, start_time="06:00", end_time="06:30", days=[0], updated_by_id=user_id,
        ))
        await db.commit()

    admin = await as_user(client, ADMIN)
    path = f"/api/v1/admin/farms/{farm_id}"
    assert (await client.post(f"{path}/archive", json={"reason": " "}, headers=admin)).status_code == 422
    assert (await client.post(f"{path}/restore", json={"reason": "ลองดู"}, headers=admin)).json()["code"] == "FARM_NOT_ARCHIVED"
    assert (await client.post(f"{path}/archive", json={"reason": "  เจ้าของแจ้งเลิก "}, headers=admin)).status_code == 200
    assert (await client.post(f"{path}/archive", json={"reason": "อีกครั้ง"}, headers=admin)).json()["code"] == "FARM_ALREADY_ARCHIVED"
    shown = (await client.get("/api/v1/admin/farms", params={"status": "ARCHIVED"})).json()["items"]
    assert [item["id"] for item in shown] == [farm_id]

    # Times that were set long ago must not start a pump on the day the farm comes back.
    back = await client.post(f"{path}/restore", json={"reason": "กลับมาใช้ใหม่"}, headers=admin)
    assert (back.status_code, back.json()["stopped_schedules"]) == (200, 1)
    async with SessionLocal() as db:
        assert (await db.get(Farm, UUID(farm_id))).status.value == "ACTIVE"
        assert not await db.scalar(select(RelaySchedule.enabled))
        assert (await db.scalars(select(AutoWatering))).all() == []
        log = await db.scalar(select(AuditLog).where(AuditLog.action == "admin.farm_archived"))
        assert log.detail == {"reason": "เจ้าของแจ้งเลิก"}


async def test_decommission_a_device_of_any_farm(client):
    farm_id = await set_up(client)
    device_id = await station(client, await as_user(client, OWNER), farm_id)
    admin = await as_user(client, ADMIN)
    path = f"/api/v1/admin/devices/{device_id}/decommission"
    assert (await client.post(path, json={"reason": "อุปกรณ์หาย"}, headers=admin)).status_code == 200
    assert (await client.post(path, json={"reason": "อุปกรณ์หาย"}, headers=admin)).json()["code"] == "DEVICE_ALREADY_DECOMMISSIONED"
    assert (await client.post(f"/api/v1/admin/devices/{uuid4()}/decommission", json={"reason": "ไม่มี"}, headers=admin)).status_code == 404
    async with SessionLocal() as db:
        record = await db.scalar(select(DecommissionRecord))
        admin_id = await db.scalar(select(User.id).where(User.email == ADMIN))
        assert (record.reason, record.actor_id) == ("อุปกรณ์หาย", admin_id)
    gone = (await client.get("/api/v1/admin/devices", params={"status": "ACTIVE"})).json()["items"]
    assert gone == []


async def test_list_of_members_and_a_change_that_is_not_possible(client):
    await set_up(client)
    admin = await as_user(client, ADMIN)
    users = (await client.get("/api/v1/admin/users", params={"search": "scientist"})).json()
    assert [(user["email"], set(user["roles"])) for user in users] == [(SCIENTIST, {"FARMER", "RESEARCHER"})]
    assert users[0]["last_login_at"] is None
    path = f"/api/v1/admin/users/{users[0]['id']}"
    assert (await client.post(f"{path}/suspend", json={"reason": "ทดสอบ"}, headers=admin)).status_code == 200
    refused = await client.post(f"{path}/reject", json={"reason": "ทดสอบ"}, headers=admin)
    assert (refused.status_code, refused.json()["code"]) == (409, "ACCOUNT_STATUS_CHANGED")
    assert (await client.post(f"{path}/approve", json={"reason": "ทดสอบ"}, headers=admin)).status_code == 200


@pytest.mark.parametrize("first, second, due", [
    ("2027-06-01", None, None),  # the newer record of the same value counts, and it has no date
    ("2027-06-01", "2027-08-01", "2027-08-01"),
])
async def test_next_calibration_date(client, first, second, due):
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    sensor = (await client.post("/api/v1/soil-sensors", json={
        "farm_id": farm_id, "device_code": "SOIL-A", "display_name": "ดิน", "sensor_type": "SOIL_7_IN_1",
    }, headers=headers)).json()["id"]

    async def calibrate(day, metric, next_due):
        return await client.post(f"/api/v1/soil-sensors/{sensor}/calibrations", json={
            "calibrated_at": f"{day}T03:00:00Z", "metric_key": metric, "next_due_on": next_due,
        }, headers=headers)

    assert (await calibrate("2026-12-01", "soil_ph", first)).json()["next_due_on"] == first
    assert (await calibrate("2026-12-20", "soil_ph", second)).status_code == 201
    assert (await calibrate("2026-12-20", "soil_ph", "2026-12-01")).status_code == 422
    device = (await client.get(f"/api/v1/devices/{sensor}")).json()
    assert device["calibration_due_on"] == due
    # Another value of the same sensor may be due earlier.
    await calibrate("2026-12-21", "soil_moisture", "2027-02-01")
    listed = (await client.get("/api/v1/devices", params={"farm_id": farm_id})).json()
    assert [item["calibration_due_on"] for item in listed] == ["2027-02-01"]


async def test_a_station_takes_no_more_sensors_than_it_can_read(client):
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    plot = (await client.post(f"/api/v1/farms/{farm_id}/plots", json={"name": "โซน 1"}, headers=headers)).json()["id"]
    device_id = await station(client, headers, farm_id, max_soil_sensors=1)
    sensors = [
        (await client.post("/api/v1/soil-sensors", json={
            "farm_id": farm_id, "device_code": f"SOIL-{number}", "display_name": "ดิน", "sensor_type": "SOIL_7_IN_1",
        }, headers=headers)).json()["id"] for number in (1, 2)
    ]

    async def install(sensor, when="2026-12-01T00:00:00Z"):
        return await client.post("/api/v1/sensor-assignments", json={
            "sensor_id": sensor, "station_id": device_id, "plot_id": plot, "valid_from": when,
        }, headers=headers)

    assert (await install(sensors[0])).status_code == 201
    refused = await install(sensors[1])
    assert (refused.status_code, refused.json()["code"]) == (409, "STATION_SENSORS_FULL")
    # Moving the sensor that is there already takes no extra place.
    assert (await install(sensors[0], "2026-12-02T00:00:00Z")).status_code == 201

    async def limit(value, target=device_id):
        return await client.patch(f"/api/v1/devices/{target}", json={"max_soil_sensors": value}, headers=headers)

    assert (await limit(2)).json()["max_soil_sensors"] == 2
    assert (await install(sensors[1])).status_code == 201
    assert (await limit(1)).json()["code"] == "STATION_SENSOR_LIMIT_TOO_LOW"
    assert (await limit(248)).status_code == 422
    assert (await limit(None)).json()["max_soil_sensors"] is None
    assert (await limit(3, sensors[0])).json()["code"] == "STATION_REQUIRED"


async def test_wiring_of_a_relay_is_noted(client):
    farm_id = await set_up(client)
    headers = await as_user(client, OWNER)
    await station(client, headers, farm_id)
    path = f"/api/v1/farms/{farm_id}/relays"
    channel = (await client.get(path)).json()[0]
    assert (channel["contact_mode"], channel["power_on_state"]) == ("NO", "OFF")
    changed = await client.patch(f"{path}/{channel['id']}", json={
        "display_name": "ปั๊มหลัก", "contact_mode": "NC", "power_on_state": "RESTORE",
    }, headers=headers)
    assert (changed.json()["contact_mode"], changed.json()["power_on_state"]) == ("NC", "RESTORE")
    kept = await client.patch(f"{path}/{channel['id']}", json={"display_name": "ปั๊มใหญ่"}, headers=headers)
    assert (kept.json()["contact_mode"], kept.json()["power_on_state"]) == ("NC", "RESTORE")
    assert (await client.patch(f"{path}/{channel['id']}", json={"display_name": "ปั๊ม", "contact_mode": "XX"}, headers=headers)).status_code == 422
