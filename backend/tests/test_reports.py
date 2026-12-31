import csv
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import io
from uuid import UUID
import zipfile

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domains.alerts.models import AlertEvent, AlertRule, AlertSeverity, AlertState
from app.domains.identity.models import AuditLog
from app.domains.operations.models import ActivityType, FarmActivity
from app.domains.reports.exporters import WorksheetSpec, build_csv_bytes, build_xlsx_bytes
from app.domains.telemetry.derived import (
    DERIVED_METRICS, calculate_dew_point_c, calculate_vpd_kpa, estimate_solar_radiation_wm2,
)
from app.domains.telemetry.models import SensorReading

from .test_auth import REGISTRATION, login, register_and_activate


def mutation_headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Origin": "http://localhost:3000"}


def test_csv_and_xlsx_exporters_unit():
    headers = ["แปลง", "ค่าเฉลี่ย", "หมายเหตุ"]
    rows = [
        ["แปลงหมอนทอง A", 48.55, "ปกติ"],
        ["แปลงก้านยาว B", -12.5, "=SUM(A1:A2)"],  # formula injection attempt must be escaped
    ]
    csv_bytes = build_csv_bytes(headers, rows)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    csv_text = csv_bytes.decode("utf-8-sig")
    assert "แปลงหมอนทอง A" in csv_text
    assert "-12.5" in csv_text
    assert "'=SUM(A1:A2)" in csv_text

    xlsx_bytes = build_xlsx_bytes([
        WorksheetSpec(
            title="ภาพรวมสวน",
            headers=headers,
            rows=rows,
            banner_title="รายงานสรุปสวนทุเรียน",
            banner_subtitle="โซนเวลา Asia/Bangkok",
        ),
        WorksheetSpec(
            title="ข้อมูลรายแปลง",
            headers=["ชื่อแปลง", "ความชื้น (%)"],
            rows=[["แปลงหมอนทอง A", 51.2]],
        ),
    ])
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "xl/workbook.xml" in names
        assert "xl/styles.xml" in names
        assert "xl/worksheets/sheet1.xml" in names
        assert "xl/worksheets/sheet2.xml" in names
        wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
        assert "ภาพรวมสวน" in wb_xml
        assert "ข้อมูลรายแปลง" in wb_xml
        sheet1_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "แปลงหมอนทอง A" in sheet1_xml
        assert "'=SUM(A1:A2)" in sheet1_xml


def test_vpd_kpa_calculation():
    # At 30 degC and 70% RH: es ~= 4.243 kPa -> VPD ~= 1.273 kPa
    vpd = calculate_vpd_kpa(30.0, 70.0)
    assert 1.25 <= vpd <= 1.30
    # 100% RH -> VPD = 0.0
    assert calculate_vpd_kpa(28.0, 100.0) == 0.0


def test_dew_point_calculation():
    assert calculate_dew_point_c(25.0, 60.0) == pytest.approx(16.7, abs=0.05)  # psychrometric tables
    assert calculate_dew_point_c(30.0, 80.0) == pytest.approx(26.2, abs=0.05)
    assert calculate_dew_point_c(28.0, 100.0) == pytest.approx(28.0)
    assert calculate_dew_point_c(28.0, 104.0) == pytest.approx(28.0)  # sensors may read a little above 100
    assert calculate_dew_point_c(28.0, 0.0) is None


def test_solar_radiation_estimate():
    assert estimate_solar_radiation_wm2(120_000.0) == 1000.0  # full sun
    assert estimate_solar_radiation_wm2(0.0) == 0.0
    assert estimate_solar_radiation_wm2(-3.0) == 0.0


def test_every_calculated_metric_names_its_formula_unit_and_version():
    for key, metric in DERIVED_METRICS.items():
        assert key == metric.key and metric.unit and metric.formula and metric.version in metric.description


