from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone, tzinfo
import math
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.identity.models import RoleCode, User
from app.domains.identity.service import audit
from app.domains.operations.models import ActivityType, FarmActivity, RelayCommand, RelayCommandState
from app.domains.registry.models import Device, DeviceKind, DeviceStatus, Farm, FarmMembership, Plot
from app.domains.reports.exporters import WorksheetSpec, build_csv_bytes, build_xlsx_bytes
from app.domains.reports.models import (
    ExportDatasetType,
    ExportFileFormat,
    ExportJob,
    ExportJobStatus,
)
from app.domains.reports.schemas import (
    ActivityBreakdownItem,
    AlertBreakdownItem,
    ExportJobCreateRequest,
    ExportJobResponse,
    FarmSummaryReportResponse,
    MetricStatSummary,
    PeriodBucketSummary,
    PlotReportSummary,
)
from app.domains.telemetry.models import SensorReading

CSV_MIME_TYPE = "text/csv; charset=utf-8"
XLSX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Canonical metric display metadata: (Thai label, Category, Standard Unit)
METRIC_METADATA: dict[str, tuple[str, str, str]] = {
    "air_temperature": ("อุณหภูมิอากาศ", "WEATHER", "°C"),
    "air_relative_humidity": ("ความชื้นสัมพัทธ์อากาศ", "WEATHER", "%RH"),
    "wind_speed_avg_5m": ("ความเร็วลมเฉลี่ย 5 นาที", "WEATHER", "m/s"),
    "wind_direction_deg": ("ทิศทางลม", "WEATHER", "degree"),
    "illuminance": ("ความเข้มแสง", "WEATHER", "lux"),
    "rainfall_mm": ("ปริมาณน้ำฝน", "WEATHER", "mm"),
    "soil_temperature": ("อุณหภูมิดิน", "SOIL", "°C"),
    "soil_moisture": ("ความชื้นในดิน", "SOIL", "%"),
    "soil_ec": ("ค่าการนำไฟฟ้าดิน (EC)", "SOIL", "µS/cm"),
    "soil_ph": ("ค่าความเป็นกรด-ด่างดิน (pH)", "SOIL", "pH"),
    "soil_n": ("ไนโตรเจนในดิน (N)", "SOIL", "mg/kg"),
    "soil_p": ("ฟอสฟอรัสในดิน (P)", "SOIL", "mg/kg"),
    "soil_k": ("โพแทสเซียมในดิน (K)", "SOIL", "mg/kg"),
    "vpd_kpa": ("ความดันไอขาดดุล (VPD v1.0)", "DERIVED", "kPa"),
}

ACTIVITY_LABELS_TH: dict[str, str] = {
    ActivityType.IRRIGATION.value: "การให้น้ำ",
    ActivityType.FERTILIZATION.value: "การใส่ปุ๋ย/ธาตุอาหาร",
    ActivityType.PESTICIDE.value: "การฉีดพ่นป้องกันโรค/แมลง",
    ActivityType.PRUNING.value: "การตัดแต่งกิ่ง/ดูแลทรงพุ่ม",
    ActivityType.HARVEST.value: "การเก็บเกี่ยวผลผลิต",
    ActivityType.OTHER.value: "กิจกรรมอื่นๆ",
}

PERIOD_LABELS_TH: dict[str, str] = {
    "daily": "รายงานสรุปรายวัน (24 ชั่วโมง)",
    "weekly": "รายงานสรุปรายสัปดาห์ (7 วัน)",
    "monthly": "รายงานสรุปรายเดือน (30 วัน)",
    "custom": "รายงานสรุปตามช่วงเวลาที่กำหนด",
}

