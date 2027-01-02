"""The system may open a pump only when everything speaks for it, and has to stop by itself when a run does not work out.

The rounds run through the ingestor's real entry points, with the clock set by the test.
"""
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.api.errors import APIError
from app.db.session import SessionLocal
from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.identity.models import AuditLog, User
from app.domains.operations import service, watering_modes
from app.domains.operations.models import AutoWatering, RelayChannel, RelayCommand, RelaySchedule
from app.domains.operations.schemas import RelayChannelUpdate
from app.domains.registry.models import Device, DeviceCredential
from app.domains.telemetry import auto_watering, watering_alerts
from app.domains.telemetry.models import SensorReading
from tests.test_auth import login
from tests.test_ingestor import ingestor  # noqa: F401
from tests.test_operations import device_ack, station_reports
from tests.test_registry import mutation_headers, register_tenant_colleague
from tests.test_simulator import simulator  # noqa: F401
from tests.test_soil_forecast import NOW, orchard, set_stage  # noqa: F401
from tests.test_watering_alerts import DRY, LIMIT, alerts, dry_orchard  # noqa: F401

pytestmark = pytest.mark.asyncio
MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)


async def give_password(station_id: str, issued_by: UUID | None) -> None:
    """None: the simulator plays the station. Otherwise a person made the password, for a real board."""
    async with SessionLocal() as db:
        await db.execute(update(DeviceCredential).where(DeviceCredential.device_id == UUID(station_id)).values(revoked_at=NOW))
        db.add(DeviceCredential(device_id=UUID(station_id), secret_hash=str(uuid4()), issued_by=issued_by, created_at=NOW))
        await db.commit()


@pytest_asyncio.fixture
async def farm(dry_orchard, ingestor, monkeypatch, sent_relay_messages):  # noqa: F811
    """A simulated farm whose soil is too dry, with a pump that is off."""
    await give_password(dry_orchard.station_id, None)
    pump, other = (await dry_orchard.get(f"farms/{dry_orchard.farm_id}/relays")).json()[:2]
    await station_reports(dry_orchard.station_id, at=NOW)

    class Farm:
        orchard, path, sent = dry_orchard, f"farms/{dry_orchard.farm_id}", sent_relay_messages

        @staticmethod
        def clock(now):
            for module in (ingestor, watering_modes, service):
                monkeypatch.setattr(module, "now_utc", lambda: now)

        @staticmethod
        async def choose(mode="AUTO", **body):
            if mode == "AUTO":
                body = {"channel_id": pump["id"], "max_minutes": 240, **body}
            return await dry_orchard.put(f"{Farm.path}/plots/{dry_orchard.plot_id}/watering-mode", mode=mode, **body)

        @staticmethod
        async def plot() -> dict:
            return (await dry_orchard.get(f"{Farm.path}/watering-modes")).json()["plots"][0]

        @staticmethod
        async def look(now=NOW, pump_heard=True):
            """One round over the plots and one over the pumps."""
            Farm.clock(now)
            if pump_heard:
                await station_reports(dry_orchard.station_id, at=now)
            await ingestor.run_watering_once()
            await ingestor.run_schedules_once()

        @staticmethod
        async def follow_pump(now):
            Farm.clock(now)
            await ingestor.run_schedules_once()

        @staticmethod
        async def answer(at=NOW, **ack):
            await device_ack(pump, Farm.sent[-1][1]["command_id"], at=at, **ack)

    Farm.pump, Farm.other = pump, other
    Farm.clock(NOW)
    return Farm


async def told(notice: str) -> list[AlertEvent]:
    return [alert for alert in await alerts() if alert.watering_notice == notice]


