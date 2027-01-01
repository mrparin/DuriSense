"""The 7-day weather forecast. Both weather services are played by the test: nothing goes over the network."""

import logging
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import pytest
from httpx import AsyncClient, ConnectTimeout, MockTransport, Request, Response
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.domains.registry.models import Farm, FarmStatus
from app.domains.weather import service
from app.domains.weather.models import ForecastPlace, WeatherForecast
from app.domains.weather.places import _points, find_place
from app.domains.weather.service import day_in_thailand, refresh_forecasts
from app.main import app

from .test_auth import login, register_and_activate
from .test_research import ADMIN, OWNER, as_user, set_up

TOKEN = "made-up-token"
ADDRESS = {"province": "จันทบุรี", "district": "ขลุง", "subdistrict": "ตะปอน"}


class Services:
    """Plays TMD and Open-Meteo. A number instead of an answer is an error of that kind."""

    def __init__(self, today: date):
        self.today = today
        self.asked: list[Request] = []
        self.tmd: dict | int | Exception | None = None
        self.open_meteo: dict | int | Exception | None = None
        self.tmd_days = [{"tc_max": 33.4, "tc_min": 24.1, "rain": 12.3, "ws10m": 5, "cond": 6}] * 8

    def client(self) -> AsyncClient:
        return AsyncClient(transport=MockTransport(self.answer))

    def answer(self, request: Request) -> Response:
        self.asked.append(request)
        is_tmd = request.url.host == "data.tmd.go.th"
        said = self.tmd if is_tmd else self.open_meteo
        if isinstance(said, Exception):
            raise said
        if isinstance(said, int):
            return Response(said, text="<html>no</html>")
        return Response(200, json=said if said is not None else self.tmd_answer() if is_tmd else self.open_meteo_answer())

    def tmd_answer(self) -> dict:
        return {"WeatherForecasts": [{"location": {"lat": 1, "lon": 2}, "forecasts": [
            {"time": f"{self.today + timedelta(days=i)}T00:00:00+07:00", "data": data} for i, data in enumerate(self.tmd_days)
        ]}]}

    def open_meteo_answer(self) -> dict:
        return {"daily": {
            "time": [str(self.today + timedelta(days=i)) for i in range(8)],
            "weather_code": [0, 2, 3, 45, 61, 65, 95, 71],
            "temperature_2m_max": [31.0] * 8, "temperature_2m_min": [22.0] * 8, "precipitation_sum": [0.4] * 8,
            "precipitation_probability_max": [0, 10, 20, 30, 40, 50, 60, None], "wind_speed_10m_max": [14.4] * 8,
        }}

    def hosts(self) -> list[str]:
        return [request.url.host for request in self.asked]


@pytest.fixture
def now():
    return datetime.now(timezone.utc)


@pytest.fixture
def services(now):
    return Services(day_in_thailand(now))


@pytest.fixture
def settings():
    value = get_settings().model_copy(update={"weather_forecast": True, "tmd_token": TOKEN})
    app.dependency_overrides[get_settings] = lambda: value
    yield value
    del app.dependency_overrides[get_settings]


async def farm_at(client, **address) -> str:
    await register_and_activate(client)
    await login(client)
    farm = (await client.get("/api/v1/farms")).json()[0]
    await move(farm["id"], **address)
    return farm["id"]


async def move(farm_id: str, **changes) -> None:
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        for name, value in changes.items():
            setattr(farm, name, value)
        await db.commit()


async def refresh(settings, services, now, retry_at=None) -> int:
    async with SessionLocal() as db:
        return await refresh_forecasts(db, settings, now, {} if retry_at is None else retry_at, services.client)


async def shown(client, farm_id) -> dict:
    response = await client.get(f"/api/v1/farms/{farm_id}/weather-forecast")
    assert response.status_code == 200, response.text
    return response.json()


async def stored() -> list[WeatherForecast]:
    async with SessionLocal() as db:
        return list(await db.scalars(select(WeatherForecast).order_by(WeatherForecast.source, WeatherForecast.issued_on, WeatherForecast.day)))


