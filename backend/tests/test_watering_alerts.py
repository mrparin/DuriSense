"""People hear when a plot needs water and for how long. No alert may ask for water against the stage or on a faulty sensor."""
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domains.alerts.emails import assign_recipients
from app.domains.alerts.models import AlertEmail, AlertEvent, AlertSeverity, AlertState
from app.domains.operations.models import RelayCommand
from app.domains.registry.models import Device, DeviceStatus
from app.domains.telemetry import watering_alerts
from app.domains.telemetry.watering_alerts import farms_to_advise, report_watering
from tests.test_ingestor import ingestor  # noqa: F401
from tests.test_soil_forecast import HISTORY, NOW, drying_soil, orchard, set_stage  # noqa: F401

DRY = drying_soil(HISTORY, last_wetting_ago=60)
LIMIT = round(DRY[-1] + 1, 1)


@pytest_asyncio.fixture
async def dry_orchard(orchard, monkeypatch):  # noqa: F811
    """Soil below the limit of the plot. The tests may run at night."""
    monkeypatch.setattr(watering_alerts, "FROM_HOUR", 0)
    monkeypatch.setattr(watering_alerts, "UNTIL_HOUR", 24)
    await orchard.measure(DRY)
    changed = await orchard.change_plot(
        water_below_pct=LIMIT, canopy_width_m=6, emitters_per_tree=2, emitter_lph=120, watering_every_days=3, growth_stage="FRUIT_GROWTH",
    )
    assert changed.status_code == 200
    await set_stage(orchard, "FRUIT_GROWTH", 30)
    return orchard


async def look(orchard, now=NOW) -> list[tuple[str, str]]:  # noqa: F811
    async with SessionLocal() as db:
        result = await report_watering(db, UUID(orchard.farm_id), now)
        await db.commit()
        assert result.orders == []
        return [(event.watering_notice, event.state.value) for event in result.alerts]


async def alerts() -> list[AlertEvent]:
    async with SessionLocal() as db:
        return list(await db.scalars(select(AlertEvent).order_by(AlertEvent.created_at, AlertEvent.watering_notice)))


@pytest.mark.asyncio
async def test_alert_says_when_and_how_long(dry_orchard):
    async with SessionLocal() as db:
        assert await farms_to_advise(db) == [UUID(dry_orchard.farm_id)]
    assert await look(dry_orchard) == [("WATER_NOW", "OPEN")]
    [alert] = await alerts()
    assert alert.title == "ถึงเวลาให้น้ำแปลง แปลงเหนือ"
    plan = (await dry_orchard.forecast())["watering"]
    # 2 heads of 120 litres an hour give 4 litres a minute.
    assert plan["should_take_minutes"] == pytest.approx(3 * plan["give_litres_a_day"] / 4)
    minutes = plan["should_take_minutes"]
    expected = f"{round(minutes)} นาที" if minutes < 120 else f"{minutes / 60:.1f} ชั่วโมง".replace(".0 ", " ")
    assert f"ระยะขยายผล ถ้าให้น้ำทุก 3 วัน ควรเปิดครั้งละราว {expected}" in alert.message
    assert f"{DRY[-1]:.1f}% ต่ำกว่าเกณฑ์ {LIMIT:g}%" in alert.message
    assert "ระบบไม่ได้สั่งปั๊มให้" in alert.message
    assert (alert.severity, str(alert.plot_id), str(alert.source_device_id)) == (
        AlertSeverity.WARNING, dry_orchard.plot_id, dry_orchard.sensor_id,
    )
    # And that is true.
    async with SessionLocal() as db:
        assert await db.scalar(select(RelayCommand)) is None
    # Asked again, it says nothing new.
    assert await look(dry_orchard, NOW + timedelta(minutes=15)) == []


@pytest.mark.asyncio
async def test_ingestor_saves_the_alert_although_another_farm_fails(dry_orchard, ingestor, monkeypatch):  # noqa: F811
    async def with_an_unknown_farm(db):
        return [uuid4(), *await farms_to_advise(db)]

    monkeypatch.setattr(ingestor, "farms_to_advise", with_an_unknown_farm)
    monkeypatch.setattr(ingestor, "now_utc", lambda: NOW)
    await ingestor.run_watering_once()
    [alert] = await alerts()
    assert alert.watering_notice == "WATER_NOW"
    # The people of the farm hear of it by e-mail as well.
    async with SessionLocal() as db:
        await assign_recipients(db, NOW)
        await db.commit()
        assert [email.event_id for email in await db.scalars(select(AlertEmail))] == [alert.id]


