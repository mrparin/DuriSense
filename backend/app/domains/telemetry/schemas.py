from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

from app.domains.registry.models import GrowthStage
from app.domains.weather.tmd_status import TmdState


class MetricValue(BaseModel):
    metric_key: str
    value: float | None = None
    raw_value: float | None = None
    unit: str
    quality: str = "valid"
    observed_at: datetime


class SensorTelemetrySummary(BaseModel):
    sensor_id: UUID
    sensor_code: str
    display_name: str
    sensor_type: str
    plot_id: UUID | None = None
    plot_name: str | None = None
    metrics: dict[str, MetricValue] = Field(default_factory=dict)
    last_seen: datetime | None = None


class StationRainSummary(BaseModel):
    """Rain in mm. Empty where the station said nothing about rain in that time."""

    last_hour_mm: float | None = None
    today_mm: float | None = None
    yesterday_mm: float | None = None
    week_mm: float | None = None  # today and the six days before
    # Part of it fell while the station was silent, so it may belong to another day, or the total began anew.
    today_quality: str = "valid"


class StationTelemetrySummary(BaseModel):
    station_id: UUID
    station_code: str
    display_name: str
    plot_id: UUID | None = None
    plot_name: str | None = None
    status: str = "OFFLINE"
    battery_pct: float | None = None
    rssi_dbm: int | None = None
    last_seen: datetime | None = None
    metrics: dict[str, MetricValue] = Field(default_factory=dict)
    # Follows from the readings, see DERIVED_METRICS.
    calculated: dict[str, MetricValue] = Field(default_factory=dict)
    rain: StationRainSummary | None = None  # only of a station with a rain gauge


class LatestTelemetryResponse(BaseModel):
    farm_id: UUID
    retrieved_at: datetime
    stations: list[StationTelemetrySummary] = Field(default_factory=list)
    sensors: list[SensorTelemetrySummary] = Field(default_factory=list)


class TimeSeriesPoint(BaseModel):
    timestamp: datetime
    value: float | None = None
    min_value: float | None = None
    max_value: float | None = None
    count: int = 1
    quality: str = "valid"


class TimeSeriesResponse(BaseModel):
    farm_id: UUID
    metric_key: str
    unit: str
    device_id: UUID | None = None
    interval: str = "raw"
    formula: str | None = None  # only for calculated values
    # A point is an average of its interval, except for rain (rainfall_mm): there it is the amount that fell.
    points: list[TimeSeriesPoint] = Field(default_factory=list)


class ExpectedMoisture(BaseModel):
    at: datetime
    value: float
    low: float
    high: float


class ForecastTrackRecord(BaseModel):
    """Earlier forecasts compared with what was measured afterwards."""

    days: int
    checked: int
    mean_error: float
    unchanged_error: float  # the error of simply expecting no change
    in_range: int
    wetted: int  # not compared, because it rained or somebody watered


class DaytimeAir(BaseModel):
    """How strongly the air drew water from the leaves during the daytime hours of the last 24 hours."""

    vpd_kpa: float
    level: str  # LOW, NORMAL, HIGH, VERY_HIGH


class SuggestedLimitItem(BaseModel):
    """A limit for watering that the sensor itself speaks for. Nothing uses it before somebody accepts it for the plot."""

    model_config = ConfigDict(from_attributes=True)

    water_below: float
    full_level: float  # what the soil held one to two days after it got wet
    wettings: int


class WateringNumbers(BaseModel):
    """What a form for a plot holds at the moment; the limits are those of the plot itself."""

    canopy_width_m: float | None = Field(default=None, ge=0.5, le=30)
    emitters_per_tree: int | None = Field(default=None, ge=1, le=50)
    emitter_lph: float | None = Field(default=None, ge=1, le=5000)
    watering_minutes: int | None = Field(default=None, ge=1, le=1440)
    watering_every_days: int | None = Field(default=None, ge=1, le=30)
    growth_stage: GrowthStage | None = None


