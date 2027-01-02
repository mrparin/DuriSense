"""The rain that is forecast is told along with the advice to water. It never takes the advice away."""
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.domains.registry.models import Farm
from app.domains.telemetry import service
from app.domains.weather.models import ForecastPlace, HourlyForecast, Source
from app.domains.weather.places import find_place
from app.domains.weather.rain_ahead import Rain, explain, judge
from tests.test_ingestor import ingestor  # noqa: F401
from tests.test_soil_forecast import HISTORY, NOW, drying_soil, orchard  # noqa: F401
from tests.test_watering_alerts import DRY, alerts, dry_orchard, look  # noqa: F401

ADDRESS = ("จันทบุรี", "ขลุง", "ตะปอน")
TMD, OPEN_METEO = Source.TMD.value, Source.OPEN_METEO.value
# 08:30 in Thailand.
MORNING = datetime(2027, 6, 1, 1, 30, tzinfo=timezone.utc)


def hours(source: str, rain: dict[int, float], chance: float | None = None, now: datetime = NOW, count: int = 24) -> list[HourlyForecast]:
    """Rain by the hour from now on; the other hours are dry."""
    start = now.replace(minute=0)
    return [
        HourlyForecast(
            source=source, starts_at=start + timedelta(hours=i), fetched_at=now, rain_mm=rain.get(i, 0),
            rain_chance_pct=(chance if i in rain else 5) if source == OPEN_METEO else None,
        ) for i in range(count)
    ]


def outlook(tmd: dict | None, open_meteo: dict | None, chance: float | None = 70):
    said = {TMD: tmd, OPEN_METEO: open_meteo}
    return judge({source: hours(source, rain, chance, MORNING) for source, rain in said.items() if rain is not None})


@pytest.mark.parametrize(("tmd", "open_meteo", "chance", "expected"), [
    ({5: 8, 6: 4}, {6: 15}, 70, Rain.ENOUGH),
    ({5: 10}, {6: 10}, 50, Rain.ENOUGH),
    (None, {6: 10}, 50, Rain.ENOUGH),
    ({5: 10}, {6: 10}, 49, Rain.UNSURE),
    ({5: 10}, {6: 9.9}, 90, Rain.UNSURE),
    ({5: 0}, {6: 40}, 90, Rain.UNSURE),
    # TMD alone says nothing about the chance.
    ({5: 40}, None, None, Rain.UNSURE),
    ({5: 9.9}, {6: 2}, 90, Rain.TOO_LITTLE),
    ({5: 0.9}, {6: 0.5}, 90, Rain.NONE),
    ({}, {}, 5, Rain.NONE),
])
def test_what_counts_as_enough_rain(tmd, open_meteo, chance, expected):
    assert outlook(tmd, open_meteo, chance).rain is expected


def test_nothing_is_said_without_a_forecast():
    assert judge({}) is None


def test_words():
    both = outlook({5: 8, 6: 4}, {16: 20})
    assert explain(both, False, MORNING) == (
        "พยากรณ์คาดว่าจะมีฝนราว 12-20 มม. วันนี้ 13:00 น. ถึงพรุ่งนี้ 01:00 น. (โอกาสฝน 70%) "
        "รอดูฝนก่อนได้ ถ้าเลยช่วงนี้แล้วฝนไม่ตกหรือดินยังแห้ง ให้น้ำตามปกติ"
    )
    assert "มม. วันนี้ 13:00-15:00 น. (" in explain(outlook({5: 12}, {6: 12}), False, MORNING)
    assert explain(both, True, MORNING).endswith("แต่ดินแห้งกว่าเกณฑ์มาเกิน 2 วันแล้ว จึงไม่ควรรอฝน")
    assert "สองแหล่งคาดต่างกัน (ราว 0-20 มม.)" in explain(outlook({}, {6: 20}), False, MORNING)
    assert "ฝนราว 12 มม. แต่โอกาสฝนมีแค่ 30%" in explain(outlook({5: 12}, {6: 12}, 30), False, MORNING)
    assert "ฝนราว 12 มม. แต่ยังไม่รู้โอกาสฝน" in explain(outlook({5: 12}, None), False, MORNING)
    assert "ไม่เกินราว 6 มม." in explain(outlook({5: 6}, {6: 2}), False, MORNING)
    assert explain(outlook({}, {}), True, MORNING) == "พยากรณ์ 24 ชั่วโมงข้างหน้าแทบไม่มีฝน"


