"""The forecast must rest on the past alone, and must say so when the past is not enough."""
from datetime import date, datetime, timedelta, timezone
import math
from uuid import UUID, uuid4

import pytest
import pytest_asyncio

from app.db.session import SessionLocal
from app.domains.registry.models import GrowthStage, Plot
from app.domains.telemetry import forecast, service, watering
from app.domains.telemetry.forecast import Advice, Confidence, Expected, MoistureHistory, advise
from app.domains.telemetry.models import SensorReading
from tests.test_auth import REGISTRATION, login, register_and_activate
from tests.test_registry import mutation_headers


def drying_soil(hours: int, wet_every: int = 150, last_wetting_ago: int | None = None) -> list[float]:
    """Jumps to 95% when it rains, is down to about 58% a few hours later, then dries slowly; warmer days add a wave."""
    offset = 0 if last_wetting_ago is None else (last_wetting_ago - (hours - 1)) % wet_every
    levels = []
    for hour in range(hours):
        dry = (hour + offset) % wet_every
        levels.append(50 + 8 * math.exp(-dry / 120) + 37 * math.exp(-dry / 2) + 0.2 * math.sin(hour * math.pi / 12))
    return levels


def test_forecast_follows_drying_soil():
    levels = drying_soil(60 * 24, last_wetting_ago=60)
    history = MoistureHistory(levels[:-24])
    now = len(levels) - 25
    expected = history.expect(now)
    assert expected.value == pytest.approx(levels[-1], abs=0.2)
    assert expected.low <= expected.value <= expected.high
    assert expected.value < levels[now] - 0.5  # it really expects the soil to dry


def test_forecast_never_uses_what_was_measured_later():
    levels = drying_soil(50 * 24)
    whole = MoistureHistory(levels)
    for hour in range(20 * 24, 49 * 24, 37):
        assert whole.expect(hour) == MoistureHistory(levels[:hour + 1]).expect(hour)
        # Rain on the very next hour must not show either.
        assert whole.expect(hour) == MoistureHistory(levels[:hour + 1] + [99.0] * 30).expect(hour)


def test_track_record_compares_dry_days_only():
    record = MoistureHistory(drying_soil(60 * 24)).track_record()
    assert record.checked > 50 and record.wetted > 10
    assert record.mean_error < 0.3 < record.unchanged_error
    assert record.in_range >= 0.8 * record.checked
    assert record.confidence is Confidence.HIGH


def test_no_forecast_without_enough_history():
    assert MoistureHistory(drying_soil(10 * 24)).expect(10 * 24 - 1) is None
    # Long enough, but it rained every day, so nobody knows how this soil dries.
    rainy = MoistureHistory(drying_soil(30 * 24, wet_every=20, last_wetting_ago=15))
    assert rainy.expect(30 * 24 - 1) is None
    assert MoistureHistory([]).track_record() is None


def test_no_single_number_while_the_soil_is_wet():
    levels = drying_soil(40 * 24, last_wetting_ago=1)
    assert levels[-1] > forecast.WET_ABOVE
    assert MoistureHistory(levels).expect(len(levels) - 1) is None


def test_a_silence_is_not_taken_for_a_dry_day():
    levels: list[float | None] = drying_soil(20 * 24)
    levels[100:110] = [None] * 10
    history = MoistureHistory(levels)
    assert history.day_after(99) == "unknown"
    assert history.day_after(111) == "dry"
    assert history.day_after(140) == "wet"  # hour 150 brings rain
    assert history.day_after(len(levels) - 5) == "unknown"


def test_guessing_is_called_low_confidence():
    noisy = [50 + (7919 * hour % 13) / 10 for hour in range(40 * 24)]
    record = MoistureHistory(noisy).track_record()
    assert record is None or record.confidence is not Confidence.HIGH or record.mean_error < record.unchanged_error


@pytest.mark.parametrize(("current", "expected", "advice"), [
    (44.9, None, Advice.WATER_NOW),
    (44.9, Expected(44, 43, 45), Advice.WATER_NOW),
    (45.4, Expected(44.9, 44.0, 45.2), Advice.WATER_BY_TOMORROW),
    (45.6, Expected(45.1, 44.6, 45.4), Advice.CHECK_TOMORROW),
    (45.0, Expected(45.0, 45.0, 45.0), Advice.NOT_YET),
    (60.0, Expected(58, 57, 59), Advice.NOT_YET),
    (60.1, None, Advice.SOIL_WET),
    (52.0, None, None),
])
def test_advice(current, expected, advice):
    assert advise(current, expected, 45.0) is advice


def test_no_word_about_watering_without_a_limit():
    assert advise(12.0, Expected(11, 10, 12), None) is Advice.NO_LIMIT
    assert advise(60.1, None, None) is Advice.SOIL_WET