class WateringPlanItem(BaseModel):
    """Per tree, by the month and by what is set for the plot; empty where the plot lacks a number."""

    model_config = ConfigDict(from_attributes=True)

    needs_litres_a_day: float | None = None
    give_litres_a_day: float | None = None  # with what gets lost on the way
    minutes: int | None = None
    litres: float | None = None  # what the tree gets in those minutes
    lasts_days: float | None = None
    every_days: int | None = None
    should_take_minutes: float | None = None  # to give enough for those days
    # Only while the flower buds are brought out: one watering, given once.
    first_litres_low: float | None = None
    first_litres_high: float | None = None
    first_minutes_low: float | None = None
    first_minutes_high: float | None = None


class RainForWatering(BaseModel):
    """What the rain of the next 24 hours means for a plot that needs water."""

    rain: str  # one of rain_ahead.Rain
    can_wait: bool
    message: str


class SoilMoistureForecast(BaseModel):
    sensor_id: UUID
    sensor_code: str
    display_name: str
    plot_id: UUID | None = None
    plot_name: str | None = None
    # READY; SOIL_WET: too wet for one number; COLLECTING: not enough history yet; NO_NEW_DATA: silent for a day;
    # DOUBTFUL: the newest value cannot come from the soil
    status: str
    measured_at: datetime | None = None
    current: float | None = None
    expected: ExpectedMoisture | None = None
    last_wetting_at: datetime | None = None
    advice: str | None = None  # one of forecast.Advice
    air: DaytimeAir | None = None  # to read only, the advice does not look at it
    confidence: str | None = None  # HIGH, MEDIUM, LOW
    water_below: float | None = None  # as set for the plot; without it there is no advice to water
    suggested_limit: SuggestedLimitItem | None = None
    watering: WateringPlanItem | None = None  # only for a sensor in a plot
    # The same for every growth stage, to show what a change of the stage would mean.
    watering_by_stage: dict[str, WateringPlanItem] = Field(default_factory=dict)
    # Only with the advice to water, and where people do it. The advice itself does not look at the forecast.
    rain: RainForWatering | None = None
    growth_stage: str | None = None
    growth_stage_since: datetime | None = None
    # While water is held back: since when the soil has not got wet. After that: when the first watering was.
    stage_days_from: datetime | None = None
    # Pump times that are switched on for the plot, told while they would spoil the stage.
    pump_schedules_on: int = 0
    auto_watering: bool = False  # the system orders the pump of this plot by itself
    hours_measured: int = 0
    hours_needed: int
    track_record: ForecastTrackRecord | None = None
    # For the chart: the last week as measured, and what was expected a day earlier, on to tomorrow.
    measured: list[TimeSeriesPoint] = Field(default_factory=list)
    expected_line: list[ExpectedMoisture] = Field(default_factory=list)


class SoilMoistureForecastResponse(BaseModel):
    farm_id: UUID
    calculated_at: datetime
    method: str
    version: str
    air_from_hour: int
    air_until_hour: int
    sensors: list[SoilMoistureForecast] = Field(default_factory=list)


class DeviceHealthResponse(BaseModel):
    device_id: UUID
    device_code: str
    display_name: str
    kind: str
    status: str
    battery_pct: float | None = None
    battery_voltage: float | None = None
    rssi_dbm: int | None = None
    uptime_seconds: int | None = None
    firmware_version: str | None = None
    last_seen: datetime | None = None


class DeviceHealthHistoryItem(BaseModel):
    recorded_at: datetime
    battery_pct: float | None = None
    battery_voltage: float | None = None
    battery_status: str = "UNKNOWN"
    rssi_dbm: int | None = None
    status: str = "ONLINE"
    uptime_seconds: int | None = None


