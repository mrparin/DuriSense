"""Research data: nothing leaves the system without consent, approval and pseudonyms."""

import csv
from datetime import datetime, timedelta, timezone
import io
from uuid import UUID, uuid4
import zipfile

import pyotp
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import encrypt_secret, hash_password
from app.db.session import SessionLocal
from app.domains.identity.models import AccountStatus, AuditLog, RoleCode, User
from app.domains.identity.service import ensure_roles
from app.domains.registry.models import CalibrationRecord, Device, Farm, Plot, SensorAssignment, SoilSensor, WeatherStation
from app.domains.telemetry.derived import calculate_vpd_kpa
from app.domains.research import service
from app.domains.research.builder import DATASET_TZ, MAX_ROWS, area_range, pseudonymiser, variety_name
from app.domains.research.models import ResearchConsent, ResearchDataset, ResearchDownload
from app.domains.telemetry.models import DeviceHealthHistory, SensorReading

from .test_auth import login, register_and_activate
from .test_registry import mutation_headers, register_tenant_colleague

ADMIN = "admin@example.com"
OWNER = "farmer1@example.com"
SCIENTIST = "scientist@example.com"
SECRET = pyotp.random_base32()
PERIOD = {"start_date": "2027-01-01", "end_date": "2027-01-10"}


def thai(day, hour, minute=0):
    return datetime(2027, 1, day, hour, minute, tzinfo=DATASET_TZ).astimezone(timezone.utc)


async def as_user(client, email):
    client.cookies.clear()
    if email == ADMIN:
        response = await login(client, email, "AdminStrong123", pyotp.TOTP(SECRET).now())
    else:
        response = await login(client, email=email)
    assert response.status_code == 200, response.text
    return mutation_headers(response.json()["csrf_token"])


async def set_up(client):
    """An owner with a farm, an administrator, and a researcher. Returns the owner's farm id."""
    await register_and_activate(client)
    await login(client)
    farm = (await client.get("/api/v1/farms")).json()[0]
    client.cookies.clear()
    async with SessionLocal() as db:
        db.add(User(
            email=ADMIN, full_name="Admin", password_hash=hash_password("AdminStrong123"), status=AccountStatus.ACTIVE,
            mfa_secret=encrypt_secret(SECRET, get_settings().secret_key), roles=[(await ensure_roles(db))[RoleCode.ADMIN]],
        ))
        await db.commit()
    await register_tenant_colleague(client, farm["tenant_id"], email=SCIENTIST, name="นักวิจัย ใจดี", farm_name="ห้องทดลอง")
    headers = await as_user(client, ADMIN)
    added = await client.post("/api/v1/admin/research/researchers", json={"email": SCIENTIST.upper()}, headers=headers)
    assert added.status_code == 200, added.text
    return farm["id"]


