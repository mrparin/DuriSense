import asyncio
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone, tzinfo
import math
from statistics import fmean
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.timezones import resolve_tz, utc_offset_seconds
from app.domains.alerts.models import AlertEvent, AlertRule, AlertSeverity, AlertState
from app.domains.identity.models import RoleCode, User
from app.domains.operations.backups import STATUS_ROW, backup_state
from app.domains.operations.models import AutoWatering, BackupStatus, RelayChannel, RelaySchedule
from app.domains.registry.access import check_farm_access
from app.domains.registry.models import (
    CalibratedMetric, CalibrationRecord, Device, DeviceKind, DeviceStatus, Farm, FarmStatus, GrowthStage, Plot,
    SensorAssignment,
)
from app.domains.telemetry import forecast, watering
from app.domains.telemetry.derived import DERIVED_METRICS, PAIR_SECONDS, calculate_vpd_kpa
from app.domains.telemetry.models import (
    SUMMARY_SECONDS, UNTRUSTED_QUALITIES, DeviceHealthHistory, RawMqttMessage, SensorReading,
)
from app.domains.telemetry.queries import (
    RECENT,
    TooManyReadingsError,
    as_utc,
    hourly_soil_moisture,
    last_reading_times,
    latest_health,
    latest_readings,
    measured_together,
    period_start,
    reading_value,
    station_spans,
    summed_readings,
)
from app.domains.telemetry.rain import RAIN_COUNTER, RAINFALL, Rain, rain_at_stations, rain_per_period, total_rain
from app.domains.telemetry.schemas import (
    AdminTelemetryOverview,
    AirLevelItem,
    BackupOverview,
    DataGapItem,
    DataGapReportResponse,
    DaytimeAir,
    DeviceHealthDetailResponse,
    DeviceHealthHistoryItem,
    DeviceHealthResponse,
    ExpectedMoisture,
    FarmHealthSummaryResponse,
    ForecastTrackRecord,
    LatestTelemetryResponse,
    MetricValue,
    OfflineCheckResult,
    QuarantineLogItem,
    RainForWatering,
    SensorHealthSummary,
    SensorTelemetrySummary,
    SoilMoistureForecast,
    SoilMoistureForecastResponse,
    StationGapSummary,
    StationHealthSummary,
    StationRainSummary,
    StationTelemetrySummary,
    TimeSeriesPoint,
    TimeSeriesResponse,
    TmdOverview,
    WateringNumbers,
    WateringPlanItem,
)
from app.domains.weather import rain_ahead, tmd_status
from app.domains.weather.models import TmdStatus

# A device that sends every ten minutes may miss one message before it needs attention.
LATE_AFTER = timedelta(minutes=25)
SERIES_INTERVAL_SECONDS = {"5m": 300, "15m": 900, "1h": 3600, "1d": 86400}
# More single values than this make the chart on the page slow to use.
MAX_RAW_POINTS = 20_000
# Someone may have watered since, so an older value is no ground for advice about watering.
ADVICE_NEEDS_VALUE_WITHIN = timedelta(hours=6)
# Soil that has been too dry for longer does not wait for rain. Otherwise rain that is announced anew every day, and never
# falls, would keep a plot dry.
WAIT_FOR_RAIN_AT_MOST = timedelta(hours=48)
FORECAST_CHECK_DAYS = 30
FORECAST_CHART_HOURS = 7 * 24
# Stages in which water is given by the stage and not when the soil reaches its limit.
WITHOUT_USUAL_WATERING = (GrowthStage.FLOWER_INDUCTION, GrowthStage.FIRST_WATERING)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


LOW_BATTERY_STATUSES = ("LOW", "CRITICAL")


def get_battery_status(battery_pct: float | None, battery_ok: bool | None = None) -> str:
    """`battery_ok` counts for stations that only say whether the battery is good or low."""
    if battery_pct is None:
        return "UNKNOWN" if battery_ok is None else "GOOD" if battery_ok else "LOW"
    if battery_pct >= 50.0:
        return "GOOD"
    if battery_pct >= 20.0:
        return "FAIR"
    if battery_pct >= 10.0:
        return "LOW"
    return "CRITICAL"


def get_signal_quality(rssi_dbm: int | None) -> str:
    if rssi_dbm is None:
        return "UNKNOWN"
    if rssi_dbm >= -65:
        return "EXCELLENT"
    if rssi_dbm >= -75:
        return "GOOD"
    if rssi_dbm >= -85:
        return "FAIR"
    return "POOR"


def format_duration_th(seconds: float) -> str:
    secs = int(max(0, seconds))
    if secs < 60:
        return f"{secs} วินาที"
    mins = secs // 60
    if mins < 60:
        return f"{mins} นาที"
    hours = mins // 60
    rem_mins = mins % 60
    if hours < 24:
        return f"{hours} ชม. {rem_mins} นาที" if rem_mins else f"{hours} ชม."
    days = hours // 24
    rem_hours = hours % 24
    return f"{days} วัน {rem_hours} ชม." if rem_hours else f"{days} วัน"


def determine_device_health_status(
    last_seen: datetime | None,
    battery_pct: float | None = None,
    rssi_dbm: int | None = None,
    timeout_seconds: int = 3600,
    battery_ok: bool | None = None,
) -> str:
    if not last_seen:
        return "NEVER_SEEN"
    silence = now_utc() - last_seen
    if silence.total_seconds() > timeout_seconds:
        return "OFFLINE"
    low_battery = get_battery_status(battery_pct, battery_ok) in LOW_BATTERY_STATUSES
    if low_battery or (rssi_dbm is not None and rssi_dbm < -85) or silence > LATE_AFTER:
        return "DEGRADED"
    return "ONLINE"


def _metric_values(readings: list[SensorReading]) -> dict[str, MetricValue]:
    return {
        r.metric_key: MetricValue(
            metric_key=r.metric_key,
            value=r.normalized_value if r.normalized_value is not None else r.raw_value,
            raw_value=r.raw_value,
            unit=r.unit,
            quality=r.quality,
            observed_at=r.observed_at,
        )
        for r in readings
    }