@pytest.mark.parametrize(("vpd", "pull"), [
    (0.0, "LOW"), (0.49, "LOW"), (0.5, "NORMAL"), (1.49, "NORMAL"), (1.5, "HIGH"), (2.49, "HIGH"), (2.5, "VERY_HIGH"), (6.0, "VERY_HIGH"),
])
def test_how_dry_the_air_is(vpd, pull):
    assert forecast.air_level(vpd) == pull


def after_wettings(*full_levels: float, days: int = 4, begin: float = 50.0) -> list[float]:
    """The soil gets wet once for each level, drains down to it within a day and dries by half a point a day."""
    levels = [begin] * 24
    for full in full_levels:
        levels += [full + 20 * math.exp(-hour / 4) - 0.5 * max(0, hour - 24) / 24 for hour in range(days * 24)]
    return levels


def test_a_limit_is_suggested_a_little_below_full_soil():
    # Only the last five count, and a single odd one does not move the limit.
    suggested = MoistureHistory(after_wettings(40.0, 40.0, 40.0, 55.2, 55.2, 48.0, 55.2, 55.2)).suggest_limit()
    assert (suggested.water_below, suggested.wettings) == (53.5, 5)
    assert suggested.full_level == pytest.approx(55.0, abs=0.1)
    # Each sensor speaks for itself: the same rule gives a very different limit where the soil shows less.
    assert MoistureHistory(after_wettings(32.2, 32.2, 32.2)).suggest_limit().water_below == 30.5


def test_no_limit_is_suggested_from_too_little():
    assert MoistureHistory([]).suggest_limit() is None
    assert MoistureHistory([50.0] * 600).suggest_limit() is None  # never got wet
    assert MoistureHistory(after_wettings(55.0, 55.0)).suggest_limit() is None
    # The last one is not a day and a half ago yet.
    assert MoistureHistory(after_wettings(55.0, 55.0, 55.0)[:-60]).suggest_limit() is None
    # Watered every day, so the soil was never left alone for long enough to see what it holds.
    assert MoistureHistory(after_wettings(*[55.0] * 20, days=1)).suggest_limit() is None
    # Every other day is enough.
    assert MoistureHistory(after_wettings(*[55.0] * 10, days=2)).suggest_limit().water_below == 53.5


def test_no_limit_is_suggested_that_no_plot_could_be_given():
    assert MoistureHistory(after_wettings(75.0, 75.0, 75.0)).suggest_limit() is None
    assert MoistureHistory(after_wettings(5.0, 5.0, 5.0, begin=3.0)).suggest_limit() is None


def test_showers_of_one_evening_count_once():
    evening = [70.0, 66.0, 64.0, 72.0, 66.0, 62.0]
    levels = [50.0] * 24 + evening + [55.0] * 60 + evening + [55.0] * 60
    assert len(MoistureHistory(levels).full_levels()) == 2


HISTORY = 25 * 24
NOW = datetime.now(timezone.utc).replace(minute=30, second=0, microsecond=0)