INTERVAL_SECONDS_MAP: dict[str, int] = {
    "raw": 0,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "1d": 86400,
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def resolve_tz(tz_name: str | None) -> tzinfo:
    name = tz_name or "Asia/Bangkok"
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name == "Asia/Bangkok":
            return timezone(timedelta(hours=7), name="Asia/Bangkok")
        return timezone.utc


def format_local_dt(dt: datetime | None, tz_obj: tzinfo) -> str:
    if dt is None:
        return ""
    local_dt = ensure_utc(dt).astimezone(tz_obj)
    return local_dt.strftime("%Y-%m-%d %H:%M:%S %z")


def format_utc_dt(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return ensure_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def calculate_vpd_kpa(air_temp_c: float, air_rh_pct: float) -> float:
    """Calculate Vapor Pressure Deficit (kPa) using Tetens formula v1.0."""
    clamped_rh = max(0.0, min(100.0, air_rh_pct))
    es = 0.61078 * math.exp((17.27 * air_temp_c) / (air_temp_c + 237.3))
    vpd = es * (1.0 - (clamped_rh / 100.0))
    return round(max(0.0, vpd), 3)


def resolve_period_bounds(
    period: str | None,
    start_date: datetime | None,
    end_date: datetime | None,
) -> tuple[str, datetime, datetime]:
    now = now_utc()
    normalized_period = (period or "daily").lower()
    if start_date and end_date:
        s = ensure_utc(start_date)
        e = ensure_utc(end_date)
        if s > e:
            raise APIError(422, "INVALID_DATE_RANGE", "เวลาเริ่มต้นต้องไม่มากกว่าเวลาสิ้นสุด")
        if (e - s).days > 366:
            raise APIError(422, "DATE_RANGE_TOO_LARGE", "ช่วงเวลาส่งออกสูงสุดไม่เกิน 366 วันต่อครั้ง")
        effective_period = normalized_period if normalized_period in ("daily", "weekly", "monthly") and not period == "custom" else "custom"
        if period in ("daily", "weekly", "monthly"):
            effective_period = period
        return effective_period, s, e

    actual_end = ensure_utc(end_date) if end_date else now
    if normalized_period == "weekly":
        actual_start = ensure_utc(start_date) if start_date else (actual_end - timedelta(days=7))
        return "weekly", actual_start, actual_end
    if normalized_period == "monthly":
        actual_start = ensure_utc(start_date) if start_date else (actual_end - timedelta(days=30))
        return "monthly", actual_start, actual_end
    actual_start = ensure_utc(start_date) if start_date else (actual_end - timedelta(hours=24))
    return "daily", actual_start, actual_end


async def check_farm_access(db: AsyncSession, farm_id: UUID, user: User) -> Farm | None:
    is_admin = any(role.code == RoleCode.ADMIN for role in user.roles)
    if is_admin:
        return await db.scalar(select(Farm).where(Farm.id == farm_id))

    membership = await db.scalar(
        select(FarmMembership).where(
            FarmMembership.farm_id == farm_id,
            FarmMembership.user_id == user.id,
            FarmMembership.active.is_(True),
        )
    )
    if not membership:
        return None
    return await db.scalar(select(Farm).where(Farm.id == farm_id))


async def _validate_plot_and_device(
    db: AsyncSession,
    farm_id: UUID,
    plot_id: UUID | None,
    device_id: UUID | None,
) -> tuple[Plot | None, Device | None]:
    plot_obj = None
    if plot_id is not None:
        plot_obj = await db.scalar(select(Plot).where(Plot.id == plot_id, Plot.farm_id == farm_id))
        if not plot_obj:
            raise APIError(404, "PLOT_NOT_FOUND", "ไม่พบแปลงที่ระบุในสวนนี้")

    device_obj = None
    if device_id is not None:
        device_obj = await db.scalar(select(Device).where(Device.id == device_id, Device.farm_id == farm_id))
        if not device_obj:
            raise APIError(404, "DEVICE_NOT_FOUND", "ไม่พบอุปกรณ์ที่ระบุในสวนนี้")

    return plot_obj, device_obj


def _compute_station_completeness(
    station_ids: list[UUID],
    readings: list[SensorReading],
    start_dt: datetime,
    end_dt: datetime,
    threshold_seconds: float = 1800.0,
) -> tuple[float, int]:
    total_window = max(1.0, (end_dt - start_dt).total_seconds())
    if not station_ids:
        return 100.0, 0

    station_ts_map: dict[UUID, list[datetime]] = defaultdict(list)
    for r in readings:
        station_ts_map[r.station_id].append(ensure_utc(r.observed_at))

    completeness_scores: list[float] = []
    total_gaps = 0

    for st_id in station_ids:
        raw_ts = sorted(set(station_ts_map.get(st_id, [])))
        if not raw_ts:
            total_gaps += 1
            completeness_scores.append(0.0)
            continue

        gap_sec = 0.0
        lead = (raw_ts[0] - start_dt).total_seconds()
        if lead >= threshold_seconds:
            gap_sec += lead
            total_gaps += 1

        for idx in range(len(raw_ts) - 1):
            diff = (raw_ts[idx + 1] - raw_ts[idx]).total_seconds()
            if diff >= threshold_seconds:
                gap_sec += diff
                total_gaps += 1

        trail = (end_dt - raw_ts[-1]).total_seconds()
        if trail >= threshold_seconds:
            gap_sec += trail
            total_gaps += 1

        pct = max(0.0, min(100.0, ((total_window - gap_sec) / total_window) * 100.0))
        completeness_scores.append(pct)

    avg_pct = round(sum(completeness_scores) / len(completeness_scores), 2)
    return avg_pct, total_gaps


async def get_farm_summary_report(
    db: AsyncSession,
    farm_id: UUID,
    user: User,
    period: str = "daily",
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    plot_id: UUID | None = None,
) -> FarmSummaryReportResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    selected_plot, _ = await _validate_plot_and_device(db, farm_id, plot_id, None)
    effective_period, s_dt, e_dt = resolve_period_bounds(period, start_date, end_date)
    tz_obj = resolve_tz(farm.timezone)

    # Load Plots & Devices in Farm
    plots_all = (await db.scalars(select(Plot).where(Plot.farm_id == farm_id, Plot.active.is_(True)))).all()
    devices_all = (await db.scalars(select(Device).where(Device.farm_id == farm_id, Device.status == DeviceStatus.ACTIVE))).all()
    plot_map = {p.id: p for p in plots_all}
    device_map = {d.id: d for d in devices_all}

    scoped_stations = [
        d for d in devices_all
        if d.kind == DeviceKind.WEATHER_STATION and (plot_id is None or d.plot_id == plot_id)
    ]
    scoped_sensors = [
        d for d in devices_all
        if d.kind == DeviceKind.SOIL_SENSOR and (plot_id is None or d.plot_id == plot_id)
    ]

    # Query telemetry readings in window
    reading_stmt = select(SensorReading).where(
        SensorReading.farm_id == farm_id,
        SensorReading.observed_at >= s_dt,
        SensorReading.observed_at <= e_dt,
    )
    if plot_id is not None:
        reading_stmt = reading_stmt.where(SensorReading.plot_id == plot_id)
    reading_stmt = reading_stmt.order_by(SensorReading.observed_at.asc())
    readings = (await db.scalars(reading_stmt)).all()

    # Query alerts in window
    alert_stmt = select(AlertEvent).where(
        AlertEvent.farm_id == farm_id,
        AlertEvent.created_at >= s_dt,
        AlertEvent.created_at <= e_dt,
    )
    if plot_id is not None:
        alert_stmt = alert_stmt.where(AlertEvent.plot_id == plot_id)
    alert_stmt = alert_stmt.order_by(desc(AlertEvent.created_at))
    alerts = (await db.scalars(alert_stmt)).all()

    # Query farm activities in window
    act_stmt = select(FarmActivity).where(
        FarmActivity.farm_id == farm_id,
        FarmActivity.performed_at >= s_dt,
        FarmActivity.performed_at <= e_dt,
    )
    if plot_id is not None:
        act_stmt = act_stmt.where(FarmActivity.plot_id == plot_id)
    act_stmt = act_stmt.order_by(desc(FarmActivity.performed_at))
    activities = (await db.scalars(act_stmt)).all()

    # Query relay commands in window
    relay_stmt = select(RelayCommand).where(
        RelayCommand.farm_id == farm_id,
        RelayCommand.created_at >= s_dt,
        RelayCommand.created_at <= e_dt,
    )
    relay_commands = (await db.scalars(relay_stmt)).all()

    # Compute executive telemetry quality & completeness
    total_readings = len(readings)
    valid_count = sum(1 for r in readings if r.quality == "valid" and (r.normalized_value is not None or r.raw_value is not None))
    valid_readings_pct = round((valid_count / total_readings) * 100.0, 2) if total_readings > 0 else 100.0
    completeness_pct, total_gaps = _compute_station_completeness(
        [st.id for st in scoped_stations],
        readings,
        s_dt,
        e_dt,
    )

    # Metric statistics (Min, Max, Avg, Latest, Missing/Suspect)
    metric_values: dict[str, list[float]] = defaultdict(list)
    metric_latest: dict[str, float] = {}
    metric_units: dict[str, str] = {}
    metric_missing_suspect: dict[str, int] = defaultdict(int)

    # Also group air_temp & air_rh by (station_id, 5-min bucket) to compute VPD
    vpd_pair_buckets: dict[tuple[UUID, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))

    for r in readings:
        val = r.normalized_value if r.normalized_value is not None else r.raw_value
        if r.unit:
            metric_units[r.metric_key] = r.unit
        if val is None or r.quality in ("missing", "error", "out_of_bounds", "suspect"):
            metric_missing_suspect[r.metric_key] += 1
        if val is not None and r.quality in ("valid", "degraded", "calibrated"):
            metric_values[r.metric_key].append(float(val))
            metric_latest[r.metric_key] = float(val)
            if r.metric_key in ("air_temperature", "air_relative_humidity"):
                ts_bucket = int(ensure_utc(r.observed_at).timestamp()) // 300
                vpd_pair_buckets[(r.station_id, ts_bucket)][r.metric_key].append(float(val))

    vpd_series: list[float] = []
    for pair in vpd_pair_buckets.values():
        if pair["air_temperature"] and pair["air_relative_humidity"]:
            avg_t = sum(pair["air_temperature"]) / len(pair["air_temperature"])
            avg_rh = sum(pair["air_relative_humidity"]) / len(pair["air_relative_humidity"])
            vpd_series.append(calculate_vpd_kpa(avg_t, avg_rh))

    if vpd_series:
        metric_values["vpd_kpa"] = vpd_series
        metric_latest["vpd_kpa"] = vpd_series[-1]
        metric_units["vpd_kpa"] = "kPa"

    ordered_keys = list(METRIC_METADATA.keys())
    extra_keys = sorted(set(metric_values.keys() | metric_missing_suspect.keys()) - set(ordered_keys))
    metrics_summary: list[MetricStatSummary] = []

    for m_key in ordered_keys + extra_keys:
        vals = metric_values.get(m_key, [])
        miss = metric_missing_suspect.get(m_key, 0)
        if not vals and miss == 0:
            continue
        meta_label, meta_cat, meta_unit = METRIC_METADATA.get(m_key, (m_key, "OTHER", metric_units.get(m_key, "")))
        display_unit = meta_unit or metric_units.get(m_key, "")
        metrics_summary.append(
            MetricStatSummary(
                metric_key=m_key,
                metric_label_th=meta_label,
                category=meta_cat,
                unit=display_unit,
                min_value=round(min(vals), 2) if vals else None,
                max_value=round(max(vals), 2) if vals else None,
                avg_value=round(sum(vals) / len(vals), 2) if vals else None,
                latest_value=round(metric_latest[m_key], 2) if m_key in metric_latest else None,
                sample_count=len(vals),
                missing_or_suspect_count=miss,
            )
        )

    # Plot-by-plot summary
    target_plots = [selected_plot] if selected_plot else plots_all
    plots_summary: list[PlotReportSummary] = []
    for p in target_plots:
        p_readings = [r for r in readings if r.plot_id == p.id]
        p_by_metric: dict[str, list[float]] = defaultdict(list)
        for r in p_readings:
            v = r.normalized_value if r.normalized_value is not None else r.raw_value
            if v is not None and r.quality in ("valid", "degraded", "calibrated"):
                p_by_metric[r.metric_key].append(float(v))

        def _avg_or_none(items: list[float]) -> float | None:
            return round(sum(items) / len(items), 2) if items else None

        p_alerts = [a for a in alerts if a.plot_id == p.id]
        p_acts = [act for act in activities if act.plot_id == p.id]
        p_irrig = sum(float(act.volume_liters or 0.0) for act in p_acts if act.activity_type == ActivityType.IRRIGATION)

        plots_summary.append(
            PlotReportSummary(
                plot_id=p.id,
                plot_name=p.name,
                crop_variety=p.crop_variety,
                area_rai=p.area_rai,
                station_count=sum(1 for d in devices_all if d.plot_id == p.id and d.kind == DeviceKind.WEATHER_STATION),
                sensor_count=sum(1 for d in devices_all if d.plot_id == p.id and d.kind == DeviceKind.SOIL_SENSOR),
                reading_count=len(p_readings),
                avg_air_temp=_avg_or_none(p_by_metric["air_temperature"]),
                avg_air_humidity=_avg_or_none(p_by_metric["air_relative_humidity"]),
                avg_soil_moisture=_avg_or_none(p_by_metric["soil_moisture"]),
                avg_soil_ph=_avg_or_none(p_by_metric["soil_ph"]),
                avg_soil_ec=_avg_or_none(p_by_metric["soil_ec"]),
                alerts_count=len(p_alerts),
                activities_count=len(p_acts),
                irrigation_liters=round(p_irrig, 2),
            )
        )

    # Period time-buckets ("1h" for <= 48h, else "1d")
    total_hours = (e_dt - s_dt).total_seconds() / 3600.0
    bucket_interval = "1h" if total_hours <= 48.0 else "1d"
    bucket_sec = 3600 if bucket_interval == "1h" else 86400

    bucket_metrics: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    bucket_counts: dict[int, int] = defaultdict(int)
    bucket_alerts: dict[int, int] = defaultdict(int)
    bucket_acts: dict[int, int] = defaultdict(int)

    for r in readings:
        b_ts = (int(ensure_utc(r.observed_at).timestamp()) // bucket_sec) * bucket_sec
        bucket_counts[b_ts] += 1
        v = r.normalized_value if r.normalized_value is not None else r.raw_value
        if v is not None and r.quality in ("valid", "degraded", "calibrated"):
            bucket_metrics[b_ts][r.metric_key].append(float(v))

    for a in alerts:
        b_ts = (int(ensure_utc(a.created_at).timestamp()) // bucket_sec) * bucket_sec
        bucket_alerts[b_ts] += 1

    for act in activities:
        b_ts = (int(ensure_utc(act.performed_at).timestamp()) // bucket_sec) * bucket_sec
        bucket_acts[b_ts] += 1

    all_bucket_keys = sorted(set(bucket_counts.keys()) | set(bucket_alerts.keys()) | set(bucket_acts.keys()))
    period_buckets: list[PeriodBucketSummary] = []
    for b_ts in all_bucket_keys:
        b_dt_utc = datetime.fromtimestamp(b_ts, tz=timezone.utc)
        b_dt_local = b_dt_utc.astimezone(tz_obj)
        b_label = b_dt_local.strftime("%d/%m %H:00") if bucket_interval == "1h" else b_dt_local.strftime("%Y-%m-%d")
        bm = bucket_metrics[b_ts]
        avg_t = round(sum(bm["air_temperature"]) / len(bm["air_temperature"]), 2) if bm["air_temperature"] else None
        avg_rh = round(sum(bm["air_relative_humidity"]) / len(bm["air_relative_humidity"]), 2) if bm["air_relative_humidity"] else None
        avg_sm = round(sum(bm["soil_moisture"]) / len(bm["soil_moisture"]), 2) if bm["soil_moisture"] else None
        avg_ph = round(sum(bm["soil_ph"]) / len(bm["soil_ph"]), 2) if bm["soil_ph"] else None
        avg_vpd = calculate_vpd_kpa(avg_t, avg_rh) if (avg_t is not None and avg_rh is not None) else None

        period_buckets.append(
            PeriodBucketSummary(
                bucket_start=b_dt_utc,
                bucket_label=b_label,
                avg_air_temp=avg_t,
                avg_air_humidity=avg_rh,
                avg_soil_moisture=avg_sm,
                avg_soil_ph=avg_ph,
                avg_vpd_kpa=avg_vpd,
                reading_count=bucket_counts[b_ts],
                alerts_count=bucket_alerts[b_ts],
                activities_count=bucket_acts[b_ts],
            )
        )

    # Activities breakdown
    act_group: dict[str, ActivityBreakdownItem] = {}
    for act in activities:
        a_key = act.activity_type.value if hasattr(act.activity_type, "value") else str(act.activity_type)
        if a_key not in act_group:
            act_group[a_key] = ActivityBreakdownItem(
                activity_type=a_key,
                activity_label_th=ACTIVITY_LABELS_TH.get(a_key, a_key),
            )
        item = act_group[a_key]
        item.count += 1
        item.total_volume_liters = round(item.total_volume_liters + float(act.volume_liters or 0.0), 2)
        item.total_amount_kg = round(item.total_amount_kg + float(act.amount_kg or 0.0), 2)
        item.total_harvest_kg = round(item.total_harvest_kg + float(act.harvest_weight_kg or 0.0), 2)

    recent_alerts = [
        AlertBreakdownItem(
            id=a.id,
            title=a.title,
            severity=a.severity.value if hasattr(a.severity, "value") else str(a.severity),
            state=a.state.value if hasattr(a.state, "value") else str(a.state),
            plot_name=plot_map[a.plot_id].name if a.plot_id and a.plot_id in plot_map else None,
            station_name=device_map[a.station_id].display_name if a.station_id and a.station_id in device_map else None,
            triggered_value=a.triggered_value,
            created_at=ensure_utc(a.created_at),
            resolved_at=ensure_utc(a.resolved_at) if a.resolved_at else None,
        )
        for a in alerts[:15]
    ]

    irrig_acts = [act for act in activities if act.activity_type == ActivityType.IRRIGATION]
    fert_acts = [act for act in activities if act.activity_type == ActivityType.FERTILIZATION]

    return FarmSummaryReportResponse(
        farm_id=farm.id,
        farm_name=farm.name,
        timezone=farm.timezone,
        period=effective_period,
        period_label_th=PERIOD_LABELS_TH.get(effective_period, PERIOD_LABELS_TH["custom"]),
        bucket_interval=bucket_interval,
        start_date=s_dt,
        end_date=e_dt,
        generated_at=now_utc(),
        selected_plot_id=selected_plot.id if selected_plot else None,
        selected_plot_name=selected_plot.name if selected_plot else None,
        total_readings=total_readings,
        valid_readings_pct=valid_readings_pct,
        data_completeness_pct=completeness_pct,
        total_data_gaps=total_gaps,
        active_stations_count=len(scoped_stations),
        active_sensors_count=len(scoped_sensors),
        alerts_total=len(alerts),
        alerts_open=sum(1 for a in alerts if a.state == AlertState.OPEN),
        alerts_critical=sum(1 for a in alerts if a.severity == AlertSeverity.CRITICAL),
        alerts_resolved=sum(1 for a in alerts if a.state == AlertState.RESOLVED),
        activities_total=len(activities),
        irrigation_count=len(irrig_acts),
        total_irrigation_liters=round(sum(float(a.volume_liters or 0.0) for a in irrig_acts), 2),
        fertilization_count=len(fert_acts),
        total_fertilizer_kg=round(sum(float(a.amount_kg or 0.0) for a in fert_acts), 2),
        total_harvest_kg=round(sum(float(a.harvest_weight_kg or 0.0) for a in activities), 2),
        relay_commands_total=len(relay_commands),
        relay_acknowledged_count=sum(1 for c in relay_commands if c.state == RelayCommandState.ACKNOWLEDGED),
        metrics_summary=metrics_summary,
        plots_summary=plots_summary,
        period_buckets=period_buckets,
        activities_breakdown=list(act_group.values()),
        recent_alerts=recent_alerts,
    )


async def _build_telemetry_export_data(
    db: AsyncSession,
    farm: Farm,
    start_dt: datetime,
    end_dt: datetime,
    plot_id: UUID | None,
    device_id: UUID | None,
    metric_keys: list[str] | None,
    interval_bucket: str,
) -> tuple[list[str], list[list[Any]], list[WorksheetSpec], int]:
    tz_obj = resolve_tz(farm.timezone)
    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm.id))).all()}
    devices = {d.id: d for d in (await db.scalars(select(Device).where(Device.farm_id == farm.id))).all()}

    stmt = select(SensorReading).where(
        SensorReading.farm_id == farm.id,
        SensorReading.observed_at >= start_dt,
        SensorReading.observed_at <= end_dt,
    )
    if plot_id is not None:
        stmt = stmt.where(SensorReading.plot_id == plot_id)
    if device_id is not None:
        dev = devices.get(device_id)
        if dev and dev.kind == DeviceKind.WEATHER_STATION:
            stmt = stmt.where(SensorReading.station_id == device_id)
        else:
            stmt = stmt.where(SensorReading.sensor_id == device_id)
    if metric_keys:
        stmt = stmt.where(SensorReading.metric_key.in_(metric_keys))

    stmt = stmt.order_by(SensorReading.observed_at.asc())
    readings = (await db.scalars(stmt)).all()

    bucket_sec = INTERVAL_SECONDS_MAP.get(interval_bucket, 0)
    subtitle = (
        f"สวน: {farm.name} | โซนเวลา: {farm.timezone} | "
        f"ช่วงเวลา: {format_local_dt(start_dt, tz_obj)} ถึง {format_local_dt(end_dt, tz_obj)}"
    )

    if bucket_sec == 0:
        headers = [
            "เวลาสังเกต (เวลาท้องถิ่นสวน)",
            "เวลาสังเกต (UTC ISO-8601)",
            "โซนเวลา",
            "ชื่อสวน",
            "แปลง/โซน",
            "รหัสสถานี (Station Code)",
            "ชื่อสถานี",
            "รหัสเซนเซอร์ดิน (Sensor Code)",
            "ชื่อเซนเซอร์ดิน",
            "ชนิดเซนเซอร์",
            "รหัสตัวแปร (Metric Key)",
            "ชื่อตัวแปร (ภาษาไทย)",
            "ค่าที่ปรับเทียบแล้ว",
            "ค่าดิบจากอุปกรณ์",
            "หน่วย",
            "สถานะคุณภาพข้อมูล",
        ]
        rows: list[list[Any]] = []
        for r in readings:
            st = devices.get(r.station_id)
            sn = devices.get(r.sensor_id) if r.sensor_id else None
            m_label, _, std_unit = METRIC_METADATA.get(r.metric_key, (r.metric_key, "OTHER", r.unit))
            val = r.normalized_value if r.normalized_value is not None else r.raw_value
            rows.append([
                format_local_dt(r.observed_at, tz_obj),
                format_utc_dt(r.observed_at),
                farm.timezone,
                farm.name,
                plots.get(r.plot_id, "-") if r.plot_id else "-",
                st.device_code if st else str(r.station_id),
                st.display_name if st else "-",
                sn.device_code if sn else "",
                sn.display_name if sn else "",
                r.sensor_type or r.publisher_type,
                r.metric_key,
                m_label,
                round(float(val), 3) if val is not None else None,
                round(float(r.raw_value), 3) if r.raw_value is not None else None,
                std_unit or r.unit,
                r.quality,
            ])
    else:
        headers = [
            "ช่วงเวลาเริ่มต้น (เวลาท้องถิ่นสวน)",
            "ช่วงเวลาเริ่มต้น (UTC ISO-8601)",
            "ความละเอียด (Interval)",
            "โซนเวลา",
            "ชื่อสวน",
            "แปลง/โซน",
            "รหัสสถานี",
            "รหัสเซนเซอร์ดิน",
            "รหัสตัวแปร (Metric Key)",
            "ชื่อตัวแปร (ภาษาไทย)",
            "ค่าเฉลี่ย (Avg)",
            "ค่าต่ำสุด (Min)",
            "ค่าสูงสุด (Max)",
            "จำนวนตัวอย่าง (N)",
            "หน่วย",
        ]
        grouped: dict[tuple[int, UUID | None, UUID, UUID | None, str], list[float]] = defaultdict(list)
        unit_lookup: dict[str, str] = {}
        for r in readings:
            val = r.normalized_value if r.normalized_value is not None else r.raw_value
            if val is None or r.quality not in ("valid", "degraded", "calibrated"):
                continue
            b_ts = (int(ensure_utc(r.observed_at).timestamp()) // bucket_sec) * bucket_sec
            grouped[(b_ts, r.plot_id, r.station_id, r.sensor_id, r.metric_key)].append(float(val))
            unit_lookup[r.metric_key] = r.unit

        rows = []
        for (b_ts, p_id, st_id, sn_id, m_key) in sorted(grouped.keys(), key=lambda k: (k[0], k[4])):
            vals = grouped[(b_ts, p_id, st_id, sn_id, m_key)]
            b_dt = datetime.fromtimestamp(b_ts, tz=timezone.utc)
            st = devices.get(st_id)
            sn = devices.get(sn_id) if sn_id else None
            m_label, _, std_unit = METRIC_METADATA.get(m_key, (m_key, "OTHER", unit_lookup.get(m_key, "")))
            rows.append([
                format_local_dt(b_dt, tz_obj),
                format_utc_dt(b_dt),
                interval_bucket,
                farm.timezone,
                farm.name,
                plots.get(p_id, "-") if p_id else "-",
                st.device_code if st else str(st_id),
                sn.device_code if sn else "",
                m_key,
                m_label,
                round(sum(vals) / len(vals), 3),
                round(min(vals), 3),
                round(max(vals), 3),
                len(vals),
                std_unit or unit_lookup.get(m_key, ""),
            ])

    meta_rows = [
        ["ชื่อสวน", farm.name],
        ["โซนเวลาของสวน", farm.timezone],
        ["แปลงที่กรอง", plots.get(plot_id, "ทุกแปลงในสวน") if plot_id else "ทุกแปลงในสวน"],
        ["อุปกรณ์ที่กรอง", devices[device_id].display_name if device_id and device_id in devices else "ทุกอุปกรณ์"],
        ["ความละเอียดข้อมูล", "ข้อมูลดิบทุกจุด (Raw)" if bucket_sec == 0 else f"เฉลี่ยรายช่วง ({interval_bucket})"],
        ["เวลาเริ่มต้น (Local)", format_local_dt(start_dt, tz_obj)],
        ["เวลาสิ้นสุด (Local)", format_local_dt(end_dt, tz_obj)],
        ["เวลาเริ่มต้น (UTC)", format_utc_dt(start_dt)],
        ["เวลาสิ้นสุด (UTC)", format_utc_dt(end_dt)],
        ["จำนวนแถวที่ส่งออก", len(rows)],
        ["สร้างไฟล์เมื่อ (UTC)", format_utc_dt(now_utc())],
    ]
    sheets = [
        WorksheetSpec(
            title="ข้อมูลอ้างอิง (Metadata)",
            headers=["หัวข้อ", "รายละเอียด"],
            rows=meta_rows,
            banner_title=f"รายงานส่งออกข้อมูลเซนเซอร์ — {farm.name}",
            banner_subtitle=subtitle,
        ),
        WorksheetSpec(
            title="ข้อมูลเซนเซอร์ (Telemetry)",
            headers=headers,
            rows=rows,
            banner_title=f"ตารางข้อมูลตรวจวัดเซนเซอร์ ({len(rows)} รายการ)",
            banner_subtitle=subtitle,
        ),
    ]
    return headers, rows, sheets, len(rows)


async def _build_summary_export_data(
    db: AsyncSession,
    farm: Farm,
    user: User,
    period: str | None,
    start_dt: datetime,
    end_dt: datetime,
    plot_id: UUID | None,
) -> tuple[list[str], list[list[Any]], list[WorksheetSpec], int]:
    summary = await get_farm_summary_report(
        db=db,
        farm_id=farm.id,
        user=user,
        period=period or "custom",
        start_date=start_dt,
        end_date=end_dt,
        plot_id=plot_id,
    )
    assert summary is not None
    tz_obj = resolve_tz(farm.timezone)
    subtitle = (
        f"{summary.period_label_th} | สวน: {farm.name} | "
        f"{format_local_dt(summary.start_date, tz_obj)} ถึง {format_local_dt(summary.end_date, tz_obj)}"
    )

    kpi_rows: list[list[Any]] = [
        ["ชื่อสวน", summary.farm_name, ""],
        ["แปลงที่เลือก", summary.selected_plot_name or "ทุกแปลงในสวน", ""],
        ["ประเภทรายงาน", summary.period_label_th, ""],
        ["โซนเวลา", summary.timezone, ""],
        ["ช่วงเวลาเริ่มต้น (Local)", format_local_dt(summary.start_date, tz_obj), ""],
        ["ช่วงเวลาสิ้นสุด (Local)", format_local_dt(summary.end_date, tz_obj), ""],
        ["จำนวนข้อมูลตรวจวัดทั้งหมด", summary.total_readings, "รายการ"],
        ["สัดส่วนข้อมูลคุณภาพปกติ", summary.valid_readings_pct, "%"],
        ["ความสมบูรณ์ของข้อมูลต่อเนื่อง (Completeness)", summary.data_completeness_pct, "%"],
        ["จำนวนช่วงสัญญาณขาดหาย (Data Gaps)", summary.total_data_gaps, "ครั้ง"],
        ["สถานีวัดอากาศที่ใช้งาน", summary.active_stations_count, "สถานี"],
        ["เซนเซอร์ดินที่ใช้งาน", summary.active_sensors_count, "จุด"],
        ["เหตุการณ์แจ้งเตือนทั้งหมด", summary.alerts_total, "รายการ"],
        ["แจ้งเตือนระดับวิกฤต (Critical)", summary.alerts_critical, "รายการ"],
        ["กิจกรรมดูแลสวนทั้งหมด", summary.activities_total, "ครั้ง"],
        ["ปริมาณน้ำที่ให้รวม", summary.total_irrigation_liters, "ลิตร"],
        ["ปริมาณปุ๋ยที่ใส่รวม", summary.total_fertilizer_kg, "กิโลกรัม"],
        ["น้ำหนักผลผลิตเก็บเกี่ยวรวม", summary.total_harvest_kg, "กิโลกรัม"],
        ["คำสั่งควบคุมรีเลย์ทั้งหมด / ยืนยันแล้ว", f"{summary.relay_commands_total} / {summary.relay_acknowledged_count}", "คำสั่ง"],
    ]

    metric_headers = [
        "รหัสตัวแปร",
        "ตัวแปรตรวจวัด",
        "หมวดหมู่",
        "ค่าต่ำสุด (Min)",
        "ค่าเฉลี่ย (Avg)",
        "ค่าสูงสุด (Max)",
        "ค่าล่าสุด (Latest)",
        "หน่วย",
        "จำนวนตัวอย่าง",
        "ข้อมูลผิดปกติ/ขาดหาย",
    ]
    metric_rows: list[list[Any]] = [
        [
            m.metric_key,
            m.metric_label_th,
            m.category,
            m.min_value,
            m.avg_value,
            m.max_value,
            m.latest_value,
            m.unit,
            m.sample_count,
            m.missing_or_suspect_count,
        ]
        for m in summary.metrics_summary
    ]

    plot_headers = [
        "ชื่อแปลง",
        "พันธุ์ทุเรียน",
        "พื้นที่ (ไร่)",
        "สถานีอากาศ",
        "เซนเซอร์ดิน",
        "จำนวนข้อมูล",
        "อุณหภูมิอากาศเฉลี่ย (°C)",
        "ความชื้นอากาศเฉลี่ย (%RH)",
        "ความชื้นดินเฉลี่ย (%)",
        "pH ดินเฉลี่ย",
        "EC ดินเฉลี่ย (µS/cm)",
        "ปริมาณน้ำที่ให้ (ลิตร)",
        "กิจกรรมสวน (ครั้ง)",
        "แจ้งเตือน (ครั้ง)",
    ]
    plot_rows: list[list[Any]] = [
        [
            p.plot_name,
            p.crop_variety or "-",
            p.area_rai,
            p.station_count,
            p.sensor_count,
            p.reading_count,
            p.avg_air_temp,
            p.avg_air_humidity,
            p.avg_soil_moisture,
            p.avg_soil_ph,
            p.avg_soil_ec,
            p.irrigation_liters,
            p.activities_count,
            p.alerts_count,
        ]
        for p in summary.plots_summary
    ]

    bucket_headers = [
        "ช่วงเวลา (Local)",
        "เวลาเริ่มต้น (UTC)",
        "อุณหภูมิอากาศเฉลี่ย (°C)",
        "ความชื้นอากาศเฉลี่ย (%RH)",
        "ความชื้นดินเฉลี่ย (%)",
        "pH ดินเฉลี่ย",
        "VPD เฉลี่ย (kPa)",
        "จำนวนข้อมูลเซนเซอร์",
        "กิจกรรมสวน (ครั้ง)",
        "แจ้งเตือน (ครั้ง)",
    ]
    bucket_rows: list[list[Any]] = [
        [
            b.bucket_label,
            format_utc_dt(b.bucket_start),
            b.avg_air_temp,
            b.avg_air_humidity,
            b.avg_soil_moisture,
            b.avg_soil_ph,
            b.avg_vpd_kpa,
            b.reading_count,
            b.activities_count,
            b.alerts_count,
        ]
        for b in summary.period_buckets
    ]

    sheets = [
        WorksheetSpec(
            title="ภาพรวมสวน (KPIs)",
            headers=["ตัวชี้วัด", "ค่าสรุป", "หน่วย"],
            rows=kpi_rows,
            banner_title=f"รายงานสรุปภาพรวมสวนทุเรียน — {farm.name}",
            banner_subtitle=subtitle,
        ),
        WorksheetSpec(
            title="สถิติค่าเซนเซอร์",
            headers=metric_headers,
            rows=metric_rows,
            banner_title="สรุปค่าต่ำสุด สูงสุด และค่าเฉลี่ยแยกตามตัวแปร",
            banner_subtitle=subtitle,
        ),
        WorksheetSpec(
            title="เปรียบเทียบรายแปลง",
            headers=plot_headers,
            rows=plot_rows,
            banner_title="ตารางเปรียบเทียบสภาพแวดล้อมและกิจกรรมรายแปลง",
            banner_subtitle=subtitle,
        ),
        WorksheetSpec(
            title="แนวโน้มตามช่วงเวลา",
            headers=bucket_headers,
            rows=bucket_rows,
            banner_title=f"แนวโน้มรายช่วงเวลา ({summary.bucket_interval})",
            banner_subtitle=subtitle,
        ),
    ]

    # For CSV format, combine KPI header metadata + Metric Summary + Plot Summary cleanly
    csv_headers = metric_headers
    csv_rows: list[list[Any]] = list(metric_rows)
    total_rows = len(metric_rows) + len(plot_rows) + len(bucket_rows)
    return csv_headers, csv_rows, sheets, max(total_rows, len(kpi_rows))


async def _build_activities_export_data(
    db: AsyncSession,
    farm: Farm,
    start_dt: datetime,
    end_dt: datetime,
    plot_id: UUID | None,
) -> tuple[list[str], list[list[Any]], list[WorksheetSpec], int]:
    tz_obj = resolve_tz(farm.timezone)
    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm.id))).all()}

    stmt = select(FarmActivity).where(
        FarmActivity.farm_id == farm.id,
        FarmActivity.performed_at >= start_dt,
        FarmActivity.performed_at <= end_dt,
    )
    if plot_id is not None:
        stmt = stmt.where(FarmActivity.plot_id == plot_id)
    stmt = stmt.order_by(desc(FarmActivity.performed_at))
    activities = (await db.scalars(stmt)).all()

    headers = [
        "วันเวลาปฏิบัติงาน (Local)",
        "วันเวลาปฏิบัติงาน (UTC)",
        "โซนเวลา",
        "ชื่อสวน",
        "แปลง/โซน",
        "ประเภทกิจกรรม",
        "หัวข้อกิจกรรม",
        "รายละเอียด/หมายเหตุ",
        "ปริมาณน้ำ (ลิตร)",
        "ชื่อปุ๋ย/ชีวภัณฑ์/สารเคมี",
        "ปริมาณปุ๋ย/สาร (กก.)",
        "ผลผลิตที่เก็บเกี่ยว (กก.)",
    ]
    rows: list[list[Any]] = []
    for act in activities:
        a_key = act.activity_type.value if hasattr(act.activity_type, "value") else str(act.activity_type)
        rows.append([
            format_local_dt(act.performed_at, tz_obj),
            format_utc_dt(act.performed_at),
            farm.timezone,
            farm.name,
            plots.get(act.plot_id, "ทั้งสวน") if act.plot_id else "ทั้งสวน",
            ACTIVITY_LABELS_TH.get(a_key, a_key),
            act.title,
            act.description or "",
            act.volume_liters,
            act.product_name or "",
            act.amount_kg,
            act.harvest_weight_kg,
        ])

    sheets = [
        WorksheetSpec(
            title="บันทึกกิจกรรมสวน",
            headers=headers,
            rows=rows,
            banner_title=f"รายงานบันทึกกิจกรรมการดูแลสวน — {farm.name}",
            banner_subtitle=f"ช่วงเวลา: {format_local_dt(start_dt, tz_obj)} ถึง {format_local_dt(end_dt, tz_obj)}",
        )
    ]
    return headers, rows, sheets, len(rows)