async def test_tmd_leads_and_open_meteo_adds_the_chance_of_rain_and_the_wind(client, settings, services, now):
    farm_id = await farm_at(client, **ADDRESS)
    assert (await shown(client, farm_id))["status"] == "PREPARING"
    assert await refresh(settings, services, now) == 2

    forecast = await shown(client, farm_id)
    assert (forecast["status"], forecast["source"], forecast["subdistrict"]) == ("READY", "tmd", "ตะปอน")
    assert [item["day"] for item in forecast["days"]] == [str(services.today + timedelta(days=i)) for i in range(7)]
    assert forecast["days"][0] == {
        "day": str(services.today), "condition": "RAIN", "temp_max_c": 33.4, "temp_min_c": 24.1, "temp_source": "tmd", "rain_mm": 12.3,
        "rain_chance_pct": 0, "wind_max_kmh": 14.4,
    }
    assert forecast["second_source"] == "open_meteo"
    assert [item["rain_chance_pct"] for item in forecast["days"]] == [0, 10, 20, 30, 40, 50, 60]
    # The eighth day is kept as well.
    assert len(await stored()) == 16


async def test_only_the_centre_of_the_sub_district_is_sent(client, settings, services, now):
    await farm_at(client, name="สวนลับของสมชาย", **ADDRESS)
    await refresh(settings, services, now)
    tmd, open_meteo = services.asked
    place = find_place(**ADDRESS)
    assert tmd.headers["authorization"] == f"Bearer {TOKEN}"
    assert dict(tmd.url.params) == {
        "lat": str(place.latitude), "lon": str(place.longitude), "fields": "tc_max,tc_min,rain,ws10m,cond", "date": str(services.today),
        "duration": "8",
    }
    assert (open_meteo.url.params["latitude"], open_meteo.url.params["longitude"]) == (str(place.latitude), str(place.longitude))
    assert "authorization" not in open_meteo.headers
    for request in services.asked:
        sent = (str(request.url) + str(request.headers)).lower()
        assert not any(word in sent for word in ("durisense", "farm", OWNER)), sent


@pytest.mark.parametrize(("failure", "reason"), [
    (401, "the token is refused (401)"), (500, "answer 500"), (ConnectTimeout("late"), "no connection (ConnectTimeout)"),
    ({"WeatherForecasts": []}, "the answer has another form than expected"), ({}, "the answer has another form than expected"),
])
async def test_open_meteo_takes_over(client, settings, services, now, caplog, monkeypatch, failure, reason):
    # Alembic switches off the loggers that exist before the migrations.
    monkeypatch.setattr(service.logger, "disabled", False)
    farm_id = await farm_at(client, **ADDRESS)
    services.tmd = failure
    with caplog.at_level(logging.WARNING, logger=service.logger.name):
        assert await refresh(settings, services, now) == 1
    assert [record.getMessage() for record in caplog.records] == [f"No forecast from tmd: {reason}"]
    forecast = await shown(client, farm_id)
    assert (forecast["status"], forecast["source"], forecast["second_source"]) == ("READY", "open_meteo", None)
    assert [item["condition"] for item in forecast["days"]] == [
        "CLEAR", "PARTLY_CLOUDY", "OVERCAST", "FOG", "LIGHT_RAIN", "HEAVY_RAIN", "THUNDERSTORM",
    ]
    assert forecast["days"][4]["wind_max_kmh"] == 14.4


async def test_without_a_token_only_open_meteo_is_asked(client, settings, services, now):
    settings.tmd_token = ""
    farm_id = await farm_at(client, **ADDRESS)
    await refresh(settings, services, now)
    assert services.hosts() == ["api.open-meteo.com"]
    assert (await shown(client, farm_id))["source"] == "open_meteo"


async def test_tmd_alone_is_shown_without_a_chance_of_rain(client, settings, services, now):
    farm_id = await farm_at(client, **ADDRESS)
    services.open_meteo = 503
    await refresh(settings, services, now)
    forecast = await shown(client, farm_id)
    assert forecast["source"] == "tmd"
    # Its own wind is better than none: 5 m/s.
    assert {(item["rain_chance_pct"], item["wind_max_kmh"]) for item in forecast["days"]} == {(None, 18)}
    assert forecast["second_source"] is None