def _calculated_values(metrics: dict[str, MetricValue]) -> dict[str, MetricValue]:
    """Only from trusted readings that were measured together."""
    calculated = {}
    for metric in DERIVED_METRICS.values():
        inputs = [metrics.get(key) for key in metric.inputs]
        if any(m is None or m.value is None or m.quality in UNTRUSTED_QUALITIES for m in inputs):
            continue
        times = [as_utc(m.observed_at) for m in inputs]
        if max(times) - min(times) > timedelta(seconds=PAIR_SECONDS):
            continue
        if (value := metric.calculate(*(m.value for m in inputs))) is not None:
            calculated[metric.key] = MetricValue(
                metric_key=metric.key, value=value, unit=metric.unit, observed_at=min(times)
            )
    return calculated


async def _recent_rain(db: AsyncSession, farm: Farm, now: datetime) -> dict[UUID, StationRainSummary]:
    """Rain at each station today, yesterday and this week, counted from midnight in the orchard."""
    day = SERIES_INTERVAL_SECONDS["1d"]
    utc_offset = utc_offset_seconds(resolve_tz(farm.timezone), now)
    second = int(now.timestamp())
    today = second - (second + utc_offset) % day
    week_start = datetime.fromtimestamp(today - 6 * day, tz=timezone.utc)
    this_week, last_hour = defaultdict(list), defaultdict(list)
    for row in await rain_at_stations(db, farm, week_start, now, day, utc_offset):
        this_week[row.station_id].append(row)
    for row in await rain_at_stations(db, farm, now - timedelta(hours=1), now, day, utc_offset):
        last_hour[row.station_id].append(row)

    def amount(rain: Rain | None) -> float | None:
        return rain.mm if rain else None

    summaries = {}
    for station_id, rows in this_week.items():
        days = rain_per_period(rows)
        summaries[station_id] = StationRainSummary(
            last_hour_mm=amount(total_rain(rain_per_period(last_hour[station_id]))),
            today_mm=amount(days.get(today)),
            yesterday_mm=amount(days.get(today - day)),
            week_mm=amount(total_rain(days)),
            today_quality=days[today].quality if today in days else "valid",
        )
    return summaries


async def get_latest_telemetry(db: AsyncSession, farm_id: UUID, user: User) -> LatestTelemetryResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    # Load active stations and plots
    stations = (await db.scalars(
        select(Device).where(
            Device.farm_id == farm_id,
            Device.kind == DeviceKind.WEATHER_STATION,
            Device.status == DeviceStatus.ACTIVE,
        )
    )).all()

    sensors = (await db.scalars(
        select(Device).where(
            Device.farm_id == farm_id,
            Device.kind == DeviceKind.SOIL_SENSOR,
            Device.status == DeviceStatus.ACTIVE,
        )
    )).all()

    plots = {p.id: p.name for p in (await db.scalars(select(Plot).where(Plot.farm_id == farm_id))).all()}

    since = now_utc() - timedelta(days=7)
    of_stations = await latest_readings(db, farm.tenant_id, farm_id, [st.id for st in stations], since, weather=True)
    of_sensors = await latest_readings(db, farm.tenant_id, farm_id, [s.id for s in sensors], since, weather=False)
    health_of = await latest_health(db, [st.id for st in stations])
    # Silent for longer than the readings above go back is not the same as never heard of.
    earlier = await last_reading_times(db, [st.id for st in stations if not of_stations.get(st.id)])
    has_gauge = any(r.metric_key == RAIN_COUNTER for readings in of_stations.values() for r in readings)
    rain_of = await _recent_rain(db, farm, now_utc()) if has_gauge else {}

    # Build station summaries
    station_summaries: list[StationTelemetrySummary] = []
    for st in stations:
        readings = of_stations.get(st.id, [])
        last_seen = max((as_utc(r.observed_at) for r in readings), default=earlier.get(st.id))

        health = health_of.get(st.id)
        batt_pct = health.battery_pct if health else None
        rssi = health.rssi_dbm if health else None
        metrics = _metric_values(readings)
        last_heard = last_seen or (as_utc(health.recorded_at) if health else None)
        st_status = determine_device_health_status(last_heard, batt_pct, rssi, battery_ok=health.battery_ok if health else None)

        station_summaries.append(StationTelemetrySummary(
            station_id=st.id,
            station_code=st.device_code,
            display_name=st.display_name,
            plot_id=st.plot_id,
            plot_name=plots.get(st.plot_id) if st.plot_id else None,
            status=st_status,
            battery_pct=batt_pct,
            rssi_dbm=rssi,
            last_seen=last_seen,
            metrics=metrics,
            calculated=_calculated_values(metrics),
            rain=rain_of.get(st.id),
        ))

    # Build sensor summaries
    sensor_summaries: list[SensorTelemetrySummary] = []
    for s in sensors:
        readings = of_sensors.get(s.id, [])
        sensor_summaries.append(SensorTelemetrySummary(
            sensor_id=s.id,
            sensor_code=s.device_code,
            display_name=s.display_name,
            sensor_type=s.soil_sensor.sensor_type if s.soil_sensor else "SOIL_7_IN_1",
            plot_id=s.plot_id,
            plot_name=plots.get(s.plot_id) if s.plot_id else None,
            metrics=_metric_values(readings),
            last_seen=max((as_utc(r.observed_at) for r in readings), default=None),
        ))

    return LatestTelemetryResponse(
        farm_id=farm_id,
        retrieved_at=now_utc(),
        stations=station_summaries,
        sensors=sensor_summaries,
    )


