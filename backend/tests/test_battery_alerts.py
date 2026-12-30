"""A station with a low battery raises one alert, without a rule. The reports come in through the real ingestor."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domains.alerts.models import AlertEvent

from .test_ingestor import add_station, ingestor, publish, set_up_farm  # noqa: F401
from .test_simulator import simulator  # noqa: F401

START = datetime.now(timezone.utc) - timedelta(hours=5)


class Station:
    def __init__(self, client, ingestor, farm, headers, site):  # noqa: F811
        self.client, self.ingestor, self.farm, self.headers, self.site = client, ingestor, farm, headers, site

    async def report(self, minute, **values):
        await publish(self.ingestor, f"{self.site['topic']}/status", {
            "schema_version": "2.0", "message_id": uuid4().hex, "station_id": self.site["station"]["device_code"],
            "observed_at": (START + timedelta(minutes=minute)).isoformat(), **values,
        })

    async def alerts(self):
        """Oldest first."""
        async with SessionLocal() as db:
            events = (await db.scalars(select(AlertEvent).order_by(AlertEvent.created_at))).all()
            assert all(event.device_notice == "LOW_BATTERY" for event in events)
            return [event.state.value for event in events]

    async def close(self):
        [event, *_] = (await self.client.get(f"/api/v1/farms/{self.farm['id']}/alerts/events")).json()
        response = await self.client.post(
            f"/api/v1/farms/{self.farm['id']}/alerts/events/{event['id']}/resolve", json={"reason": "จะเปลี่ยนพรุ่งนี้"}, headers=self.headers
        )
        assert response.status_code == 200, response.text


@pytest.fixture
async def station(client, ingestor):  # noqa: F811
    farm, headers = await set_up_farm(client)
    return Station(client, ingestor, farm, headers, await add_station(client, headers, farm, "Plot", "A"))


async def test_percentage_opens_and_closes_one_alert(station):
    await station.report(0, battery_pct=45)
    assert await station.alerts() == []
    await station.report(10, battery_pct=19)
    await station.report(20, battery_pct=18)
    [event] = (await station.client.get(f"/api/v1/farms/{station.farm['id']}/alerts/events")).json()
    assert (event["title"], event["severity"], event["triggered_value"]) == ("แบตเตอรี่ของ Station A อ่อน", "WARNING", 19)
    assert "เหลือ 19%" in event["message"]
    assert len((await station.client.get("/api/v1/notifications/inbox")).json()) == 1

    await station.report(30, battery_pct=21)  # not good enough yet, or the alert would come and go
    assert await station.alerts() == ["OPEN"]
    await station.report(40, battery_pct=80)
    assert await station.alerts() == ["RESOLVED"]
    await station.report(50, battery_pct=15)
    assert await station.alerts() == ["RESOLVED", "OPEN"]


async def test_station_that_only_says_good_or_low(station):
    path = f"/api/v1/farms/{station.farm['id']}/health/summary"
    await station.report(0, battery_ok=1)
    summary = (await station.client.get(path)).json()
    assert (summary["stations"][0]["battery_status"], summary["low_battery_count"]) == ("GOOD", 0)
    await station.report(290, battery_ok=False)
    assert await station.alerts() == ["OPEN"]
    summary = (await station.client.get(path)).json()
    shown = summary["stations"][0]
    assert (shown["battery_pct"], shown["battery_status"], shown["status"]) == (None, "LOW", "DEGRADED")
    assert summary["low_battery_count"] == 1
    detail = (await station.client.get(f"/api/v1/devices/{station.site['station']['id']}/health/detail")).json()
    assert [item["battery_status"] for item in detail["recent_history"]] == ["LOW", "GOOD"]

    await station.report(295, rssi_dbm=-60)  # says nothing about the battery
    assert await station.alerts() == ["OPEN"]
    await station.report(299, battery_ok=True)
    assert await station.alerts() == ["RESOLVED"]


async def test_delayed_report_changes_nothing(station):
    await station.report(60, battery_ok=True)
    await station.report(30, battery_ok=False)
    assert await station.alerts() == []
    await station.report(90, battery_ok=False)
    await station.report(80, battery_ok=True)
    assert await station.alerts() == ["OPEN"]


async def test_alert_closed_by_a_person_waits_for_a_good_battery(station):
    await station.report(0, battery_pct=10)
    await station.close()
    await station.report(10, battery_pct=9)
    assert await station.alerts() == ["RESOLVED"]
    await station.report(20, battery_pct=90)
    await station.report(30, battery_pct=12)
    assert await station.alerts() == ["RESOLVED", "OPEN"]


def test_pump_runs_between_two_values_count(simulator):  # noqa: F811
    relays = simulator.RelaySimulator.__new__(simulator.RelaySimulator)
    relays.scenario, relays.runs = "ack", {}
    relays.note_run(1, "ON", START)
    assert relays.water_runs(1) == [(START, None)]
    relays.note_run(1, "OFF", START + timedelta(minutes=5))
    relays.note_run(1, "ON", START + timedelta(minutes=30))
    assert relays.water_runs(1) == [(START, START + timedelta(minutes=5)), (START + timedelta(minutes=30), None)]
    assert relays.water_runs(2) == []
    relays.note_run(1, "OFF", START + timedelta(hours=2))
    assert relays.water_runs(1) == [(START + timedelta(minutes=30), START + timedelta(hours=2))]  # the old one is gone
    relays.scenario = "no_water"
    assert relays.water_runs(1) == []
