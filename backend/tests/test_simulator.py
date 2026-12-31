from datetime import datetime, timedelta, timezone
import importlib.util
import re
from uuid import UUID

import pytest
from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.domains.registry.models import Device, DeviceCredential

from .conftest import use_rights_of
from .test_ingestor import SERVICES_DIR, add_station, ingestor, report_moisture, set_up_farm  # noqa: F401


@pytest.fixture(scope="module")
def simulator():
    spec = importlib.util.spec_from_file_location("device_simulator", SERVICES_DIR / "simulator" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    use_rights_of("simulator", module.engine)
    return module


async def test_simulated_devices_get_valid_unique_codes(client, simulator):
    farm, headers = await set_up_farm(client)
    # Same first six characters, which used to produce the same code twice
    for name in ("แปลงหมอนทอง 1", "แปลงหมอนทอง 2"):
        response = await client.post(
            f"/api/v1/farms/{farm['id']}/plots", json={"name": name, "area_rai": 5.0}, headers=headers
        )
        assert response.status_code == 201, response.text
    taken = await client.post("/api/v1/weather-stations", json={
        "farm_id": farm["id"], "device_code": "ws-001", "display_name": "สถานีเดิม", "model": "WS",
    }, headers=headers)
    assert taken.status_code == 201, taken.text

    for _ in range(2):  # the simulator runs this before every publish, so it must not add devices again
        async with simulator.SessionLocal() as db:
            await simulator.ensure_demo_devices(db)

    async with SessionLocal() as db:
        codes = sorted(await db.scalars(select(Device.device_code)))
    assert codes == ["SOIL-001", "SOIL-002", "WS-002", "WS-003", "ws-001"]
    assert all(re.fullmatch(r"[A-Za-z0-9._-]+", code) for code in codes)


async def test_made_up_values_never_enter_a_farm_with_a_real_board(client, simulator, ingestor, monkeypatch):  # noqa: F811
    sent = []

    class Board:
        def __init__(self, station, credential_id, password):
            self.credential_id, self.client, self.relays = credential_id, self, self

        def publish(self, topic, payload, qos):
            sent.append(topic)

        def heartbeat(self, prefix, sequence):
            pass

        def close(self):
            pass

    monkeypatch.setattr(simulator, "SimulatedStation", Board)
    orchard, headers = await set_up_farm(client)
    demo = (await client.post("/api/v1/farms", json={"tenant_id": orchard["tenant_id"], "name": "สวนทดลอง"}, headers=headers)).json()
    site = await add_station(client, headers, orchard, "A", "A")
    await add_station(client, headers, demo, "B", "B")
    connected = {}

    async def simulate():
        """The farms that got made-up values, and those shown as simulated."""
        sent.clear()
        await simulator.simulate_iteration(connected, 1, simulator.DryingSoil())
        farms = (await client.get("/api/v1/farms")).json()
        assert [(await client.get(f"/api/v1/farms/{farm['id']}")).json()["simulated"] for farm in farms] == [f["simulated"] for f in farms]
        return {topic.split("/")[2] for topic in sent}, {farm["id"] for farm in farms if farm["simulated"]}

    async def devices():
        async with SessionLocal() as db:
            return len((await db.scalars(select(Device.id).where(Device.farm_id == UUID(orchard["id"])))).all())

    both, only_demo = {orchard["id"], demo["id"]}, {demo["id"]}
    assert await simulate() == (both, both)

    credentials = f"/api/v1/weather-stations/{site['station']['id']}/credentials"
    assert (await client.post(credentials, headers=headers)).status_code == 201
    # A new plot would get a made-up station, and that would speak for every soil sensor of the farm.
    await client.post(f"/api/v1/farms/{orchard['id']}/plots", json={"name": "แปลงใหม่", "area_rai": 5.0}, headers=headers)
    before = await devices()
    assert await simulate() == (only_demo, only_demo) and await devices() == before

    # A password that no board ever used was only an attempt.
    assert (await client.delete(credentials, headers=headers)).status_code == 200
    assert await simulate() == (both, both)

    assert (await client.post(credentials, headers=headers)).status_code == 201
    async with SessionLocal() as db:
        await db.execute(update(DeviceCredential).where(DeviceCredential.issued_by.is_not(None), DeviceCredential.revoked_at.is_(None))
                         .values(created_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        await db.commit()
    await report_moisture(ingestor, site, 48.0, datetime.now(timezone.utc) - timedelta(minutes=10))
    before = await devices()
    removed = await client.request(
        "DELETE", f"/api/v1/devices/{site['station']['id']}", json={"reason": "เปลี่ยนสถานีใหม่"}, headers=headers,
    )
    assert removed.status_code == 200, removed.text
    # Also while the station is being replaced.
    assert await simulate() == (only_demo, only_demo) and await devices() == before

    # A farm that is no longer in use gets nothing more, and is gone from the list of farms.
    assert (await client.delete(f"/api/v1/farms/{demo['id']}", headers=headers)).status_code == 200
    assert await simulate() == (set(), set())
    assert not any(connected.values())
    assert (await client.get(f"/api/v1/farms/{demo['id']}")).json()["simulated"]


@pytest.mark.parametrize("utc_hour, light", [
    (22, "dark"),  # 05:00 in Thailand
    (5, "bright"),  # 12:00
    (12, "dark"),  # 19:00
    (17, "dark"),  # 00:00, already the next day
])
def test_simulated_sun_follows_thai_time(simulator, utc_hour, light):
    hour = simulator.thai_hour(datetime(2026, 12, 29, utc_hour, tzinfo=timezone.utc))
    readings = simulator.generate_weather_readings(hour)
    illuminance, uv_index = readings["illuminance"]["value"], readings["uv_index"]["value"]
    if light == "bright":
        assert illuminance >= 65000 and uv_index == 11.0
    else:
        assert illuminance == 0 and uv_index == 0