async def get_time_series(
    db: AsyncSession,
    farm_id: UUID,
    metric_key: str,
    device_id: UUID | None,
    from_time: datetime | None,
    to_time: datetime | None,
    interval: str,
    user: User,
) -> TimeSeriesResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    if to_time is None:
        to_time = now_utc()
    if from_time is None:
        from_time = to_time - timedelta(days=1)

    from_time, to_time = as_utc(from_time), as_utc(to_time)

    derived = DERIVED_METRICS.get(metric_key)
    metric_keys = derived.inputs if derived else (metric_key,)

    def selected(table) -> list:
        conditions = [table.farm_id == farm_id, table.metric_key.in_(metric_keys)]
        if device_id:
            conditions.append((table.station_id == device_id) | (table.sensor_id == device_id))
        return conditions

    unit = ""
    points: list[TimeSeriesPoint] = []
    utc_offset = utc_offset_seconds(resolve_tz(farm.timezone), to_time)
    if interval == "raw" and (derived or metric_key == RAINFALL):
        interval = "5m"  # the shortest period for which there is a calculated value
    if metric_key == RAINFALL:
        seconds = SERIES_INTERVAL_SECONDS[interval]
        unit = "mm"
        # The first hour or day is shown whole: a part of it would look like less rain.
        second = int(from_time.timestamp())
        from_time = datetime.fromtimestamp(second - (second + utc_offset) % seconds, tz=timezone.utc)
        rain_rows = await rain_at_stations(db, farm, from_time, to_time, seconds, utc_offset, device_id)
        points = [
            TimeSeriesPoint(
                timestamp=datetime.fromtimestamp(begin, tz=timezone.utc), value=rain.mm, quality=rain.quality,
            )
            for begin, rain in rain_per_period(rain_rows).items()
        ]
    elif derived:
        seconds = SERIES_INTERVAL_SECONDS[interval]
        unit = derived.unit
        values_of: dict[int, list[float]] = defaultdict(list)
        summed = summed_readings(from_time, to_time, selected)
        for at, readings, _ in await measured_together(db, summed, derived.inputs):
            if (value := derived.calculate(*readings)) is not None:
                values_of[at - (at + utc_offset) % seconds].append(value)
        points = [
            TimeSeriesPoint(
                timestamp=datetime.fromtimestamp(begin, tz=timezone.utc),
                value=round(sum(values) / len(values), 2),
                min_value=round(min(values), 2),
                max_value=round(max(values), 2),
                count=len(values),
            )
            for begin, values in sorted(values_of.items())
        ]
    elif interval == "raw":
        rows = (await db.execute(
            select(SensorReading.observed_at, reading_value, SensorReading.quality, SensorReading.unit)
            .where(
                *selected(SensorReading),
                SensorReading.observed_at >= from_time,
                SensorReading.observed_at <= to_time,
            ).order_by(SensorReading.observed_at.asc()).limit(MAX_RAW_POINTS + 1)
        )).all()
        if len(rows) > MAX_RAW_POINTS:
            raise TooManyReadingsError
        unit = rows[0].unit if rows else ""
        points = [TimeSeriesPoint(timestamp=at, value=value, quality=quality) for at, value, quality, _ in rows]
    else:
        summed = summed_readings(from_time, to_time, selected)
        start = period_start(summed, SERIES_INTERVAL_SECONDS[interval], utc_offset)
        rows = (await db.execute(
            select(
                start, func.sum(summed.c.value_total), func.sum(summed.c.value_count),
                func.min(summed.c.value_low), func.max(summed.c.value_high), func.min(summed.c.unit),
            ).group_by(start).order_by(start)
        )).all()
        unit = rows[0][5] if rows else ""
        points = [
            TimeSeriesPoint(
                timestamp=datetime.fromtimestamp(begin, tz=timezone.utc),
                value=round(total / count, 2),
                min_value=round(low, 2),
                max_value=round(high, 2),
                count=count,
                quality="valid",
            )
            for begin, total, count, low, high, _ in rows
            if count
        ]

    return TimeSeriesResponse(
        farm_id=farm_id,
        metric_key=metric_key,
        unit=unit,
        device_id=device_id,
        interval=interval,
        formula=derived.description if derived else None,
        points=points,
    )


async def _comparable_since(db: AsyncSession, sensor_ids: list[UUID]) -> dict[UUID, datetime]:
    """From when on the moisture of a sensor can be compared with today's: same place and same calibration formula."""
    since: dict[UUID, datetime] = {}
    for sensor_id, valid_from in await db.execute(
        select(SensorAssignment.sensor_id, func.max(SensorAssignment.valid_from))
        .where(SensorAssignment.sensor_id.in_(sensor_ids), SensorAssignment.valid_to.is_(None))
        .group_by(SensorAssignment.sensor_id)
    ):
        since[sensor_id] = as_utc(valid_from)
    formula_of: dict[UUID, tuple[float, float]] = {}
    for record in await db.scalars(
        select(CalibrationRecord).where(CalibrationRecord.sensor_id.in_(sensor_ids))
        .order_by(CalibrationRecord.calibrated_at)
    ):
        if CalibratedMetric.SOIL_MOISTURE.value not in record.metric_keys:
            continue
        formula = record.formula
        if formula != formula_of.get(record.sensor_id, (1.0, 0.0)):
            at = as_utc(record.calibrated_at)
            since[record.sensor_id] = max(at, since.get(record.sensor_id, at))
        formula_of[record.sensor_id] = formula
    return since