async def _build_alerts_export_data(
    db: AsyncSession,
    farm: Farm,
    start_dt: datetime,
    end_dt: datetime,
    plot_id: UUID | None,
) -> tuple[list[str], list[list[Any]], list[WorksheetSpec], int]:
    tz_obj = resolve_tz(farm.timezone)
    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm.id))).all()}
    devices = {d.id: d.display_name for d in (await db.scalars(select(Device).where(Device.farm_id == farm.id))).all()}

    stmt = select(AlertEvent).where(
        AlertEvent.farm_id == farm.id,
        AlertEvent.created_at >= start_dt,
        AlertEvent.created_at <= end_dt,
    )
    if plot_id is not None:
        stmt = stmt.where(AlertEvent.plot_id == plot_id)
    stmt = stmt.order_by(desc(AlertEvent.created_at))
    alerts = (await db.scalars(stmt)).all()

    headers = [
        "เวลาเกิดเหตุการณ์ (Local)",
        "เวลาเกิดเหตุการณ์ (UTC)",
        "โซนเวลา",
        "ชื่อสวน",
        "แปลง/โซน",
        "สถานีตรวจวัด",
        "ระดับความรุนแรง",
        "สถานะเหตุการณ์",
        "หัวข้อแจ้งเตือน",
        "รายละเอียดข้อความ",
        "ค่าที่ตรวจพบขณะแจ้งเตือน",
        "หมายเหตุการรับทราบ",
        "เวลาแก้ไขสำเร็จ (Local)",
        "สาเหตุ/วิธีแก้ไข",
    ]
    rows: list[list[Any]] = []
    for a in alerts:
        sev = a.severity.value if hasattr(a.severity, "value") else str(a.severity)
        st = a.state.value if hasattr(a.state, "value") else str(a.state)
        rows.append([
            format_local_dt(a.created_at, tz_obj),
            format_utc_dt(a.created_at),
            farm.timezone,
            farm.name,
            plots.get(a.plot_id, "-") if a.plot_id else "-",
            devices.get(a.station_id, "-") if a.station_id else "-",
            sev,
            st,
            a.title,
            a.message,
            a.triggered_value,
            a.acknowledge_note or "",
            format_local_dt(a.resolved_at, tz_obj) if a.resolved_at else "",
            a.resolve_reason or "",
        ])

    sheets = [
        WorksheetSpec(
            title="ประวัติการแจ้งเตือน",
            headers=headers,
            rows=rows,
            banner_title=f"รายงานประวัติเหตุการณ์แจ้งเตือน — {farm.name}",
            banner_subtitle=f"ช่วงเวลา: {format_local_dt(start_dt, tz_obj)} ถึง {format_local_dt(end_dt, tz_obj)}",
        )
    ]
    return headers, rows, sheets, len(rows)


