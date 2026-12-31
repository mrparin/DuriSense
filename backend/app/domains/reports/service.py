from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any
from uuid import UUID

from sqlalchemy import Subquery, and_, case, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIError
from app.core.timezones import resolve_tz, utc_offset_seconds
from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.identity.models import User
from app.domains.identity.service import audit
from app.domains.operations.models import ActivityType, FarmActivity, RelayCommand, RelayCommandState
from app.domains.registry.access import check_farm_access
from app.domains.registry.models import Device, DeviceKind, DeviceStatus, Farm, Plot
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
from app.domains.telemetry.derived import DERIVED_METRICS
from app.domains.telemetry.models import SensorReading
from app.domains.telemetry.queries import (
    TooManyReadingsError,
    measured_together,
    period_start,
    reading_value,
    station_spans,
    summed_readings,
    usable_value,
)
from app.domains.telemetry.rain import RAIN_COUNTER, RAINFALL, StationRain, rain_at_stations, rain_per_period, total_rain

CSV_MIME_TYPE = "text/csv; charset=utf-8"
XLSX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Canonical metric display metadata: (Thai label, Category, Standard Unit)
METRIC_METADATA: dict[str, tuple[str, str, str]] = {
    "air_temperature": ("อุณหภูมิอากาศ", "WEATHER", "°C"),
    "air_relative_humidity": ("ความชื้นอากาศ", "WEATHER", "%RH"),
    "wind_speed_avg_5m": ("ความเร็วลมเฉลี่ย 5 นาที", "WEATHER", "m/s"),
    "wind_gust": ("ลมกระโชกแรงสุด", "WEATHER", "m/s"),
    "wind_direction_deg": ("ทิศทางลม", "WEATHER", "degree"),
    "illuminance": ("ความเข้มแสง", "WEATHER", "lux"),
    "uv_index": ("ดัชนีรังสียูวี (UV)", "WEATHER", "index"),
    RAINFALL: ("ปริมาณน้ำฝน", "WEATHER", "mm"),
    RAIN_COUNTER: ("ตัวนับฝนสะสมของสถานี", "WEATHER", "mm"),
    "soil_temperature": ("อุณหภูมิดิน", "SOIL", "°C"),
    "soil_moisture": ("ความชื้นดิน", "SOIL", "%"),
    "soil_ec": ("การนำไฟฟ้าของดิน (EC)", "SOIL", "µS/cm"),
    "soil_ph": ("ความเป็นกรด-ด่างของดิน (pH)", "SOIL", "pH"),
    "soil_n": ("ไนโตรเจนในดิน (N)", "SOIL", "mg/kg"),
    "soil_p": ("ฟอสฟอรัสในดิน (P)", "SOIL", "mg/kg"),
    "soil_k": ("โพแทสเซียมในดิน (K)", "SOIL", "mg/kg"),
    **{metric.key: (metric.label_th, "DERIVED", metric.unit) for metric in DERIVED_METRICS.values()},
}

# A station that sends nothing for this long has a gap in its data.
GAP_SECONDS = 1800