async def measure(farm_id, readings, *, province=None, variety="หมอนทอง ลุงสมชาย", area=12.5):
    """A plot with a station and a soil sensor. `readings`: (time, metric, value, quality)."""
    async with SessionLocal() as db:
        farm = await db.get(Farm, UUID(farm_id))
        farm.province = province
        owner = await db.scalar(select(User).where(User.email == OWNER))
        plot = Plot(tenant_id=farm.tenant_id, farm_id=farm.id, name=f"แปลงลับ {uuid4().hex[:4]}", crop_variety=variety, area_rai=area, notes="โน้ตลับ")
        db.add(plot)
        await db.flush()
        station, sensor = (
            Device(
                tenant_id=farm.tenant_id, farm_id=farm.id, plot_id=plot.id, device_code=f"SECRET-{uuid4().hex[:6]}",
                display_name="ชื่อลับ", kind=kind, firmware_version=version,
            )
            for kind, version in (("WEATHER_STATION", "2.1.0"), ("SOIL_SENSOR", "ของ ลุงสมชาย"))
        )
        station.weather_station = WeatherStation(serial_number="SECRET-SERIAL")
        sensor.soil_sensor = SoilSensor(sensor_type="SOIL_7_IN_1")
        db.add_all([station, sensor])
        await db.flush()
        for when, metric, value, quality in readings:
            soil = metric.startswith("soil")
            db.add(SensorReading(
                tenant_id=farm.tenant_id, farm_id=farm.id, plot_id=plot.id, station_id=station.id,
                sensor_id=sensor.id if soil else None, publisher_type="SOIL_SENSOR" if soil else "WEATHER_STATION",
                sensor_type="SOIL_7_IN_1" if soil else "WEATHER", metric_key=metric, raw_value=value, normalized_value=value,
                unit={"air_temperature": "degC", "air_relative_humidity": "%RH", "wind_direction_deg": "degree"}.get(metric, "%"),
                quality=quality, observed_at=when, received_at=when, message_id=uuid4().hex,
            ))
        db.add(DeviceHealthHistory(
            tenant_id=farm.tenant_id, station_id=station.id, firmware_version="2.2.0", status="ONLINE", recorded_at=thai(2, 1)
        ))
        for when, scale, metric in (
            (thai(1, 0) - timedelta(days=90), 9.0, None), (thai(1, 0) - timedelta(days=5), 1.1, "soil_moisture"),
            (thai(1, 0) - timedelta(days=4), 1.3, "soil_ph"), (thai(3, 0), 1.2, "soil_moisture"),
        ):
            db.add(CalibrationRecord(
                tenant_id=farm.tenant_id, farm_id=farm.id, sensor_id=sensor.id, operator_id=owner.id,
                calibrated_at=when, metric_key=metric, scale_factor=scale, offset_value=0.5, notes="ผู้สอบเทียบลับ",
            ))
        db.add(SensorAssignment(
            tenant_id=farm.tenant_id, farm_id=farm.id, plot_id=plot.id, sensor_id=sensor.id, station_id=station.id,
            valid_from=thai(1, 0) - timedelta(days=100), installation_depth_cm=30, installed_by=owner.id, note="บันทึกลับ",
        ))
        await db.commit()
        return [str(item) for item in (farm.id, plot.id, station.id, sensor.id, farm.tenant_id, owner.id)]


async def consent(client, farm_id, headers, **body):
    return await client.post(
        f"/api/v1/farms/{farm_id}/research-consent",
        json={"terms_version": service.TERMS_VERSION, "data_from": "2027-01-01", "include_province": True, **body}, headers=headers,
    )


async def ask(client, headers, **body):
    return await client.post("/api/v1/research/datasets", json={
        "title": "ความชื้นดินกับสภาพอากาศ", "purpose": "ศึกษาความสัมพันธ์ของความชื้นดินกับสภาพอากาศ",
        "metric_keys": ["soil_moisture"], "interval_bucket": "1h", **PERIOD,
        "terms_version": service.TERMS_VERSION, "accept_terms": True, **body,
    }, headers=headers)


