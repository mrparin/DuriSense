"use client";

import {
  AlertTriangle,
  BarChart3,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Clock,
  Download,
  Droplets,
  FileSpreadsheet,
  FileText,
  Filter,
  LandPlot,
  Layers,
  LoaderCircle,
  RefreshCw,
  Thermometer,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, apiDownload, apiFetch } from "@/lib/api";

type Farm = {
  id: string;
  name: string;
  timezone: string;
};

type Plot = {
  id: string;
  name: string;
  area_rai: number | null;
  crop_variety: string | null;
};

type DeviceItem = {
  id: string;
  device_code: string;
  display_name: string;
  kind: "WEATHER_STATION" | "SOIL_SENSOR";
  plot_id: string | null;
  status: string;
};

type MetricStatSummary = {
  metric_key: string;
  metric_label_th: string;
  category: "WEATHER" | "SOIL" | "DERIVED" | string;
  unit: string;
  min_value: number | null;
  max_value: number | null;
  avg_value: number | null;
  latest_value: number | null;
  sample_count: number;
  missing_or_suspect_count: number;
};

type PlotReportSummary = {
  plot_id: string;
  plot_name: string;
  crop_variety: string | null;
  area_rai: number | null;
  station_count: number;
  sensor_count: number;
  reading_count: number;
  avg_air_temp: number | null;
  avg_air_humidity: number | null;
  avg_soil_moisture: number | null;
  avg_soil_ph: number | null;
  avg_soil_ec: number | null;
  alerts_count: number;
  activities_count: number;
  irrigation_liters: number;
};

type PeriodBucketSummary = {
  bucket_start: string;
  bucket_label: string;
  avg_air_temp: number | null;
  avg_air_humidity: number | null;
  avg_soil_moisture: number | null;
  avg_soil_ph: number | null;
  avg_vpd_kpa: number | null;
  reading_count: number;
  alerts_count: number;
  activities_count: number;
};

type ActivityBreakdownItem = {
  activity_type: string;
  activity_label_th: string;
  count: number;
  total_volume_liters: number;
  total_amount_kg: number;
  total_harvest_kg: number;
};

type AlertBreakdownItem = {
  id: string;
  title: string;
  severity: string;
  state: string;
  plot_name: string | null;
  station_name: string | null;
  triggered_value: number | null;
  created_at: string;
  resolved_at: string | null;
};

type FarmSummaryReport = {
  farm_id: string;
  farm_name: string;
  timezone: string;
  period: "daily" | "weekly" | "monthly" | "custom";
  period_label_th: string;
  bucket_interval: string;
  start_date: string;
  end_date: string;
  generated_at: string;
  selected_plot_id: string | null;
  selected_plot_name: string | null;
  total_readings: number;
  valid_readings_pct: number;
  data_completeness_pct: number;
  total_data_gaps: number;
  active_stations_count: number;
  active_sensors_count: number;
  alerts_total: number;
  alerts_open: number;
  alerts_critical: number;
  alerts_resolved: number;
  activities_total: number;
  irrigation_count: number;
  total_irrigation_liters: number;
  fertilization_count: number;
  total_fertilizer_kg: number;
  total_harvest_kg: number;
  relay_commands_total: number;
  relay_acknowledged_count: number;
  metrics_summary: MetricStatSummary[];
  plots_summary: PlotReportSummary[];
  period_buckets: PeriodBucketSummary[];
  activities_breakdown: ActivityBreakdownItem[];
  recent_alerts: AlertBreakdownItem[];
};

type ExportDatasetType = "TELEMETRY" | "SUMMARY" | "ACTIVITIES" | "ALERTS";
type ExportFileFormat = "XLSX" | "CSV";
type ExportJobStatus = "QUEUED" | "READY" | "FAILED";

type ExportJobItem = {
  id: string;
  farm_id: string;
  farm_name: string;
  plot_id: string | null;
  plot_name: string | null;
  device_id: string | null;
  device_name: string | null;
  dataset_type: ExportDatasetType;
  file_format: ExportFileFormat;
  period_type: string | null;
  interval_bucket: string;
  metric_keys: string[] | null;
  start_date: string;
  end_date: string;
  timezone: string;
  status: ExportJobStatus;
  row_count: number;
  file_size_bytes: number | null;
  file_name: string;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
  download_url: string;
};

const SELECTABLE_METRICS: Array<{ key: string; label: string; group: "WEATHER" | "SOIL" }> = [
  { key: "air_temperature", label: "อุณหภูมิอากาศ (°C)", group: "WEATHER" },
  { key: "air_relative_humidity", label: "ความชื้นสัมพัทธ์อากาศ (%RH)", group: "WEATHER" },
  { key: "wind_speed_avg_5m", label: "ความเร็วลมเฉลี่ย (m/s)", group: "WEATHER" },
  { key: "wind_direction_deg", label: "ทิศทางลม (องศา)", group: "WEATHER" },
  { key: "illuminance", label: "ความเข้มแสง (lux)", group: "WEATHER" },
  { key: "soil_temperature", label: "อุณหภูมิดิน (°C)", group: "SOIL" },
  { key: "soil_moisture", label: "ความชื้นในดิน (%)", group: "SOIL" },
  { key: "soil_ec", label: "การนำไฟฟ้าดิน EC (µS/cm)", group: "SOIL" },
  { key: "soil_ph", label: "กรด-ด่างดิน pH", group: "SOIL" },
  { key: "soil_n", label: "ไนโตรเจน N (mg/kg)", group: "SOIL" },
  { key: "soil_p", label: "ฟอสฟอรัส P (mg/kg)", group: "SOIL" },
  { key: "soil_k", label: "โพแทสเซียม K (mg/kg)", group: "SOIL" },
];

const DATASET_LABELS: Record<ExportDatasetType, string> = {
  TELEMETRY: "ข้อมูลเซนเซอร์ (Telemetry)",
  SUMMARY: "รายงานสรุปภาพรวมสวน (Summary)",
  ACTIVITIES: "บันทึกกิจกรรมดูแลสวน (Activities)",
  ALERTS: "ประวัติการแจ้งเตือน (Alerts)",
};

function toLocalInputValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatThaiDateTime(iso: string | null): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("th-TH", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatBytes(bytes: number | null): string {
  if (bytes === null || bytes === undefined) return "-";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatNum(val: number | null | undefined, digits = 2): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "-";
  return val.toLocaleString("th-TH", { minimumFractionDigits: 0, maximumFractionDigits: digits });
}

export function ReportsCenter() {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [farmId, setFarmId] = useState<string>("");
  const [plots, setPlots] = useState<Plot[]>([]);
  const [devices, setDevices] = useState<DeviceItem[]>([]);

  // Shared top-level filters
  const [activeTab, setActiveTab] = useState<"summary" | "export">("summary");
  const [selectedPlotId, setSelectedPlotId] = useState<string>("all");

  // Summary Report state
  const [summaryPeriod, setSummaryPeriod] = useState<"daily" | "weekly" | "monthly" | "custom">("daily");
  const [customSummaryStart, setCustomSummaryStart] = useState<string>(() =>
    toLocalInputValue(new Date(Date.now() - 7 * 24 * 3600 * 1000)),
  );
  const [customSummaryEnd, setCustomSummaryEnd] = useState<string>(() => toLocalInputValue(new Date()));
  const [metricCategoryFilter, setMetricCategoryFilter] = useState<"ALL" | "WEATHER" | "SOIL" | "DERIVED">("ALL");
  const [report, setReport] = useState<FarmSummaryReport | null>(null);
  const [reportLoading, setReportLoading] = useState<boolean>(true);
  const [reportError, setReportError] = useState<string>("");

  // Export Builder & History state
  const [datasetType, setDatasetType] = useState<ExportDatasetType>("TELEMETRY");
  const [fileFormat, setFileFormat] = useState<ExportFileFormat>("XLSX");
  const [exportDeviceId, setExportDeviceId] = useState<string>("all");
  const [intervalBucket, setIntervalBucket] = useState<"raw" | "5m" | "15m" | "1h" | "1d">("raw");
  const [exportStart, setExportStart] = useState<string>(() =>
    toLocalInputValue(new Date(Date.now() - 24 * 3600 * 1000)),
  );
  const [exportEnd, setExportEnd] = useState<string>(() => toLocalInputValue(new Date()));
  const [selectedMetrics, setSelectedMetrics] = useState<string[]>(() =>
    SELECTABLE_METRICS.map((m) => m.key),
  );
  const [exportStatusFilter, setExportStatusFilter] = useState<"ALL" | ExportJobStatus>("ALL");
  const [exportJobs, setExportJobs] = useState<ExportJobItem[]>([]);
  const [jobsLoading, setJobsLoading] = useState<boolean>(false);
  const [exportSubmitting, setExportSubmitting] = useState<boolean>(false);
  const [downloadingId, setDownloadingId] = useState<string>("");
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);

  const showToast = useCallback((kind: "success" | "error", message: string) => {
    setToast({ kind, message });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(timer);
  }, [toast]);

  // 1. Load Farms
  useEffect(() => {
    let active = true;
    apiFetch<Farm[]>("/farms")
      .then((list) => {
        if (!active) return;
        setFarms(list);
        if (list.length > 0) {
          setFarmId(list[0].id);
        } else {
          setReportLoading(false);
        }
      })
      .catch((err) => {
        if (!active) return;
        setReportError(err instanceof ApiError ? err.message : "ไม่สามารถโหลดข้อมูลสวนได้");
        setReportLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  // 2. Load Plots & Devices when farm changes
  useEffect(() => {
    if (!farmId) return;
    let active = true;
    Promise.all([
      apiFetch<Plot[]>(`/farms/${farmId}/plots`).catch(() => [] as Plot[]),
      apiFetch<DeviceItem[]>(`/devices?farm_id=${farmId}`).catch(() => [] as DeviceItem[]),
    ]).then(([plotList, deviceList]) => {
      if (!active) return;
      setPlots(plotList);
      setDevices(deviceList.filter((d) => d.status === "ACTIVE"));
    });
    return () => {
      active = false;
    };
  }, [farmId]);

  // 3. Load Summary Report
  const fetchSummaryReport = useCallback(async () => {
    if (!farmId) return;
    setReportLoading(true);
    setReportError("");
    try {
      const qs = new URLSearchParams({ period: summaryPeriod });
      if (selectedPlotId !== "all") {
        qs.set("plot_id", selectedPlotId);
      }
      if (summaryPeriod === "custom") {
        const s = new Date(customSummaryStart);
        const e = new Date(customSummaryEnd);
        if (!Number.isNaN(s.getTime()) && !Number.isNaN(e.getTime())) {
          qs.set("start_date", s.toISOString());
          qs.set("end_date", e.toISOString());
        }
      }
      const res = await apiFetch<FarmSummaryReport>(`/farms/${farmId}/reports/summary?${qs.toString()}`);
      setReport(res);
    } catch (err) {
      setReportError(err instanceof ApiError ? err.message : "ไม่สามารถโหลดรายงานสรุปได้");
    } finally {
      setReportLoading(false);
    }
  }, [farmId, summaryPeriod, selectedPlotId, customSummaryStart, customSummaryEnd]);

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    const qs = new URLSearchParams({ period: summaryPeriod });
    if (selectedPlotId !== "all") {
      qs.set("plot_id", selectedPlotId);
    }
    if (summaryPeriod === "custom") {
      const s = new Date(customSummaryStart);
      const e = new Date(customSummaryEnd);
      if (!Number.isNaN(s.getTime()) && !Number.isNaN(e.getTime())) {
        qs.set("start_date", s.toISOString());
        qs.set("end_date", e.toISOString());
      }
    }
    apiFetch<FarmSummaryReport>(`/farms/${farmId}/reports/summary?${qs.toString()}`)
      .then((res) => {
        if (!active) return;
        setReport(res);
        setReportError("");
      })
      .catch((err) => {
        if (!active) return;
        setReportError(err instanceof ApiError ? err.message : "ไม่สามารถโหลดรายงานสรุปได้");
      })
      .finally(() => {
        if (active) setReportLoading(false);
      });
    return () => {
      active = false;
    };
  }, [farmId, summaryPeriod, selectedPlotId, customSummaryStart, customSummaryEnd]);

  // 4. Load Export Jobs History
  const fetchExportJobs = useCallback(async () => {
    if (!farmId) return;
    setJobsLoading(true);
    try {
      const qs = new URLSearchParams({ limit: "25" });
      if (exportStatusFilter !== "ALL") {
        qs.set("status", exportStatusFilter);
      }
      const items = await apiFetch<ExportJobItem[]>(`/farms/${farmId}/exports?${qs.toString()}`);
      setExportJobs(items);
    } catch {
      // ignore background list error
    } finally {
      setJobsLoading(false);
    }
  }, [farmId, exportStatusFilter]);

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    const qs = new URLSearchParams({ limit: "25" });
    if (exportStatusFilter !== "ALL") {
      qs.set("status", exportStatusFilter);
    }
    apiFetch<ExportJobItem[]>(`/farms/${farmId}/exports?${qs.toString()}`)
      .then((items) => {
        if (active) setExportJobs(items);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [farmId, exportStatusFilter]);

  // Quick export from Summary tab
  async function handleQuickSummaryExport(format: ExportFileFormat) {
    if (!farmId) return;
    setDownloadingId(`quick-${format}`);
    try {
      const body: Record<string, unknown> = {
        dataset_type: "SUMMARY",
        file_format: format,
        period_type: summaryPeriod,
        plot_id: selectedPlotId !== "all" ? selectedPlotId : null,
      };
      if (summaryPeriod === "custom") {
        body.start_date = new Date(customSummaryStart).toISOString();
        body.end_date = new Date(customSummaryEnd).toISOString();
      }
      const job = await apiFetch<ExportJobItem>(`/farms/${farmId}/exports`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      if (job.status === "READY") {
        const savedName = await apiDownload(job.download_url, job.file_name);
        showToast("success", `ดาวน์โหลดรายงานสรุป ${savedName} สำเร็จ`);
      } else {
        showToast("error", job.error_message || "ไม่สามารถสร้างไฟล์รายงานสรุปได้");
      }
      await fetchExportJobs();
    } catch (err) {
      showToast("error", err instanceof ApiError ? err.message : "เกิดข้อผิดพลาดในการส่งออกรายงานสรุป");
    } finally {
      setDownloadingId("");
    }
  }

  // Create export job & download from Export tab
  async function handleCreateExportJob(e: React.FormEvent) {
    e.preventDefault();
    if (!farmId) return;

    const startDt = new Date(exportStart);
    const endDt = new Date(exportEnd);
    if (Number.isNaN(startDt.getTime()) || Number.isNaN(endDt.getTime()) || startDt > endDt) {
      showToast("error", "กรุณาระบุช่วงเวลาเริ่มต้นและสิ้นสุดให้ถูกต้อง");
      return;
    }
    if (datasetType === "TELEMETRY" && selectedMetrics.length === 0) {
      showToast("error", "กรุณาเลือกตัวแปรเซนเซอร์อย่างน้อย 1 รายการ");
      return;
    }

    setExportSubmitting(true);
    try {
      const payload = {
        dataset_type: datasetType,
        file_format: fileFormat,
        period_type: "custom",
        plot_id: selectedPlotId !== "all" ? selectedPlotId : null,
        device_id: datasetType === "TELEMETRY" && exportDeviceId !== "all" ? exportDeviceId : null,
        interval_bucket: datasetType === "TELEMETRY" ? intervalBucket : "raw",
        metric_keys:
          datasetType === "TELEMETRY" && selectedMetrics.length < SELECTABLE_METRICS.length
            ? selectedMetrics
            : null,
        start_date: startDt.toISOString(),
        end_date: endDt.toISOString(),
      };
      const job = await apiFetch<ExportJobItem>(`/farms/${farmId}/exports`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      await fetchExportJobs();
      if (job.status === "READY") {
        const savedName = await apiDownload(job.download_url, job.file_name);
        showToast("success", `สร้างและดาวน์โหลดไฟล์ ${savedName} (${job.row_count.toLocaleString("th-TH")} รายการ) สำเร็จ`);
      } else {
        showToast("error", job.error_message || "สร้างไฟล์ส่งออกไม่สำเร็จ");
      }
    } catch (err) {
      showToast("error", err instanceof ApiError ? err.message : "เกิดข้อผิดพลาดในการส่งออกข้อมูล");
    } finally {
      setExportSubmitting(false);
    }
  }

  async function handleDownloadExistingJob(job: ExportJobItem) {
    setDownloadingId(job.id);
    try {
      const savedName = await apiDownload(job.download_url, job.file_name);
      showToast("success", `ดาวน์โหลดไฟล์ ${savedName} สำเร็จ`);
    } catch (err) {
      showToast("error", err instanceof ApiError ? err.message : "ไม่สามารถดาวน์โหลดไฟล์ได้");
    } finally {
      setDownloadingId("");
    }
  }

  function applyExportPreset(days: number) {
    const end = new Date();
    const start = new Date(end.getTime() - days * 24 * 3600 * 1000);
    setExportStart(toLocalInputValue(start));
    setExportEnd(toLocalInputValue(end));
  }

  function toggleMetric(key: string) {
    setSelectedMetrics((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key],
    );
  }

  const currentFarm = useMemo(() => farms.find((f) => f.id === farmId) ?? null, [farms, farmId]);

  const filteredDevicesForPlot = useMemo(() => {
    if (selectedPlotId === "all") return devices;
    return devices.filter((d) => d.plot_id === selectedPlotId);
  }, [devices, selectedPlotId]);

  const filteredMetricsSummary = useMemo(() => {
    if (!report) return [];
    if (metricCategoryFilter === "ALL") return report.metrics_summary;
    return report.metrics_summary.filter((m) => m.category === metricCategoryFilter);
  }, [report, metricCategoryFilter]);

  const keyMetricLookup = useMemo(() => {
    const map: Record<string, MetricStatSummary> = {};
    if (report) {
      for (const m of report.metrics_summary) {
        map[m.metric_key] = m;
      }
    }
    return map;
  }, [report]);

  // SVG Trend Chart Geometry
  const trendChart = useMemo(() => {
    const buckets = report?.period_buckets ?? [];
    if (buckets.length === 0) return null;
    const width = 860;
    const height = 240;
    const padLeft = 48;
    const padRight = 48;
    const padTop = 24;
    const padBottom = 42;
    const innerW = width - padLeft - padRight;
    const innerH = height - padTop - padBottom;

    const moistVals = buckets.map((b) => b.avg_soil_moisture).filter((v): v is number => v !== null);
    const tempVals = buckets.map((b) => b.avg_air_temp).filter((v): v is number => v !== null);

    const moistMin = moistVals.length ? Math.max(0, Math.floor(Math.min(...moistVals) - 5)) : 0;
    const moistMax = moistVals.length ? Math.min(100, Math.ceil(Math.max(...moistVals) + 5)) : 100;
    const tempMin = tempVals.length ? Math.floor(Math.min(...tempVals) - 2) : 20;
    const tempMax = tempVals.length ? Math.ceil(Math.max(...tempVals) + 2) : 40;

    const xFor = (idx: number) =>
      buckets.length === 1 ? padLeft + innerW / 2 : padLeft + (idx / (buckets.length - 1)) * innerW;
    const yMoist = (val: number) =>
      padTop + innerH - ((val - moistMin) / Math.max(1, moistMax - moistMin)) * innerH;
    const yTemp = (val: number) =>
      padTop + innerH - ((val - tempMin) / Math.max(1, tempMax - tempMin)) * innerH;

    const moistPoints = buckets
      .map((b, idx) => (b.avg_soil_moisture !== null ? { x: xFor(idx), y: yMoist(b.avg_soil_moisture), b } : null))
      .filter((p): p is { x: number; y: number; b: PeriodBucketSummary } => p !== null);

    const tempPoints = buckets
      .map((b, idx) => (b.avg_air_temp !== null ? { x: xFor(idx), y: yTemp(b.avg_air_temp), b } : null))
      .filter((p): p is { x: number; y: number; b: PeriodBucketSummary } => p !== null);

    const toPolyline = (pts: Array<{ x: number; y: number }>) =>
      pts.map((p, idx) => `${idx === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");

    return {
      width,
      height,
      padLeft,
      padRight,
      padTop,
      padBottom,
      innerH,
      moistMin,
      moistMax,
      tempMin,
      tempMax,
      moistPath: toPolyline(moistPoints),
      tempPath: toPolyline(tempPoints),
      moistPoints,
      tempPoints,
      buckets,
      xFor,
    };
  }, [report]);

  if (!reportLoading && farms.length === 0) {
    return (
      <section style={{ padding: "2rem", background: "#fff", border: "1px solid var(--line)", borderRadius: "8px" }}>
        <p className="eyebrow">รายงานและส่งออกข้อมูล</p>
        <h2 style={{ fontSize: "1.6rem", marginBottom: "0.5rem" }}>ยังไม่มีสวนในบัญชีของคุณ</h2>
        <p style={{ color: "var(--ink-600)", marginBottom: "1.25rem" }}>
          กรุณาสร้างสวนและแปลงทุเรียนก่อนเพื่อดูรายงานสรุปภาพรวมและส่งออกข้อมูล CSV / XLSX
        </p>
        <Link href="/farms" className="button button--primary">
          ไปยังหน้าจัดการสวนและแปลง
        </Link>
      </section>
    );
  }

  return (
    <div style={{ display: "grid", gap: "1.5rem" }}>
      {/* Toast Notification */}
      {toast && (
        <div
          role="status"
          style={{
            position: "fixed",
            right: "1.25rem",
            bottom: "1.25rem",
            zIndex: 1100,
            maxWidth: "420px",
            padding: "0.9rem 1.15rem",
            borderRadius: "8px",
            background: toast.kind === "success" ? "#083d2a" : "#991b1b",
            color: "#ffffff",
            boxShadow: "0 16px 36px rgba(6, 35, 23, 0.22)",
            display: "flex",
            alignItems: "center",
            gap: "0.65rem",
            fontWeight: 600,
            fontSize: "0.95rem",
          }}
        >
          {toast.kind === "success" ? <CheckCircle2 size={20} /> : <AlertTriangle size={20} />}
          <span>{toast.message}</span>
        </div>
      )}

      {/* Workspace Heading & Global Farm/Plot Scope */}
      <header
        style={{
          background: "#ffffff",
          border: "1px solid var(--line)",
          borderRadius: "8px",
          padding: "1.5rem",
          display: "grid",
          gap: "1.25rem",
        }}
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: "1rem",
          }}
        >
          <div>
            <p className="eyebrow" style={{ marginBottom: "0.35rem" }}>
              Phase 2C • Analytics & Data Export
            </p>
            <h1 style={{ fontSize: "1.85rem", margin: "0 0 0.35rem 0", color: "var(--ink-950)" }}>
              รายงานสรุปภาพรวมและส่งออกข้อมูลสวน
            </h1>
            <p style={{ margin: 0, color: "var(--ink-600)", fontSize: "0.98rem" }}>
              สรุปสถิติสภาพอากาศ สุขภาพดิน กิจกรรมดูแลสวนรายวัน/สัปดาห์/เดือน พร้อมส่งออกไฟล์ Excel (.xlsx) และ CSV มาตรฐานงานวิจัย
            </p>
          </div>

          {/* Farm & Plot Selectors */}
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", alignItems: "center" }}>
            <label style={{ display: "grid", gap: "0.25rem", fontSize: "0.85rem", fontWeight: 700, color: "var(--ink-700)" }}>
              <span>เลือกสวน</span>
              <select
                value={farmId}
                onChange={(e) => {
                  setFarmId(e.target.value);
                  setSelectedPlotId("all");
                  setExportDeviceId("all");
                }}
                style={{
                  minHeight: "44px",
                  minWidth: "200px",
                  padding: "0.45rem 0.75rem",
                  borderRadius: "6px",
                  border: "1px solid var(--line-strong)",
                  background: "#fff",
                  fontWeight: 600,
                }}
              >
                {farms.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "grid", gap: "0.25rem", fontSize: "0.85rem", fontWeight: 700, color: "var(--ink-700)" }}>
              <span>กรองเฉพาะแปลง</span>
              <select
                value={selectedPlotId}
                onChange={(e) => {
                  setSelectedPlotId(e.target.value);
                  setExportDeviceId("all");
                }}
                style={{
                  minHeight: "44px",
                  minWidth: "190px",
                  padding: "0.45rem 0.75rem",
                  borderRadius: "6px",
                  border: "1px solid var(--line-strong)",
                  background: "#fff",
                  fontWeight: 600,
                }}
              >
                <option value="all">ทุกแปลงในสวน ({plots.length})</option>
                {plots.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              onClick={() => {
                fetchSummaryReport();
                fetchExportJobs();
              }}
              style={{
                alignSelf: "flex-end",
                minHeight: "44px",
                padding: "0.5rem 0.9rem",
                borderRadius: "6px",
                border: "1px solid var(--line-strong)",
                background: "var(--canvas-soft)",
                cursor: "pointer",
                display: "inline-flex",
                alignItems: "center",
                gap: "0.45rem",
                fontWeight: 700,
              }}
              title="รีเฟรชข้อมูลรายงาน"
            >
              <RefreshCw size={17} />
              <span>รีเฟรช</span>
            </button>
          </div>
        </div>

        {/* Mode Tabs */}
        <div
          role="tablist"
          aria-label="เลือกรูปแบบการใช้งานรายงาน"
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "0.6rem",
            borderTop: "1px solid var(--line)",
            paddingTop: "1rem",
          }}
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "summary"}
            onClick={() => setActiveTab("summary")}
            style={{
              minHeight: "44px",
              padding: "0.55rem 1.15rem",
              borderRadius: "6px",
              border: activeTab === "summary" ? "1px solid var(--brand-800)" : "1px solid var(--line)",
              background: activeTab === "summary" ? "var(--brand-800)" : "#ffffff",
              color: activeTab === "summary" ? "#ffffff" : "var(--ink-800)",
              fontWeight: 750,
              cursor: "pointer",
              display: "inline-flex",
              alignItems: "center",
              gap: "0.5rem",
            }}
          >
            <BarChart3 size={18} />
            <span>รายงานสรุปภาพรวม (รายวัน / สัปดาห์ / เดือน)</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "export"}
            onClick={() => setActiveTab("export")}
            style={{
              minHeight: "44px",
              padding: "0.55rem 1.15rem",
              borderRadius: "6px",
              border: activeTab === "export" ? "1px solid var(--brand-800)" : "1px solid var(--line)",
              background: activeTab === "export" ? "var(--brand-800)" : "#ffffff",
              color: activeTab === "export" ? "#ffffff" : "var(--ink-800)",
              fontWeight: 750,
              cursor: "pointer",
              display: "inline-flex",
              alignItems: "center",
              gap: "0.5rem",
            }}
          >
            <FileSpreadsheet size={18} />
            <span>ส่งออกข้อมูล CSV / XLSX และประวัติไฟล์ ({exportJobs.length})</span>
          </button>
        </div>
      </header>

      {/* ===================================================================== */}
      {/* TAB 1: SUMMARY REPORTS (DAILY / WEEKLY / MONTHLY)                     */}
      {/* ===================================================================== */}
      {activeTab === "summary" && (
        <div style={{ display: "grid", gap: "1.5rem" }}>
          {/* Period Controls & Quick Export Bar */}
          <section
            style={{
              background: "#ffffff",
              border: "1px solid var(--line)",
              borderRadius: "8px",
              padding: "1.25rem 1.5rem",
              display: "grid",
              gap: "1rem",
            }}
          >
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "1rem",
              }}
            >
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", alignItems: "center" }}>
                <span style={{ fontWeight: 700, color: "var(--ink-700)", marginRight: "0.25rem" }}>
                  รอบรายงานสรุป:
                </span>
                {(
                  [
                    { id: "daily", label: "รายวัน (24 ชม.)" },
                    { id: "weekly", label: "รายสัปดาห์ (7 วัน)" },
                    { id: "monthly", label: "รายเดือน (30 วัน)" },
                    { id: "custom", label: "กำหนดช่วงเวลาเอง" },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSummaryPeriod(item.id)}
                    style={{
                      minHeight: "44px",
                      padding: "0.45rem 0.95rem",
                      borderRadius: "6px",
                      border: summaryPeriod === item.id ? "2px solid var(--brand-700)" : "1px solid var(--line-strong)",
                      background: summaryPeriod === item.id ? "var(--brand-50)" : "#ffffff",
                      color: summaryPeriod === item.id ? "var(--brand-900)" : "var(--ink-800)",
                      fontWeight: 700,
                      cursor: "pointer",
                    }}
                  >
                    {item.label}
                  </button>
                ))}
              </div>

              {/* Quick Export Summary Buttons */}
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.6rem" }}>
                <button
                  type="button"
                  disabled={downloadingId !== "" || reportLoading}
                  onClick={() => handleQuickSummaryExport("XLSX")}
                  style={{
                    minHeight: "44px",
                    padding: "0.5rem 1rem",
                    borderRadius: "6px",
                    border: "1px solid var(--brand-800)",
                    background: "var(--brand-800)",
                    color: "#ffffff",
                    fontWeight: 750,
                    cursor: "pointer",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "0.45rem",
                  }}
                >
                  {downloadingId === "quick-XLSX" ? <LoaderCircle size={17} /> : <FileSpreadsheet size={17} />}
                  <span>ส่งออกรายงานสรุป (.XLSX)</span>
                </button>

                <button
                  type="button"
                  disabled={downloadingId !== "" || reportLoading}
                  onClick={() => handleQuickSummaryExport("CSV")}
                  style={{
                    minHeight: "44px",
                    padding: "0.5rem 1rem",
                    borderRadius: "6px",
                    border: "1px solid var(--line-strong)",
                    background: "#ffffff",
                    color: "var(--ink-950)",
                    fontWeight: 700,
                    cursor: "pointer",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "0.45rem",
                  }}
                >
                  {downloadingId === "quick-CSV" ? <LoaderCircle size={17} /> : <FileText size={17} />}
                  <span>ส่งออก (.CSV)</span>
                </button>
              </div>
            </div>

            {summaryPeriod === "custom" && (
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  gap: "1rem",
                  alignItems: "flex-end",
                  paddingTop: "0.75rem",
                  borderTop: "1px solid var(--line)",
                }}
              >
                <label style={{ display: "grid", gap: "0.25rem", fontSize: "0.88rem", fontWeight: 700 }}>
                  <span>ตั้งแต่เวลา</span>
                  <input
                    type="datetime-local"
                    value={customSummaryStart}
                    onChange={(e) => setCustomSummaryStart(e.target.value)}
                    style={{
                      minHeight: "44px",
                      padding: "0.4rem 0.7rem",
                      borderRadius: "6px",
                      border: "1px solid var(--line-strong)",
                    }}
                  />
                </label>
                <label style={{ display: "grid", gap: "0.25rem", fontSize: "0.88rem", fontWeight: 700 }}>
                  <span>ถึงเวลา</span>
                  <input
                    type="datetime-local"
                    value={customSummaryEnd}
                    onChange={(e) => setCustomSummaryEnd(e.target.value)}
                    style={{
                      minHeight: "44px",
                      padding: "0.4rem 0.7rem",
                      borderRadius: "6px",
                      border: "1px solid var(--line-strong)",
                    }}
                  />
                </label>
              </div>
            )}

            {report && (
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  gap: "1rem",
                  fontSize: "0.88rem",
                  color: "var(--ink-600)",
                  borderTop: "1px solid var(--line)",
                  paddingTop: "0.75rem",
                }}
              >
                <span>
                  <strong>ขอบเขตรายงาน:</strong> {report.farm_name} ({report.selected_plot_name ?? "ทุกแปลงในสวน"})
                </span>
                <span>•</span>
                <span>
                  <strong>ช่วงเวลา:</strong> {formatThaiDateTime(report.start_date)} – {formatThaiDateTime(report.end_date)}
                </span>
                <span>•</span>
                <span>
                  <strong>โซนเวลาสวน:</strong> {report.timezone}
                </span>
              </div>
            )}
          </section>

          {reportLoading ? (
            <div
              style={{
                background: "#fff",
                border: "1px solid var(--line)",
                borderRadius: "8px",
                padding: "3rem",
                textAlign: "center",
                color: "var(--ink-600)",
              }}
            >
              <LoaderCircle size={28} style={{ margin: "0 auto 0.75rem auto" }} />
              กำลังประมวลผลรายงานสรุปภาพรวมสวน...
            </div>
          ) : reportError ? (
            <div
              role="alert"
              style={{
                background: "var(--danger-soft)",
                border: "1px solid var(--danger)",
                borderRadius: "8px",
                padding: "1.25rem",
                color: "var(--danger)",
                fontWeight: 700,
              }}
            >
              {reportError}
            </div>
          ) : report ? (
            <>
              {/* 4 Executive Summary KPI Cards */}
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
                  gap: "1rem",
                }}
              >
                {/* KPI 1: Data Quality & Completeness */}
                <article
                  style={{
                    background: "#ffffff",
                    border: "1px solid var(--line)",
                    borderTop: "4px solid var(--brand-600)",
                    borderRadius: "8px",
                    padding: "1.25rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                    <span style={{ fontSize: "0.88rem", fontWeight: 700, color: "var(--ink-600)" }}>
                      ความสมบูรณ์ข้อมูลตรวจวัด
                    </span>
                    <Layers size={18} color="var(--brand-700)" />
                  </div>
                  <div style={{ fontSize: "1.9rem", fontWeight: 800, color: "var(--ink-950)" }}>
                    {formatNum(report.data_completeness_pct, 1)}%
                  </div>
                  <div style={{ fontSize: "0.86rem", color: "var(--ink-600)", marginTop: "0.35rem" }}>
                    รับข้อมูลรวม <strong>{report.total_readings.toLocaleString("th-TH")}</strong> จุด • สัญญาณขาดช่วง{" "}
                    <strong>{report.total_data_gaps}</strong> ครั้ง
                  </div>
                  <div style={{ fontSize: "0.82rem", color: "var(--ink-500)", marginTop: "0.2rem" }}>
                    สถานีอากาศ {report.active_stations_count} จุด • เซนเซอร์ดิน {report.active_sensors_count} จุด
                  </div>
                </article>

                {/* KPI 2: Orchard Microclimate & Soil Highlights */}
                <article
                  style={{
                    background: "#ffffff",
                    border: "1px solid var(--line)",
                    borderTop: "4px solid #2563eb",
                    borderRadius: "8px",
                    padding: "1.25rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                    <span style={{ fontSize: "0.88rem", fontWeight: 700, color: "var(--ink-600)" }}>
                      ค่าเฉลี่ยความชื้นดิน & อากาศ
                    </span>
                    <Droplets size={18} color="#2563eb" />
                  </div>
                  <div style={{ fontSize: "1.9rem", fontWeight: 800, color: "var(--ink-950)" }}>
                    {keyMetricLookup.soil_moisture?.avg_value !== null && keyMetricLookup.soil_moisture?.avg_value !== undefined
                      ? `${formatNum(keyMetricLookup.soil_moisture.avg_value, 1)}%`
                      : "-"}
                  </div>
                  <div style={{ fontSize: "0.86rem", color: "var(--ink-600)", marginTop: "0.35rem" }}>
                    อุณหภูมิอากาศเฉลี่ย{" "}
                    <strong>
                      {keyMetricLookup.air_temperature?.avg_value !== null && keyMetricLookup.air_temperature?.avg_value !== undefined
                        ? `${formatNum(keyMetricLookup.air_temperature.avg_value, 1)} °C`
                        : "-"}
                    </strong>
                  </div>
                  <div style={{ fontSize: "0.82rem", color: "var(--ink-500)", marginTop: "0.2rem" }}>
                    ค่า VPD เฉลี่ย:{" "}
                    <strong>
                      {keyMetricLookup.vpd_kpa?.avg_value !== null && keyMetricLookup.vpd_kpa?.avg_value !== undefined
                        ? `${formatNum(keyMetricLookup.vpd_kpa.avg_value, 2)} kPa`
                        : "รอข้อมูลคู่ Temp/RH"}
                    </strong>
                  </div>
                </article>

                {/* KPI 3: Irrigation, Fertilizer & Harvest */}
                <article
                  style={{
                    background: "#ffffff",
                    border: "1px solid var(--line)",
                    borderTop: "4px solid #d97706",
                    borderRadius: "8px",
                    padding: "1.25rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                    <span style={{ fontSize: "0.88rem", fontWeight: 700, color: "var(--ink-600)" }}>
                      การให้น้ำและกิจกรรมดูแลสวน
                    </span>
                    <ClipboardList size={18} color="#d97706" />
                  </div>
                  <div style={{ fontSize: "1.9rem", fontWeight: 800, color: "var(--ink-950)" }}>
                    {formatNum(report.total_irrigation_liters, 0)} <span style={{ fontSize: "1rem", fontWeight: 700 }}>ลิตร</span>
                  </div>
                  <div style={{ fontSize: "0.86rem", color: "var(--ink-600)", marginTop: "0.35rem" }}>
                    กิจกรรมรวม <strong>{report.activities_total}</strong> ครั้ง • ปุ๋ย{" "}
                    <strong>{formatNum(report.total_fertilizer_kg, 1)}</strong> กก.
                  </div>
                  <div style={{ fontSize: "0.82rem", color: "var(--ink-500)", marginTop: "0.2rem" }}>
                    สั่งงานรีเลย์ยืนยันแล้ว {report.relay_acknowledged_count}/{report.relay_commands_total} ครั้ง • เก็บเกี่ยว{" "}
                    {formatNum(report.total_harvest_kg, 1)} กก.
                  </div>
                </article>

                {/* KPI 4: Alerts Summary */}
                <article
                  style={{
                    background: "#ffffff",
                    border: "1px solid var(--line)",
                    borderTop: `4px solid ${report.alerts_open > 0 ? "var(--danger)" : "var(--success)"}`,
                    borderRadius: "8px",
                    padding: "1.25rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                    <span style={{ fontSize: "0.88rem", fontWeight: 700, color: "var(--ink-600)" }}>
                      เหตุการณ์แจ้งเตือนในรอบนี้
                    </span>
                    <AlertTriangle size={18} color={report.alerts_open > 0 ? "var(--danger)" : "var(--success)"} />
                  </div>
                  <div style={{ fontSize: "1.9rem", fontWeight: 800, color: "var(--ink-950)" }}>
                    {report.alerts_total} <span style={{ fontSize: "1rem", fontWeight: 700 }}>รายการ</span>
                  </div>
                  <div style={{ fontSize: "0.86rem", color: "var(--ink-600)", marginTop: "0.35rem" }}>
                    ค้างดำเนินการ <strong style={{ color: report.alerts_open > 0 ? "var(--danger)" : "inherit" }}>{report.alerts_open}</strong>{" "}
                    • วิกฤต <strong>{report.alerts_critical}</strong>
                  </div>
                  <div style={{ fontSize: "0.82rem", color: "var(--ink-500)", marginTop: "0.2rem" }}>
                    แก้ไขเรียบร้อยแล้ว {report.alerts_resolved} รายการ
                  </div>
                </article>
              </div>

              {/* Trend Chart across Period Buckets */}
              <section
                style={{
                  background: "#ffffff",
                  border: "1px solid var(--line)",
                  borderRadius: "8px",
                  padding: "1.5rem",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "0.75rem",
                    marginBottom: "1rem",
                  }}
                >
                  <div>
                    <h2 style={{ fontSize: "1.25rem", margin: "0 0 0.2rem 0" }}>
                      แนวโน้มความชื้นดินและอุณหภูมิอากาศ ({report.bucket_interval === "1h" ? "เฉลี่ยรายชั่วโมง" : "เฉลี่ยรายวัน"})
                    </h2>
                    <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--ink-600)" }}>
                      เปรียบเทียบการเปลี่ยนแปลงสภาพแวดล้อมควบคู่กับช่วงที่มีกิจกรรมสวนและการแจ้งเตือน
                    </p>
                  </div>
                  <div style={{ display: "flex", gap: "1rem", fontSize: "0.86rem", fontWeight: 700 }}>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem", color: "#2563eb" }}>
                      <span style={{ width: "12px", height: "12px", borderRadius: "50%", background: "#2563eb", display: "inline-block" }} />
                      ความชื้นดินเฉลี่ย (%)
                    </span>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem", color: "#e0633b" }}>
                      <span style={{ width: "12px", height: "12px", borderRadius: "50%", background: "#e0633b", display: "inline-block" }} />
                      อุณหภูมิอากาศเฉลี่ย (°C)
                    </span>
                  </div>
                </div>

                {!trendChart ? (
                  <div
                    style={{
                      padding: "2.25rem",
                      textAlign: "center",
                      background: "var(--canvas-soft)",
                      borderRadius: "6px",
                      color: "var(--ink-600)",
                    }}
                  >
                    ยังไม่มีข้อมูลตรวจวัดในช่วงเวลาที่เลือก
                  </div>
                ) : (
                  <div style={{ overflowX: "auto" }}>
                    <svg
                      viewBox={`0 0 ${trendChart.width} ${trendChart.height}`}
                      style={{ width: "100%", minWidth: "580px", height: "auto" }}
                      role="img"
                      aria-label="กราฟแนวโน้มความชื้นดินและอุณหภูมิอากาศ"
                    >
                      {/* Horizontal Grid Lines */}
                      {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
                        const y = trendChart.padTop + trendChart.innerH * ratio;
                        const moistTick = trendChart.moistMax - (trendChart.moistMax - trendChart.moistMin) * ratio;
                        const tempTick = trendChart.tempMax - (trendChart.tempMax - trendChart.tempMin) * ratio;
                        return (
                          <g key={ratio}>
                            <line
                              x1={trendChart.padLeft}
                              y1={y}
                              x2={trendChart.width - trendChart.padRight}
                              y2={y}
                              stroke="#e5ece8"
                              strokeDasharray="4 4"
                            />
                            <text x={trendChart.padLeft - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#2563eb" fontWeight="700">
                              {moistTick.toFixed(0)}%
                            </text>
                            <text
                              x={trendChart.width - trendChart.padRight + 8}
                              y={y + 4}
                              textAnchor="start"
                              fontSize="11"
                              fill="#e0633b"
                              fontWeight="700"
                            >
                              {tempTick.toFixed(0)}°C
                            </text>
                          </g>
                        );
                      })}

                      {/* Soil Moisture Line */}
                      {trendChart.moistPath && (
                        <path d={trendChart.moistPath} fill="none" stroke="#2563eb" strokeWidth="3" strokeLinecap="round" />
                      )}
                      {trendChart.moistPoints.map((pt, idx) => (
                        <circle key={`m-${idx}`} cx={pt.x} cy={pt.y} r="4" fill="#2563eb">
                          <title>{`${pt.b.bucket_label}: ความชื้นดินเฉลี่ย ${pt.b.avg_soil_moisture}%`}</title>
                        </circle>
                      ))}

                      {/* Air Temp Line */}
                      {trendChart.tempPath && (
                        <path d={trendChart.tempPath} fill="none" stroke="#e0633b" strokeWidth="2.5" strokeDasharray="6 3" />
                      )}
                      {trendChart.tempPoints.map((pt, idx) => (
                        <circle key={`t-${idx}`} cx={pt.x} cy={pt.y} r="3.5" fill="#e0633b">
                          <title>{`${pt.b.bucket_label}: อุณหภูมิอากาศเฉลี่ย ${pt.b.avg_air_temp}°C`}</title>
                        </circle>
                      ))}

                      {/* X-Axis Labels */}
                      {trendChart.buckets.map((b, idx) => {
                        const step = Math.max(1, Math.ceil(trendChart.buckets.length / 7));
                        if (idx % step !== 0 && idx !== trendChart.buckets.length - 1) return null;
                        const x = trendChart.xFor(idx);
                        return (
                          <text
                            key={b.bucket_start}
                            x={x}
                            y={trendChart.height - 12}
                            textAnchor="middle"
                            fontSize="11"
                            fill="#405149"
                          >
                            {b.bucket_label}
                          </text>
                        );
                      })}
                    </svg>
                  </div>
                )}
              </section>

              {/* Metric Statistics Table (Min / Avg / Max / Latest) */}
              <section
                style={{
                  background: "#ffffff",
                  border: "1px solid var(--line)",
                  borderRadius: "8px",
                  padding: "1.5rem",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "0.75rem",
                    marginBottom: "1rem",
                  }}
                >
                  <div>
                    <h2 style={{ fontSize: "1.25rem", margin: "0 0 0.2rem 0" }}>
                      ตารางสถิติตัวแปรตรวจวัด (ต่ำสุด / เฉลี่ย / สูงสุด / ล่าสุด)
                    </h2>
                    <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--ink-600)" }}>
                      สรุปค่าทางสถิติพร้อมหน่วยวัดมาตรฐานและจำนวนข้อมูลผิดปกติหรือขาดหาย
                    </p>
                  </div>

                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
                    {(
                      [
                        { id: "ALL", label: "ทั้งหมด" },
                        { id: "WEATHER", label: "สภาพอากาศ" },
                        { id: "SOIL", label: "ดินและธาตุอาหาร" },
                        { id: "DERIVED", label: "ค่าคำนวณ (VPD)" },
                      ] as const
                    ).map((cat) => (
                      <button
                        key={cat.id}
                        type="button"
                        onClick={() => setMetricCategoryFilter(cat.id)}
                        style={{
                          minHeight: "38px",
                          padding: "0.3rem 0.75rem",
                          borderRadius: "6px",
                          border: metricCategoryFilter === cat.id ? "1px solid var(--brand-800)" : "1px solid var(--line)",
                          background: metricCategoryFilter === cat.id ? "var(--brand-800)" : "var(--canvas-soft)",
                          color: metricCategoryFilter === cat.id ? "#fff" : "var(--ink-800)",
                          fontSize: "0.86rem",
                          fontWeight: 700,
                          cursor: "pointer",
                        }}
                      >
                        {cat.label}
                      </button>
                    ))}
                  </div>
                </div>

                {filteredMetricsSummary.length === 0 ? (
                  <div style={{ padding: "1.75rem", textAlign: "center", color: "var(--ink-600)", background: "var(--canvas-soft)", borderRadius: "6px" }}>
                    ไม่มีข้อมูลตัวแปรในหมวดหมู่นี้สำหรับช่วงเวลาที่เลือก
                  </div>
                ) : (
                  <div style={{ overflowX: "auto" }}>
                    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.94rem" }}>
                      <thead>
                        <tr style={{ background: "var(--canvas-soft)", borderBottom: "2px solid var(--line)" }}>
                          <th style={{ textAlign: "left", padding: "0.75rem" }}>ตัวแปรตรวจวัด</th>
                          <th style={{ textAlign: "left", padding: "0.75rem" }}>หมวดหมู่</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>ต่ำสุด (Min)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>เฉลี่ย (Avg)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>สูงสุด (Max)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>ล่าสุด</th>
                          <th style={{ textAlign: "center", padding: "0.75rem" }}>หน่วย</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>ตัวอย่าง (N)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>ผิดปกติ/ขาด</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredMetricsSummary.map((m) => (
                          <tr key={m.metric_key} style={{ borderBottom: "1px solid var(--line)" }}>
                            <td style={{ padding: "0.75rem", fontWeight: 700 }}>
                              <div>{m.metric_label_th}</div>
                              <div style={{ fontSize: "0.78rem", color: "var(--ink-500)", fontWeight: 500 }}>{m.metric_key}</div>
                            </td>
                            <td style={{ padding: "0.75rem" }}>
                              <span
                                style={{
                                  display: "inline-block",
                                  padding: "0.15rem 0.5rem",
                                  borderRadius: "4px",
                                  fontSize: "0.78rem",
                                  fontWeight: 700,
                                  background:
                                    m.category === "WEATHER"
                                      ? "var(--info-soft)"
                                      : m.category === "SOIL"
                                        ? "var(--brand-50)"
                                        : "var(--warning-soft)",
                                  color:
                                    m.category === "WEATHER"
                                      ? "var(--info)"
                                      : m.category === "SOIL"
                                        ? "var(--brand-800)"
                                        : "var(--warning)",
                                }}
                              >
                                {m.category === "WEATHER" ? "สภาพอากาศ" : m.category === "SOIL" ? "ดิน 7-in-1" : "ค่าคำนวณ"}
                              </span>
                            </td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{formatNum(m.min_value)}</td>
                            <td style={{ padding: "0.75rem", textAlign: "right", fontWeight: 800, color: "var(--brand-800)" }}>
                              {formatNum(m.avg_value)}
                            </td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{formatNum(m.max_value)}</td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{formatNum(m.latest_value)}</td>
                            <td style={{ padding: "0.75rem", textAlign: "center", fontWeight: 600, color: "var(--ink-600)" }}>
                              {m.unit}
                            </td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{m.sample_count.toLocaleString("th-TH")}</td>
                            <td
                              style={{
                                padding: "0.75rem",
                                textAlign: "right",
                                color: m.missing_or_suspect_count > 0 ? "var(--warning)" : "var(--ink-500)",
                                fontWeight: m.missing_or_suspect_count > 0 ? 700 : 400,
                              }}
                            >
                              {m.missing_or_suspect_count}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {/* Plot-by-Plot Comparison Table */}
              <section
                style={{
                  background: "#ffffff",
                  border: "1px solid var(--line)",
                  borderRadius: "8px",
                  padding: "1.5rem",
                }}
              >
                <div style={{ marginBottom: "1rem" }}>
                  <h2 style={{ fontSize: "1.25rem", margin: "0 0 0.2rem 0", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                    <LandPlot size={20} color="var(--brand-700)" />
                    <span>เปรียบเทียบภาพรวมรายแปลงทุเรียน</span>
                  </h2>
                  <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--ink-600)" }}>
                    เปรียบเทียบค่าเฉลี่ยความชื้นดิน pH EC ปริมาณการให้น้ำ และเหตุการณ์แจ้งเตือนแยกตามแปลง
                  </p>
                </div>

                {report.plots_summary.length === 0 ? (
                  <div style={{ padding: "1.5rem", textAlign: "center", color: "var(--ink-600)", background: "var(--canvas-soft)", borderRadius: "6px" }}>
                    ยังไม่มีแปลงในสวนนี้
                  </div>
                ) : (
                  <div style={{ overflowX: "auto" }}>
                    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.93rem" }}>
                      <thead>
                        <tr style={{ background: "var(--canvas-soft)", borderBottom: "2px solid var(--line)" }}>
                          <th style={{ textAlign: "left", padding: "0.75rem" }}>แปลง / พันธุ์</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>พื้นที่ (ไร่)</th>
                          <th style={{ textAlign: "center", padding: "0.75rem" }}>สถานี / เซนเซอร์</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>อากาศเฉลี่ย (°C)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>ความชื้นดิน (%)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>pH ดิน</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>EC (µS/cm)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>ให้น้ำ (ลิตร)</th>
                          <th style={{ textAlign: "right", padding: "0.75rem" }}>กิจกรรม / แจ้งเตือน</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.plots_summary.map((p) => (
                          <tr key={p.plot_id} style={{ borderBottom: "1px solid var(--line)" }}>
                            <td style={{ padding: "0.75rem", fontWeight: 700 }}>
                              <div>{p.plot_name}</div>
                              <div style={{ fontSize: "0.8rem", color: "var(--ink-500)", fontWeight: 500 }}>
                                {p.crop_variety || "ไม่ระบุพันธุ์"}
                              </div>
                            </td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{formatNum(p.area_rai, 1)}</td>
                            <td style={{ padding: "0.75rem", textAlign: "center" }}>
                              {p.station_count} / {p.sensor_count}
                            </td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{formatNum(p.avg_air_temp, 1)}</td>
                            <td style={{ padding: "0.75rem", textAlign: "right", fontWeight: 700, color: "#2563eb" }}>
                              {formatNum(p.avg_soil_moisture, 1)}
                            </td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{formatNum(p.avg_soil_ph, 2)}</td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>{formatNum(p.avg_soil_ec, 0)}</td>
                            <td style={{ padding: "0.75rem", textAlign: "right", fontWeight: 700 }}>
                              {formatNum(p.irrigation_liters, 0)}
                            </td>
                            <td style={{ padding: "0.75rem", textAlign: "right" }}>
                              <span>{p.activities_count} ครั้ง</span>
                              {" / "}
                              <span style={{ color: p.alerts_count > 0 ? "var(--danger)" : "var(--ink-600)", fontWeight: 700 }}>
                                {p.alerts_count} แจ้งเตือน
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {/* Bottom 2-column Operational Breakdown: Activities & Alerts */}
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
                  gap: "1.25rem",
                }}
              >
                <section
                  style={{
                    background: "#ffffff",
                    border: "1px solid var(--line)",
                    borderRadius: "8px",
                    padding: "1.35rem",
                  }}
                >
                  <h3 style={{ fontSize: "1.12rem", marginBottom: "0.85rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                    <ClipboardList size={18} color="var(--brand-700)" />
                    <span>สรุปกิจกรรมดูแลสวนตามประเภท</span>
                  </h3>
                  {report.activities_breakdown.length === 0 ? (
                    <p style={{ color: "var(--ink-600)", margin: 0 }}>ไม่มีบันทึกกิจกรรมสวนในช่วงเวลานี้</p>
                  ) : (
                    <div style={{ display: "grid", gap: "0.6rem" }}>
                      {report.activities_breakdown.map((act) => (
                        <div
                          key={act.activity_type}
                          style={{
                            padding: "0.75rem 0.9rem",
                            borderRadius: "6px",
                            background: "var(--canvas-soft)",
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            gap: "0.75rem",
                          }}
                        >
                          <div>
                            <div style={{ fontWeight: 700 }}>{act.activity_label_th}</div>
                            <div style={{ fontSize: "0.82rem", color: "var(--ink-600)" }}>
                              {act.total_volume_liters > 0 && `น้ำ ${formatNum(act.total_volume_liters, 0)} ลิตร `}
                              {act.total_amount_kg > 0 && `ปุ๋ย/สาร ${formatNum(act.total_amount_kg, 1)} กก. `}
                              {act.total_harvest_kg > 0 && `ผลผลิต ${formatNum(act.total_harvest_kg, 1)} กก.`}
                            </div>
                          </div>
                          <span
                            style={{
                              padding: "0.25rem 0.65rem",
                              borderRadius: "999px",
                              background: "#fff",
                              border: "1px solid var(--line)",
                              fontWeight: 800,
                              fontSize: "0.86rem",
                            }}
                          >
                            {act.count} ครั้ง
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <section
                  style={{
                    background: "#ffffff",
                    border: "1px solid var(--line)",
                    borderRadius: "8px",
                    padding: "1.35rem",
                  }}
                >
                  <h3 style={{ fontSize: "1.12rem", marginBottom: "0.85rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                    <AlertTriangle size={18} color="var(--warning)" />
                    <span>เหตุการณ์แจ้งเตือนล่าสุดในรอบรายงาน</span>
                  </h3>
                  {report.recent_alerts.length === 0 ? (
                    <p style={{ color: "var(--ink-600)", margin: 0 }}>ไม่พบเหตุการณ์แจ้งเตือนผิดปกติในช่วงเวลานี้</p>
                  ) : (
                    <div style={{ display: "grid", gap: "0.6rem" }}>
                      {report.recent_alerts.slice(0, 6).map((al) => (
                        <div
                          key={al.id}
                          style={{
                            padding: "0.75rem 0.9rem",
                            borderRadius: "6px",
                            border: "1px solid var(--line)",
                            background: al.state === "OPEN" ? "var(--danger-soft)" : "#ffffff",
                          }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", fontWeight: 700 }}>
                            <span>{al.title}</span>
                            <span style={{ fontSize: "0.78rem", color: al.severity === "CRITICAL" ? "var(--danger)" : "var(--warning)" }}>
                              {al.severity} • {al.state}
                            </span>
                          </div>
                          <div style={{ fontSize: "0.82rem", color: "var(--ink-600)", marginTop: "0.2rem" }}>
                            {al.plot_name ?? "ทั้งสวน"} • {formatThaiDateTime(al.created_at)}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </div>
            </>
          ) : null}
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 2: CUSTOM CSV / XLSX EXPORT BUILDER & EXPORT JOBS HISTORY          */}
      {/* ===================================================================== */}
      {activeTab === "export" && (
        <div style={{ display: "grid", gap: "1.5rem" }}>
          {/* Export Builder Form */}
          <form
            onSubmit={handleCreateExportJob}
            style={{
              background: "#ffffff",
              border: "1px solid var(--line)",
              borderRadius: "8px",
              padding: "1.5rem",
              display: "grid",
              gap: "1.25rem",
            }}
          >
            <div>
              <h2 style={{ fontSize: "1.3rem", margin: "0 0 0.25rem 0", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <Download size={20} color="var(--brand-700)" />
                <span>กำหนดเงื่อนไขการส่งออกข้อมูล (CSV / XLSX)</span>
              </h2>
              <p style={{ margin: 0, fontSize: "0.92rem", color: "var(--ink-600)" }}>
                ทุกไฟล์ระบุโซนเวลาสวน ({currentFarm?.timezone ?? "Asia/Bangkok"}) เวลา UTC และหน่วยวัดอย่างชัดเจน พร้อมบันทึกประวัติ Audit Log
              </p>
            </div>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))",
                gap: "1rem",
              }}
            >
              {/* Dataset Type */}
              <label style={{ display: "grid", gap: "0.35rem", fontWeight: 700, fontSize: "0.9rem" }}>
                <span>ชุดข้อมูลที่ต้องการส่งออก</span>
                <select
                  value={datasetType}
                  onChange={(e) => setDatasetType(e.target.value as ExportDatasetType)}
                  style={{
                    minHeight: "44px",
                    padding: "0.45rem 0.75rem",
                    borderRadius: "6px",
                    border: "1px solid var(--line-strong)",
                    background: "#fff",
                  }}
                >
                  <option value="TELEMETRY">ข้อมูลเซนเซอร์ (Telemetry)</option>
                  <option value="SUMMARY">รายงานสรุปภาพรวมสวน (Summary 4 ชีต)</option>
                  <option value="ACTIVITIES">บันทึกกิจกรรมดูแลสวน (Activities)</option>
                  <option value="ALERTS">ประวัติเหตุการณ์แจ้งเตือน (Alerts)</option>
                </select>
              </label>

              {/* File Format */}
              <label style={{ display: "grid", gap: "0.35rem", fontWeight: 700, fontSize: "0.9rem" }}>
                <span>รูปแบบไฟล์ผลลัพธ์</span>
                <select
                  value={fileFormat}
                  onChange={(e) => setFileFormat(e.target.value as ExportFileFormat)}
                  style={{
                    minHeight: "44px",
                    padding: "0.45rem 0.75rem",
                    borderRadius: "6px",
                    border: "1px solid var(--line-strong)",
                    background: "#fff",
                  }}
                >
                  <option value="XLSX">Excel (.xlsx) — แยกชีตพร้อมข้อมูลอ้างอิง</option>
                  <option value="CSV">CSV (.csv) — รองรับภาษาไทย UTF-8 BOM</option>
                </select>
              </label>

              {/* Device Filter (only for TELEMETRY) */}
              {datasetType === "TELEMETRY" && (
                <label style={{ display: "grid", gap: "0.35rem", fontWeight: 700, fontSize: "0.9rem" }}>
                  <span>กรองตามอุปกรณ์</span>
                  <select
                    value={exportDeviceId}
                    onChange={(e) => setExportDeviceId(e.target.value)}
                    style={{
                      minHeight: "44px",
                      padding: "0.45rem 0.75rem",
                      borderRadius: "6px",
                      border: "1px solid var(--line-strong)",
                      background: "#fff",
                    }}
                  >
                    <option value="all">ทุกสถานีและเซนเซอร์ดิน ({filteredDevicesForPlot.length})</option>
                    {filteredDevicesForPlot.map((d) => (
                      <option key={d.id} value={d.id}>
                        [{d.kind === "WEATHER_STATION" ? "สถานี" : "ดิน"}] {d.display_name} ({d.device_code})
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {/* Interval Bucket (only for TELEMETRY) */}
              {datasetType === "TELEMETRY" && (
                <label style={{ display: "grid", gap: "0.35rem", fontWeight: 700, fontSize: "0.9rem" }}>
                  <span>ความละเอียดเวลา (Aggregation)</span>
                  <select
                    value={intervalBucket}
                    onChange={(e) => setIntervalBucket(e.target.value as "raw" | "5m" | "15m" | "1h" | "1d")}
                    style={{
                      minHeight: "44px",
                      padding: "0.45rem 0.75rem",
                      borderRadius: "6px",
                      border: "1px solid var(--line-strong)",
                      background: "#fff",
                    }}
                  >
                    <option value="raw">ข้อมูลดิบทุกจุดตรวจวัด (Raw)</option>
                    <option value="5m">เฉลี่ยทุก 5 นาที (Avg/Min/Max)</option>
                    <option value="15m">เฉลี่ยทุก 15 นาที (Avg/Min/Max)</option>
                    <option value="1h">เฉลี่ยรายชั่วโมง (1 ชม.)</option>
                    <option value="1d">เฉลี่ยรายวัน (1 วัน)</option>
                  </select>
                </label>
              )}
            </div>

            {/* Date Range Inputs + Quick Presets */}
            <div
              style={{
                padding: "1rem",
                borderRadius: "6px",
                background: "var(--canvas-soft)",
                border: "1px solid var(--line)",
                display: "grid",
                gap: "0.85rem",
              }}
            >
              <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                <span style={{ fontWeight: 700, fontSize: "0.92rem", display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                  <Calendar size={17} color="var(--brand-700)" />
                  <span>ช่วงเวลาที่ต้องการส่งออก</span>
                </span>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem" }}>
                  {[
                    { label: "24 ชม. ล่าสุด", days: 1 },
                    { label: "7 วันย้อนหลัง", days: 7 },
                    { label: "30 วันย้อนหลัง", days: 30 },
                  ].map((preset) => (
                    <button
                      key={preset.days}
                      type="button"
                      onClick={() => applyExportPreset(preset.days)}
                      style={{
                        minHeight: "36px",
                        padding: "0.25rem 0.7rem",
                        borderRadius: "5px",
                        border: "1px solid var(--line-strong)",
                        background: "#ffffff",
                        fontSize: "0.84rem",
                        fontWeight: 700,
                        cursor: "pointer",
                      }}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "1rem" }}>
                <label style={{ display: "grid", gap: "0.3rem", fontSize: "0.88rem", fontWeight: 700 }}>
                  <span>ตั้งแต่วันที่และเวลา</span>
                  <input
                    type="datetime-local"
                    value={exportStart}
                    onChange={(e) => setExportStart(e.target.value)}
                    required
                    style={{
                      minHeight: "44px",
                      padding: "0.45rem 0.75rem",
                      borderRadius: "6px",
                      border: "1px solid var(--line-strong)",
                      background: "#fff",
                    }}
                  />
                </label>

                <label style={{ display: "grid", gap: "0.3rem", fontSize: "0.88rem", fontWeight: 700 }}>
                  <span>ถึงวันที่และเวลา</span>
                  <input
                    type="datetime-local"
                    value={exportEnd}
                    onChange={(e) => setExportEnd(e.target.value)}
                    required
                    style={{
                      minHeight: "44px",
                      padding: "0.45rem 0.75rem",
                      borderRadius: "6px",
                      border: "1px solid var(--line-strong)",
                      background: "#fff",
                    }}
                  />
                </label>
              </div>
            </div>

            {/* Metric Multi-Select (only for TELEMETRY) */}
            {datasetType === "TELEMETRY" && (
              <div style={{ display: "grid", gap: "0.65rem" }}>
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                  <span style={{ fontWeight: 700, fontSize: "0.92rem", display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                    <Thermometer size={17} color="var(--brand-700)" />
                    <span>เลือกตัวแปรเซนเซอร์ ({selectedMetrics.length}/{SELECTABLE_METRICS.length})</span>
                  </span>
                  <div style={{ display: "flex", gap: "0.5rem" }}>
                    <button
                      type="button"
                      onClick={() => setSelectedMetrics(SELECTABLE_METRICS.map((m) => m.key))}
                      style={{
                        minHeight: "36px",
                        padding: "0.2rem 0.65rem",
                        borderRadius: "5px",
                        border: "1px solid var(--line)",
                        background: "#fff",
                        fontSize: "0.82rem",
                        fontWeight: 700,
                        cursor: "pointer",
                      }}
                    >
                      เลือกทั้งหมด
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedMetrics(SELECTABLE_METRICS.filter((m) => m.group === "SOIL").map((m) => m.key))
                      }
                      style={{
                        minHeight: "36px",
                        padding: "0.2rem 0.65rem",
                        borderRadius: "5px",
                        border: "1px solid var(--line)",
                        background: "#fff",
                        fontSize: "0.82rem",
                        fontWeight: 700,
                        cursor: "pointer",
                      }}
                    >
                      เฉพาะดิน 7-in-1
                    </button>
                  </div>
                </div>

                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fill, minmax(215px, 1fr))",
                    gap: "0.5rem",
                  }}
                >
                  {SELECTABLE_METRICS.map((m) => {
                    const checked = selectedMetrics.includes(m.key);
                    return (
                      <label
                        key={m.key}
                        style={{
                          minHeight: "42px",
                          padding: "0.45rem 0.7rem",
                          borderRadius: "6px",
                          border: checked ? "1px solid var(--brand-700)" : "1px solid var(--line)",
                          background: checked ? "var(--brand-50)" : "#ffffff",
                          display: "flex",
                          alignItems: "center",
                          gap: "0.5rem",
                          fontSize: "0.88rem",
                          fontWeight: checked ? 700 : 500,
                          cursor: "pointer",
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleMetric(m.key)}
                          style={{ width: "18px", height: "18px" }}
                        />
                        <span>{m.label}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "flex-end", gap: "0.75rem", paddingTop: "0.5rem" }}>
              <button
                type="submit"
                disabled={exportSubmitting}
                className="button button--primary"
                style={{
                  minHeight: "46px",
                  padding: "0.6rem 1.4rem",
                  background: "var(--brand-800)",
                  color: "#ffffff",
                  borderRadius: "6px",
                }}
              >
                {exportSubmitting ? <LoaderCircle size={18} /> : <Download size={18} />}
                <span>
                  {exportSubmitting
                    ? "กำลังจัดเตรียมไฟล์ส่งออก..."
                    : `สร้างและดาวน์โหลดไฟล์ .${fileFormat}`}
                </span>
              </button>
            </div>
          </form>

          {/* Export Jobs History Table */}
          <section
            style={{
              background: "#ffffff",
              border: "1px solid var(--line)",
              borderRadius: "8px",
              padding: "1.5rem",
            }}
          >
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "0.75rem",
                marginBottom: "1rem",
              }}
            >
              <div>
                <h2 style={{ fontSize: "1.25rem", margin: "0 0 0.2rem 0", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                  <Clock size={19} color="var(--brand-700)" />
                  <span>ประวัติการส่งออกข้อมูลของสวน</span>
                </h2>
                <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--ink-600)" }}>
                  สามารถดาวน์โหลดไฟล์ย้อนหลังและตรวจสอบสถานะรายการส่งออก (พร้อมดาวน์โหลด / กำลังประมวลผล / ล้มเหลว)
                </p>
              </div>

              <label style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem", fontSize: "0.88rem", fontWeight: 700 }}>
                <Filter size={16} />
                <span>สถานะ:</span>
                <select
                  value={exportStatusFilter}
                  onChange={(e) => setExportStatusFilter(e.target.value as "ALL" | ExportJobStatus)}
                  style={{
                    minHeight: "40px",
                    padding: "0.35rem 0.65rem",
                    borderRadius: "6px",
                    border: "1px solid var(--line-strong)",
                    background: "#fff",
                  }}
                >
                  <option value="ALL">ทุกสถานะ</option>
                  <option value="READY">พร้อมดาวน์โหลด (READY)</option>
                  <option value="QUEUED">กำลังประมวลผล (QUEUED)</option>
                  <option value="FAILED">ล้มเหลว (FAILED)</option>
                </select>
              </label>
            </div>

            {jobsLoading && exportJobs.length === 0 ? (
              <div style={{ padding: "2rem", textAlign: "center", color: "var(--ink-600)" }}>
                กำลังโหลดประวัติการส่งออก...
              </div>
            ) : exportJobs.length === 0 ? (
              <div
                style={{
                  padding: "2rem",
                  textAlign: "center",
                  background: "var(--canvas-soft)",
                  borderRadius: "6px",
                  color: "var(--ink-600)",
                }}
              >
                ยังไม่มีประวัติการสร้างไฟล์ส่งออกในสถานะที่เลือก
              </div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.92rem" }}>
                  <thead>
                    <tr style={{ background: "var(--canvas-soft)", borderBottom: "2px solid var(--line)" }}>
                      <th style={{ textAlign: "left", padding: "0.75rem" }}>วันเวลาที่สร้าง</th>
                      <th style={{ textAlign: "left", padding: "0.75rem" }}>ชุดข้อมูล / ขอบเขต</th>
                      <th style={{ textAlign: "center", padding: "0.75rem" }}>รูปแบบ</th>
                      <th style={{ textAlign: "left", padding: "0.75rem" }}>ช่วงเวลาข้อมูล</th>
                      <th style={{ textAlign: "right", padding: "0.75rem" }}>จำนวนแถว / ขนาด</th>
                      <th style={{ textAlign: "center", padding: "0.75rem" }}>สถานะ</th>
                      <th style={{ textAlign: "right", padding: "0.75rem" }}>การดำเนินการ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {exportJobs.map((job) => (
                      <tr key={job.id} style={{ borderBottom: "1px solid var(--line)" }}>
                        <td style={{ padding: "0.75rem", whiteSpace: "nowrap" }}>
                          {formatThaiDateTime(job.created_at)}
                        </td>
                        <td style={{ padding: "0.75rem" }}>
                          <div style={{ fontWeight: 700 }}>{DATASET_LABELS[job.dataset_type] ?? job.dataset_type}</div>
                          <div style={{ fontSize: "0.8rem", color: "var(--ink-500)" }}>
                            {job.plot_name ?? "ทุกแปลง"}
                            {job.device_name ? ` • ${job.device_name}` : ""}
                            {job.dataset_type === "TELEMETRY" ? ` • ${job.interval_bucket}` : ""}
                          </div>
                        </td>
                        <td style={{ padding: "0.75rem", textAlign: "center" }}>
                          <span
                            style={{
                              display: "inline-block",
                              padding: "0.18rem 0.55rem",
                              borderRadius: "4px",
                              fontWeight: 800,
                              fontSize: "0.78rem",
                              background: job.file_format === "XLSX" ? "var(--brand-50)" : "var(--info-soft)",
                              color: job.file_format === "XLSX" ? "var(--brand-800)" : "var(--info)",
                            }}
                          >
                            {job.file_format}
                          </span>
                        </td>
                        <td style={{ padding: "0.75rem", fontSize: "0.85rem", color: "var(--ink-700)" }}>
                          {formatThaiDateTime(job.start_date)} – {formatThaiDateTime(job.end_date)}
                        </td>
                        <td style={{ padding: "0.75rem", textAlign: "right", whiteSpace: "nowrap" }}>
                          <div style={{ fontWeight: 700 }}>{job.row_count.toLocaleString("th-TH")} รายการ</div>
                          <div style={{ fontSize: "0.78rem", color: "var(--ink-500)" }}>{formatBytes(job.file_size_bytes)}</div>
                        </td>
                        <td style={{ padding: "0.75rem", textAlign: "center" }}>
                          {job.status === "READY" ? (
                            <span
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "0.3rem",
                                padding: "0.22rem 0.6rem",
                                borderRadius: "999px",
                                background: "var(--success-soft)",
                                color: "var(--success)",
                                fontWeight: 700,
                                fontSize: "0.8rem",
                              }}
                            >
                              <CheckCircle2 size={14} />
                              <span>พร้อมดาวน์โหลด</span>
                            </span>
                          ) : job.status === "FAILED" ? (
                            <span
                              title={job.error_message ?? ""}
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "0.3rem",
                                padding: "0.22rem 0.6rem",
                                borderRadius: "999px",
                                background: "var(--danger-soft)",
                                color: "var(--danger)",
                                fontWeight: 700,
                                fontSize: "0.8rem",
                              }}
                            >
                              <XCircle size={14} />
                              <span>ล้มเหลว</span>
                            </span>
                          ) : (
                            <span
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "0.3rem",
                                padding: "0.22rem 0.6rem",
                                borderRadius: "999px",
                                background: "var(--warning-soft)",
                                color: "var(--warning)",
                                fontWeight: 700,
                                fontSize: "0.8rem",
                              }}
                            >
                              <Clock size={14} />
                              <span>กำลังประมวลผล</span>
                            </span>
                          )}
                        </td>
                        <td style={{ padding: "0.75rem", textAlign: "right" }}>
                          {job.status === "READY" && (
                            <button
                              type="button"
                              disabled={downloadingId === job.id}
                              onClick={() => handleDownloadExistingJob(job)}
                              style={{
                                minHeight: "40px",
                                padding: "0.35rem 0.85rem",
                                borderRadius: "6px",
                                border: "1px solid var(--brand-800)",
                                background: "#ffffff",
                                color: "var(--brand-800)",
                                fontWeight: 750,
                                cursor: "pointer",
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "0.35rem",
                              }}
                            >
                              {downloadingId === job.id ? <LoaderCircle size={15} /> : <Download size={15} />}
                              <span>ดาวน์โหลด</span>
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