class DeviceHealthDetailResponse(BaseModel):
    device_id: UUID
    device_code: str
    display_name: str
    kind: str
    plot_id: UUID | None = None
    plot_name: str | None = None
    status: str = "ONLINE"  # ONLINE, DEGRADED, OFFLINE, NEVER_SEEN
    battery_pct: float | None = None
    battery_voltage: float | None = None
    battery_status: str = "GOOD"  # GOOD, FAIR, LOW, CRITICAL, UNKNOWN
    rssi_dbm: int | None = None
    signal_quality: str = "GOOD"  # EXCELLENT, GOOD, FAIR, POOR, UNKNOWN
    uptime_seconds: int | None = None
    uptime_formatted: str | None = None
    firmware_version: str | None = None
    last_seen: datetime | None = None
    offline_duration_seconds: float | None = None
    recent_history: list[DeviceHealthHistoryItem] = Field(default_factory=list)


class StationHealthSummary(BaseModel):
    station_id: UUID
    station_code: str
    display_name: str
    plot_id: UUID | None = None
    plot_name: str | None = None
    status: str = "ONLINE"
    battery_pct: float | None = None
    battery_status: str = "GOOD"
    rssi_dbm: int | None = None
    signal_quality: str = "GOOD"
    last_seen: datetime | None = None
    assigned_sensor_count: int = 0


class SensorHealthSummary(BaseModel):
    sensor_id: UUID
    sensor_code: str
    display_name: str
    sensor_type: str = "SOIL_7_IN_1"
    plot_id: UUID | None = None
    plot_name: str | None = None
    status: str = "ONLINE"
    last_seen: datetime | None = None


class FarmHealthSummaryResponse(BaseModel):
    farm_id: UUID
    total_stations: int = 0
    total_sensors: int = 0
    online_stations: int = 0
    degraded_stations: int = 0
    offline_stations: int = 0
    never_seen_stations: int = 0
    low_battery_count: int = 0
    weak_signal_count: int = 0
    stations: list[StationHealthSummary] = Field(default_factory=list)
    sensors: list[SensorHealthSummary] = Field(default_factory=list)


class DataGapItem(BaseModel):
    id: str
    station_id: UUID
    station_code: str
    station_name: str
    plot_name: str | None = None
    gap_start: datetime
    gap_end: datetime
    duration_seconds: float
    duration_formatted: str
    severity: str = "MINOR"  # MINOR, MODERATE, CRITICAL
    probable_cause: str = "ไม่มีข้อมูลส่งเข้ามา"


class StationGapSummary(BaseModel):
    station_id: UUID
    station_code: str
    station_name: str
    total_gaps: int = 0
    total_gap_seconds: float = 0.0
    completeness_pct: float = 100.0


class DataGapReportResponse(BaseModel):
    farm_id: UUID
    start_date: datetime
    end_date: datetime
    threshold_minutes: int
    total_gaps_count: int = 0
    total_gap_duration_seconds: float = 0.0
    overall_completeness_pct: float = 100.0
    gaps: list[DataGapItem] = Field(default_factory=list)
    stations_summary: list[StationGapSummary] = Field(default_factory=list)


class OfflineCheckResult(BaseModel):
    checked_at: datetime
    total_devices_checked: int = 0
    offline_devices_count: int = 0
    offline_device_codes: list[str] = Field(default_factory=list)
    alerts_triggered: int = 0


class QuarantineLogItem(BaseModel):
    id: UUID
    topic: str
    message_id: str | None = None
    quarantine_reason: str | None = None
    validation_status: str
    received_at: datetime


class BackupOverview(BaseModel):
    state: str  # OK, WAITING, FAILING, SILENT
    last_backup_at: datetime | None = None
    last_test_at: datetime | None = None
    failing_since: datetime | None = None
    last_error: str | None = None


class TmdOverview(BaseModel):
    state: TmdState
    expires_at: datetime | None = None
    failing_since: datetime | None = None
    last_error: str | None = None


class AdminTelemetryOverview(BaseModel):
    active_stations_count: int
    online_stations_count: int
    total_readings_24h: int
    quarantined_messages_24h: int
    ingestion_rate_per_min: float
    recent_quarantine_logs: list[QuarantineLogItem] = Field(default_factory=list)
    backup: BackupOverview
    tmd: TmdOverview