async def test_a_dry_plot_is_watered_once_a_day_and_the_soil_is_checked(farm):
    assert (await farm.plot())["mode"] == "MANUAL"
    chosen = await farm.choose()
    assert chosen.status_code == 200, chosen.text
    assert (chosen.json()["auto_available"], chosen.json()["plots"][0]["mode"]) == (True, "AUTO")
    assert farm.sent == []  # choosing opens nothing yet
    assert (await farm.orchard.forecast())["auto_watering"] is True

    await farm.look()
    [(topic, order)] = farm.sent
    minutes = round((await farm.plot())["minutes_now"])
    assert topic.endswith("/WS-F/relay/command")
    assert (order["relay_channel"], order["desired_state"], order["duration_seconds"]) == (1, "ON", minutes * 60)
    [run] = await alerts()  # and nobody is asked to water as well
    assert (run.watering_notice, run.severity, run.state) == ("AUTO_WATERING", AlertSeverity.INFO, AlertState.OPEN)
    assert f"{DRY[-1]:.1f}% ต่ำกว่าเกณฑ์ {LIMIT:g}%" in run.message and f"สั่งเปิด {farm.pump['display_name']} {minutes} นาที" in run.message
    async with SessionLocal() as db:
        [command] = await db.scalars(select(RelayCommand))
        assert command.issued_by_id == (await db.scalar(select(AutoWatering))).updated_by_id

    await farm.answer()
    await farm.follow_pump(NOW + MINUTE)
    assert (await farm.plot())["last_run_state"] == "SOAKING"
    # A rise that is too small to be the water, and the rounds that go on meanwhile.
    await farm.orchard.measure([DRY[-1] + 0.8], hours_ago=-1)
    await farm.look(NOW + HOUR)
    assert (len(farm.sent), (await farm.plot())["last_run_state"]) == (1, "SOAKING")

    await farm.orchard.measure([75.0], hours_ago=-2)
    await farm.look(NOW + 2 * HOUR)
    plot = await farm.plot()
    assert (plot["mode"], plot["last_run_state"], plot["last_run_to_pct"]) == ("AUTO", "WETTED", 75.0)
    [run] = await alerts()
    assert run.state is AlertState.RESOLVED and run.resolve_reason.startswith("ดินเปียกแล้ว")

    # Dry again on the next day.
    await farm.orchard.measure([DRY[-1]] * 4, hours_ago=-24)
    await farm.look(NOW + DAY)
    assert len(farm.sent) == 2


async def test_no_second_run_on_the_same_day(farm, monkeypatch):
    monkeypatch.setattr(auto_watering, "SOAK_TIME", timedelta(0))
    await farm.choose()
    async with SessionLocal() as db:
        (await db.scalar(select(AutoWatering))).last_run_at = NOW
        await db.commit()
    await farm.look()
    assert farm.sent == []
    [alert] = await told("WATER_NOW")
    assert "รอบนี้ระบบไม่ได้สั่งปั๊ม เพราะวันนี้ระบบสั่งปั๊มไปแล้ว 1 รอบ" in alert.message


async def test_the_longest_time_is_kept(farm):
    await farm.choose(max_minutes=5)
    await farm.look()
    assert farm.sent[0][1]["duration_seconds"] == 300
    [run] = await alerts()
    assert "แต่ตั้งไว้ไม่เกิน 5 นาที" in run.message


async def test_a_real_board_is_never_ordered(farm):
    async with SessionLocal() as db:
        person = await db.scalar(select(User.id))
    await give_password(farm.orchard.station_id, person)
    refused = await farm.choose()
    assert (refused.status_code, refused.json()["code"]) == (409, "AUTO_WATERING_SIMULATED_ONLY")
    assert (await farm.orchard.get(f"{farm.path}/watering-modes")).json()["auto_available"] is False

    # Switched on while the farm was simulated, and then a real board was connected.
    await give_password(farm.orchard.station_id, None)
    assert (await farm.choose()).status_code == 200
    await give_password(farm.orchard.station_id, person)
    await farm.look()
    assert farm.sent == []
    plot = await farm.plot()
    assert plot["mode"] == "MANUAL" and "อุปกรณ์จริง" in plot["stop_reason"]
    assert len(await told("AUTO_STOPPED")) == 1
    # People are asked instead, right away.
    assert len(await told("WATER_NOW")) == 1


async def test_one_real_board_in_the_farm_is_enough_to_refuse(farm):
    async with SessionLocal() as db:
        person = await db.scalar(select(User.id))
    second = await farm.orchard.post("weather-stations", farm_id=farm.orchard.farm_id, device_code="WS-REAL", display_name="สถานีจริง", model="WS")
    assert (await farm.choose()).status_code == 200
    await give_password(second.json()["id"], person)
    assert (await farm.choose()).json()["code"] == "AUTO_WATERING_SIMULATED_ONLY"
    await farm.look()
    assert farm.sent == [] and (await farm.plot())["mode"] == "MANUAL"


async def _pump_is_on(farm):
    await station_reports(farm.orchard.station_id, state="ON", at=NOW)


async def _pump_is_silent(farm):
    await station_reports(farm.orchard.station_id, at=NOW - 6 * MINUTE)