async def approve(client, dataset_id, days=30):
    headers = await as_user(client, ADMIN)
    response = await client.post(
        f"/api/v1/admin/research/datasets/{dataset_id}/approve", json={"access_days": days}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


async def download(client, dataset_id, file_format="CSV"):
    return await client.get(f"/api/v1/research/datasets/{dataset_id}/download?file_format={file_format}")


def tables(response):
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return {
            name.removesuffix(".csv"): list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8-sig"))))
            for name in archive.namelist()
        }


async def approved_dataset(client, farm_id, readings, **body):
    """Consent, request and approval; ends signed in as the researcher."""
    secrets = await measure(farm_id, readings)
    assert (await consent(client, farm_id, await as_user(client, OWNER))).status_code == 200
    created = await ask(client, await as_user(client, SCIENTIST), **body)
    assert created.status_code == 201, created.text
    await approve(client, created.json()["id"])
    await as_user(client, SCIENTIST)
    return created.json()["id"], secrets


MOISTURE = [(thai(2, 6, 0), "soil_moisture", 40.0, "valid"), (thai(2, 6, 59), "soil_moisture", 50.0, "calculated")]


async def test_a_file_has_averages_and_provenance_but_no_identity(client):
    farm_id = await set_up(client)
    dataset_id, secrets = await approved_dataset(client, farm_id, [
        *MOISTURE,
        (thai(2, 6, 30), "soil_moisture", 900.0, "out_of_bounds"),
        (thai(2, 7, 0), "soil_moisture", 60.0, "valid"),
    ])
    response = await download(client, dataset_id)
    content = tables(response)

    first, second = content["data"]
    assert (first["time_local"], first["time_utc"]) == ("2027-01-02T06:00:00+07:00", "2027-01-01T23:00:00Z")
    assert [first[key] for key in ("mean", "min", "max", "n_used", "n_excluded", "unit")] == ["45.0", "40.0", "50.0", "2", "1", "%"]
    assert (second["time_local"][11:16], second["mean"]) == ("07:00", "60.0")
    assert first["farm"].startswith("farm_") and first["sensor"].startswith("sensor_")

    plot = next(row for row in content["places"] if row["plot"])
    assert (plot["plot"], plot["variety"], plot["area_rai_range"]) == (first["plot"], "หมอนทอง", "5 ถึงน้อยกว่า 20")
    devices = {row["kind"]: row for row in content["devices"]}
    assert (devices["station"]["device"], devices["station"]["firmware_versions"]) == (first["station"], "2.2.0")
    assert (devices["sensor"]["device"], devices["sensor"]["firmware_versions"]) == (first["sensor"], "")
    # The one from 90 days earlier was for all three values. Only that of EC was not replaced before the period started.
    assert sorted((row["metric"], row["scale"]) for row in content["calibrations"]) == [
        ("soil_ec", "9.0"), ("soil_moisture", "1.1"), ("soil_moisture", "1.2"), ("soil_ph", "1.3"),
    ]
    installed = content["installations"][0]
    assert (installed["sensor"], installed["depth_cm"], installed["from_utc"], installed["to_utc"]) == (
        first["sensor"], "30.0", "2026-12-31T17:00:00Z", ""
    )

    everything = zipfile.ZipFile(io.BytesIO(response.content))
    text = "\n".join(everything.read(name).decode("utf-8-sig") for name in everything.namelist())
    for secret in (*secrets, "ลุงสมชาย", "ลับ", "SECRET", OWNER, "สวน"):
        if secret == "สวน":  # The word is in the explanations; the farm's own name must not be.
            async with SessionLocal() as db:
                secret = (await db.get(Farm, UUID(farm_id))).name
        assert secret not in text, secret
    assert "เครื่องจำลอง" in text

    async with SessionLocal() as db:
        (record,) = (await db.scalars(select(ResearchDownload))).all()
        key = (await db.get(ResearchDataset, UUID(dataset_id))).pseudonym_key
    assert record.content_sha256 in text and record.row_count == 2
    assert key not in text and key not in (await client.get("/api/v1/research/datasets")).text

    excel = await download(client, dataset_id, "XLSX")
    with zipfile.ZipFile(io.BytesIO(excel.content)) as workbook:
        assert len([name for name in workbook.namelist() if "worksheets" in name]) == 7
    assert excel.headers["content-disposition"].endswith('.xlsx"')


async def test_wind_vpd_and_days_are_averaged_correctly(client):
    farm_id = await set_up(client)
    readings = [
        # 00:30 in Thailand is still the previous day in UTC.
        (thai(2, 0, 30), "wind_direction_deg", 350.0, "valid"), (thai(2, 23, 30), "wind_direction_deg", 10.0, "valid"),
        (thai(2, 0, 30), "air_temperature", 20.0, "valid"), (thai(2, 0, 31), "air_relative_humidity", 50.0, "valid"),
        (thai(2, 13, 0), "air_temperature", 36.0, "valid"), (thai(2, 13, 0), "air_relative_humidity", 50.0, "valid"),
        (thai(2, 15, 0), "air_temperature", 40.0, "valid"),
    ]
    dataset_id, _ = await approved_dataset(
        client, farm_id, readings, metric_keys=["vpd_kpa", "wind_direction_deg"], interval_bucket="1d"
    )
    vpd, wind = tables(await download(client, dataset_id))["data"]
    assert (vpd["metric"], vpd["time_local"], vpd["n_used"]) == ("vpd_kpa", "2027-01-02T00:00:00+07:00", "2")
    cool, hot = calculate_vpd_kpa(20, 50), calculate_vpd_kpa(36, 50)
    assert float(vpd["mean"]) == pytest.approx((cool + hot) / 2, abs=0.001)
    assert (float(vpd["min"]), float(vpd["max"])) == (cool, hot)
    assert float(wind["mean"]) % 360 == pytest.approx(0, abs=0.01) or float(wind["mean"]) == pytest.approx(360, abs=0.01)
    assert (wind["min"], wind["max"], wind["n_used"]) == ("", "", "2")


async def test_only_consented_data_is_used_and_withdrawal_is_immediate(client):
    farm_id = await set_up(client)
    dataset_id, _ = await approved_dataset(client, farm_id, [(thai(day, 6), "soil_moisture", 40.0, "valid") for day in (1, 3, 5, 12)])
    assert len(tables(await download(client, dataset_id))["data"]) == 3  # The 12th is outside the request.

    # A later start date takes effect without a new approval, and the old consent stays on record.
    assert (await consent(client, farm_id, await as_user(client, OWNER), data_from="2027-01-03")).status_code == 200
    await as_user(client, SCIENTIST)
    assert [row["time_local"][:10] for row in tables(await download(client, dataset_id))["data"]] == ["2027-01-03", "2027-01-05"]

    headers = await as_user(client, OWNER)
    withdrawn = await client.delete(f"/api/v1/farms/{farm_id}/research-consent", headers=headers)
    assert (withdrawn.status_code, withdrawn.json()["consent"]) == (200, None)
    (use,) = withdrawn.json()["uses"]  # The owner still sees who received the data before.
    assert (use["title"], use["researcher_name"]) == ("ความชื้นดินกับสภาพอากาศ", "นักวิจัย ใจดี")
    await as_user(client, SCIENTIST)
    refused = await download(client, dataset_id)
    assert (refused.status_code, refused.json()["code"]) == (409, "RESEARCH_NO_DATA")
    assert (await client.get("/api/v1/research/datasets")).json()[0]["farm_count"] == 0

    async with SessionLocal() as db:
        rows = (await db.scalars(select(ResearchConsent))).all()
        actions = set(await db.scalars(select(AuditLog.action).where(AuditLog.action.like("research.%"))))
    assert len(rows) == 2 and all(row.revoked_at for row in rows)
    assert actions == {f"research.{name}" for name in (
        "researcher_added", "consent_given", "consent_withdrawn", "dataset_requested", "dataset_approved", "dataset_downloaded"
    )}


async def test_consent_withdrawn_while_the_file_is_built_stops_it(client, monkeypatch):
    farm_id = await set_up(client)
    dataset_id, _ = await approved_dataset(client, farm_id, MOISTURE)
    healthy = service.build_content

    async def slow(db, dataset, shared, max_rows):
        content = await healthy(db, dataset, shared, max_rows)
        await db.commit()  # Ends the read transaction, as SQLite would otherwise block the other writer.
        async with SessionLocal() as other:
            (await other.scalar(select(ResearchConsent))).revoked_at = datetime.now(timezone.utc)
            await other.commit()
        return content

    monkeypatch.setattr(service, "build_content", slow)
    refused = await download(client, dataset_id)
    assert (refused.status_code, refused.json()["code"]) == (409, "RESEARCH_CONSENT_CHANGED")
    async with SessionLocal() as db:
        assert (await db.scalars(select(ResearchDownload))).all() == []


async def test_a_request_needs_a_valid_approval(client):
    farm_id = await set_up(client)
    await measure(farm_id, MOISTURE)
    await consent(client, farm_id, await as_user(client, OWNER))
    headers = await as_user(client, SCIENTIST)
    dataset_id = (await ask(client, headers)).json()["id"]
    url = f"/api/v1/admin/research/datasets/{dataset_id}"
    assert (await download(client, dataset_id)).json()["code"] == "RESEARCH_NOT_APPROVED"
    assert (await client.post(f"{url}/approve", json={}, headers=headers)).status_code == 403

    approved = await approve(client, dataset_id)
    assert (approved["status"], approved["requested_by_email"], approved["farm_count"], approved["small_group"]) == ("APPROVED", SCIENTIST, 1, True)
    headers = await as_user(client, ADMIN)
    assert (await client.post(f"{url}/approve", json={}, headers=headers)).json()["code"] == "RESEARCH_DATASET_STATE_INVALID"
    # Approving does not give the administrator the data.
    assert (await download(client, dataset_id)).json()["code"] == "RESEARCHER_REQUIRED"

    headers = await as_user(client, SCIENTIST)
    assert (await download(client, dataset_id)).status_code == 200
    assert (await client.delete(f"/api/v1/research/datasets/{dataset_id}", headers=headers)).status_code == 409
    async with SessionLocal() as db:
        (await db.get(ResearchDataset, UUID(dataset_id))).access_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    assert (await download(client, dataset_id)).json()["code"] == "RESEARCH_ACCESS_EXPIRED"
    assert (await client.get("/api/v1/research/datasets")).json()[0]["status"] == "EXPIRED"

    headers = await as_user(client, ADMIN)
    assert (await client.post(f"{url}/revoke", json={"reason": " "}, headers=headers)).status_code == 422
    assert (await client.post(f"{url}/revoke", json={"reason": "จบโครงการแล้ว"}, headers=headers)).json()["status"] == "REVOKED"
    await as_user(client, SCIENTIST)
    assert (await download(client, dataset_id)).json()["code"] == "RESEARCH_NOT_APPROVED"

    headers = await as_user(client, SCIENTIST)
    unwanted = (await ask(client, headers)).json()["id"]
    assert (await client.delete(f"/api/v1/research/datasets/{unwanted}", headers=headers)).status_code == 204
    assert [item["id"] for item in (await client.get("/api/v1/research/datasets")).json()] == [dataset_id]


async def test_only_the_owner_gives_consent(client):
    farm_id = await set_up(client)
    url = f"/api/v1/farms/{farm_id}/research-consent"
    headers = await as_user(client, ADMIN)
    assert (await consent(client, farm_id, headers)).json()["code"] == "FARM_OWNER_REQUIRED"
    assert (await client.get(url)).json()["can_manage"] is False
    headers = await as_user(client, SCIENTIST)
    assert (await consent(client, farm_id, headers)).status_code == 404
    assert (await client.get(url)).status_code == 404

    headers = await as_user(client, OWNER)
    for role, email in (("MANAGER", SCIENTIST),):
        added = await client.post(f"/api/v1/farms/{farm_id}/memberships", json={"email": email, "role": role}, headers=headers)
        assert added.status_code == 201
    assert (await client.get(url)).json()["consent"] is None  # Off until the owner decides.
    old_terms = await consent(client, farm_id, headers, terms_version="2020-01")
    assert (old_terms.status_code, old_terms.json()["code"]) == (409, "RESEARCH_TERMS_CHANGED")
    assert (await consent(client, farm_id, {})).json()["code"] == "CSRF_INVALID"

    headers = await as_user(client, SCIENTIST)
    assert (await consent(client, farm_id, headers)).status_code == 403
    assert (await client.delete(url, headers=headers)).status_code == 403
    assert (await client.get(url)).json()["can_manage"] is False


async def test_consent_for_older_terms_is_not_used(client, monkeypatch):
    farm_id = await set_up(client)
    dataset_id, _ = await approved_dataset(client, farm_id, MOISTURE)
    monkeypatch.setattr(service, "TERMS_VERSION", "2030-01")
    assert (await download(client, dataset_id)).json()["code"] == "RESEARCH_NO_DATA"
    await as_user(client, OWNER)
    shown = (await client.get(f"/api/v1/farms/{farm_id}/research-consent")).json()
    assert (shown["needs_renewal"], shown["consent"]["terms_version"]) == (True, "2026-12-draft")


async def test_researchers_are_separate_and_can_be_removed(client):
    farm_id = await set_up(client)
    dataset_id, _ = await approved_dataset(client, farm_id, MOISTURE)
    await as_user(client, OWNER)
    assert (await client.get("/api/v1/research/datasets")).json()["code"] == "RESEARCHER_REQUIRED"

    headers = await as_user(client, ADMIN)
    base = "/api/v1/admin/research/researchers"
    assert (await client.post(base, json={"email": OWNER}, headers=headers)).status_code == 200
    assert (await client.post(base, json={"email": "nobody@example.com"}, headers=headers)).json()["code"] == "RESEARCHER_NOT_ELIGIBLE"
    people = {item["email"]: item["id"] for item in (await client.get(base)).json()}
    assert set(people) == {OWNER, SCIENTIST}

    await as_user(client, OWNER)  # A second researcher does not see the first one's work, and keeps the farm.
    assert (await client.get("/api/v1/research/datasets")).json() == []
    assert (await download(client, dataset_id)).status_code == 404
    assert len((await client.get("/api/v1/farms")).json()) == 1

    headers = await as_user(client, ADMIN)
    assert (await client.delete(f"{base}/{people[SCIENTIST]}", headers=headers)).status_code == 200
    assert (await client.delete(f"{base}/{people[SCIENTIST]}", headers=headers)).status_code == 404
    await as_user(client, SCIENTIST)
    assert (await download(client, dataset_id)).json()["code"] == "RESEARCHER_REQUIRED"


@pytest.mark.parametrize("bad", [
    {"metric_keys": []}, {"metric_keys": ["battery"]}, {"interval_bucket": "raw"}, {"end_date": "2026-12-31"},
    {"end_date": "2028-01-02"}, {"purpose": "สั้น"}, {"accept_terms": False}, {"start_date": "2026-01-01", "end_date": "2026-06-01"},
])
async def test_unusable_requests_are_rejected(client, bad):
    await set_up(client)
    assert (await ask(client, await as_user(client, SCIENTIST), **bad)).status_code == 422


async def test_too_much_data_is_refused_before_the_file_is_built(client, monkeypatch):
    farm_id = await set_up(client)
    dataset_id, _ = await approved_dataset(client, farm_id, [(thai(2, hour), "soil_moisture", 40.0, "valid") for hour in range(4)])
    monkeypatch.setitem(MAX_ROWS, "XLSX", 3)
    assert (await download(client, dataset_id, "XLSX")).json()["code"] == "RESEARCH_EXCEL_TOO_LARGE"
    assert (await download(client, dataset_id, "CSV")).status_code == 200
    monkeypatch.setitem(MAX_ROWS, "CSV", 3)
    assert (await download(client, dataset_id, "CSV")).json()["code"] == "RESEARCH_DATASET_TOO_LARGE"


async def test_the_province_is_only_named_for_a_group(client):
    farm_id = await set_up(client)
    async with SessionLocal() as db:
        first = await db.get(Farm, UUID(farm_id))
        owner = await db.scalar(select(User).where(User.email == OWNER))
        others = [Farm(tenant_id=first.tenant_id, name=f"สวน {number}") for number in range(3)]
        db.add_all(others)
        await db.flush()
        for farm in others:
            db.add(ResearchConsent(
                tenant_id=farm.tenant_id, farm_id=farm.id, granted_by_id=owner.id, granted_at=datetime.now(timezone.utc),
                terms_version=service.TERMS_VERSION, data_from=thai(1, 1).date(), include_province=farm is not others[2],
            ))
        await db.commit()
        ids = [str(farm.id) for farm in others]
    dataset_id, _ = await approved_dataset(client, farm_id, MOISTURE)
    await measure(farm_id, [], province="จันทบุรี")
    await measure(ids[0], MOISTURE, province="จันทบุรี")
    await measure(ids[2], MOISTURE, province="จันทบุรี")
    # Four farms in the province, but only two both have data and agreed to name it.
    assert {row["province"] for row in tables(await download(client, dataset_id))["places"]} == {""}

    await measure(ids[1], MOISTURE, province="จันทบุรี")
    places = tables(await download(client, dataset_id))["places"]
    named = {row["farm"] for row in places if row["province"] == "จันทบุรี"}
    assert len(named) == 3 and len({row["farm"] for row in places}) == 4


def test_pseudonyms_and_ranges():
    farm = uuid4()
    first, second = pseudonymiser("aa" * 32), pseudonymiser("bb" * 32)
    assert first("farm", farm) == first("farm", farm) != second("farm", farm)
    assert first("farm", farm).split("_")[1] != first("plot", farm).split("_")[1]
    assert first("sensor", None) == ""
    assert (variety_name("หมอนทองและชะนี ของลุง"), variety_name("ต้นของลุง"), variety_name(" ")) == ("หมอนทอง, ชะนี", "อื่น ๆ", "")
    assert [area_range(rai) for rai in (None, 4.9, 5, 20, 50)] == ["", "น้อยกว่า 5", "5 ถึงน้อยกว่า 20", "20 ถึงน้อยกว่า 50", "50 ขึ้นไป"]