@pytest_asyncio.fixture
async def orchard(client, monkeypatch):
    monkeypatch.setattr(service, "now_utc", lambda: NOW)
    await register_and_activate(client)
    signed_in = (await login(client)).json()
    headers = mutation_headers(signed_in["csrf_token"])
    farm_id = (await client.get("/api/v1/farms")).json()[0]["id"]

    async def create(path: str, **body) -> str:
        response = await client.post(f"/api/v1/{path}", json=body, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    plot = await create(f"farms/{farm_id}/plots", name="แปลงเหนือ")
    station = await create("weather-stations", farm_id=farm_id, plot_id=plot, device_code="WS-F", display_name="สถานี", model="WS")
    sensor = await create("soil-sensors", farm_id=farm_id, plot_id=plot, device_code="SOIL-F", display_name="ดิน", sensor_type="SOIL_7_IN_1", modbus_address=1)

    class Orchard:
        plot_id, station_id, sensor_id = plot, station, sensor

        @staticmethod
        async def measure(levels: list[float], hours_ago: int = 0, quality: str = "valid") -> None:
            """One value an hour, the last one this many hours ago."""
            async with SessionLocal() as db:
                for index, level in enumerate(reversed(levels)):
                    at = NOW - timedelta(hours=hours_ago + index, minutes=10)
                    db.add(SensorReading(
                        id=uuid4(), tenant_id=UUID(signed_in["user"]["tenants"][0]["id"]), farm_id=UUID(farm_id),
                        plot_id=UUID(plot), station_id=UUID(station), sensor_id=UUID(sensor), publisher_type="SOIL_SENSOR",
                        metric_key="soil_moisture", raw_value=level, unit="%", quality=quality, observed_at=at, received_at=at,
                    ))
                await db.commit()

        @staticmethod
        async def measure_air(temperature_at, humidity: float = 50.0, by: str = station, hours: int = 24) -> None:
            """Temperature by the hour of the day in Thailand, once an hour; gives humidity along with it."""
            async with SessionLocal() as db:
                for ago in range(hours):
                    at = NOW - timedelta(hours=ago, minutes=10)
                    air_temp = temperature_at((at.hour + 7) % 24)
                    for metric, value, unit in (("air_temperature", air_temp, "degC"), ("air_relative_humidity", humidity, "%RH")):
                        if air_temp is not None:
                            db.add(SensorReading(
                                id=uuid4(), tenant_id=UUID(signed_in["user"]["tenants"][0]["id"]), farm_id=UUID(farm_id),
                                plot_id=UUID(plot), station_id=UUID(by), publisher_type="WEATHER_STATION",
                                metric_key=metric, raw_value=value, unit=unit, quality="valid", observed_at=at, received_at=at,
                            ))
                await db.commit()

        @staticmethod
        async def forecast() -> dict:
            response = await client.get(f"/api/v1/farms/{farm_id}/soil-moisture/forecast")
            assert response.status_code == 200, response.text
            assert response.json()["version"] == forecast.VERSION
            return response.json()["sensors"][0]

        @staticmethod
        async def change_plot(**changes):
            return await client.patch(f"/api/v1/plots/{plot}", json=changes, headers=headers)

        @staticmethod
        async def post(path: str, **body):
            return await client.post(f"/api/v1/{path}", json=body, headers=headers)

        @staticmethod
        async def put(path: str, **body):
            return await client.put(f"/api/v1/{path}", json=body, headers=headers)

        @staticmethod
        async def get(path: str):
            return await client.get(f"/api/v1/{path}")

    Orchard.farm_id = farm_id
    return Orchard


@pytest.mark.asyncio
async def test_page_gets_forecast_and_advice(orchard):
    levels = drying_soil(HISTORY, last_wetting_ago=60)
    await orchard.measure(levels)
    # Values that must not be trusted do not count.
    await orchard.measure([5.0] * 48, quality="error")

    result = await orchard.forecast()
    assert result["status"] == "READY"
    assert result["current"] == pytest.approx(levels[-1], abs=0.05)
    at = datetime.fromisoformat(result["expected"]["at"])
    assert at - datetime.fromisoformat(result["measured_at"]) == timedelta(hours=24)
    assert at == NOW.replace(minute=0) + timedelta(hours=24)
    assert result["expected"]["value"] == pytest.approx(levels[-1] - 0.9, abs=0.4)
    assert (result["water_below"], result["advice"]) == (None, "NO_LIMIT")
    # It got wet four times and dried for days after each.
    assert result["suggested_limit"] == {"water_below": 54.5, "full_level": pytest.approx(56, abs=0.5), "wettings": 4}
    assert result["confidence"] == "HIGH"
    assert datetime.fromisoformat(result["last_wetting_at"]) == NOW.replace(minute=0) - timedelta(hours=60)
    assert result["track_record"]["mean_error"] < result["track_record"]["unchanged_error"]
    # The line of earlier forecasts runs on into tomorrow and ends at the forecast shown.
    assert result["expected_line"][-1] == result["expected"]
    assert datetime.fromisoformat(result["expected_line"][0]["at"]) >= NOW - timedelta(days=7, hours=2)
    assert len(result["measured"]) == 7 * 24 + 1


@pytest.mark.asyncio
async def test_each_plot_has_its_own_limit(orchard):
    levels = drying_soil(HISTORY, last_wetting_ago=60)
    await orchard.measure(levels)
    now = levels[-1]
    for limit, advice in ((now + 1, "WATER_NOW"), (now - 0.2, "WATER_BY_TOMORROW"), (now - 6, "NOT_YET")):
        limit = round(limit, 1)
        assert (await orchard.change_plot(water_below_pct=limit)).json()["water_below_pct"] == limit
        result = await orchard.forecast()
        assert (result["water_below"], result["advice"]) == (limit, advice)
    assert (await orchard.change_plot(water_below_pct=None)).status_code == 200
    without = await orchard.forecast()
    assert (without["water_below"], without["advice"]) == (None, "NO_LIMIT")
    assert without["expected"] == result["expected"]  # what the soil will do is known all the same
    # A limit in the range that counts as wet would ask for water and forbid it at the same time.
    for impossible in (60, 4.9, -1):
        assert (await orchard.change_plot(water_below_pct=impossible)).status_code == 422


@pytest.mark.asyncio
async def test_dry_daytime_air_is_told_but_does_not_change_the_advice(orchard):
    levels = drying_soil(HISTORY, last_wetting_ago=60)
    await orchard.measure(levels)
    limit = round(levels[-1] - 1.5, 1)
    await orchard.change_plot(water_below_pct=limit)
    without_air = await orchard.forecast()
    assert (without_air["air"], without_air["water_below"]) == (None, limit)
    assert without_air["advice"] != "WATER_NOW"

    # 36 degC and 50% give 2.97 kPa during the day. The cool night must not lower it.
    await orchard.measure_air(lambda hour: 36.0 if 10 <= hour < 16 else 20.0)
    result = await orchard.forecast()
    assert result["air"] == {"vpd_kpa": pytest.approx(2.97, abs=0.01), "level": "VERY_HIGH"}
    assert (result["water_below"], result["advice"]) == (limit, without_air["advice"])


@pytest.mark.asyncio
async def test_wet_soil_needs_no_water_in_dry_air(orchard):
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=1))
    await orchard.measure_air(lambda hour: 38.0)
    result = await orchard.forecast()
    assert (result["air"]["level"], result["advice"]) == ("VERY_HIGH", "SOIL_WET")