async def _pump_has_times(farm):
    async with SessionLocal() as db:
        auto = await db.scalar(select(AutoWatering))
        db.add(RelaySchedule(
            tenant_id=auto.tenant_id, farm_id=auto.farm_id, channel_id=auto.channel_id, start_time="06:00", end_time="06:30",
            days=[0], enabled=True, effective_from=NOW + DAY, updated_by_id=auto.updated_by_id,
        ))
        await db.commit()


async def _somebody_watered(farm):
    async with SessionLocal() as db:
        auto = await db.scalar(select(AutoWatering))
        db.add(RelayCommand(
            tenant_id=auto.tenant_id, farm_id=auto.farm_id, channel_id=auto.channel_id, issued_by_id=auto.updated_by_id,
            target_state="ON", duration_seconds=600, state="ACKNOWLEDGED", created_at=NOW - 2 * HOUR, acknowledged_at=NOW - 2 * HOUR,
        ))
        await db.commit()


async def _emitters_unknown(farm):
    assert (await farm.orchard.change_plot(emitter_lph=None)).status_code == 200


async def _second_sensor_without_history(farm):
    created = await farm.orchard.post(
        "soil-sensors", farm_id=farm.orchard.farm_id, plot_id=farm.orchard.plot_id, device_code="SOIL-2", display_name="ดิน 2",
        sensor_type="SOIL_7_IN_1", modbus_address=2,
    )
    assert created.status_code == 201


async def _second_sensor_with_a_few_hours(farm):
    await _second_sensor_without_history(farm)
    async with SessionLocal() as db:
        first = list(await db.scalars(select(SensorReading).order_by(SensorReading.observed_at.desc()).limit(30)))
        second = await db.scalar(select(Device.id).where(Device.device_code == "SOIL-2"))
        for reading in first:
            db.add(SensorReading(
                id=uuid4(), tenant_id=reading.tenant_id, farm_id=reading.farm_id, plot_id=reading.plot_id, station_id=reading.station_id,
                sensor_id=second, publisher_type="SOIL_SENSOR", metric_key="soil_moisture", raw_value=reading.raw_value, unit="%",
                quality="valid", observed_at=reading.observed_at, received_at=reading.received_at,
            ))
        await db.commit()


@pytest.mark.parametrize(("prepare", "reason"), [
    (_pump_is_on, "เปิดอยู่แล้ว"),
    (_pump_is_silent, "มาเกิน 5 นาที"),
    (_pump_has_times, "มีเวลาเปิดปิดที่ตั้งไว้อยู่แล้ว"),
    (_somebody_watered, "เพิ่งเปิด"),
    (_emitters_unknown, "ไม่ครบ"),
    (_second_sensor_without_history, "ดิน 2 ไม่มีค่าใหม่หรือค่าผิดปกติ"),
    (_second_sensor_with_a_few_hours, "ดิน 2 มีข้อมูลไม่ถึง 3 วัน"),
])
async def test_in_doubt_people_are_asked_instead(farm, prepare, reason):
    assert (await farm.choose()).status_code == 200
    await prepare(farm)
    await farm.look(pump_heard=False)
    assert farm.sent == []
    [alert] = await told("WATER_NOW")
    assert "รอบนี้ระบบไม่ได้สั่งปั๊ม เพราะ" in alert.message and reason in alert.message
    assert (await farm.plot())["mode"] == "AUTO"  # it may do so when the doubt is gone


async def test_no_order_on_an_old_value(farm):
    await farm.choose()
    await farm.look(NOW + 3 * HOUR)
    assert farm.sent == []
    [alert] = await told("WATER_NOW")
    assert "ค่าล่าสุดของ" in alert.message and "เก่าเกินไป" in alert.message


@pytest.mark.parametrize("stage", ["FLOWER_INDUCTION", "FIRST_WATERING"])
async def test_no_order_while_the_stage_decides(farm, stage):
    await farm.choose()
    await set_stage(farm.orchard, stage, 0)
    await farm.look()
    assert farm.sent == [] and await told("AUTO_WATERING") == []


async def test_no_order_at_night(farm, monkeypatch):
    monkeypatch.setattr(watering_alerts, "UNTIL_HOUR", 0)
    await farm.choose()
    await farm.look()
    assert farm.sent == []


