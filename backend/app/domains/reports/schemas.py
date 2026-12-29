from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.domains.reports.models import ExportDatasetType, ExportFileFormat, ExportJobStatus


class ExportJobCreateRequest(BaseModel):
    dataset_type: ExportDatasetType = ExportDatasetType.TELEMETRY
    file_format: ExportFileFormat = ExportFileFormat.XLSX
    plot_id: UUID | None = None
    device_id: UUID | None = None
    period_type: str | None = Field(default=None, pattern="^(daily|weekly|monthly|custom)$")
    interval_bucket: str = Field(default="raw", pattern="^(raw|5m|15m|1h|1d)$")
    metric_keys: list[str] | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None


class ExportJobResponse(BaseModel):
    id: UUID
    farm_id: UUID
    farm_name: str
    plot_id: UUID | None = None
    plot_name: str | None = None
    device_id: UUID | None = None
    device_name: str | None = None
    dataset_type: ExportDatasetType
    file_format: ExportFileFormat
    period_type: str | None = None
    interval_bucket: str
    metric_keys: list[str] | None = None
    start_date: datetime
    end_date: datetime
    timezone: str
    status: ExportJobStatus
    row_count: int
    file_size_bytes: int | None = None
    file_name: str
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    download_url: str


class MetricStatSummary(BaseModel):
    metric_key: str
    metric_label_th: str
    category: str  # "WEATHER" | "SOIL" | "DERIVED"
    unit: str
    min_value: float | None = None
    max_value: float | None = None
    avg_value: float | None = None
    latest_value: float | None = None
    total_value: float | None = None  # only for rain, which adds up instead of having an average
    sample_count: int = 0
    missing_or_suspect_count: int = 0
    formula: str | None = None  # only for calculated values


class PlotReportSummary(BaseModel):
    plot_id: UUID
    plot_name: str
    crop_variety: str | None = None
    area_rai: float | None = None
    station_count: int = 0
    sensor_count: int = 0
    reading_count: int = 0
    avg_air_temp: float | None = None
    avg_air_humidity: float | None = None
    avg_soil_moisture: float | None = None
    avg_soil_ph: float | None = None
    avg_soil_ec: float | None = None
    rainfall_mm: float | None = None
    alerts_count: int = 0
    activities_count: int = 0
    irrigation_liters: float = 0.0


class PeriodBucketSummary(BaseModel):
    bucket_start: datetime
    bucket_label: str
    avg_air_temp: float | None = None
    avg_air_humidity: float | None = None
    avg_soil_moisture: float | None = None
    avg_soil_ph: float | None = None
    avg_vpd_kpa: float | None = None
    rainfall_mm: float | None = None
    reading_count: int = 0
    alerts_count: int = 0
    activities_count: int = 0


class ActivityBreakdownItem(BaseModel):
    activity_type: str
    activity_label_th: str
    count: int = 0
    total_volume_liters: float = 0.0
    total_amount_kg: float = 0.0
    total_harvest_kg: float = 0.0


class AlertBreakdownItem(BaseModel):
    id: UUID
    title: str
    severity: str
    state: str
    plot_name: str | None = None
    station_name: str | None = None
    triggered_value: float | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class FarmSummaryReportResponse(BaseModel):
    farm_id: UUID
    farm_name: str
    timezone: str
    period: str  # "daily" | "weekly" | "monthly" | "custom"
    period_label_th: str
    bucket_interval: str  # "1h" | "1d"
    start_date: datetime
    end_date: datetime
    generated_at: datetime
    selected_plot_id: UUID | None = None
    selected_plot_name: str | None = None

    # Executive KPIs
    total_readings: int = 0
    valid_readings_pct: float = 100.0
    data_completeness_pct: float = 100.0
    total_data_gaps: int = 0
    active_stations_count: int = 0
    active_sensors_count: int = 0

    # None when no rain gauge reported in the period.
    total_rainfall_mm: float | None = None
    late_rainfall_mm: float = 0.0  # part of it that fell while the station was silent, so at an unknown time
    rain_gauge_restarted: bool = False  # some rain may be missing from the total

    alerts_total: int = 0
    alerts_open: int = 0
    alerts_critical: int = 0
    alerts_resolved: int = 0

    activities_total: int = 0
    irrigation_count: int = 0
    total_irrigation_liters: float = 0.0
    fertilization_count: int = 0
    total_fertilizer_kg: float = 0.0
    total_harvest_kg: float = 0.0
    relay_commands_total: int = 0
    relay_acknowledged_count: int = 0

    # Detailed Breakdowns
    metrics_summary: list[MetricStatSummary] = Field(default_factory=list)
    plots_summary: list[PlotReportSummary] = Field(default_factory=list)
    period_buckets: list[PeriodBucketSummary] = Field(default_factory=list)
    activities_breakdown: list[ActivityBreakdownItem] = Field(default_factory=list)
    recent_alerts: list[AlertBreakdownItem] = Field(default_factory=list)