async def test_summary_reports_exports_audit_and_tenant_isolation(client):
    await register_and_activate(client)
    auth_res = await login(client)
    csrf = auth_res.json()["csrf_token"]
    user_id = UUID(auth_res.json()["user"]["id"])
    tenant_id = UUID(auth_res.json()["user"]["tenants"][0]["id"])
    headers = mutation_headers(csrf)

    farms_res = await client.get("/api/v1/farms")
    assert farms_res.status_code == 200
    farm_id = farms_res.json()[0]["id"]
    farm_uuid = UUID(farm_id)

    # Create 2 plots, 1 weather station, 1 soil sensor
    plot_a = (await client.post(
        f"/api/v1/farms/{farm_id}/plots",
        json={"name": "แปลงหมอนทอง 1", "area_rai": 10.0, "crop_variety": "หมอนทอง"},
        headers=headers,
    )).json()
    plot_b = (await client.post(
        f"/api/v1/farms/{farm_id}/plots",
        json={"name": "แปลงชะนี 2", "area_rai": 6.5, "crop_variety": "ชะนี"},
        headers=headers,
    )).json()

    station = (await client.post(
        "/api/v1/weather-stations",
        json={
            "farm_id": farm_id,
            "plot_id": plot_a["id"],
            "device_code": "WS-REP-01",
            "display_name": "สถานีหลักแปลง 1",
            "model": "DuriSense WS",
        },
        headers=headers,
    )).json()

    sensor = (await client.post(
        "/api/v1/soil-sensors",
        json={
            "farm_id": farm_id,
            "plot_id": plot_a["id"],
            "device_code": "SOIL-REP-01",
            "display_name": "เซนเซอร์ดินแปลง 1",
            "sensor_type": "SOIL_7_IN_1",
            "modbus_address": 1,
        },
        headers=headers,
    )).json()

    now = datetime.now(timezone.utc)
    plot_a_uuid = UUID(plot_a["id"])
    station_uuid = UUID(station["id"])
    sensor_uuid = UUID(sensor["id"])

    # Seed telemetry readings, activity, and alert event
    async with SessionLocal() as db:
        for i in range(4):
            obs = now - timedelta(hours=i * 2)
            db.add_all([
                SensorReading(
                    tenant_id=tenant_id,
                    farm_id=farm_uuid,
                    plot_id=plot_a_uuid,
                    station_id=station_uuid,
                    sensor_id=None,
                    publisher_type="WEATHER_STATION",
                    sensor_type="WEATHER",
                    metric_key="air_temperature",
                    raw_value=30.0 + i,
                    normalized_value=30.0 + i,
                    unit="degC",
                    quality="valid",
                    observed_at=obs,
                    received_at=obs,
                    message_id=f"msg-air-t-{i}",
                ),
                SensorReading(
                    tenant_id=tenant_id,
                    farm_id=farm_uuid,
                    plot_id=plot_a_uuid,
                    station_id=station_uuid,
                    sensor_id=None,
                    publisher_type="WEATHER_STATION",
                    sensor_type="WEATHER",
                    metric_key="air_relative_humidity",
                    raw_value=70.0 - i,
                    normalized_value=70.0 - i,
                    unit="%RH",
                    quality="valid",
                    observed_at=obs,
                    received_at=obs,
                    message_id=f"msg-air-rh-{i}",
                ),
                SensorReading(
                    tenant_id=tenant_id,
                    farm_id=farm_uuid,
                    plot_id=plot_a_uuid,
                    station_id=station_uuid,
                    sensor_id=sensor_uuid,
                    publisher_type="SOIL_SENSOR",
                    sensor_type="SOIL_7_IN_1",
                    metric_key="soil_moisture",
                    raw_value=48.0 + i,
                    normalized_value=48.0 + i,
                    unit="%",
                    quality="valid",
                    observed_at=obs,
                    received_at=obs,
                    message_id=f"msg-soil-m-{i}",
                ),
                SensorReading(
                    tenant_id=tenant_id,
                    farm_id=farm_uuid,
                    plot_id=plot_a_uuid,
                    station_id=station_uuid,
                    sensor_id=sensor_uuid,
                    publisher_type="SOIL_SENSOR",
                    sensor_type="SOIL_7_IN_1",
                    metric_key="soil_ph",
                    raw_value=6.2,
                    normalized_value=6.2,
                    unit="pH",
                    quality="valid",
                    observed_at=obs,
                    received_at=obs,
                    message_id=f"msg-soil-ph-{i}",
                ),
            ])

        db.add(FarmActivity(
            tenant_id=tenant_id,
            farm_id=farm_uuid,
            plot_id=plot_a_uuid,
            recorded_by_id=user_id,
            activity_type=ActivityType.IRRIGATION,
            title="ให้น้ำสปริงเกลอร์เช้า",
            volume_liters=1500.0,
            performed_at=now - timedelta(hours=3),
        ))

        rule = AlertRule(
            tenant_id=tenant_id,
            farm_id=farm_uuid,
            plot_id=plot_a_uuid,
            name="ความชื้นต่ำ",
            metric_type="SOIL_MOISTURE",
            operator="LESS_THAN",
            threshold_min=40.0,
            severity=AlertSeverity.WARNING,
        )
        db.add(rule)
        await db.flush()

        db.add(AlertEvent(
            tenant_id=tenant_id,
            farm_id=farm_uuid,
            rule_id=rule.id,
            plot_id=plot_a_uuid,
            station_id=station_uuid,
            severity=AlertSeverity.WARNING,
            state=AlertState.OPEN,
            triggered_value=38.5,
            title="แจ้งเตือนความชื้นดินลดต่ำ",
            message="ความชื้นแปลง 1 ต่ำกว่าเกณฑ์",
            created_at=now - timedelta(hours=1),
        ))
        await db.commit()

    # 1. Verify Daily, Weekly, Monthly Summary Report endpoints
    for period in ("daily", "weekly", "monthly"):
        rep = await client.get(f"/api/v1/farms/{farm_id}/reports/summary?period={period}")
        assert rep.status_code == 200
        body = rep.json()
        assert body["period"] == period
        assert body["total_readings"] == 16
        assert body["total_irrigation_liters"] == 1500.0
        assert body["alerts_total"] == 1
        assert body["alerts_open"] == 1
        assert len(body["plots_summary"]) == 2
        metric_keys = {m["metric_key"] for m in body["metrics_summary"]}
        assert {"air_temperature", "air_relative_humidity", "soil_moisture", "soil_ph", "vpd_kpa"}.issubset(metric_keys)

    # Plot filter on summary report
    rep_plot_b = await client.get(f"/api/v1/farms/{farm_id}/reports/summary?period=daily&plot_id={plot_b['id']}")
    assert rep_plot_b.status_code == 200
    assert rep_plot_b.json()["total_readings"] == 0
    assert len(rep_plot_b.json()["plots_summary"]) == 1

    # 2. Create XLSX Summary Export Job & Download
    xlsx_job_res = await client.post(
        f"/api/v1/farms/{farm_id}/exports",
        json={"dataset_type": "SUMMARY", "file_format": "XLSX", "period_type": "weekly"},
        headers=headers,
    )
    assert xlsx_job_res.status_code == 201
    xlsx_job = xlsx_job_res.json()
    assert xlsx_job["status"] == "READY"
    assert xlsx_job["file_format"] == "XLSX"
    assert xlsx_job["file_size_bytes"] > 0

    dl_xlsx = await client.get(f"/api/v1{xlsx_job['download_url']}")
    assert dl_xlsx.status_code == 200
    assert "spreadsheetml.sheet" in dl_xlsx.headers["content-type"]
    with zipfile.ZipFile(io.BytesIO(dl_xlsx.content), "r") as zf:
        wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
        assert "ภาพรวมสวน" in wb_xml
        assert "สถิติค่าเซนเซอร์" in wb_xml
        assert "เปรียบเทียบรายแปลง" in wb_xml
        assert "แนวโน้มตามช่วงเวลา" in wb_xml

    # 3. Create CSV Telemetry Export Job (with 1h downsampling) & List Jobs
    csv_job_res = await client.post(
        f"/api/v1/farms/{farm_id}/exports",
        json={
            "dataset_type": "TELEMETRY",
            "file_format": "CSV",
            "plot_id": plot_a["id"],
            "interval_bucket": "1h",
            "metric_keys": ["soil_moisture", "soil_ph"],
        },
        headers=headers,
    )
    assert csv_job_res.status_code == 201
    csv_job = csv_job_res.json()
    assert csv_job["status"] == "READY"
    assert csv_job["row_count"] == 8

    jobs_list = await client.get(f"/api/v1/farms/{farm_id}/exports")
    assert jobs_list.status_code == 200
    assert len(jobs_list.json()) == 2

    # 4. Direct Contract Endpoint (/api/v1/telemetry/export)
    direct_csv = await client.get(f"/api/v1/telemetry/export?farm_id={farm_id}&file_format=CSV&interval=raw")
    assert direct_csv.status_code == 200
    text = direct_csv.content.decode("utf-8-sig")
    assert "แปลงหมอนทอง 1" in text
    assert "soil_moisture" in text

    # 5. Verify Audit Logs recorded for exports
    async with SessionLocal() as db:
        audit_actions = set((await db.scalars(
            select(AuditLog.action).where(AuditLog.tenant_id == tenant_id)
        )).all())
        assert "REPORT_EXPORT_CREATED" in audit_actions
        assert "REPORT_EXPORT_DOWNLOADED" in audit_actions
        assert "DIRECT_DATA_EXPORTED" in audit_actions

    # 6. Cross-Tenant Isolation Check (Farmer 2 must receive 404)
    client.cookies.clear()
    second_farmer = deepcopy(REGISTRATION)
    second_farmer.update({
        "email": "farmer2_phase2c@example.com",
        "full_name": "Farmer Two",
        "farm_name": "Second Orchard",
    })
    await register_and_activate(client, second_farmer)
    login2 = await login(client, email=second_farmer["email"])
    headers2 = mutation_headers(login2.json()["csrf_token"])

    assert (await client.get(f"/api/v1/farms/{farm_id}/reports/summary")).status_code == 404
    assert (await client.get(f"/api/v1/farms/{farm_id}/exports")).status_code == 404
    assert (await client.post(
        f"/api/v1/farms/{farm_id}/exports",
        json={"dataset_type": "TELEMETRY", "file_format": "CSV"},
        headers=headers2,
    )).status_code == 404
    assert (await client.get(f"/api/v1{xlsx_job['download_url']}")).status_code == 404
    assert (await client.get(f"/api/v1/telemetry/export?farm_id={farm_id}")).status_code == 404