@pytest.mark.parametrize("refused", [True, False])
async def test_a_pump_that_does_not_open_ends_it(farm, refused):
    await farm.choose()
    await farm.look()
    if refused:
        await farm.answer(accepted=False, reported="OFF", message="ปั๊มมีน้ำไม่พอ")
    else:
        async with SessionLocal() as db:
            (await db.scalar(select(RelayCommand))).created_at = NOW - MINUTE
            await db.commit()
        await farm.orchard.get(f"{farm.path}/relays")  # notices that no answer came
    await farm.follow_pump(NOW + MINUTE)
    plot = await farm.plot()
    assert (plot["mode"], plot["last_run_state"]) == ("MANUAL", "FAILED")
    assert ("ปั๊มมีน้ำไม่พอ" if refused else "ไม่ตอบกลับ") in plot["stop_reason"]
    [stopped] = await told("AUTO_STOPPED")
    assert stopped.severity is AlertSeverity.CRITICAL
    assert (await told("AUTO_WATERING"))[0].state is AlertState.RESOLVED
    await farm.look(NOW + DAY)
    assert len(farm.sent) == 1


async def test_taking_the_limit_away_ends_it_and_says_so(farm):
    await farm.choose()
    await farm.orchard.change_plot(water_below_pct=None)
    await farm.look()
    plot = await farm.plot()
    assert (plot["mode"], plot["missing"]) == ("MANUAL", ["WATER_LIMIT"]) and "ไม่ได้ตั้งเกณฑ์ให้น้ำ" in plot["stop_reason"]
    assert farm.sent == [] and len(await told("AUTO_STOPPED")) == 1


async def test_soil_that_stays_dry_ends_it(farm):
    await farm.choose()
    await farm.look()
    await farm.answer()
    await farm.follow_pump(NOW + MINUTE)
    await farm.orchard.measure([DRY[-1] - 0.05 * hour for hour in range(1, 11)], hours_ago=-10)
    run_minutes = farm.sent[0][1]["duration_seconds"] / 60
    await farm.look(NOW + 6 * HOUR + (run_minutes - 2) * MINUTE)
    assert (await farm.plot())["mode"] == "AUTO"
    await farm.look(NOW + 6 * HOUR + (run_minutes + 2) * MINUTE)
    plot = await farm.plot()
    assert (plot["mode"], plot["last_run_state"]) == ("MANUAL", "FAILED") and "ความชื้นดินไม่เพิ่มขึ้น" in plot["stop_reason"]
    assert len(await told("AUTO_STOPPED")) == 1 and len(await told("WATER_NOW")) == 1
    await farm.look(NOW + DAY)
    assert len(farm.sent) == 1

    # Switching it on again is a decision of a person, and closes the matter.
    await station_reports(farm.orchard.station_id, at=NOW + DAY)
    assert (await farm.choose()).json()["plots"][0]["stop_reason"] is None
    assert (await told("AUTO_STOPPED"))[0].state is AlertState.RESOLVED


async def test_a_pump_that_stays_on_ends_it(farm):
    await farm.choose()
    await farm.look()
    await farm.answer()
    await farm.follow_pump(NOW + MINUTE)
    over = NOW + farm.sent[0][1]["duration_seconds"] / 60 * MINUTE + 3 * MINUTE
    await station_reports(farm.orchard.station_id, state="ON", at=over)
    await farm.follow_pump(over)
    plot = await farm.plot()
    assert plot["mode"] == "MANUAL" and "ไม่ยืนยันว่า" in plot["stop_reason"]
    # Not before somebody has seen to the pump.
    assert (await farm.choose()).json()["code"] == "AUTO_WATERING_PUMP_UNCONFIRMED"


async def test_a_person_at_the_pump_takes_over(farm):
    await farm.choose()
    await farm.look()
    await farm.answer()
    await farm.follow_pump(NOW + MINUTE)
    farm.clock(NOW + 2 * MINUTE)
    off = await farm.orchard.post(f"{farm.path}/relays/{farm.pump['id']}/command", target_state="OFF")
    assert off.status_code == 202
    await farm.follow_pump(NOW + 2 * MINUTE)
    plot = await farm.plot()
    assert (plot["mode"], plot["last_run_state"]) == ("MANUAL", "LEFT") and "มีคนสั่ง" in plot["stop_reason"]
    assert (await told("AUTO_STOPPED"))[0].severity is AlertSeverity.INFO


