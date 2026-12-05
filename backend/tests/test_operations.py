from app.domains.operations.models import ActivityType, RelayCommandState
from app.domains.operations.schemas import DispatchRelayCommandRequest, FarmActivityCreate

from .test_auth import login, register_and_activate


def mutation_headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Origin": "http://localhost:3000"}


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


async def test_relay_pulse_timer_countdown_metadata(client):
    await register_and_activate(client)
    auth_res = await login(client)
    headers = mutation_headers(auth_res.json()["csrf_token"])

    farms_res = await client.get("/api/v1/farms")
    farm_id = farms_res.json()[0]["id"]

    plot_res = await client.post(
        f"/api/v1/farms/{farm_id}/plots",
        json={"name": "ZoneA", "area_rai": 5.0, "crop_variety": "หมอนทอง"},
        headers=headers,
    )
    plot_id = plot_res.json()["id"]

    await client.post(
        "/api/v1/weather-stations",
        json={
            "farm_id": farm_id,
            "plot_id": plot_id,
            "device_code": "WS-ZONEA-01",
            "display_name": "สถานี ZoneA",
            "model": "DuriSense WS",
        },
        headers=headers,
    )

    channels_res = await client.get(f"/api/v1/farms/{farm_id}/relays")
    assert channels_res.status_code == 200
    channels = channels_res.json()
    assert len(channels) == 4
    ch1 = channels[0]
    assert ch1["remaining_seconds"] is None
    assert ch1["auto_off_at"] is None

    # Turn ON Channel 1 with 300s (5 min) Pulse Timer
    cmd_on = await client.post(
        f"/api/v1/farms/{farm_id}/relays/{ch1['id']}/command",
        json={"target_state": "ON", "duration_seconds": 300},
        headers=headers,
    )
    assert cmd_on.status_code == 200
    cmd_body = cmd_on.json()
    assert cmd_body["duration_seconds"] == 300
    assert cmd_body["auto_off_at"] is not None
    assert 295 <= cmd_body["remaining_seconds"] <= 300

    # Verify GET /relays returns active countdown fields across page refreshes
    refreshed = (await client.get(f"/api/v1/farms/{farm_id}/relays")).json()
    ch1_after_on = next(c for c in refreshed if c["id"] == ch1["id"])
    assert ch1_after_on["reported_state"] == "ON"
    assert ch1_after_on["active_duration_seconds"] == 300
    assert ch1_after_on["auto_off_at"] is not None
    assert 290 <= ch1_after_on["remaining_seconds"] <= 300

    # Turn OFF manually -> countdown fields must clear
    cmd_off = await client.post(
        f"/api/v1/farms/{farm_id}/relays/{ch1['id']}/command",
        json={"target_state": "OFF", "duration_seconds": None},
        headers=headers,
    )
    assert cmd_off.status_code == 200

    after_off = (await client.get(f"/api/v1/farms/{farm_id}/relays")).json()
    ch1_after_off = next(c for c in after_off if c["id"] == ch1["id"])
    assert ch1_after_off["reported_state"] == "OFF"
    assert ch1_after_off["active_duration_seconds"] is None
    assert ch1_after_off["auto_off_at"] is None
    assert ch1_after_off["remaining_seconds"] is None