@pytest.mark.asyncio
async def test_alert_without_emitters_says_what_is_missing(dry_orchard):
    await dry_orchard.change_plot(emitter_lph=None)
    await look(dry_orchard)
    assert "ถ้ากรอกหัวจ่ายน้ำ" in (await alerts())[0].message


@pytest.mark.asyncio
async def test_alert_closes_when_the_soil_got_wet(dry_orchard):
    await look(dry_orchard)
    await dry_orchard.measure([75.0, 85.0], hours_ago=-2)
    later = NOW + timedelta(hours=2)
    assert await look(dry_orchard, later) == [("WATER_NOW", "RESOLVED")]
    [alert] = await alerts()
    assert alert.resolve_reason.startswith("ดินเปียกแล้วเมื่อ ")
    assert await look(dry_orchard, later) == []


@pytest.mark.asyncio
async def test_swinging_around_the_limit_is_no_new_alert(dry_orchard):
    await look(dry_orchard)
    # A little above the limit is not enough to close it.
    await dry_orchard.change_plot(water_below_pct=round(DRY[-1] - 0.3, 1))
    assert await look(dry_orchard, NOW + timedelta(minutes=15)) == []
    await dry_orchard.change_plot(water_below_pct=round(DRY[-1] - 0.6, 1))
    assert await look(dry_orchard, NOW + timedelta(minutes=30)) == [("WATER_NOW", "RESOLVED")]
    assert (await alerts())[0].resolve_reason.endswith("ไม่ต่ำกว่าเกณฑ์แล้ว")
    await dry_orchard.change_plot(water_below_pct=LIMIT)
    assert await look(dry_orchard, NOW + timedelta(minutes=45)) == []


@pytest.mark.asyncio
async def test_no_alert_without_a_limit(dry_orchard):
    await look(dry_orchard)
    await dry_orchard.change_plot(water_below_pct=None)
    assert await look(dry_orchard, NOW + timedelta(minutes=15)) == [("WATER_NOW", "RESOLVED")]
    assert (await alerts())[0].resolve_reason == "แปลงนี้ไม่ได้ตั้งเกณฑ์ให้น้ำแล้ว"
    assert await look(dry_orchard, NOW + timedelta(days=3)) == []


@pytest.mark.asyncio
async def test_alert_closed_by_hand_returns_after_two_days(dry_orchard):
    await look(dry_orchard)
    async with SessionLocal() as db:
        (await db.scalar(select(AlertEvent))).state = AlertState.RESOLVED
        await db.commit()
    assert await look(dry_orchard, NOW + timedelta(hours=3)) == []
    async with SessionLocal() as db:
        (await db.scalar(select(AlertEvent))).created_at = NOW - timedelta(days=2, minutes=1)
        await db.commit()
    assert await look(dry_orchard) == [("WATER_NOW", "OPEN")]


@pytest.mark.asyncio
async def test_one_low_value_sends_nobody_to_the_orchard(orchard, monkeypatch):  # noqa: F811
    monkeypatch.setattr(watering_alerts, "FROM_HOUR", 0)
    monkeypatch.setattr(watering_alerts, "UNTIL_HOUR", 24)
    await orchard.measure(DRY[:-1] + [DRY[-1] - 3])
    await orchard.change_plot(water_below_pct=round(DRY[-1] - 2, 1))
    assert (await orchard.forecast())["advice"] == "WATER_NOW"
    assert await look(orchard) == []


@pytest.mark.asyncio
async def test_no_alert_at_night(dry_orchard, monkeypatch):
    hour = (NOW + timedelta(hours=7)).hour
    monkeypatch.setattr(watering_alerts, "FROM_HOUR", hour + 1)
    assert await look(dry_orchard) == []
    monkeypatch.setattr(watering_alerts, "FROM_HOUR", hour)
    monkeypatch.setattr(watering_alerts, "UNTIL_HOUR", hour)
    assert await look(dry_orchard) == []
    monkeypatch.setattr(watering_alerts, "UNTIL_HOUR", hour + 1)
    assert await look(dry_orchard) == [("WATER_NOW", "OPEN")]