@pytest.mark.asyncio
async def test_air_needs_most_of_the_daytime(orchard):
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=60))
    await orchard.measure_air(lambda hour: 36.0 if hour < 13 else None)
    assert (await orchard.forecast())["air"] is None


@pytest.mark.asyncio
async def test_air_of_the_own_plot_comes_first(orchard):
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=60))
    other_plot = (await orchard.post(f"farms/{orchard.farm_id}/plots", name="แปลงใต้")).json()["id"]
    other = (await orchard.post(
        "weather-stations", farm_id=orchard.farm_id, plot_id=other_plot, device_code="WS-G", display_name="สถานีใต้", model="WS",
    )).json()["id"]
    await orchard.measure_air(lambda hour: 36.0, by=other)
    # Nothing from the station in the plot, so the rest of the farm has to do.
    assert (await orchard.forecast())["air"]["level"] == "VERY_HIGH"
    await orchard.measure_air(lambda hour: 25.0, humidity=80.0)
    assert (await orchard.forecast())["air"] == {"vpd_kpa": pytest.approx(0.63, abs=0.01), "level": "NORMAL"}


@pytest.mark.asyncio
async def test_old_values_are_no_ground_for_advice(orchard):
    levels = drying_soil(HISTORY, last_wetting_ago=60)
    await orchard.measure(levels, hours_ago=8)
    result = await orchard.forecast()
    assert (result["status"], result["advice"]) == ("READY", "CHECK_SENSOR")


@pytest.mark.asyncio
async def test_a_sensor_silent_for_a_day_gets_no_forecast(orchard):
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=60), hours_ago=26)
    result = await orchard.forecast()
    assert (result["status"], result["advice"], result["expected"]) == ("NO_NEW_DATA", "CHECK_SENSOR", None)
    # How well it did before can still be seen.
    assert result["track_record"]["checked"] > 10 and result["measured"]


@pytest.mark.asyncio
async def test_new_sensor_collects_first(orchard):
    empty = await orchard.forecast()
    assert (empty["status"], empty["advice"], empty["hours_measured"]) == ("COLLECTING", None, 0)
    await orchard.measure(drying_soil(5 * 24, last_wetting_ago=60))
    result = await orchard.forecast()
    assert (result["status"], result["expected"], result["advice"]) == ("COLLECTING", None, "NO_LIMIT")
    assert result["suggested_limit"] is None
    await orchard.change_plot(water_below_pct=45)
    assert (await orchard.forecast())["advice"] is None  # not below the limit, and nobody can say for how long
    assert (result["hours_measured"], result["hours_needed"]) == (120, 336)


@pytest.mark.asyncio
async def test_history_starts_again_after_moving_or_calibrating(orchard):
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=60))
    assert (await orchard.forecast())["status"] == "READY"

    async def calibrate(days_ago: int, scale: float, metric: str = "soil_moisture"):
        response = await orchard.post(
            f"soil-sensors/{orchard.sensor_id}/calibrations", calibrated_at=(NOW - timedelta(days=days_ago)).isoformat(),
            metric_key=metric, formula_type="LINEAR", scale_factor=scale, offset_value=0,
        )
        assert response.status_code == 201, response.text

    # Checked without a change of the formula: the values stay comparable.
    await calibrate(9, 1.0)
    # Nor does a pH or EC liquid change anything about the moisture.
    await calibrate(5, 1.3, "soil_ph")
    await calibrate(4, 0.8, "soil_ec")
    assert (await orchard.forecast())["status"] == "READY"
    await calibrate(3, 1.1)
    result = await orchard.forecast()
    assert result["status"] == "COLLECTING" and 70 <= result["hours_measured"] <= 73

    # Another place in the orchard dries in its own way.
    for days_ago in (20, 2):
        response = await orchard.post(
            "sensor-assignments", sensor_id=orchard.sensor_id, station_id=orchard.station_id, plot_id=orchard.plot_id,
            valid_from=(NOW - timedelta(days=days_ago)).isoformat(),
        )
        assert response.status_code == 201, response.text
    assert 46 <= (await orchard.forecast())["hours_measured"] <= 49