async def build_export_artifact(
    db: AsyncSession,
    farm: Farm,
    user: User,
    dataset_type: ExportDatasetType,
    file_format: ExportFileFormat,
    start_dt: datetime,
    end_dt: datetime,
    plot_id: UUID | None = None,
    device_id: UUID | None = None,
    period_type: str | None = None,
    interval_bucket: str = "raw",
    metric_keys: list[str] | None = None,
) -> tuple[bytes, str, str, int]:
    if dataset_type == ExportDatasetType.SUMMARY:
        csv_headers, csv_rows, sheets, row_count = await _build_summary_export_data(
            db, farm, user, period_type, start_dt, end_dt, plot_id
        )
        prefix = f"durisense_summary_{period_type or 'report'}"
    elif dataset_type == ExportDatasetType.ACTIVITIES:
        csv_headers, csv_rows, sheets, row_count = await _build_activities_export_data(
            db, farm, start_dt, end_dt, plot_id
        )
        prefix = "durisense_activities"
    elif dataset_type == ExportDatasetType.ALERTS:
        csv_headers, csv_rows, sheets, row_count = await _build_alerts_export_data(
            db, farm, start_dt, end_dt, plot_id
        )
        prefix = "durisense_alerts"
    else:
        csv_headers, csv_rows, sheets, row_count = await _build_telemetry_export_data(
            db, farm, start_dt, end_dt, plot_id, device_id, metric_keys, interval_bucket
        )
        prefix = f"durisense_telemetry_{interval_bucket}"

    date_tag = ensure_utc(start_dt).strftime("%Y%m%d") + "_" + ensure_utc(end_dt).strftime("%Y%m%d")
    if file_format == ExportFileFormat.CSV:
        payload_bytes = build_csv_bytes(csv_headers, csv_rows)
        file_name = f"{prefix}_{date_tag}.csv"
        media_type = CSV_MIME_TYPE
    else:
        payload_bytes = build_xlsx_bytes(sheets)
        file_name = f"{prefix}_{date_tag}.xlsx"
        media_type = XLSX_MIME_TYPE

    return payload_bytes, file_name, media_type, row_count