async def test_calibrated_readings_count_in_reports_and_averaged_exports(client):
    await register_and_activate(client)
    auth = (await login(client)).json()
    headers = mutation_headers(auth["csrf_token"])
    farm_id = (await client.get("/api/v1/farms")).json()[0]["id"]
    plot = (await client.post(f"/api/v1/farms/{farm_id}/plots", json={"name": "แปลง 1", "area_rai": 5.0}, headers=headers)).json()
    place = {"farm_id": farm_id, "plot_id": plot["id"]}
    station = (await client.post(
        "/api/v1/weather-stations", json={**place, "device_code": "WS-CAL-01", "display_name": "สถานี"}, headers=headers,
    )).json()
    sensor = (await client.post(
        "/api/v1/soil-sensors",
        json={**place, "device_code": "SOIL-CAL-01", "display_name": "ดิน", "sensor_type": "SOIL_7_IN_1", "modbus_address": 1},
        headers=headers,
    )).json()

    # What the ingestor stores for a calibrated sensor, plus one adjusted value that is outside the possible range.
    observed = datetime.now(timezone.utc) - timedelta(minutes=5)
    async with SessionLocal() as db:
        db.add_all([
            SensorReading(
                tenant_id=UUID(auth["user"]["tenants"][0]["id"]), farm_id=UUID(farm_id), plot_id=UUID(plot["id"]),
                station_id=UUID(station["id"]), sensor_id=UUID(sensor["id"]), publisher_type="SOIL_SENSOR",
                sensor_type="SOIL_7_IN_1", metric_key="soil_moisture", raw_value=raw, normalized_value=adjusted,
                unit="%", quality=quality, observed_at=observed, received_at=observed, message_id=f"msg-{raw}",
            )
            for raw, adjusted, quality in (
                (50.0, 52.0, "calculated"), (52.0, 54.0, "calculated"), (54.0, 56.0, "calculated"), (99.0, 101.0, "out_of_bounds"),
            )
        ])
        await db.commit()

    report = (await client.get(f"/api/v1/farms/{farm_id}/reports/summary?period=daily")).json()
    moisture = next(item for item in report["metrics_summary"] if item["metric_key"] == "soil_moisture")
    assert (moisture["min_value"], moisture["avg_value"], moisture["max_value"]) == (52.0, 54.0, 56.0)
    assert (moisture["sample_count"], moisture["missing_or_suspect_count"]) == (3, 1)
    assert report["plots_summary"][0]["avg_soil_moisture"] == 54.0
    assert [bucket["avg_soil_moisture"] for bucket in report["period_buckets"]] == [54.0]
    assert report["valid_readings_pct"] == 75.0

    export = await client.get(f"/api/v1/telemetry/export?farm_id={farm_id}&file_format=CSV&interval=1h")
    rows = list(csv.reader(io.StringIO(export.content.decode("utf-8-sig"))))
    header = next(row for row in rows if "ค่าเฉลี่ย (Avg)" in row)
    data = [row for row in rows if "soil_moisture" in row]
    assert len(data) == 1
    assert float(data[0][header.index("ค่าเฉลี่ย (Avg)")]) == 54.0