def test_water_per_tree_and_how_long_it_lasts():
    # December in the table: 118 mm and 0.75. A canopy of 6 m is 28.27 m2.
    plan = watering.plan_watering(date(2026, 12, 29), 6, 2, 120, 30, 3)
    assert plan.litres == pytest.approx(120)
    assert plan.needs_litres_a_day == pytest.approx(118 * 0.75 / 31 * 28.274, abs=0.05)
    # 30% on top for what never reaches the roots.
    assert plan.give_litres_a_day == pytest.approx(104.93, abs=0.05)
    assert plan.lasts_days == pytest.approx(120 / 104.93, abs=0.01)
    # Three days at 4 litres a minute.
    assert plan.should_take_minutes == pytest.approx(3 * 104.93 / 4, abs=0.05)
    wider = watering.plan_watering(date(2026, 12, 29), 7, 2, 120, 30, 3)
    assert wider.litres == plan.litres  # the sprinklers do not care about the tree
    assert wider.should_take_minutes > plan.should_take_minutes
    # Four times the canopy at twice the width.
    assert watering.litres_a_day(12, date(2026, 12, 1)) == pytest.approx(4 * plan.needs_litres_a_day)


def test_growth_stage_goes_before_the_month():
    day, seen = date(2026, 12, 29), {}
    for stage in GrowthStage:
        plan = seen[stage] = watering.plan_watering(day, 6, 2, 120, 30, 3, stage)
        assert plan.litres == 120
    # A trial in Chanthaburi: 0.85 while the flowers develop, 1.0 while the fruit grows.
    assert seen[GrowthStage.FLOWERING].needs_litres_a_day == pytest.approx(118 * 0.85 / 31 * 28.274, abs=0.05)
    by_the_day = {stage: plan for stage, plan in seen.items() if stage is not GrowthStage.FIRST_WATERING}
    assert max(by_the_day, key=lambda stage: by_the_day[stage].give_litres_a_day) is GrowthStage.FRUIT_GROWTH
    assert set(watering.STAGE_NAMES) == set(GrowthStage)
    held_back = seen[GrowthStage.FLOWER_INDUCTION]
    assert (held_back.needs_litres_a_day, held_back.give_litres_a_day) == (0, 0)
    assert (held_back.lasts_days, held_back.should_take_minutes) == (None, None)


def test_first_watering_after_holding_back_is_given_once():
    plan = watering.plan_watering(date(2026, 12, 29), 6, 2, 120, 30, 3, GrowthStage.FIRST_WATERING)
    # 300-400 litres a tree at 4 litres a minute. No amount by the day and no rounds.
    assert (plan.first_litres_low, plan.first_litres_high) == (300, 400)
    assert (plan.first_minutes_low, plan.first_minutes_high) == (75, 100)
    assert (plan.needs_litres_a_day, plan.give_litres_a_day, plan.should_take_minutes, plan.lasts_days) == (None,) * 4
    without_emitters = watering.plan_watering(date(2026, 12, 29), None, None, None, None, None, GrowthStage.FIRST_WATERING)
    assert (without_emitters.first_litres_low, without_emitters.first_minutes_low) == (300, None)
    assert watering.plan_watering(date(2026, 12, 29), 6, 2, 120, 30, 3, GrowthStage.FLOWERING).first_litres_low is None


def test_soil_that_only_dries_and_drains_is_believed():
    levels = drying_soil(60 * 24)
    assert max(levels) - min(levels) > 40  # rain drains away fast, which is no fault
    assert forecast.impossible_hours(levels) == set()
    assert not forecast.is_stuck(levels)
    # A new sensor in wet sand sees most of the water run off at once.
    assert forecast.impossible_hours([92.0] * 20 + [70.0, 48.0, 33.0, 25.0] + [22 - hour / 50 for hour in range(200)]) == set()
    # Dry as never before, but step by step.
    assert forecast.impossible_hours([60 - hour / 6 for hour in range(300)]) == set()


@pytest.mark.parametrize("fault", [lambda level: 0.0, lambda level: level / 2, lambda level: level - 14])
def test_values_no_soil_can_cause_are_found_and_end_with_the_fault(fault):
    levels: list[float | None] = drying_soil(40 * 24)
    broken = range(700, 760)
    for hour in broken:
        levels[hour] = fault(50.0)
    assert forecast.impossible_hours(levels) == set(broken)


def test_soil_may_dry_on_during_a_silence():
    before = [50.0] * 100
    # Six points lower after an hour cannot be; after five days without a value it can.
    assert forecast.impossible_hours(before + [44.0]) == {100}
    assert forecast.impossible_hours(before + [None] * 5 * 24 + [44.0]) == set()


def test_a_value_that_never_moves_is_no_soil():
    assert forecast.is_stuck([50.0] * 48)
    assert not forecast.is_stuck([50.0] * 30)  # too short to tell
    assert not forecast.is_stuck([50.0] * 47 + [50.1])
    assert not forecast.is_stuck([50.0] * 100 + [None] * 40 + [50.0] * 8)