ACTIVITY_LABELS_TH: dict[str, str] = {
    ActivityType.IRRIGATION.value: "การให้น้ำ",
    ActivityType.FERTILIZATION.value: "การใส่ปุ๋ย",
    ActivityType.PESTICIDE.value: "การฉีดพ่นสาร",
    ActivityType.PRUNING.value: "การตัดแต่งกิ่ง ดอก และผล",
    ActivityType.HARVEST.value: "การเก็บเกี่ยว",
    ActivityType.OTHER.value: "อื่น ๆ",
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

# Rows of sensor data in one file. The whole file is made in memory.
MAX_TELEMETRY_ROWS = {ExportFileFormat.CSV: 200_000, ExportFileFormat.XLSX: 200_000}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_local_dt(dt: datetime | None, tz_obj: tzinfo) -> str:
    if dt is None:
        return ""
    local_dt = ensure_utc(dt).astimezone(tz_obj)
    return local_dt.strftime("%Y-%m-%d %H:%M:%S %z")


def format_utc_dt(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return ensure_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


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
            raise APIError(422, "DATE_RANGE_TOO_LARGE", "เลือกช่วงเวลาได้ไม่เกิน 366 วันต่อครั้ง")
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


@dataclass
class ReadingStats:
    """Averages of several groups cannot be averaged again, so groups are merged from their sums and counts."""

    total: float = 0.0
    used: int = 0
    low: float | None = None
    high: float | None = None
    readings: int = 0

    def add(self, group: Any) -> None:
        self.readings += group.readings
        if group.used_count:
            self.total += group.used_total
            self.used += group.used_count
            self.low = group.used_low if self.low is None else min(self.low, group.used_low)
            self.high = group.used_high if self.high is None else max(self.high, group.used_high)

    def add_value(self, value: float) -> None:
        self.readings += 1
        self.total += value
        self.used += 1
        self.low = value if self.low is None else min(self.low, value)
        self.high = value if self.high is None else max(self.high, value)

    @property
    def average(self) -> float | None:
        return round(self.total / self.used, 2) if self.used else None


async def _reading_groups(db: AsyncSession, summed: Subquery, bucket_sec: int, utc_offset: int) -> Sequence[Any]:
    """Readings summed up per period, plot and metric, oldest period first."""
    start = period_start(summed, bucket_sec, utc_offset)
    return (await db.execute(
        select(
            start.label("start"),
            summed.c.plot_id,
            summed.c.metric_key,
            func.sum(summed.c.readings).label("readings"),
            func.sum(summed.c.normal_count).label("normal_count"),
            func.sum(summed.c.used_count).label("used_count"),
            func.sum(summed.c.used_total).label("used_total"),
            func.min(summed.c.used_low).label("used_low"),
            func.max(summed.c.used_high).label("used_high"),
            func.max(summed.c.last_used_at).label("last_used_at"),
            func.max(summed.c.unit).label("unit"),
        ).group_by(start, summed.c.plot_id, summed.c.metric_key).order_by(start)
    )).all()


async def _latest_values(
    db: AsyncSession, farm_id: UUID, plot_id: UUID | None, newest: dict[str, datetime]
) -> dict[str, float]:
    if not newest:
        return {}
    stmt = select(SensorReading.metric_key, usable_value).where(
        SensorReading.farm_id == farm_id,
        or_(*(
            and_(SensorReading.metric_key == metric_key, SensorReading.observed_at == observed_at)
            for metric_key, observed_at in newest.items()
        )),
        usable_value.is_not(None),
    )
    if plot_id is not None:
        stmt = stmt.where(SensorReading.plot_id == plot_id)
    return {metric_key: float(value) for metric_key, value in await db.execute(stmt.order_by(SensorReading.id))}


def _compute_station_completeness(
    station_ids: Sequence[UUID],
    spans_by_station: dict[UUID, list[tuple[datetime, datetime]]],
    start_dt: datetime,
    end_dt: datetime,
) -> tuple[float, int]:
    total_window = max(1.0, (end_dt - start_dt).total_seconds())
    if not station_ids:
        return 100.0, 0

    completeness_scores: list[float] = []
    total_gaps = 0

    for st_id in station_ids:
        spans = spans_by_station.get(st_id)
        if not spans:
            total_gaps += 1
            completeness_scores.append(0.0)
            continue

        silences = [
            (spans[0][0] - start_dt).total_seconds(),
            *((following[0] - span[1]).total_seconds() for span, following in zip(spans, spans[1:])),
            (end_dt - spans[-1][1]).total_seconds(),
        ]
        gaps = [seconds for seconds in silences if seconds >= GAP_SECONDS]
        total_gaps += len(gaps)

        pct = max(0.0, min(100.0, ((total_window - sum(gaps)) / total_window) * 100.0))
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

    # Telemetry readings in window, summed up per period ("1h" for <= 48h, else "1d")
    total_hours = (e_dt - s_dt).total_seconds() / 3600.0
    bucket_interval = "1h" if total_hours <= 48.0 else "1d"
    bucket_sec = INTERVAL_SECONDS_MAP[bucket_interval]
    utc_offset = utc_offset_seconds(tz_obj, e_dt)  # a day begins at midnight in the orchard, not in UTC

    def selected(table) -> list:
        conditions = [table.farm_id == farm_id]
        if plot_id is not None:
            conditions.append(table.plot_id == plot_id)
        return conditions

    summed = summed_readings(s_dt, e_dt, selected)
    groups = await _reading_groups(db, summed, bucket_sec, utc_offset)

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
    total_readings = sum(g.readings for g in groups)
    valid_count = sum(g.normal_count for g in groups)
    valid_readings_pct = round((valid_count / total_readings) * 100.0, 2) if total_readings > 0 else 100.0
    station_ids = [st.id for st in scoped_stations]
    completeness_pct, total_gaps = _compute_station_completeness(
        station_ids,
        await station_spans(db, summed, station_ids, GAP_SECONDS),
        s_dt,
        e_dt,
    )

    # Metric statistics (Min, Max, Avg, Latest, Missing/Suspect)
    metric_stats: dict[str, ReadingStats] = defaultdict(ReadingStats)
    plot_stats: dict[tuple[UUID | None, str], ReadingStats] = defaultdict(ReadingStats)
    bucket_stats: dict[tuple[int, str], ReadingStats] = defaultdict(ReadingStats)
    plot_counts: dict[UUID | None, int] = defaultdict(int)
    bucket_counts: dict[int, int] = defaultdict(int)
    metric_newest: dict[str, datetime] = {}
    metric_units: dict[str, str] = {}

    for g in groups:
        metric_stats[g.metric_key].add(g)
        plot_stats[(g.plot_id, g.metric_key)].add(g)
        bucket_stats[(g.start, g.metric_key)].add(g)
        plot_counts[g.plot_id] += g.readings
        bucket_counts[g.start] += g.readings
        if g.unit:
            metric_units[g.metric_key] = g.unit
        if g.last_used_at is not None:
            newest = ensure_utc(g.last_used_at)
            metric_newest[g.metric_key] = max(metric_newest.get(g.metric_key, newest), newest)

    metric_latest = await _latest_values(db, farm_id, plot_id, metric_newest)

    # The total of a rain gauge says nothing in itself; the report shows what it has grown by.
    gauge_stats = metric_stats.pop(RAIN_COUNTER, None)
    rain_rows = await rain_at_stations(db, farm, s_dt, e_dt, bucket_sec, utc_offset) if gauge_stats else []
    bucket_rain = rain_per_period(row for row in rain_rows if plot_id is None or row.plot_id == plot_id)
    period_rain = total_rain(bucket_rain)

    for inputs in dict.fromkeys(metric.inputs for metric in DERIVED_METRICS.values()):
        metrics = [metric for metric in DERIVED_METRICS.values() if metric.inputs == inputs]
        for at, readings, _ in await measured_together(db, summed, inputs):
            for metric in metrics:
                value = metric.calculate(*readings)
                if value is not None:
                    metric_stats[metric.key].add_value(value)
                    bucket_stats[(at - (at + utc_offset) % bucket_sec, metric.key)].add_value(value)
                    metric_latest[metric.key] = value

    if gauge_stats:
        metric_stats[RAINFALL] = ReadingStats(used=gauge_stats.used, readings=gauge_stats.readings)

    ordered_keys = list(METRIC_METADATA.keys())
    extra_keys = sorted(metric_stats.keys() - set(ordered_keys))
    metrics_summary: list[MetricStatSummary] = []

    for m_key in ordered_keys + extra_keys:
        stats = metric_stats.get(m_key)
        if stats is None:
            continue
        meta_label, meta_cat, meta_unit = METRIC_METADATA.get(m_key, (m_key, "OTHER", metric_units.get(m_key, "")))
        display_unit = meta_unit or metric_units.get(m_key, "")
        metrics_summary.append(
            MetricStatSummary(
                metric_key=m_key,
                metric_label_th=meta_label,
                category=meta_cat,
                unit=display_unit,
                min_value=round(stats.low, 2) if stats.low is not None else None,
                max_value=round(stats.high, 2) if stats.high is not None else None,
                avg_value=None if m_key == RAINFALL else stats.average,
                total_value=period_rain.mm if m_key == RAINFALL and period_rain else None,
                latest_value=round(metric_latest[m_key], 2) if m_key in metric_latest else None,
                sample_count=stats.used,
                missing_or_suspect_count=stats.readings - stats.used,
                formula=DERIVED_METRICS[m_key].description if m_key in DERIVED_METRICS else None,
            )
        )

    # Plot-by-plot summary
    target_plots = [selected_plot] if selected_plot else plots_all
    plots_summary: list[PlotReportSummary] = []
    for p in target_plots:
        def plot_average(metric_key: str) -> float | None:
            stats = plot_stats.get((p.id, metric_key))
            return stats.average if stats else None

        plot_rain = total_rain(rain_per_period(row for row in rain_rows if row.plot_id == p.id))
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
                reading_count=plot_counts.get(p.id, 0),
                avg_air_temp=plot_average("air_temperature"),
                avg_air_humidity=plot_average("air_relative_humidity"),
                avg_soil_moisture=plot_average("soil_moisture"),
                avg_soil_ph=plot_average("soil_ph"),
                avg_soil_ec=plot_average("soil_ec"),
                rainfall_mm=plot_rain.mm if plot_rain else None,
                alerts_count=len(p_alerts),
                activities_count=len(p_acts),
                irrigation_liters=round(p_irrig, 2),
            )
        )

    # Period time-buckets
    def bucket_of(moment: datetime) -> int:
        second = int(ensure_utc(moment).timestamp())
        return second - (second + utc_offset) % bucket_sec

    bucket_alerts: dict[int, int] = defaultdict(int)
    bucket_acts: dict[int, int] = defaultdict(int)

    for a in alerts:
        bucket_alerts[bucket_of(a.created_at)] += 1

    for act in activities:
        bucket_acts[bucket_of(act.performed_at)] += 1

    all_bucket_keys = sorted(set(bucket_counts.keys()) | set(bucket_alerts.keys()) | set(bucket_acts.keys()))
    period_buckets: list[PeriodBucketSummary] = []
    for b_ts in all_bucket_keys:
        b_dt_utc = datetime.fromtimestamp(b_ts, tz=timezone.utc)
        b_dt_local = b_dt_utc.astimezone(tz_obj)
        b_label = b_dt_local.strftime("%d/%m %H:00") if bucket_interval == "1h" else b_dt_local.strftime("%Y-%m-%d")
        avg_t, avg_rh, avg_sm, avg_ph, avg_vpd = (
            stats.average if (stats := bucket_stats.get((b_ts, metric_key))) else None
            for metric_key in ("air_temperature", "air_relative_humidity", "soil_moisture", "soil_ph", "vpd_kpa")
        )

        period_buckets.append(
            PeriodBucketSummary(
                bucket_start=b_dt_utc,
                bucket_label=b_label,
                avg_air_temp=avg_t,
                avg_air_humidity=avg_rh,
                avg_soil_moisture=avg_sm,
                avg_soil_ph=avg_ph,
                avg_vpd_kpa=avg_vpd,
                rainfall_mm=bucket_rain[b_ts].mm if b_ts in bucket_rain else None,
                reading_count=bucket_counts.get(b_ts, 0),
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
        total_rainfall_mm=period_rain.mm if period_rain else None,
        late_rainfall_mm=period_rain.late_mm if period_rain else 0.0,
        rain_gauge_restarted=period_rain is not None and period_rain.restarted,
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
    max_rows: int,
) -> tuple[list[str], list[list[Any]], list[WorksheetSpec], int]:
    tz_obj = resolve_tz(farm.timezone)
    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm.id))).all()}
    devices = {d.id: d for d in (await db.scalars(select(Device).where(Device.farm_id == farm.id))).all()}

    bucket_sec = INTERVAL_SECONDS_MAP.get(interval_bucket, 0)
    device = devices.get(device_id)
    of_station = device is not None and device.kind == DeviceKind.WEATHER_STATION
    # Single readings of rain are the running total of the gauge; per hour or day it is the rain that fell.
    keys = {RAIN_COUNTER if key == RAINFALL else key for key in metric_keys or ()}

    def selected(table) -> list:
        conditions = [table.farm_id == farm.id]
        if plot_id is not None:
            conditions.append(table.plot_id == plot_id)
        if device_id is not None:
            conditions.append((table.station_id if of_station else table.sensor_id) == device_id)
        if keys:
            conditions.append(table.metric_key.in_(keys))
        if bucket_sec:
            conditions.append(table.metric_key != RAIN_COUNTER)
        return conditions

    subtitle = (
        f"สวน: {farm.name} | โซนเวลา: {farm.timezone} | "
        f"ช่วงเวลา: {format_local_dt(start_dt, tz_obj)} ถึง {format_local_dt(end_dt, tz_obj)}"
    )

    if bucket_sec == 0:
        stmt = select(
            SensorReading.observed_at, SensorReading.plot_id, SensorReading.station_id, SensorReading.sensor_id,
            SensorReading.sensor_type, SensorReading.publisher_type, SensorReading.metric_key,
            reading_value.label("value"), SensorReading.raw_value, SensorReading.unit, SensorReading.quality,
        ).where(
            *selected(SensorReading),
            SensorReading.observed_at >= start_dt,
            SensorReading.observed_at <= end_dt,
        ).order_by(SensorReading.observed_at.asc())
    else:
        summed = summed_readings(start_dt, end_dt, selected)
        start = period_start(summed, bucket_sec, utc_offset_seconds(tz_obj, end_dt))
        series = (summed.c.plot_id, summed.c.station_id, summed.c.sensor_id)
        used = func.sum(summed.c.used_count)
        stmt = select(
            start.label("start"), *series, summed.c.metric_key,
            func.sum(summed.c.used_total).label("used_total"), used.label("used_count"),
            func.min(summed.c.used_low).label("used_low"), func.max(summed.c.used_high).label("used_high"),
            func.max(summed.c.unit).label("unit"),
        ).group_by(start, *series, summed.c.metric_key).having(used > 0).order_by(start, summed.c.metric_key, *series)
    readings = (await db.execute(stmt.limit(max_rows + 1))).all()
    if bucket_sec and (not keys or RAIN_COUNTER in keys) and (device_id is None or of_station):
        rain = await rain_at_stations(
            db, farm, start_dt, end_dt, bucket_sec, utc_offset_seconds(tz_obj, end_dt), device_id
        )
        readings = sorted(
            [*readings, *(row for row in rain if plot_id is None or row.plot_id == plot_id)], key=lambda row: row.start
        )
    if len(readings) > max_rows:
        raise TooManyReadingsError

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

        def make_row(r: Any) -> list[Any]:
            st = devices.get(r.station_id)
            sn = devices.get(r.sensor_id) if r.sensor_id else None
            m_label, _, std_unit = METRIC_METADATA.get(r.metric_key, (r.metric_key, "OTHER", r.unit))
            return [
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
                round(float(r.value), 3) if r.value is not None else None,
                round(float(r.raw_value), 3) if r.raw_value is not None else None,
                std_unit or r.unit,
                r.quality,
            ]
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
            "ปริมาณรวม (เฉพาะน้ำฝน)",
        ]

        def make_row(r: Any) -> list[Any]:
            b_dt = datetime.fromtimestamp(r.start, tz=timezone.utc)
            st = devices.get(r.station_id)
            if isinstance(r, StationRain):
                sn, metric_key, unit = None, RAINFALL, ""
                values = [None, None, None, r.readings]
            else:
                sn, metric_key, unit = devices.get(r.sensor_id) if r.sensor_id else None, r.metric_key, r.unit
                values = [
                    round(r.used_total / r.used_count, 3), round(r.used_low, 3), round(r.used_high, 3), r.used_count,
                ]
            m_label, _, std_unit = METRIC_METADATA.get(metric_key, (metric_key, "OTHER", unit))
            return [
                format_local_dt(b_dt, tz_obj),
                format_utc_dt(b_dt),
                interval_bucket,
                farm.timezone,
                farm.name,
                plots.get(r.plot_id, "-") if r.plot_id else "-",
                st.device_code if st else str(r.station_id),
                sn.device_code if sn else "",
                metric_key,
                m_label,
                *values,
                std_unit or unit,
                round(r.mm, 2) if isinstance(r, StationRain) else None,
            ]

    # Formatting many rows takes seconds, so it must not hold up the other requests.
    rows = await asyncio.to_thread(lambda: [make_row(r) for r in readings])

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
        ["จำนวนครั้งที่ข้อมูลขาดหาย", summary.total_data_gaps, "ครั้ง"],
        ["สถานีวัดอากาศที่ใช้งาน", summary.active_stations_count, "สถานี"],
        ["เซนเซอร์ดินที่ใช้งาน", summary.active_sensors_count, "จุด"],
        ["เหตุการณ์แจ้งเตือนทั้งหมด", summary.alerts_total, "รายการ"],
        ["แจ้งเตือนระดับวิกฤต (Critical)", summary.alerts_critical, "รายการ"],
        ["กิจกรรมดูแลสวนทั้งหมด", summary.activities_total, "ครั้ง"],
        ["ปริมาณน้ำฝนรวม", summary.total_rainfall_mm, "มิลลิเมตร"],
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
        "สูตรที่ใช้คำนวณ",
        "ปริมาณรวม (เฉพาะน้ำฝน)",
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
            m.formula or "",
            m.total_value,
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
        "ปริมาณน้ำฝนรวม (มม.)",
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
            p.rainfall_mm,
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
        "ปริมาณน้ำฝน (มม.)",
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
            b.rainfall_mm,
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
        try:
            csv_headers, csv_rows, sheets, row_count = await _build_telemetry_export_data(
                db, farm, start_dt, end_dt, plot_id, device_id, metric_keys, interval_bucket,
                MAX_TELEMETRY_ROWS[file_format],
            )
        except TooManyReadingsError:
            raise APIError(422, "EXPORT_TOO_LARGE", "ข้อมูลมากเกินไปสำหรับหนึ่งไฟล์ กรุณาเลือกช่วงเวลาสั้นลง หรือเลือกค่าเฉลี่ย")
        prefix = f"durisense_telemetry_{interval_bucket}"

    date_tag = ensure_utc(start_dt).strftime("%Y%m%d") + "_" + ensure_utc(end_dt).strftime("%Y%m%d")
    if file_format == ExportFileFormat.CSV:
        payload_bytes = await asyncio.to_thread(build_csv_bytes, csv_headers, csv_rows)
        file_name = f"{prefix}_{date_tag}.csv"
        media_type = CSV_MIME_TYPE
    else:
        payload_bytes = await asyncio.to_thread(build_xlsx_bytes, sheets)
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
    except APIError:
        # The person can solve this by choosing something else, so tell them instead of storing a failed file.
        raise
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
        raise APIError(409, "EXPORT_JOB_FAILED", job.error_message or "สร้างไฟล์ไม่สำเร็จ จึงดาวน์โหลดไม่ได้")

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