async def test_choosing_manual_closes_the_pump_the_system_opened(farm):
    assert (await farm.choose("MANUAL")).status_code == 200  # nothing to do yet
    await farm.choose()
    await farm.look()
    await farm.answer()
    farm.clock(NOW + 2 * MINUTE)
    left = await farm.choose("MANUAL")
    assert left.status_code == 200
    plot = left.json()["plots"][0]
    assert (plot["mode"], plot["last_run_state"], plot["stop_reason"], plot["max_minutes"]) == ("MANUAL", "LEFT", None, 240)
    assert [message["desired_state"] for _, message in farm.sent] == ["ON", "OFF"]
    assert await told("AUTO_STOPPED") == [] and (await told("AUTO_WATERING"))[0].state is AlertState.RESOLVED
    # A second time there is nothing to close any more.
    await farm.choose("MANUAL")
    assert len(farm.sent) == 2


async def test_what_is_needed_before_it_can_be_chosen(farm):
    times = f"{farm.path}/relays/{farm.pump['id']}/schedules"
    planned = await farm.orchard.post(times, start_time="06:00", end_time="06:30", days=[0])
    assert (await farm.choose()).json()["code"] == "AUTO_WATERING_HAS_SCHEDULES"
    changed = await farm.orchard.put(f"{times}/{planned.json()['id']}", start_time="06:00", end_time="06:30", days=[0], enabled=False)
    assert changed.status_code == 200

    await farm.orchard.change_plot(canopy_width_m=None)
    assert (await farm.plot())["missing"] == ["CANOPY_WIDTH"]
    assert (await farm.choose()).json()["code"] == "AUTO_WATERING_INCOMPLETE"
    await farm.orchard.change_plot(canopy_width_m=6, water_below_pct=None)
    assert (await farm.plot())["missing"] == ["WATER_LIMIT"]
    assert (await farm.choose()).json()["code"] == "AUTO_WATERING_INCOMPLETE"
    await farm.orchard.change_plot(water_below_pct=50)

    # On a normally closed contact "on" would stop the pump and "off" would run it.
    async def contact(mode):
        async with SessionLocal() as db:
            await db.execute(update(RelayChannel).where(RelayChannel.id == UUID(farm.pump["id"])).values(contact_mode=mode))
            await db.commit()

    await contact("NC")
    assert (await farm.choose()).json()["code"] == "AUTO_WATERING_NEEDS_NO"
    await contact("NO")

    assert (await farm.choose(channel_id=str(uuid4()))).status_code == 404
    for wrong in ({"max_minutes": 0}, {"max_minutes": 241}, {"max_minutes": None}, {"channel_id": None}):
        assert (await farm.choose(**wrong)).status_code == 422
    assert (await farm.choose()).status_code == 200

    async with SessionLocal() as db:
        owner = await db.scalar(select(User).order_by(User.created_at).limit(1))
        rewired = RelayChannelUpdate(display_name="ปั๊มหลัก", contact_mode="NC")
        with pytest.raises(APIError) as refused:
            await service.rename_relay_channel(db, UUID(farm.orchard.farm_id), UUID(farm.pump["id"]), rewired, owner)
    assert refused.value.code == "AUTO_WATERING_NEEDS_NO"

    # Times and the system would open the same pump twice.
    clash = await farm.orchard.put(f"{times}/{planned.json()['id']}", start_time="06:00", end_time="06:30", days=[0], enabled=True)
    assert (clash.status_code, clash.json()["code"]) == (409, "RELAY_SCHEDULE_AUTO_WATERING")

    plot = await farm.orchard.post(f"{farm.path}/plots", name="แปลงใต้", canopy_width_m=6, emitters_per_tree=2, emitter_lph=120, watering_every_days=3, water_below_pct=50)
    assert plot.status_code == 201, plot.text
    await farm.orchard.post("soil-sensors", farm_id=farm.orchard.farm_id, plot_id=plot.json()["id"], device_code="SOIL-S", display_name="ดินใต้", sensor_type="SOIL_7_IN_1", modbus_address=3)
    same_pump = await farm.orchard.put(f"{farm.path}/plots/{plot.json()['id']}/watering-mode", mode="AUTO", channel_id=farm.pump["id"], max_minutes=30)
    assert (same_pump.status_code, same_pump.json()["code"]) == (409, "AUTO_WATERING_CHANNEL_IN_USE")

    async with SessionLocal() as db:
        entries = list(await db.scalars(select(AuditLog).where(AuditLog.action == "operations.watering_mode_changed")))
    assert [entry.detail["mode"] for entry in entries] == ["AUTO"]