def test_water_table_covers_the_year():
    needs = [watering.litres_a_day(6, date(2028, month, 1)) for month in range(1, 13)]
    assert max(needs) < 2.2 * min(needs)
    assert needs.index(min(needs)) in (5, 6, 7)  # the wet months


@pytest.mark.parametrize(("known", "filled"), [
    ({}, set()),
    ({"canopy_width_m": 6}, {"needs_litres_a_day", "give_litres_a_day"}),
    ({"emitters_per_tree": 2, "emitter_lph": 120}, set()),
    ({"emitters_per_tree": 2, "emitter_lph": 120, "watering_minutes": 30}, {"minutes", "litres"}),
    ({"canopy_width_m": 6, "emitters_per_tree": 2, "emitter_lph": 120}, {"needs_litres_a_day", "give_litres_a_day"}),
    ({"emitters_per_tree": 2, "emitter_lph": 120, "watering_every_days": 3}, {"every_days"}),
    ({"canopy_width_m": 6, "emitters_per_tree": 2, "emitter_lph": 120, "watering_every_days": 3},
     {"needs_litres_a_day", "give_litres_a_day", "every_days", "should_take_minutes"}),
    ({"canopy_width_m": 6, "emitters_per_tree": 2, "watering_minutes": 30}, {"needs_litres_a_day", "give_litres_a_day", "minutes"}),
])
@pytest.mark.asyncio
async def test_each_plot_waters_in_its_own_way(orchard, known, filled):
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=60))
    changed = (await orchard.change_plot(**known)).json()
    assert {field: changed[field] for field in known} == known
    plan = (await orchard.forecast())["watering"]
    assert {field for field, value in plan.items() if value is not None} == filled


@pytest.mark.asyncio
async def test_page_and_form_see_what_another_stage_or_number_would_mean(client, orchard):
    known = {"canopy_width_m": 6, "emitters_per_tree": 2, "emitter_lph": 120, "watering_every_days": 3, "watering_minutes": 30}
    await orchard.change_plot(**known, growth_stage="BRANCH")
    sensor = await orchard.forecast()
    by_stage = sensor["watering_by_stage"]
    assert set(by_stage) == {stage.value for stage in GrowthStage}
    assert by_stage["BRANCH"] == sensor["watering"] and sensor["growth_stage"] == "BRANCH"
    assert by_stage["FRUIT_GROWTH"]["should_take_minutes"] == pytest.approx(sensor["watering"]["should_take_minutes"] / 0.75)
    assert by_stage["FIRST_WATERING"]["first_minutes_low"] == 75

    path = f"farms/{orchard.farm_id}/watering-plan"
    numbers = "&".join(f"{field}={value}" for field, value in known.items())
    assert (await orchard.get(f"{path}?{numbers}&growth_stage=YOUNG_FRUIT")).json() == by_stage["YOUNG_FRUIT"]
    assert (await orchard.get(path)).json()["should_take_minutes"] is None
    assert (await orchard.get(f"{path}?emitter_lph=0")).status_code == 422
    assert (await orchard.forecast())["growth_stage"] == "BRANCH"  # asking changes nothing
    client.cookies.clear()
    assert (await orchard.get(path)).status_code == 401
    await register_and_activate(client, {**REGISTRATION, "email": "farmer3@example.com", "farm_name": "Orchard Three"})
    assert (await login(client, email="farmer3@example.com")).status_code == 200
    assert (await orchard.get(path)).status_code == 404


@pytest.mark.asyncio
async def test_no_advice_to_water_while_water_is_held_back(orchard):
    levels = drying_soil(HISTORY, last_wetting_ago=60)
    await orchard.measure(levels)
    await orchard.measure_air(lambda hour: 36.0)
    limit = round(levels[-1] + 1, 1)
    await orchard.change_plot(water_below_pct=limit, canopy_width_m=6, growth_stage="FLOWERING")
    result = await orchard.forecast()
    assert (result["advice"], result["growth_stage"]) == ("WATER_NOW", "FLOWERING")
    assert result["watering"]["give_litres_a_day"] > 0

    await orchard.change_plot(growth_stage="FLOWER_INDUCTION")
    held_back = await orchard.forecast()
    assert held_back["advice"] == "WITHHELD"
    # What is measured and expected stays.
    assert (held_back["air"], held_back["expected"]) == (result["air"], result["expected"])
    assert held_back["watering"]["give_litres_a_day"] == 0

    await orchard.change_plot(growth_stage=None)
    assert (await orchard.forecast())["advice"] == "WATER_NOW"