async def test_a_temperature_far_from_that_of_open_meteo_is_not_shown(client, settings, services, now):
    """Open-Meteo says 22 to 31 degrees on every day."""
    farm_id = await farm_at(client, **ADDRESS)
    services.tmd_days = [
        {"tc_max": high, "tc_min": low, "rain": 7, "cond": 6}
        for high, low in ((36, 27), (36.1, 24), (41.9, 20.5), (30, 16.9), (25.9, 21), (None, 27.1), (None, None))
    ]
    await refresh(settings, services, now)
    days = (await shown(client, farm_id))["days"]
    assert [(item["temp_max_c"], item["temp_min_c"], item["temp_source"]) for item in days] == [
        (36, 27, "tmd"), *[(31, 22, "open_meteo")] * 5, (None, None, "tmd"),
    ]
    # The rest of such a day is still that of TMD, and what it said is kept.
    assert {(item["condition"], item["rain_mm"]) for item in days} == {("RAIN", 7)}
    assert 41.9 in [row.temp_max_c for row in await stored()]


async def test_the_form_of_the_manual_of_tmd_is_read_too(client, settings, services, now):
    farm_id = await farm_at(client, **ADDRESS)
    services.tmd = {"weather_forecast": {"locations": services.tmd_answer()["WeatherForecasts"]}}
    await refresh(settings, services, now)
    assert (await shown(client, farm_id))["source"] == "tmd"


async def test_values_that_cannot_be_true_are_left_out(client, settings, services, now):
    farm_id = await farm_at(client, **ADDRESS)
    services.open_meteo = 503
    services.tmd_days = [
        {"tc_max": 999, "tc_min": None, "rain": 0, "ws10m": -1, "cond": 77}, {"tc_max": None, "rain": None}, {"tc_max": 30, "cond": 1},
    ]
    await refresh(settings, services, now)
    days = (await shown(client, farm_id))["days"]
    # A day without rain and temperature is no forecast.
    assert [item["day"] for item in days] == [str(services.today), str(services.today + timedelta(days=2))]
    assert {name: days[0][name] for name in ("temp_max_c", "temp_min_c", "rain_mm", "wind_max_kmh", "condition")} == {
        "temp_max_c": None, "temp_min_c": None, "rain_mm": 0, "wind_max_kmh": None, "condition": None,
    }


async def test_asks_again_after_six_hours_and_replaces_the_forecast_of_that_day(client, settings, services):
    # Noon in Thailand, so that six hours later is still the same day.
    noon = datetime.now(timezone.utc).replace(hour=5, minute=0, second=0, microsecond=0)
    services.today = noon.date()
    await farm_at(client, **ADDRESS)
    assert await refresh(settings, services, noon) == 2
    assert await refresh(settings, services, noon + timedelta(hours=5, minutes=59)) == 0
    services.tmd_days = [{"tc_max": 40, "rain": 0}] * 8
    assert await refresh(settings, services, noon + timedelta(hours=6)) == 2
    rows = [row for row in await stored() if row.source == "tmd"]
    assert [row.temp_max_c for row in rows] == [40] * 8

    # What was said today stays when tomorrow's forecast comes.
    services.today += timedelta(days=1)
    assert await refresh(settings, services, noon + timedelta(days=1)) == 2
    rows = [row for row in await stored() if row.source == "tmd"]
    assert len(rows) == 16 and len({row.issued_on for row in rows}) == 2


async def test_a_failure_is_tried_again_after_half_an_hour(client, settings, services, now):
    await farm_at(client, **ADDRESS)
    services.tmd, retry_at = 429, {}
    assert await refresh(settings, services, now, retry_at) == 1
    assert await refresh(settings, services, now + timedelta(minutes=29), retry_at) == 0
    assert services.hosts().count("data.tmd.go.th") == 1
    services.tmd = None
    assert await refresh(settings, services, now + timedelta(minutes=30), retry_at) == 1
    assert retry_at == {}