async def test_minutes_of_every_stage(farm):
    plot = await farm.plot()
    stages = {item["stage"]: item for item in plot["stages"]}
    assert list(stages) == [
        "BRANCH", "FLOWER_INDUCTION", "FIRST_WATERING", "FLOWERING", "FRUIT_SET", "YOUNG_FRUIT", "FRUIT_GROWTH", "RIPENING",
    ]
    now, first = stages["FRUIT_GROWTH"], stages["FIRST_WATERING"]
    assert (plot["growth_stage"], plot["every_days"]) == ("FRUIT_GROWTH", 3)
    assert now["minutes_low"] == now["minutes_high"] == pytest.approx(plot["minutes_now"])
    # 2 heads of 120 litres an hour give 4 litres a minute.
    assert now["litres_low"] == pytest.approx(4 * now["minutes_low"])
    assert (first["minutes_low"], first["minutes_high"], first["litres_low"], first["litres_high"]) == (75, 100, 300, 400)
    assert stages["FLOWER_INDUCTION"]["minutes_high"] == 0
    assert stages["YOUNG_FRUIT"]["minutes_low"] == pytest.approx(0.95 * now["minutes_low"])

    # The first watering does not depend on the canopy.
    await farm.orchard.change_plot(canopy_width_m=None)
    assert [item["stage"] for item in (await farm.plot())["stages"]] == ["FLOWER_INDUCTION", "FIRST_WATERING"]


async def test_simulated_soil_dries_and_gets_wet_only_where_the_system_waters(farm, simulator):  # noqa: F811
    plot, station = UUID(farm.orchard.plot_id), UUID(farm.orchard.station_id)
    async with simulator.SessionLocal() as db:
        assert await simulator.pumps_of_auto_plots(db) == {}
        await farm.choose()
        assert await simulator.pumps_of_auto_plots(db) == {plot: (station, 1, False)}

        soil, sensor = simulator.DryingSoil(), UUID(farm.orchard.sensor_id)
        begin = await soil.moisture(db, sensor, NOW, [])
        assert begin == pytest.approx(DRY[-1])  # goes on from the newest stored value
        dry = await soil.moisture(db, sensor, NOW + HOUR, [])
        assert 0.19 <= begin - dry <= 0.91
        still_open = [(NOW + HOUR, None)]
        wet = await soil.moisture(db, sensor, NOW + HOUR + 15 * MINUTE, still_open)
        assert wet - dry == pytest.approx(10.5)
        assert await soil.moisture(db, sensor, NOW + 3 * HOUR, still_open) == soil.WETTEST

    await farm.choose("MANUAL")
    async with simulator.SessionLocal() as db:
        assert await simulator.pumps_of_auto_plots(db) == {plot: (station, 1, True)}
        # No sudden drop to the usual level, which would look like a broken sensor.
        dry = await soil.moisture(db, sensor, NOW + 4 * HOUR, [], True)
        assert 0.19 <= soil.WETTEST - dry <= 0.91
        assert await soil.moisture(db, sensor, NOW + 9 * DAY, [], True) is None


async def test_only_owner_and_manager_choose(client, farm):
    tenant_id = (await farm.orchard.get(farm.path)).json()["tenant_id"]
    client.cookies.clear()
    worker = await register_tenant_colleague(client, tenant_id, email="worker@example.com", name="Worker", farm_name="Worker Farm")
    url = f"/api/v1/{farm.path}/plots/{farm.orchard.plot_id}/watering-mode"
    body = {"mode": "AUTO", "channel_id": farm.pump["id"], "max_minutes": 30}

    async def attempt():
        client.cookies.clear()
        headers = mutation_headers((await login(client, email=worker["email"])).json()["csrf_token"])
        return await client.put(url, json=body, headers=headers), await client.get(f"/api/v1/{farm.path}/watering-modes")

    changed, seen = await attempt()
    assert (changed.status_code, seen.status_code) == (404, 404)
    client.cookies.clear()
    owner = mutation_headers((await login(client)).json()["csrf_token"])
    added = await client.post(f"/api/v1/{farm.path}/memberships", json={"email": worker["email"], "role": "MEMBER"}, headers=owner)
    assert added.status_code == 201
    changed, seen = await attempt()
    assert (changed.status_code, changed.json()["code"]) == (403, "FARM_MANAGER_REQUIRED")
    assert seen.status_code == 200 and seen.json()["can_control"] is False