@pytest.mark.parametrize("fault", ["reads nothing", "stands still"])
@pytest.mark.asyncio
async def test_faulty_sensor_gives_no_advice_to_water(orchard, fault):
    await orchard.change_plot(water_below_pct=45)
    levels = drying_soil(HISTORY, last_wetting_ago=60)
    levels[-5:] = [0.0] * 5
    if fault == "stands still":
        levels[-60:] = [44.0] * 60
        levels[:-60] = [level - 9 for level in levels[:-60]]  # so that 44 is a value this soil can have
    await orchard.measure(levels)
    result = await orchard.forecast()
    # Far below the limit, and still not a word about watering.
    assert result["current"] < result["water_below"]
    assert (result["status"], result["advice"]) == ("DOUBTFUL", "CHECK_READING")
    assert (result["expected"], result["confidence"], result["suggested_limit"]) == (None, None, None)
    assert result["measured"][-1]["value"] == result["current"]  # the chart shows what came in


@pytest.mark.asyncio
async def test_fault_of_the_past_is_no_rain(orchard):
    levels = drying_soil(HISTORY, last_wetting_ago=60)
    levels[-40:-30] = [0.0] * 10
    await orchard.measure(levels)
    await orchard.change_plot(water_below_pct=45)
    result = await orchard.forecast()
    # Coming back from 0 to 55% looks like a downpour, but the last rain was 60 hours ago.
    assert datetime.fromisoformat(result["last_wetting_at"]) == NOW.replace(minute=0) - timedelta(hours=60)
    assert (result["status"], result["advice"]) == ("READY", "NOT_YET")


async def set_stage(orchard, stage: str, days_ago: float) -> None:
    assert (await orchard.change_plot(growth_stage=stage)).status_code == 200
    async with SessionLocal() as db:
        plot = await db.get(Plot, UUID(orchard.plot_id))
        plot.growth_stage_since = NOW - timedelta(days=days_ago)
        await db.commit()


@pytest.mark.parametrize(("stage", "set_days_ago", "wet_hours_ago", "advice"), [
    ("FLOWER_INDUCTION", 9, 300, "WITHHELD"),
    ("FLOWER_INDUCTION", 11, 300, "LOOK_AT_LEAVES"),
    ("FLOWER_INDUCTION", 20, 100, "WITHHELD"),  # rain: the days are counted from it
    ("FIRST_WATERING", 1, 300, "FIRST_WATERING"),
    ("FIRST_WATERING", 2, 30, "WAIT_FOR_BUDS"),
    ("FIRST_WATERING", 1, 40, "WAIT_FOR_BUDS"),  # watered in the morning, stage changed in the evening
    ("FIRST_WATERING", 5, 100, "LOOK_FOR_BUDS"),
    ("FIRST_WATERING", 9, 300, "FIRST_WATERING"),  # wet long before the stage does not count
])
@pytest.mark.asyncio
async def test_bringing_on_the_flowers_step_by_step(orchard, stage, set_days_ago, wet_hours_ago, advice):
    levels = drying_soil(HISTORY, wet_every=310, last_wetting_ago=wet_hours_ago)
    await orchard.measure(levels)
    # The soil is below the limit all the time, but the stage decides.
    await orchard.change_plot(water_below_pct=59, canopy_width_m=6, emitters_per_tree=2, emitter_lph=120)
    await set_stage(orchard, stage, set_days_ago)
    result = await orchard.forecast()
    assert result["advice"] == advice
    if advice in ("WAIT_FOR_BUDS", "LOOK_FOR_BUDS") or wet_hours_ago == 100:
        assert datetime.fromisoformat(result["stage_days_from"]) == NOW.replace(minute=0) - timedelta(hours=wet_hours_ago)


@pytest.mark.asyncio
async def test_pump_times_are_told_while_water_is_held_back(orchard):
    await orchard.measure(drying_soil(HISTORY, last_wetting_ago=60))
    channel = (await orchard.get(f"farms/{orchard.farm_id}/relays")).json()[0]
    planned = await orchard.post(
        f"farms/{orchard.farm_id}/relays/{channel['id']}/schedules", start_time="06:00", end_time="06:30", days=[0, 1, 2], enabled=True,
    )
    assert planned.status_code == 201, planned.text
    assert (await orchard.forecast())["pump_schedules_on"] == 0  # nothing wrong with it in other stages
    await orchard.change_plot(growth_stage="FLOWER_INDUCTION")
    assert (await orchard.forecast())["pump_schedules_on"] == 1


@pytest.mark.parametrize(("levels", "hours_ago", "advice"), [
    (drying_soil(HISTORY, last_wetting_ago=1), 0, "SOIL_WET"),
    (drying_soil(HISTORY, last_wetting_ago=60), 8, "CHECK_SENSOR"),
    (drying_soil(5 * 24, last_wetting_ago=60), 0, "WITHHELD"),  # too new for a forecast
])
@pytest.mark.asyncio
async def test_wet_soil_and_silence_are_told_while_water_is_held_back(orchard, levels, hours_ago, advice):
    await orchard.change_plot(growth_stage="FLOWER_INDUCTION")
    await orchard.measure(levels, hours_ago=hours_ago)
    assert (await orchard.forecast())["advice"] == advice