async def test_an_old_forecast_gives_way(client, settings, services, now):
    """TMD stopped answering more than a day ago, Open-Meteo did not."""
    farm_id = await farm_at(client, **ADDRESS)
    before = now - timedelta(hours=25)
    services.today = day_in_thailand(before)
    services.open_meteo = 500
    await refresh(settings, services, before)
    assert (await shown(client, farm_id))["status"] == "PREPARING"
    services.today = day_in_thailand(now)
    services.tmd, services.open_meteo = 401, None
    await refresh(settings, services, now)
    assert (await shown(client, farm_id))["source"] == "open_meteo"


async def test_after_midnight_the_forecast_of_yesterday_still_gives_seven_days(client, settings, services, now):
    farm_id = await farm_at(client, **ADDRESS)
    settings.tmd_token = None
    before = now - timedelta(hours=23)
    services.today = day_in_thailand(now) - timedelta(days=1)
    await refresh(settings, services, before)
    days = (await shown(client, farm_id))["days"]
    assert [item["day"] for item in days] == [str(day_in_thailand(now) + timedelta(days=i)) for i in range(7)]


async def test_two_farms_in_one_sub_district_share_a_forecast(client, settings, services, now):
    farm_id = await farm_at(client, **ADDRESS)
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        db.add_all([
            Farm(tenant_id=farm.tenant_id, name="ข้างบ้าน", **ADDRESS),
            Farm(tenant_id=farm.tenant_id, name="ปิดแล้ว", status=FarmStatus.ARCHIVED, **{**ADDRESS, "district": "ท่าใหม่"}),
            Farm(tenant_id=farm.tenant_id, name="ไม่รู้ที่"),
        ])
        await db.commit()
    assert await refresh(settings, services, now) == 2
    async with SessionLocal() as db:
        assert [place.district for place in await db.scalars(select(ForecastPlace))] == ["ขลุง"]


@pytest.mark.parametrize("address", [
    {}, {"province": "จันทบุรี"}, {"province": "จันทบุรี", "district": "ที่ไม่มีจริง"}, {"province": "ระยอง", "district": "ขลุง", "subdistrict": "ตะปอน"},
])
async def test_without_a_known_district_there_is_no_forecast(client, settings, services, now, address):
    farm_id = await farm_at(client, **address)
    await refresh(settings, services, now)
    assert services.asked == []
    assert (await shown(client, farm_id))["status"] == "NO_ADDRESS"


async def test_an_unknown_sub_district_uses_the_centre_of_the_district(client, settings, services, now):
    farm_id = await farm_at(client, **{**ADDRESS, "subdistrict": "พิมพ์เอง"})
    await refresh(settings, services, now)
    forecast = await shown(client, farm_id)
    assert (forecast["status"], forecast["district"], forecast["subdistrict"]) == ("READY", "ขลุง", "")


async def test_switched_off_or_closed(client, settings, services, now):
    farm_id = await farm_at(client, **ADDRESS)
    await refresh(settings, services, now)
    settings.weather_forecast = False
    assert (await shown(client, farm_id))["status"] == "OFF"
    settings.weather_forecast = True
    await move(farm_id, status=FarmStatus.ARCHIVED)
    assert (await shown(client, farm_id))["status"] == "OFF"
    assert Settings.model_fields["weather_forecast"].default is False


async def test_only_members_and_administrators_see_it(client, settings):
    farm_id = await set_up(client)
    await move(farm_id, **ADDRESS)
    client.cookies.clear()
    assert (await client.get(f"/api/v1/farms/{farm_id}/weather-forecast")).status_code == 401
    await as_user(client, "scientist@example.com")
    assert (await client.get(f"/api/v1/farms/{farm_id}/weather-forecast")).json()["code"] == "FARM_NOT_FOUND"
    for person in (OWNER, ADMIN):
        await as_user(client, person)
        assert (await shown(client, farm_id))["status"] == "PREPARING"


def test_every_district_has_a_point_in_thailand():
    points = _points()
    assert len(points) == 77
    for province, districts in points.items():
        for district, (latitude, longitude, subdistricts) in districts.items():
            for lat, lon in [(latitude, longitude), *subdistricts.values()]:
                assert 5.5 < lat < 20.6 and 97.3 < lon < 105.7, (province, district)