def _serialize_export_job(
    job: ExportJob,
    farm_name: str,
    plot_name: str | None = None,
    device_name: str | None = None,
) -> ExportJobResponse:
    return ExportJobResponse(
        id=job.id,
        farm_id=job.farm_id,
        farm_name=farm_name,
        plot_id=job.plot_id,
        plot_name=plot_name,
        device_id=job.device_id,
        device_name=device_name,
        dataset_type=job.dataset_type,
        file_format=job.file_format,
        period_type=job.period_type,
        interval_bucket=job.interval_bucket,
        metric_keys=job.metric_keys,
        start_date=ensure_utc(job.start_date),
        end_date=ensure_utc(job.end_date),
        timezone=job.timezone,
        status=job.status,
        row_count=job.row_count,
        file_size_bytes=job.file_size_bytes,
        file_name=job.file_name,
        error_message=job.error_message,
        created_at=ensure_utc(job.created_at),
        completed_at=ensure_utc(job.completed_at) if job.completed_at else None,
        download_url=f"/exports/{job.id}/download",
    )


async def create_export_job(
    db: AsyncSession,
    farm_id: UUID,
    req: ExportJobCreateRequest,
    user: User,
    request_id: str,
) -> ExportJobResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    plot_obj, device_obj = await _validate_plot_and_device(db, farm_id, req.plot_id, req.device_id)
    effective_period, s_dt, e_dt = resolve_period_bounds(req.period_type, req.start_date, req.end_date)

    job = ExportJob(
        tenant_id=farm.tenant_id,
        farm_id=farm.id,
        plot_id=plot_obj.id if plot_obj else None,
        device_id=device_obj.id if device_obj else None,
        requested_by_id=user.id,
        dataset_type=req.dataset_type,
        file_format=req.file_format,
        period_type=effective_period,
        interval_bucket=req.interval_bucket,
        metric_keys=req.metric_keys,
        start_date=s_dt,
        end_date=e_dt,
        timezone=farm.timezone,
        status=ExportJobStatus.QUEUED,
        row_count=0,
        file_name="preparing",
    )
    db.add(job)
    await db.flush()

    try:
        payload_bytes, file_name, _, row_count = await build_export_artifact(
            db=db,
            farm=farm,
            user=user,
            dataset_type=req.dataset_type,
            file_format=req.file_format,
            start_dt=s_dt,
            end_dt=e_dt,
            plot_id=job.plot_id,
            device_id=job.device_id,
            period_type=effective_period,
            interval_bucket=req.interval_bucket,
            metric_keys=req.metric_keys,
        )
        job.status = ExportJobStatus.READY
        job.row_count = row_count
        job.file_size_bytes = len(payload_bytes)
        job.file_name = file_name
        job.completed_at = now_utc()
    except Exception as exc:
        job.status = ExportJobStatus.FAILED
        job.error_message = str(exc)[:500]
        job.file_name = f"failed_{job.id}.txt"

    await audit(
        db=db,
        request_id=request_id,
        action="REPORT_EXPORT_CREATED",
        resource_type="export_job",
        resource_id=job.id,
        actor_id=user.id,
        tenant_id=farm.tenant_id,
        detail={
            "farm_id": str(farm.id),
            "dataset_type": req.dataset_type.value,
            "file_format": req.file_format.value,
            "plot_id": str(job.plot_id) if job.plot_id else None,
            "row_count": job.row_count,
            "status": job.status.value,
        },
    )
    await db.commit()
    await db.refresh(job)

    return _serialize_export_job(
        job,
        farm_name=farm.name,
        plot_name=plot_obj.name if plot_obj else None,
        device_name=device_obj.display_name if device_obj else None,
    )