@pytest.mark.asyncio
async def test_holding_water_back_ends_the_alert(dry_orchard):
    assert await look(dry_orchard, NOW - timedelta(minutes=1)) == [("WATER_NOW", "OPEN")]
    await set_stage(dry_orchard, "FLOWER_INDUCTION", 0)
    assert await look(dry_orchard) == [("WATER_NOW", "RESOLVED")]
    assert (await alerts())[0].resolve_reason == "เปลี่ยนระยะของต้นแล้ว"


@pytest.mark.asyncio
async def test_leaves_are_looked_at_once_after_ten_dry_days(orchard, monkeypatch):  # noqa: F811
    monkeypatch.setattr(watering_alerts, "FROM_HOUR", 0)
    monkeypatch.setattr(watering_alerts, "UNTIL_HOUR", 24)
    await orchard.measure(drying_soil(HISTORY, wet_every=310, last_wetting_ago=241))
    await orchard.change_plot(water_below_pct=59)
    await set_stage(orchard, "FLOWER_INDUCTION", 12)
    assert await look(orchard) == [("LOOK_AT_LEAVES", "OPEN")]
    leaves = (await alerts())[-1]
    assert (leaves.title, leaves.severity) == ("แปลง แปลงเหนือ กักโศกมา 10 วันแล้ว", AlertSeverity.INFO)
    async with SessionLocal() as db:
        event = await db.get(AlertEvent, leaves.id)
        event.state, event.created_at = AlertState.RESOLVED, NOW - timedelta(days=5)
        await db.commit()
    assert await look(orchard) == []


@pytest.mark.asyncio
async def test_first_watering_and_buds(dry_orchard):
    await set_stage(dry_orchard, "FIRST_WATERING", 0.1)
    assert await look(dry_orchard) == [("FIRST_WATERING", "OPEN")]
    first = (await alerts())[0]
    assert "300-400 ลิตรต่อต้น โดยเปิดราว 75 นาที ถึง 100 นาที แล้วงดน้ำต่ออีก 4-5 วัน" in first.message

    await dry_orchard.measure([75.0, 85.0], hours_ago=-2)
    assert await look(dry_orchard, NOW + timedelta(hours=2)) == [("FIRST_WATERING", "RESOLVED")]
    assert (await alerts())[0].resolve_reason.startswith("ดินเปียกแล้วเมื่อ ")


@pytest.mark.asyncio
async def test_buds_are_looked_for_after_four_days(orchard, monkeypatch):  # noqa: F811
    monkeypatch.setattr(watering_alerts, "FROM_HOUR", 0)
    monkeypatch.setattr(watering_alerts, "UNTIL_HOUR", 24)
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=98))
    await set_stage(orchard, "FIRST_WATERING", 5)
    assert await look(orchard) == [("LOOK_FOR_BUDS", "OPEN")]
    assert "ให้น้ำครั้งแรกมาแล้ว 4 วัน" in (await alerts())[0].message


@pytest.mark.asyncio
async def test_faulty_sensor_is_reported_and_asks_for_no_water(dry_orchard):
    await dry_orchard.measure([0.0, 0.0, 0.0, 0.0], hours_ago=-4)
    later = NOW + timedelta(hours=4)
    assert await look(dry_orchard, later) == [("CHECK_READING", "OPEN")]
    assert "0.0%" in (await alerts())[0].message
    await dry_orchard.measure([DRY[-1] + 5] * 2, hours_ago=-6)
    assert ("CHECK_READING", "RESOLVED") in await look(dry_orchard, later + timedelta(hours=2))


@pytest.mark.asyncio
async def test_silence_ends_no_alert_but_removal_does(dry_orchard):
    await look(dry_orchard)
    assert await look(dry_orchard, NOW + timedelta(hours=30)) == []
    async with SessionLocal() as db:
        (await db.get(Device, UUID(dry_orchard.sensor_id))).status = DeviceStatus.DECOMMISSIONED
        await db.commit()
        assert await farms_to_advise(db) == []
    assert await look(dry_orchard) == [("WATER_NOW", "RESOLVED")]