@pytest.mark.asyncio
async def test_plot_knows_since_when_it_is_in_a_stage(orchard):
    def since(plot: dict) -> datetime:
        # The test database gives times back without their zone.
        return datetime.fromisoformat(plot["growth_stage_since"].removesuffix("Z")).replace(tzinfo=timezone.utc)

    assert (await orchard.forecast())["growth_stage_since"] is None
    first = (await orchard.change_plot(growth_stage="FLOWER_INDUCTION")).json()
    assert (await orchard.forecast())["growth_stage"] == first["growth_stage"] == "FLOWER_INDUCTION"
    assert timedelta(0) <= datetime.now(timezone.utc) - since(first) < timedelta(minutes=1)
    # The form sends the stage along with every other change.
    again = (await orchard.change_plot(growth_stage="FLOWER_INDUCTION", canopy_width_m=7)).json()
    assert since(again) == since(first)
    assert (await orchard.change_plot(canopy_width_m=6)).json()["growth_stage"] == "FLOWER_INDUCTION"
    next_stage = (await orchard.change_plot(growth_stage="FLOWERING")).json()
    assert since(next_stage) > since(first)
    # Taking the change back keeps the days counted so far; nobody can start a stage in the future.
    back = (await orchard.change_plot(growth_stage="FLOWER_INDUCTION", growth_stage_since=since(first).isoformat())).json()
    assert since(back) == since(first)
    await orchard.change_plot(growth_stage="FLOWERING")
    ahead = (await orchard.change_plot(growth_stage="RIPENING", growth_stage_since="2100-01-01T00:00:00Z")).json()
    assert since(ahead) <= datetime.now(timezone.utc)
    cleared = (await orchard.change_plot(growth_stage=None)).json()
    assert (cleared["growth_stage"], cleared["growth_stage_since"]) == (None, None)
    assert (await orchard.change_plot(growth_stage="SLEEPING")).status_code == 422

    created = (await orchard.post(f"farms/{orchard.farm_id}/plots", name="แปลงใหม่", growth_stage="RIPENING")).json()
    assert created["growth_stage"] == "RIPENING" and created["growth_stage_since"]
    # Only the server says since when.
    assert (await orchard.post(f"farms/{orchard.farm_id}/plots", name="แปลงว่าง", growth_stage_since="2020-01-01T00:00:00Z")).json()["growth_stage_since"] is None


@pytest.mark.asyncio
async def test_plot_is_created_with_its_emitters(orchard):
    details = {"canopy_width_m": 5.5, "emitters_per_tree": 2, "emitter_lph": 8.0, "watering_minutes": 90, "watering_every_days": 2}
    created = await orchard.post(f"farms/{orchard.farm_id}/plots", name="แปลงน้ำหยด", area_rai=2.5, **details)
    assert created.status_code == 201, created.text
    assert {field: created.json()[field] for field in details} == details
    assert created.json()["area_rai"] == 2.5


@pytest.mark.parametrize("impossible", [
    {"canopy_width_m": 0}, {"canopy_width_m": 31}, {"emitters_per_tree": 0}, {"emitters_per_tree": 2.5},
    {"emitter_lph": 0}, {"emitter_lph": 5001}, {"watering_minutes": 0}, {"watering_minutes": 1441},
    {"watering_every_days": 0}, {"watering_every_days": 31},
])
@pytest.mark.asyncio
async def test_impossible_emitters_are_refused(orchard, impossible):
    assert (await orchard.change_plot(**impossible)).status_code == 422


@pytest.mark.asyncio
async def test_water_need_follows_the_month_at_the_farm(orchard, monkeypatch):
    await orchard.change_plot(canopy_width_m=6)
    needs = []
    for now in (datetime(2026, 1, 31, 16, 30, tzinfo=timezone.utc), datetime(2026, 1, 31, 17, 30, tzinfo=timezone.utc)):
        monkeypatch.setattr(service, "now_utc", lambda now=now: now)
        needs.append((await orchard.forecast())["watering"]["needs_litres_a_day"])
    assert needs == [pytest.approx(watering.litres_a_day(6, date(2026, month, 1))) for month in (1, 2)]


@pytest.mark.asyncio
async def test_forecast_of_someone_elses_farm_is_not_found(client, orchard):
    path = f"/api/v1/farms/{orchard.farm_id}/soil-moisture/forecast"
    assert (await client.get(path)).status_code == 200
    client.cookies.clear()
    assert (await client.get(path)).status_code == 401
    await register_and_activate(client, {**REGISTRATION, "email": "farmer2@example.com", "farm_name": "Orchard Two"})
    assert (await login(client, email="farmer2@example.com")).status_code == 200
    assert (await client.get(path)).status_code == 404