async def list_export_jobs(
    db: AsyncSession,
    farm_id: UUID,
    user: User,
    dataset_type: ExportDatasetType | None = None,
    status: ExportJobStatus | None = None,
    limit: int = 25,
) -> list[ExportJobResponse] | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm_id))).all()}
    devices = {d.id: d.display_name for d in (await db.scalars(select(Device).where(Device.farm_id == farm_id))).all()}

    stmt = select(ExportJob).where(ExportJob.farm_id == farm_id)
    if dataset_type is not None:
        stmt = stmt.where(ExportJob.dataset_type == dataset_type)
    if status is not None:
        stmt = stmt.where(ExportJob.status == status)
    stmt = stmt.order_by(desc(ExportJob.created_at)).limit(limit)
    jobs = (await db.scalars(stmt)).all()

    return [
        _serialize_export_job(
            j,
            farm_name=farm.name,
            plot_name=plots.get(j.plot_id) if j.plot_id else None,
            device_name=devices.get(j.device_id) if j.device_id else None,
        )
        for j in jobs
    ]


async def download_export_job(
    db: AsyncSession,
    export_id: UUID,
    user: User,
    request_id: str,
) -> tuple[bytes, str, str] | None:
    job = await db.scalar(select(ExportJob).where(ExportJob.id == export_id))
    if not job:
        return None

    farm = await check_farm_access(db, job.farm_id, user)
    if not farm:
        return None

    if job.status == ExportJobStatus.FAILED:
        raise APIError(409, "EXPORT_JOB_FAILED", job.error_message or "รายการส่งออกล้มเหลว ไม่สามารถดาวน์โหลดได้")

    payload_bytes, file_name, media_type, row_count = await build_export_artifact(
        db=db,
        farm=farm,
        user=user,
        dataset_type=job.dataset_type,
        file_format=job.file_format,
        start_dt=ensure_utc(job.start_date),
        end_dt=ensure_utc(job.end_date),
        plot_id=job.plot_id,
        device_id=job.device_id,
        period_type=job.period_type,
        interval_bucket=job.interval_bucket,
        metric_keys=job.metric_keys,
    )
    job.row_count = row_count
    job.file_size_bytes = len(payload_bytes)
    job.file_name = file_name

    await audit(
        db=db,
        request_id=request_id,
        action="REPORT_EXPORT_DOWNLOADED",
        resource_type="export_job",
        resource_id=job.id,
        actor_id=user.id,
        tenant_id=farm.tenant_id,
        detail={
            "farm_id": str(farm.id),
            "dataset_type": job.dataset_type.value,
            "file_format": job.file_format.value,
            "file_name": file_name,
            "row_count": row_count,
        },
    )
    await db.commit()
    return payload_bytes, file_name, media_type