async def expect_rain(farm_id: str, *said: list[HourlyForecast], fetched_at: datetime = NOW) -> None:
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        farm.province, farm.district, farm.subdistrict = ADDRESS
        place = await db.scalar(select(ForecastPlace))
        if place is None:
            place = ForecastPlace(id=uuid4(), **find_place(*ADDRESS)._asdict())
            db.add(place)
            await db.flush()
        await db.execute(delete(HourlyForecast))
        for item in (item for items in said for item in items):
            item.place_id, item.fetched_at = place.id, fetched_at
            db.add(item)
        await db.commit()


def much_rain() -> tuple[list[HourlyForecast], list[HourlyForecast]]:
    return hours(TMD, {5: 12}), hours(OPEN_METEO, {6: 20}, 80)


@pytest.mark.asyncio
async def test_page_and_alert_say_that_rain_may_do(dry_orchard, ingestor, monkeypatch):  # noqa: F811
    await expect_rain(dry_orchard.farm_id, *much_rain())
    sensor = await dry_orchard.forecast()
    assert sensor["advice"] == "WATER_NOW"
    assert (sensor["rain"]["rain"], sensor["rain"]["can_wait"]) == ("ENOUGH", True)
    assert "ราว 12-20 มม." in sensor["rain"]["message"]

    # By the ingestor, whose account of the database has to be allowed to read the forecast.
    monkeypatch.setattr(ingestor, "now_utc", lambda: NOW)
    await ingestor.run_watering_once()
    [alert] = await alerts()
    assert alert.title == "ถึงเวลาให้น้ำแปลง แปลงเหนือ แต่รอดูฝนก่อนได้"
    assert sensor["rain"]["message"] in alert.message
    assert "ควรเปิดครั้งละราว" in alert.message and "ระบบไม่ได้สั่งปั๊มให้" in alert.message


@pytest.mark.asyncio
async def test_soil_that_is_dry_for_long_does_not_wait(dry_orchard, monkeypatch):  # noqa: F811
    await expect_rain(dry_orchard.farm_id, *much_rain())
    monkeypatch.setattr(service, "WAIT_FOR_RAIN_AT_MOST", timedelta(hours=3))
    rain = (await dry_orchard.forecast())["rain"]
    assert (rain["rain"], rain["can_wait"]) == ("ENOUGH", False)
    await look(dry_orchard)
    [alert] = await alerts()
    assert alert.title == "ถึงเวลาให้น้ำแปลง แปลงเหนือ"
    assert "ไม่ควรรอฝน" in alert.message


@pytest.mark.asyncio
async def test_rain_is_told_before_the_limit_is_reached_too(orchard):  # noqa: F811
    await orchard.measure(DRY)
    await orchard.change_plot(water_below_pct=round(DRY[-1] - 0.3, 1))
    await expect_rain(orchard.farm_id, *much_rain())
    sensor = await orchard.forecast()
    assert (sensor["advice"], sensor["rain"]["can_wait"]) == ("WATER_BY_TOMORROW", True)
    # Where no water is needed there is nothing to wait for.
    await orchard.change_plot(water_below_pct=20)
    sensor = await orchard.forecast()
    assert (sensor["advice"], sensor["rain"]) == ("NOT_YET", None)


@pytest.mark.asyncio
async def test_no_word_about_rain_that_is_not_known(dry_orchard):  # noqa: F811
    async def said():
        return (await dry_orchard.forecast())["rain"]

    assert await said() is None  # no address
    await expect_rain(dry_orchard.farm_id)
    assert await said() is None  # no forecast yet
    await expect_rain(dry_orchard.farm_id, *much_rain(), fetched_at=NOW - timedelta(hours=25))
    assert await said() is None  # an old one
    await expect_rain(dry_orchard.farm_id, hours(TMD, {5: 12}, count=20))
    assert await said() is None  # a part of the day
    await look(dry_orchard)
    [alert] = await alerts()
    assert "ฝน" not in alert.title + alert.message


@pytest.mark.asyncio
async def test_plot_that_the_system_waters_is_left_alone(dry_orchard):  # noqa: F811
    await expect_rain(dry_orchard.farm_id, *much_rain())
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(dry_orchard.farm_id))
        [sensor] = await service.soil_moisture_forecasts(db, farm, NOW)
        assert sensor.rain is not None
        sensor.rain, sensor.auto_watering = None, True
        await service._add_rain(db, farm, [sensor], NOW)
        assert sensor.rain is None


def test_ingestor_needs_no_web_client():
    """Its image has no httpx, which the rest of the weather code uses."""
    code = "import sys; sys.modules['httpx'] = None; import app.domains.telemetry.watering_alerts"
    subprocess.run([sys.executable, "-c", code], check=True)