async def _daytime_vpd(db: AsyncSession, farm: Farm, now: datetime) -> dict[UUID, float]:
    """Average VPD of each station in the daytime hours of the last 24 hours, so at noon half of it is yesterday's."""
    tz = resolve_tz(farm.timezone)
    values: dict[UUID, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    summed = summed_readings(now - timedelta(hours=24), now, lambda table: [table.farm_id == farm.id])
    air = ("air_temperature", "air_relative_humidity")
    for at, readings, station_id in await measured_together(db, summed, air):
        hour = datetime.fromtimestamp(at, tz).hour
        if forecast.AIR_FROM_HOUR <= hour < forecast.AIR_UNTIL_HOUR:
            values[station_id][hour].append(calculate_vpd_kpa(*readings))
    # Every hour counts the same, however often the station reported in it.
    return {
        station_id: fmean(map(fmean, by_hour.values()))
        for station_id, by_hour in values.items() if len(by_hour) >= forecast.AIR_NEEDED_HOURS
    }


def _watering_plan(numbers: Plot | WateringNumbers, stage: GrowthStage | None, today: date) -> WateringPlanItem:
    return WateringPlanItem.model_validate(watering.plan_watering(
        today, numbers.canopy_width_m, numbers.emitters_per_tree, numbers.emitter_lph, numbers.watering_minutes,
        numbers.watering_every_days, stage,
    ))


async def get_watering_plan(db: AsyncSession, farm_id: UUID, numbers: WateringNumbers, user: User) -> WateringPlanItem | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None
    return _watering_plan(numbers, numbers.growth_stage, now_utc().astimezone(resolve_tz(farm.timezone)).date())


def _forecast_moisture(
    sensor: Device, plot: Plot | None, hours: dict[int, float], vpd_kpa: float | None, now: datetime, tz: tzinfo
) -> SoilMoistureForecast:
    own_limit = plot.water_below_pct if plot else None
    limit = forecast.DEFAULT_WATER_BELOW if own_limit is None else own_limit
    stage = plot.growth_stage if plot else None
    limit_today = limit if stage in WITHOUT_USUAL_WATERING else forecast.limit_in_air(limit, vpd_kpa)
    result = SoilMoistureForecast(
        sensor_id=sensor.id, sensor_code=sensor.device_code, display_name=sensor.display_name,
        plot_id=sensor.plot_id, plot_name=plot.name if plot else None, status="COLLECTING",
        water_below=limit, water_below_is_default=own_limit is None, water_below_today=limit_today,
        hours_needed=forecast.NEEDED_HOURS,
    )
    if vpd_kpa is not None:
        result.air = DaytimeAir(vpd_kpa=round(vpd_kpa, 2), level=forecast.air_level(vpd_kpa).pull.value)
    if plot:
        today = now.astimezone(tz).date()
        result.watering = _watering_plan(plot, plot.growth_stage, today)
        result.watering_by_stage = {stage.value: _watering_plan(plot, stage, today) for stage in GrowthStage}
        result.growth_stage = stage.value if stage else None
        result.growth_stage_since = plot.growth_stage_since and as_utc(plot.growth_stage_since)
    if not hours:
        return result

    first, last = min(hours), max(hours)

    def time_of(index: int) -> datetime:
        return datetime.fromtimestamp((first + index) * 3600, tz=timezone.utc)

    levels = [hours.get(hour) for hour in range(first, last + 1)]
    impossible = forecast.impossible_hours(levels)
    history = forecast.MoistureHistory([None if hour in impossible else level for hour, level in enumerate(levels)])
    end = last - first
    # A value stands for the hour that begins at its time.
    age = now - time_of(end) - timedelta(hours=1)
    current = levels[end]

    def expected_at(hour: int) -> ExpectedMoisture | None:
        found = history.expect(hour)
        return found and ExpectedMoisture(
            at=time_of(hour + forecast.AHEAD), value=found.value, low=found.low, high=found.high,
        )

    result.measured_at = time_of(end)
    result.current = round(current, 1)
    result.hours_measured = history.measured_hours
    if history.last_wetting is not None:
        result.last_wetting_at = time_of(history.last_wetting)
    if result.growth_stage_since and stage is GrowthStage.FLOWER_INDUCTION:
        result.stage_days_from = max(filter(None, (result.growth_stage_since, result.last_wetting_at)))
    elif result.growth_stage_since and stage is GrowthStage.FIRST_WATERING:
        begin = result.growth_stage_since - watering.STAGE_SET_LATE
        watered = history.first_wetting_from(math.ceil((begin - time_of(0)) / timedelta(hours=1)))
        result.stage_days_from = None if watered is None else time_of(watered)

    record = history.track_record(FORECAST_CHECK_DAYS)
    if record:
        result.track_record = ForecastTrackRecord(
            days=FORECAST_CHECK_DAYS, checked=record.checked, mean_error=round(record.mean_error, 2),
            unchanged_error=round(record.unchanged_error, 2), in_range=record.in_range, wetted=record.wetted,
        )
    chart_start = max(0, end - FORECAST_CHART_HOURS)
    result.measured = [
        TimeSeriesPoint(timestamp=time_of(hour), value=round(levels[hour], 2))
        for hour in range(chart_start, end + 1) if levels[hour] is not None
    ]
    # Every third hour is enough for the line, counted back from the last one so that it ends at the newest forecast.
    starts = reversed(range(end, max(-1, chart_start - forecast.AHEAD - 1), -3))
    result.expected_line = [item for item in map(expected_at, starts) if item]

    if age >= timedelta(hours=forecast.AHEAD):
        result.status, result.advice = "NO_NEW_DATA", forecast.Advice.CHECK_SENSOR.value
        return result
    if end in impossible or forecast.is_stuck(levels):
        result.status, result.advice = "DOUBTFUL", forecast.Advice.CHECK_READING.value
        return result
    found = history.expect(end)
    if found:
        result.status, result.expected = "READY", expected_at(end)
        result.confidence = (record.confidence if record else forecast.Confidence.LOW).value
    elif current > forecast.WET_ABOVE:
        result.status = "SOIL_WET"
    if age > ADVICE_NEEDS_VALUE_WITHIN:
        result.advice = forecast.Advice.CHECK_SENSOR.value
    else:
        advice, by_soil_alone = (
            watering.advise_in_stage(stage, forecast.advise(result.current, found, below), result.stage_days_from, now)
            for below in (limit_today, limit)
        )
        result.advice = advice.value if advice else None
        result.advice_by_soil_alone = by_soil_alone.value if by_soil_alone else None
    return result


async def _pump_schedules_on(db: AsyncSession, plot_ids: list[UUID]) -> dict[UUID, int]:
    if not plot_ids:
        return {}
    plot_id = func.coalesce(RelayChannel.plot_id, Device.plot_id)
    rows = await db.execute(
        select(plot_id, func.count(RelaySchedule.id))
        .join(RelayChannel, RelayChannel.id == RelaySchedule.channel_id)
        .join(Device, Device.id == RelayChannel.station_id)
        .where(RelaySchedule.enabled.is_(True), Device.status == DeviceStatus.ACTIVE, plot_id.in_(plot_ids))
        .group_by(plot_id)
    )
    return dict(rows.tuples().all())


async def soil_moisture_forecasts(db: AsyncSession, farm: Farm, now: datetime) -> list[SoilMoistureForecast]:
    """Forecast and advice for every soil sensor in use on the farm."""
    farm_id = farm.id
    sensors = (await db.scalars(
        select(Device).where(
            Device.farm_id == farm_id, Device.kind == DeviceKind.SOIL_SENSOR, Device.status == DeviceStatus.ACTIVE,
        ).order_by(Device.display_name, Device.device_code)
    )).all()
    plots = {plot.id: plot for plot in await db.scalars(select(Plot).where(Plot.farm_id == farm_id))}

    stations = (await db.execute(
        select(Device.id, Device.plot_id).where(
            Device.farm_id == farm_id, Device.kind == DeviceKind.WEATHER_STATION, Device.status == DeviceStatus.ACTIVE,
        )
    )).all()

    schedules_of = await _pump_schedules_on(
        db, [plot.id for plot in plots.values() if plot.growth_stage in WITHOUT_USUAL_WATERING]
    )
    auto_plots = set(await db.scalars(
        select(AutoWatering.plot_id).where(AutoWatering.farm_id == farm_id, AutoWatering.enabled.is_(True))
    ))
    vpd_of = await _daytime_vpd(db, farm, now) if sensors else {}
    sensor_ids = [sensor.id for sensor in sensors]
    newest = await last_reading_times(db, sensor_ids)
    span = timedelta(hours=forecast.MEMORY_HOURS, days=FORECAST_CHECK_DAYS + 1)
    results: list[SoilMoistureForecast] = []
    if newest:
        since = await _comparable_since(db, sensor_ids)
        # A sensor that has been silent for long still shows how it did before.
        hours_of = await hourly_soil_moisture(db, farm_id, list(newest), min(newest.values()) - span, now)
    for sensor in sensors:
        hours: dict[int, float] = {}
        if sensor.id in newest:
            begin = max(newest[sensor.id] - span, since.get(sensor.id, newest[sensor.id] - span)).timestamp()
            hours = {hour: level for hour, level in hours_of[sensor.id].items() if hour * 3600 >= begin}
        # The air of the same plot, or else of the whole farm.
        in_farm = [(station.plot_id, vpd_of[station.id]) for station in stations if station.id in vpd_of]
        in_plot = [vpd for plot_id, vpd in in_farm if plot_id and plot_id == sensor.plot_id]
        vpds = in_plot or [vpd for _, vpd in in_farm]
        # A tenth of a second of plain arithmetic; other requests go on meanwhile.
        results.append(await asyncio.to_thread(
            _forecast_moisture, sensor, plots.get(sensor.plot_id), hours, fmean(vpds) if vpds else None, now,
            resolve_tz(farm.timezone),
        ))
        results[-1].pump_schedules_on = schedules_of.get(sensor.plot_id, 0)
        results[-1].auto_watering = sensor.plot_id in auto_plots
    await _add_rain(db, farm, results, now)
    return results


async def _add_rain(db: AsyncSession, farm: Farm, sensors: list[SoilMoistureForecast], now: datetime) -> None:
    """Tells where people are to water what the coming rain means for that."""
    to_water = [
        sensor for sensor in sensors if not sensor.auto_watering
        and sensor.advice in (forecast.Advice.WATER_NOW.value, forecast.Advice.WATER_BY_TOMORROW.value)
    ]
    outlook = await rain_ahead.rain_ahead(db, (farm.province, farm.district, farm.subdistrict), now) if to_water else None
    if outlook is None:
        return
    for sensor in to_water:
        dry_for_long = not any(
            point.value >= sensor.water_below_today for point in sensor.measured if point.timestamp > now - WAIT_FOR_RAIN_AT_MOST
        )
        sensor.rain = RainForWatering(
            rain=outlook.rain.value, can_wait=outlook.rain is rain_ahead.Rain.ENOUGH and not dry_for_long,
            message=rain_ahead.explain(outlook, dry_for_long, now),
        )


async def get_soil_moisture_forecast(db: AsyncSession, farm_id: UUID, user: User) -> SoilMoistureForecastResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None
    now = now_utc()
    return SoilMoistureForecastResponse(
        farm_id=farm_id, calculated_at=now, method=forecast.METHOD, version=forecast.VERSION,
        sensors=await soil_moisture_forecasts(db, farm, now),
        air_from_hour=forecast.AIR_FROM_HOUR, air_until_hour=forecast.AIR_UNTIL_HOUR,
        air_levels=[
            AirLevelItem(
                level=level.pull.value, from_kpa=level.from_kpa,
                default_limit_becomes=forecast.limit_in_air(forecast.DEFAULT_WATER_BELOW, level.from_kpa),
            )
            for level in forecast.AIR_LEVELS
        ],
    )


async def get_device_health(db: AsyncSession, device_id: UUID, user: User) -> DeviceHealthResponse | None:
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        return None

    farm = await check_farm_access(db, device.farm_id, user)
    if not farm:
        return None

    health = (await latest_health(db, [device_id])).get(device_id)
    last_reading = (await last_reading_times(db, [device_id])).get(device_id)

    return DeviceHealthResponse(
        device_id=device.id,
        device_code=device.device_code,
        display_name=device.display_name,
        kind=device.kind.value,
        status=health.status if health else "ONLINE" if last_reading else "UNKNOWN",
        battery_pct=health.battery_pct if health else None,
        battery_voltage=health.battery_voltage if health else None,
        rssi_dbm=health.rssi_dbm if health else None,
        uptime_seconds=health.uptime_seconds if health else None,
        firmware_version=device.firmware_version or (health.firmware_version if health else None),
        last_seen=last_reading,
    )


async def get_admin_telemetry_overview(db: AsyncSession, user: User, settings: Settings) -> AdminTelemetryOverview | None:
    is_admin = any(role.code == RoleCode.ADMIN for role in user.roles)
    if not is_admin:
        return None

    active_stations_count = await db.scalar(
        select(func.count(Device.id)).where(
            Device.kind == DeviceKind.WEATHER_STATION,
            Device.status == DeviceStatus.ACTIVE,
        )
    ) or 0

    one_day_ago = now_utc() - timedelta(days=1)

    online_stations_count = await db.scalar(
        select(func.count(func.distinct(SensorReading.station_id))).where(
            SensorReading.observed_at >= now_utc() - LATE_AFTER,
        )
    ) or 0

    total_readings_24h = await db.scalar(
        select(func.count(SensorReading.id)).where(
            SensorReading.observed_at >= one_day_ago,
        )
    ) or 0

    quarantined_messages_24h = await db.scalar(
        select(func.count(RawMqttMessage.id)).where(
            RawMqttMessage.validation_status == "QUARANTINED",
            RawMqttMessage.received_at >= one_day_ago,
        )
    ) or 0

    recent_quarantine = (await db.scalars(
        select(RawMqttMessage).where(
            RawMqttMessage.validation_status == "QUARANTINED",
            RawMqttMessage.received_at >= now_utc() - RECENT,
        ).order_by(desc(RawMqttMessage.received_at)).limit(20)
    )).all()

    quarantine_items = [
        QuarantineLogItem(
            id=msg.id,
            topic=msg.topic,
            message_id=msg.message_id,
            quarantine_reason=msg.quarantine_reason,
            validation_status=msg.validation_status,
            received_at=msg.received_at,
        ) for msg in recent_quarantine
    ]

    ingestion_rate = round(total_readings_24h / 1440.0, 2)
    backup = await db.get(BackupStatus, STATUS_ROW)
    tmd = await db.get(TmdStatus, tmd_status.STATUS_ROW)

    return AdminTelemetryOverview(
        active_stations_count=active_stations_count,
        online_stations_count=online_stations_count,
        total_readings_24h=total_readings_24h,
        quarantined_messages_24h=quarantined_messages_24h,
        ingestion_rate_per_min=ingestion_rate,
        recent_quarantine_logs=quarantine_items,
        backup=BackupOverview(
            state=backup_state(backup, now_utc()).value,
            last_backup_at=backup.last_backup_at if backup else None,
            last_test_at=backup.last_test_at if backup else None,
            failing_since=backup.failing_since if backup else None,
            last_error=backup.last_error if backup else None,
        ),
        tmd=TmdOverview(
            state=tmd_status.tmd_state(tmd, settings, now_utc()),
            expires_at=tmd_status.expiry_of(settings.tmd_token or ""),
            failing_since=tmd.failing_since if tmd else None,
            last_error=tmd.last_error if tmd else None,
        ),
    )


# ==================== Phase 2B: Device Health & Data Gap ====================

async def get_farm_health_summary(
    db: AsyncSession,
    farm_id: UUID,
    user: User,
) -> FarmHealthSummaryResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    # Load active stations and plots
    stations = (await db.scalars(
        select(Device).where(
            Device.farm_id == farm_id,
            Device.kind == DeviceKind.WEATHER_STATION,
            Device.status == DeviceStatus.ACTIVE,
        )
    )).all()

    sensors = (await db.scalars(
        select(Device).where(
            Device.farm_id == farm_id,
            Device.kind == DeviceKind.SOIL_SENSOR,
            Device.status == DeviceStatus.ACTIVE,
        )
    )).all()

    plot_ids = [st.plot_id for st in stations if st.plot_id] + [s.plot_id for s in sensors if s.plot_id]
    plots = {}
    if plot_ids:
        plot_items = (await db.scalars(select(Plot).where(Plot.id.in_(plot_ids)))).all()
        plots = {p.id: p.name for p in plot_items}

    last_readings = await last_reading_times(db, [device.id for device in (*stations, *sensors)])
    health_of = await latest_health(db, [st.id for st in stations])

    # Station health summaries
    station_summaries: list[StationHealthSummary] = []
    online_count = 0
    degraded_count = 0
    offline_count = 0
    never_seen_count = 0
    low_battery_count = 0
    weak_signal_count = 0

    for st in stations:
        health = health_of.get(st.id)
        last_seen = last_readings.get(st.id) or (as_utc(health.recorded_at) if health else None)
        batt_pct = health.battery_pct if health else None
        rssi = health.rssi_dbm if health else None

        batt_ok = health.battery_ok if health else None
        status = determine_device_health_status(last_seen, batt_pct, rssi, battery_ok=batt_ok)
        batt_status = get_battery_status(batt_pct, batt_ok)
        signal_qual = get_signal_quality(rssi)

        if status == "ONLINE":
            online_count += 1
        elif status == "DEGRADED":
            degraded_count += 1
        elif status == "NEVER_SEEN":
            never_seen_count += 1
        else:
            offline_count += 1

        if batt_status in LOW_BATTERY_STATUSES:
            low_battery_count += 1
        if rssi is not None and rssi < -85:
            weak_signal_count += 1

        sensor_cnt = await db.scalar(
            select(func.count(SensorAssignment.id)).where(
                SensorAssignment.station_id == st.id,
                SensorAssignment.valid_to.is_(None),
            )
        ) or 0

        station_summaries.append(StationHealthSummary(
            station_id=st.id,
            station_code=st.device_code,
            display_name=st.display_name,
            plot_id=st.plot_id,
            plot_name=plots.get(st.plot_id) if st.plot_id else None,
            status=status,
            battery_pct=batt_pct,
            battery_status=batt_status,
            rssi_dbm=rssi,
            signal_quality=signal_qual,
            last_seen=last_seen,
            assigned_sensor_count=sensor_cnt,
        ))

    # Sensor health summaries
    sensor_summaries: list[SensorHealthSummary] = []
    for s in sensors:
        last_s_reading = last_readings.get(s.id)
        s_status = determine_device_health_status(last_s_reading)
        sensor_type_val = s.soil_sensor.sensor_type.value if (s.soil_sensor and hasattr(s.soil_sensor.sensor_type, 'value')) else (s.soil_sensor.sensor_type if s.soil_sensor else "SOIL_7_IN_1")
        sensor_summaries.append(SensorHealthSummary(
            sensor_id=s.id,
            sensor_code=s.device_code,
            display_name=s.display_name,
            sensor_type=str(sensor_type_val),
            plot_id=s.plot_id,
            plot_name=plots.get(s.plot_id) if s.plot_id else None,
            status=s_status,
            last_seen=last_s_reading,
        ))

    return FarmHealthSummaryResponse(
        farm_id=farm_id,
        total_stations=len(stations),
        total_sensors=len(sensors),
        online_stations=online_count,
        degraded_stations=degraded_count,
        offline_stations=offline_count,
        never_seen_stations=never_seen_count,
        low_battery_count=low_battery_count,
        weak_signal_count=weak_signal_count,
        stations=station_summaries,
        sensors=sensor_summaries,
    )


async def get_device_health_detail(
    db: AsyncSession,
    device_id: UUID,
    user: User,
) -> DeviceHealthDetailResponse | None:
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        return None

    farm = await check_farm_access(db, device.farm_id, user)
    if not farm:
        return None

    plot = None
    if device.plot_id:
        plot = await db.scalar(select(Plot).where(Plot.id == device.plot_id))

    health = (await latest_health(db, [device_id])).get(device_id)
    history_records = (await db.scalars(
        select(DeviceHealthHistory).where(
            DeviceHealthHistory.tenant_id == device.tenant_id,
            DeviceHealthHistory.station_id == device_id,
            DeviceHealthHistory.recorded_at >= as_utc(health.recorded_at) - RECENT,
        ).order_by(desc(DeviceHealthHistory.recorded_at)).limit(50)
    )).all() if health else []

    last_reading = (await last_reading_times(db, [device_id])).get(device_id)
    last_seen = last_reading or (as_utc(health.recorded_at) if health else None)
    batt_pct = health.battery_pct if health else None
    rssi = health.rssi_dbm if health else None
    batt_ok = health.battery_ok if health else None
    status = determine_device_health_status(last_seen, batt_pct, rssi, battery_ok=batt_ok)

    offline_sec = (now_utc() - last_seen).total_seconds() if last_seen else None
    uptime_fmt = format_duration_th(health.uptime_seconds) if (health and health.uptime_seconds) else None

    return DeviceHealthDetailResponse(
        device_id=device.id,
        device_code=device.device_code,
        display_name=device.display_name,
        kind=device.kind.value if hasattr(device.kind, "value") else str(device.kind),
        plot_id=device.plot_id,
        plot_name=plot.name if plot else None,
        status=status,
        battery_pct=batt_pct,
        battery_voltage=health.battery_voltage if health else None,
        battery_status=get_battery_status(batt_pct, batt_ok),
        rssi_dbm=rssi,
        signal_quality=get_signal_quality(rssi),
        uptime_seconds=health.uptime_seconds if health else None,
        uptime_formatted=uptime_fmt,
        firmware_version=device.firmware_version or (health.firmware_version if health else None),
        last_seen=last_seen,
        offline_duration_seconds=offline_sec if status == "OFFLINE" else None,
        recent_history=[
            DeviceHealthHistoryItem(
                recorded_at=h.recorded_at,
                battery_pct=h.battery_pct,
                battery_voltage=h.battery_voltage,
                battery_status=get_battery_status(h.battery_pct, h.battery_ok),
                rssi_dbm=h.rssi_dbm,
                status=h.status,
                uptime_seconds=h.uptime_seconds,
            ) for h in history_records
        ],
    )


async def get_farm_data_gaps(
    db: AsyncSession,
    farm_id: UUID,
    start_date: datetime,
    end_date: datetime,
    threshold_minutes: int = 30,
    station_id: UUID | None = None,
    user: User | None = None,
) -> DataGapReportResponse | None:
    if user:
        farm = await check_farm_access(db, farm_id, user)
        if not farm:
            return None

    query = select(Device).where(
        Device.farm_id == farm_id,
        Device.kind == DeviceKind.WEATHER_STATION,
        Device.status == DeviceStatus.ACTIVE,
    )
    if station_id:
        query = query.where(Device.id == station_id)

    stations = (await db.scalars(query)).all()
    if not stations:
        return DataGapReportResponse(
            farm_id=farm_id,
            start_date=start_date,
            end_date=end_date,
            threshold_minutes=threshold_minutes,
            total_gaps_count=0,
            total_gap_duration_seconds=0.0,
            overall_completeness_pct=100.0,
            gaps=[],
            stations_summary=[],
        )

    plot_ids = [st.plot_id for st in stations if st.plot_id]
    plots = {}
    if plot_ids:
        plot_items = (await db.scalars(select(Plot).where(Plot.id.in_(plot_ids)))).all()
        plots = {p.id: p.name for p in plot_items}

    threshold_seconds = threshold_minutes * 60
    total_window_seconds = max((end_date - start_date).total_seconds(), 1.0)
    effective_end = min(end_date, now_utc())

    summed = summed_readings(start_date, end_date, lambda row: (row.farm_id == farm_id,))
    spans_of = await station_spans(db, summed, [st.id for st in stations], SUMMARY_SECONDS)

    all_gaps: list[DataGapItem] = []
    stations_summary: list[StationGapSummary] = []

    for st in stations:
        spans = spans_of.get(st.id)
        if spans:
            silences = [
                (start_date, spans[0][0], "ยังไม่มีข้อมูลในช่วงแรกของเวลาที่เลือก"),
                *((before[1], after[0], None) for before, after in zip(spans, spans[1:])),
                (spans[-1][1], effective_end, "สถานีหยุดส่งข้อมูลและยังไม่กลับมา"),
            ]
        else:
            silences = [(start_date, effective_end, "ไม่มีข้อมูลส่งเข้ามาเลยในช่วงที่เลือก")]

        st_gaps: list[DataGapItem] = []
        for gap_start, gap_end, cause in silences:
            seconds = (gap_end - gap_start).total_seconds()
            if seconds < threshold_seconds:
                continue
            if cause is None:
                cause = "สถานีหยุดส่งข้อมูลชั่วคราว" if seconds < 7200 else "สถานีหยุดส่งข้อมูลเป็นเวลานาน"
            st_gaps.append(DataGapItem(
                id=f"gap-{st.device_code}-{len(all_gaps) + len(st_gaps) + 1}",
                station_id=st.id,
                station_code=st.device_code,
                station_name=st.display_name,
                plot_name=plots.get(st.plot_id) if st.plot_id else None,
                gap_start=gap_start,
                gap_end=gap_end,
                duration_seconds=seconds,
                duration_formatted=format_duration_th(seconds),
                severity="CRITICAL" if seconds >= 21600 else "MODERATE" if seconds >= 7200 else "MINOR",
                probable_cause=cause,
            ))
        st_gap_seconds = sum((gap.duration_seconds for gap in st_gaps), 0.0)

        st_completeness = max(0.0, min(100.0, round(((total_window_seconds - st_gap_seconds) / total_window_seconds) * 100.0, 1)))
        stations_summary.append(StationGapSummary(
            station_id=st.id,
            station_code=st.device_code,
            station_name=st.display_name,
            total_gaps=len(st_gaps),
            total_gap_seconds=round(st_gap_seconds, 1),
            completeness_pct=st_completeness,
        ))
        all_gaps.extend(st_gaps)

    all_gaps.sort(key=lambda g: g.gap_start, reverse=True)
    total_gap_sec = sum(g.duration_seconds for g in all_gaps)
    overall_comp = round(sum(s.completeness_pct for s in stations_summary) / len(stations_summary), 1) if stations_summary else 100.0

    return DataGapReportResponse(
        farm_id=farm_id,
        start_date=start_date,
        end_date=end_date,
        threshold_minutes=threshold_minutes,
        total_gaps_count=len(all_gaps),
        total_gap_duration_seconds=round(total_gap_sec, 1),
        overall_completeness_pct=overall_comp,
        gaps=all_gaps,
        stations_summary=stations_summary,
    )


def is_offline_rule():
    return (AlertRule.metric_type == "OFFLINE_TIMEOUT") | (AlertRule.operator == "OFFLINE_TIMEOUT")


async def farms_with_offline_rules(db: AsyncSession) -> list[UUID]:
    return list(await db.scalars(
        select(AlertRule.farm_id).join(Farm, Farm.id == AlertRule.farm_id)
        .where(Farm.status == FarmStatus.ACTIVE, AlertRule.is_active.is_(True), is_offline_rule()).distinct()
    ))


async def check_farm_offline_devices(
    db: AsyncSession,
    farm_id: UUID,
    timeout_seconds: int = 3600,
    user: User | None = None,
    monitoring_since: datetime | None = None,
) -> OfflineCheckResult:
    """Count offline stations and open or resolve OFFLINE_TIMEOUT alerts.

    Each rule uses its own duration_seconds; `timeout_seconds` covers the count and rules without one.
    `monitoring_since` is when the ingestor started: silence before that is our outage, not the device's.
    """
    now = now_utc()
    farm = (
        await check_farm_access(db, farm_id, user) if user
        else await db.scalar(select(Farm).where(Farm.id == farm_id))
    )
    if not farm:
        return OfflineCheckResult(checked_at=now)

    stations = (await db.scalars(
        select(Device).where(
            Device.farm_id == farm_id,
            Device.kind == DeviceKind.WEATHER_STATION,
            Device.status == DeviceStatus.ACTIVE,
        )
    )).all()
    rules = (await db.scalars(
        select(AlertRule).where(AlertRule.farm_id == farm_id, is_offline_rule())
    )).all()
    open_events = {
        (event.rule_id, event.station_id): event
        for event in (await db.scalars(
            select(AlertEvent).where(
                AlertEvent.rule_id.in_([rule.id for rule in rules]),
                AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED]),
            )
        )).all()
    }

    last_readings = await last_reading_times(db, [st.id for st in stations])
    health_of = await latest_health(db, [st.id for st in stations])

    offline_codes: list[str] = []
    alerts_triggered = 0
    for st in stations:
        health = health_of.get(st.id)
        seen = [last_readings.get(st.id), as_utc(health.recorded_at) if health else None]
        last_seen = max((at for at in seen if at is not None), default=None)
        if last_seen is None or (now - last_seen).total_seconds() > timeout_seconds:
            offline_codes.append(st.device_code)

        silent_since = max(
            last_seen or as_utc(st.created_at),
            monitoring_since or datetime.min.replace(tzinfo=timezone.utc),
        )
        silent_seconds = (now - silent_since).total_seconds()
        if last_seen is None:
            title, reason = "ยังไม่เคยส่งข้อมูล", "ยังไม่เคยส่งข้อมูลเข้ามา รอมาแล้ว"
        else:
            title, reason = "ขาดการติดต่อ", "ไม่ได้ส่งข้อมูลมา"
        for rule in rules:
            limit_seconds = max(60, rule.duration_seconds) if rule.duration_seconds else timeout_seconds
            event = open_events.get((rule.id, st.id))
            if event is not None:
                if last_seen is not None and (now - last_seen).total_seconds() <= limit_seconds:
                    event.state = AlertState.RESOLVED
                    event.resolved_at = now
                    event.resolve_reason = "สถานีกลับมาส่งข้อมูลตามปกติแล้ว"
                    event.updated_at = now
                continue
            if not rule.is_active or silent_seconds <= limit_seconds:
                continue
            if (rule.plot_id and rule.plot_id != st.plot_id) or (rule.station_id and rule.station_id != st.id):
                continue
            db.add(AlertEvent(
                tenant_id=farm.tenant_id,
                farm_id=farm_id,
                rule_id=rule.id,
                station_id=st.id,
                source_device_id=st.id,
                plot_id=st.plot_id,
                severity=rule.severity or AlertSeverity.CRITICAL,
                state=AlertState.OPEN,
                triggered_value=round(silent_seconds / 60.0, 1),
                title=f"สถานี {st.device_code} {title}",
                message=f"{st.display_name} {reason} {format_duration_th(silent_seconds)} (แจ้งเตือนเมื่อเกิน {format_duration_th(limit_seconds)})",
                created_at=now,
            ))
            alerts_triggered += 1

    await db.commit()

    return OfflineCheckResult(
        checked_at=now,
        total_devices_checked=len(stations),
        offline_devices_count=len(offline_codes),
        offline_device_codes=offline_codes,
        alerts_triggered=alerts_triggered,
    )