async def export_direct_download(
    db: AsyncSession,
    farm_id: UUID,
    user: User,
    request_id: str,
    dataset_type: ExportDatasetType = ExportDatasetType.TELEMETRY,
    file_format: ExportFileFormat = ExportFileFormat.CSV,
    period_type: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    plot_id: UUID | None = None,
    device_id: UUID | None = None,
    interval_bucket: str = "raw",
    metric_keys: list[str] | None = None,
) -> tuple[bytes, str, str] | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    await _validate_plot_and_device(db, farm_id, plot_id, device_id)
    effective_period, s_dt, e_dt = resolve_period_bounds(period_type, start_date, end_date)

    payload_bytes, file_name, media_type, row_count = await build_export_artifact(
        db=db,
        farm=farm,
        user=user,
        dataset_type=dataset_type,
        file_format=file_format,
        start_dt=s_dt,
        end_dt=e_dt,
        plot_id=plot_id,
        device_id=device_id,
        period_type=effective_period,
        interval_bucket=interval_bucket,
        metric_keys=metric_keys,
    )

    await audit(
        db=db,
        request_id=request_id,
        action="DIRECT_DATA_EXPORTED",
        resource_type="farm_export",
        resource_id=farm.id,
        actor_id=user.id,
        tenant_id=farm.tenant_id,
        detail={
            "dataset_type": dataset_type.value,
            "file_format": file_format.value,
            "plot_id": str(plot_id) if plot_id else None,
            "device_id": str(device_id) if device_id else None,
            "interval_bucket": interval_bucket,
            "row_count": row_count,
            "file_name": file_name,
        },
    )
    await db.commit()
    return payload_bytes, file_name, media_type
