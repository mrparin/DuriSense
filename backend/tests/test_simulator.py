from datetime import datetime, timezone
import importlib.util
import re

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domains.registry.models import Device

from .test_ingestor import SERVICES_DIR, set_up_farm


@pytest.fixture(scope="module")
def simulator():
    spec = importlib.util.spec_from_file_location("device_simulator", SERVICES_DIR / "simulator" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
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
        async with SessionLocal() as db:
            await simulator.ensure_demo_devices(db)

    async with SessionLocal() as db:
        codes = sorted(await db.scalars(select(Device.device_code)))
    assert codes == ["SOIL-001", "SOIL-002", "WS-002", "WS-003", "ws-001"]
    assert all(re.fullmatch(r"[A-Za-z0-9._-]+", code) for code in codes)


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
