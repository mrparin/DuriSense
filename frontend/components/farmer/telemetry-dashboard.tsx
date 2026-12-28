"use client";

import {
  Battery,
  CloudSun,
  Cpu,
  Droplets,
  Leaf,
  LineChart,
  LoaderCircle,
  Radio,
  RefreshCw,
  Sliders,
  Sun,
  Thermometer,
  Wind,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { DEVICE_STATUS_LABELS } from "./device-labels";

type Farm = { id: string; name: string; timezone: string };
type Plot = { id: string; name: string };

type MetricValue = {
  metric_key: string;
  value: number | null;
  raw_value: number | null;
  unit: string;
  quality: string;
  observed_at: string;
};

type StationSummary = {
  station_id: string;
  station_code: string;
  display_name: string;
  plot_id: string | null;
  plot_name: string | null;
  status: string;
  battery_pct: number | null;
  rssi_dbm: number | null;
  last_seen: string | null;
  metrics: Record<string, MetricValue>;
  calculated: Record<string, MetricValue>;
};

type SensorSummary = {
  sensor_id: string;
  sensor_code: string;
  display_name: string;
  sensor_type: string;
  plot_id: string | null;
  plot_name: string | null;
  last_seen: string | null;
  metrics: Record<string, MetricValue>;
};

type LatestTelemetry = {
  farm_id: string;
  retrieved_at: string;
  stations: StationSummary[];
  sensors: SensorSummary[];
};

type TimeSeriesPoint = {
  timestamp: string;
  value: number | null;
  min_value?: number | null;
  max_value?: number | null;
  count?: number;
  quality?: string;
};

type TimeSeriesData = {
  farm_id: string;
  metric_key: string;
  device_id: string | null;
  unit: string;
  interval: string;
  formula: string | null;
  points: TimeSeriesPoint[];
};

// Used by both the card badge and the chart text. Provisional until a durian specialist confirms it.
const SOIL_MOISTURE_RANGE = { min: 45, max: 60 };

const METRIC_LABELS: Record<string, { label: string; unit: string; icon: typeof Thermometer; color: string; desc: string; digits?: number }> = {
  air_temperature: { label: "อุณหภูมิอากาศ", unit: "°C", icon: Thermometer, color: "#e0633b", desc: "ช่วงเหมาะสม 24-34°C" },
  air_relative_humidity: { label: "ความชื้นอากาศ", unit: "%RH", icon: Droplets, color: "#1982c4", desc: "ช่วงเหมาะสม 60-85%RH" },
  illuminance: { label: "ความเข้มแสง", unit: "lux", icon: Sun, color: "#e89923", desc: "แสงที่ใบใช้สร้างอาหาร" },
  wind_speed_avg_5m: { label: "ความเร็วลมเฉลี่ย", unit: "m/s", icon: Wind, color: "#6a7b82", desc: "ช่วยให้อากาศในทรงพุ่มถ่ายเท" },
  vpd_kpa: { label: "แรงดึงระเหยน้ำของอากาศ (VPD)", unit: "kPa", icon: CloudSun, color: "#c2410c", desc: "ยิ่งสูง อากาศยิ่งดึงน้ำออกจากใบมาก", digits: 2 },
  dew_point: { label: "อุณหภูมิจุดน้ำค้าง", unit: "°C", icon: Droplets, color: "#4f46e5", desc: "เมื่ออากาศเย็นลงถึงอุณหภูมินี้ น้ำค้างจะเริ่มเกาะใบ" },
  soil_temperature: { label: "อุณหภูมิดิน", unit: "°C", icon: Thermometer, color: "#b36200", desc: "ช่วงเหมาะสม 25-30°C" },
  soil_moisture: { label: "ความชื้นดิน", unit: "%", icon: Droplets, color: "#2563eb", desc: `ช่วงเหมาะสม ${SOIL_MOISTURE_RANGE.min}-${SOIL_MOISTURE_RANGE.max}%` },
  soil_ec: { label: "การนำไฟฟ้าของดิน (EC)", unit: "µS/cm", icon: Zap, color: "#8b5cf6", desc: "ช่วงเหมาะสม 800-1500 µS/cm" },
  soil_ph: { label: "ความเป็นกรด-ด่างของดิน (pH)", unit: "pH", icon: Sliders, color: "#10b981", desc: "ช่วงเหมาะสม 5.5-6.5" },
  soil_n: { label: "ไนโตรเจน (N)", unit: "mg/kg", icon: Leaf, color: "#059669", desc: "ช่วยบำรุงใบและยอด" },
  soil_p: { label: "ฟอสฟอรัส (P)", unit: "mg/kg", icon: Leaf, color: "#d97706", desc: "ช่วยให้รากแข็งแรงและสร้างตาดอก" },
  soil_k: { label: "โพแทสเซียม (K)", unit: "mg/kg", icon: Leaf, color: "#7c3aed", desc: "ช่วยขยายผลและเพิ่มความหวาน" },
};

// These two share one chart: the distance between the lines shows how close the air is to dew.
const AIR_PAIR = {
  metric: "air_temperature",
  companion: "dew_point",
  label: "อุณหภูมิอากาศและจุดน้ำค้าง",
  desc: "ยิ่งสองเส้นใกล้กัน อากาศยิ่งชื้น และน้ำค้างยิ่งมีโอกาสเกาะใบ",
};

const chartFor = (metricKey: string) => (metricKey === AIR_PAIR.companion ? AIR_PAIR.metric : metricKey);

export function TelemetryDashboard() {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [farmId, setFarmId] = useState("");
  const [plots, setPlots] = useState<Plot[]>([]);
  const [selectedPlotId, setSelectedPlotId] = useState<string>("all");

  const [telemetry, setTelemetry] = useState<LatestTelemetry | null>(null);
  const [loading, setLoading] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);

  // Time Series States
  const [selectedMetric, setSelectedMetric] = useState<string>("soil_moisture");
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [timeRange, setTimeRange] = useState<"24h" | "7d" | "30d">("24h");
  const [seriesInterval, setSeriesInterval] = useState<"auto" | "raw" | "5m" | "15m" | "1h" | "1d">("auto");
  const [seriesData, setSeriesData] = useState<(TimeSeriesData & { from: number; to: number; companion: TimeSeriesData | null }) | null>(null);
  const [seriesError, setSeriesError] = useState("");
  const [error, setError] = useState("");
  const chartRef = useRef<HTMLElement>(null);

  // Determine effective downsample interval
  const effectiveInterval = useMemo(() => {
    if (seriesInterval !== "auto") return seriesInterval;
    if (timeRange === "24h") return "15m";
    if (timeRange === "7d") return "1h";
    return "1d";
  }, [seriesInterval, timeRange]);

  // Load farms
  useEffect(() => {
    let cancelled = false;
    apiFetch<Farm[]>("/farms")
      .then((items) => {
        if (cancelled) return;
        setFarms(items);
        setFarmId(items[0]?.id || "");
      })
      .catch(() => {
        if (!cancelled) setError("โหลดข้อมูลสวนไม่สำเร็จ");
      });
    return () => { cancelled = true; };
  }, []);

  // Load plots when farmId changes
  useEffect(() => {
    if (!farmId) return;
    apiFetch<Plot[]>(`/farms/${farmId}/plots`)
      .then(setPlots)
      .catch(() => setPlots([]));
  }, [farmId]);

  // Load latest telemetry
  const loadLatestTelemetry = useCallback(async () => {
    if (!farmId) return;
    try {
      const data = await apiFetch<LatestTelemetry>(`/farms/${farmId}/telemetry/latest`);
      setTelemetry(data);
    } catch {
      // keep previous telemetry if temporary network hitch
    } finally {
      setLoading(false);
    }
  }, [farmId]);

  useEffect(() => {
    let active = true;
    if (!farmId) return;
    apiFetch<LatestTelemetry>(`/farms/${farmId}/telemetry/latest`)
      .then((data) => {
        if (active) {
          setTelemetry(data);
          setLoading(false);
        }
      })
      .catch(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [farmId]);

  // Auto-refresh timer
  useEffect(() => {
    if (!autoRefresh || !farmId) return;
    const interval = setInterval(() => {
      loadLatestTelemetry();
      setRefreshTick((t) => t + 1);
    }, 10000); // 10s auto-refresh
    return () => clearInterval(interval);
  }, [autoRefresh, farmId, loadLatestTelemetry]);

  // Filtered stations and sensors by plot
  const filteredStations = useMemo(() => {
    if (!telemetry) return [];
    if (selectedPlotId === "all") return telemetry.stations;
    return telemetry.stations.filter((st) => st.plot_id === selectedPlotId);
  }, [telemetry, selectedPlotId]);

  const filteredSensors = useMemo(() => {
    if (!telemetry) return [];
    if (selectedPlotId === "all") return telemetry.sensors;
    return telemetry.sensors.filter((s) => s.plot_id === selectedPlotId);
  }, [telemetry, selectedPlotId]);

  // Devices that measure the selected metric, within the plot filter
  const isSoilMetric = selectedMetric.startsWith("soil_");
  const chartDevices = useMemo(() => {
    const place = (plotName: string | null) => (plotName ? ` · แปลง ${plotName}` : "");
    return isSoilMetric
      ? filteredSensors.map((s) => ({ id: s.sensor_id, name: s.display_name + place(s.plot_name) }))
      : filteredStations.map((s) => ({ id: s.station_id, name: s.display_name + place(s.plot_name) }));
  }, [isSoilMetric, filteredSensors, filteredStations]);

  // null means every device in the farm combined, which only makes sense without a plot filter
  const chartDevice =
    chartDevices.find((d) => d.id === selectedDeviceId)
    ?? (selectedPlotId === "all" ? null : chartDevices[0] ?? null);
  const chartDeviceId = chartDevice?.id ?? null;
  const plotHasNoDevice = selectedPlotId !== "all" && chartDevice === null;

  const isCharted = (metricKey: string, deviceId: string) =>
    selectedMetric === chartFor(metricKey) && !plotHasNoDevice && (chartDeviceId === null || chartDeviceId === deviceId);

  // The chart sits below every device card, so bring it into view as well.
  // Not smooth: the browser drops a smooth scroll when the chart re-renders partway through it.
  const showChart = (metricKey: string, deviceId: string) => {
    setSelectedMetric(chartFor(metricKey));
    setSelectedDeviceId(deviceId);
    chartRef.current?.scrollIntoView({ block: "start", behavior: "instant" });
  };

  // Load time series
  useEffect(() => {
    let active = true;
    if (!farmId || !selectedMetric || plotHasNoDevice) return;
    const now = new Date();
    let fromTime: Date;
    if (timeRange === "24h") fromTime = new Date(now.getTime() - 24 * 3600 * 1000);
    else if (timeRange === "7d") fromTime = new Date(now.getTime() - 7 * 24 * 3600 * 1000);
    else fromTime = new Date(now.getTime() - 30 * 24 * 3600 * 1000);

    const loadSeries = (metricKey: string) => {
      const qs = new URLSearchParams({
        metric_key: metricKey,
        from_time: fromTime.toISOString(),
        to_time: now.toISOString(),
        interval: effectiveInterval,
      });
      if (chartDeviceId) qs.set("device_id", chartDeviceId);
      return apiFetch<TimeSeriesData>(`/farms/${farmId}/telemetry/series?${qs.toString()}`);
    };

    Promise.all([
      loadSeries(selectedMetric),
      selectedMetric === AIR_PAIR.metric ? loadSeries(AIR_PAIR.companion) : null,
    ])
      .then(([res, companion]) => {
        if (!active) return;
        setSeriesData({ ...res, companion, from: fromTime.getTime(), to: now.getTime() });
        setSeriesError("");
      })
      .catch((err) => {
        if (!active) return;
        setSeriesData(null);
        setSeriesError(err instanceof ApiError ? err.message : "");
      });

    return () => { active = false; };
  }, [farmId, selectedMetric, chartDeviceId, plotHasNoDevice, timeRange, effectiveInterval, refreshTick]);

  // Never draw one device's line under another device's name while the next one loads
  const seriesLoading =
    seriesData !== null
    && (seriesData.farm_id !== farmId
      || seriesData.metric_key !== selectedMetric
      || (seriesData.device_id ?? null) !== chartDeviceId);

  const isAirPair = selectedMetric === AIR_PAIR.metric;

  const calculatedCard = (key: string, station: StationSummary) => (
    <MetricCard
      icon={METRIC_LABELS[key].icon}
      label={METRIC_LABELS[key].label}
      value={station.calculated?.[key]?.value}
      unit={METRIC_LABELS[key].unit}
      digits={METRIC_LABELS[key].digits}
      color={METRIC_LABELS[key].color}
      note="คำนวณจากค่าที่วัด"
      deviceName={station.display_name}
      active={isCharted(key, station.station_id)}
      onClick={() => showChart(key, station.station_id)}
    />
  );

  return (
    <>
      <div className="workspace-heading">
        <div>
          <p className="eyebrow">ข้อมูลล่าสุดจากสวน</p>
          <h1>สภาพอากาศและดินในสวน</h1>
          <p>ดูอากาศ ความชื้นดิน และธาตุอาหารในดินของแต่ละแปลง พร้อมกราฟย้อนหลัง</p>
        </div>
        <div className="workspace-heading__actions" style={{ display: "flex", gap: "var(--space-2)", alignItems: "center" }}>
          <button
            className={`button ${autoRefresh ? "button--secondary" : "button--ghost-light"}`}
            onClick={() => setAutoRefresh((v) => !v)}
            title="กดเพื่อเปิดหรือหยุดการอัปเดตเองทุก 10 วินาที"
          >
            <Radio style={{ width: 16, color: autoRefresh ? "var(--brand-700)" : "inherit" }} />
            {autoRefresh ? "อัปเดตเองทุก 10 วินาที" : "หยุดอัปเดตอยู่"}
          </button>
          <button className="button button--secondary" onClick={() => { loadLatestTelemetry(); setRefreshTick((t) => t + 1); }}>
            <RefreshCw style={{ width: 16 }} />โหลดข้อมูลใหม่
          </button>
        </div>
      </div>

      {/* Farm & Plot Selector Bar */}
      <div className="registry-toolbar" style={{ flexWrap: "wrap", gap: "var(--space-3)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          <label htmlFor="farm-select"><strong>สวน:</strong></label>
          <select
            id="farm-select"
            value={farmId}
            onChange={(e) => { setFarmId(e.target.value); setSelectedPlotId("all"); }}
            style={{ fontWeight: 600 }}
          >
            {farms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          <label htmlFor="plot-select"><strong>แปลง:</strong></label>
          <select
            id="plot-select"
            value={selectedPlotId}
            onChange={(e) => setSelectedPlotId(e.target.value)}
          >
            <option value="all">ทุกแปลงในสวน ({plots.length} แปลง)</option>
            {plots.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>

        <span style={{ marginLeft: "auto", fontSize: 13, color: "var(--ink-600)" }}>
          {telemetry?.retrieved_at ? `โหลดข้อมูลเมื่อ: ${new Date(telemetry.retrieved_at).toLocaleTimeString("th-TH")}` : ""}
        </span>
      </div>

      {error && <div className="form-status form-status--danger">{error}</div>}

      {loading ? (
        <div className="workspace-state"><LoaderCircle className="is-spinning" /><h2>กำลังโหลดข้อมูล...</h2></div>
      ) : (
        <div style={{ display: "grid", gap: "var(--space-6)", marginTop: "var(--space-4)" }}>

          {/* Section 1: Weather Station Overview (All Weather Stations in Farm/Plot) */}
          <section className="registry-surface" style={{ padding: "var(--space-5)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-4)", flexWrap: "wrap", gap: "var(--space-2)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                <CloudSun style={{ color: "var(--brand-700)", width: 24, height: 24 }} />
                <div>
                  <h2 style={{ fontSize: 18, margin: 0 }}>
                    สภาพอากาศ ({filteredStations.length} สถานี)
                  </h2>
                  <span style={{ fontSize: 13, color: "var(--ink-600)" }}>
                    ค่าล่าสุดจากสถานีตรวจอากาศในแต่ละแปลง
                  </span>
                </div>
              </div>
            </div>

            {filteredStations.length === 0 ? (
              <div className="registry-empty" style={{ padding: "var(--space-5)" }}>
                <CloudSun style={{ opacity: 0.4 }} />
                <p>แปลงนี้ยังไม่มีสถานีตรวจอากาศ</p>
              </div>
            ) : (
              <div style={{ display: "grid", gap: "var(--space-4)" }}>
                {filteredStations.map((station) => (
                  <div
                    key={station.station_id}
                    style={{
                      background: "var(--canvas-soft)",
                      border: "1px solid var(--line-strong)",
                      borderRadius: "var(--radius-sm)",
                      padding: "var(--space-4)",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-3)", flexWrap: "wrap" }}>
                      <div>
                        <strong style={{ fontSize: 16, color: "var(--ink-900)" }}>{station.display_name}</strong>
                        <DeviceCaption plotName={station.plot_name} code={station.station_code} />
                      </div>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-3)", alignItems: "center" }}>
                        <LastMeasured at={station.last_seen} loadedAt={telemetry?.retrieved_at} />
                        {station.battery_pct != null && (
                          <span style={{ display: "flex", alignItems: "center", gap: "4px", fontSize: 13, color: "var(--ink-700)" }}>
                            <Battery style={{ width: 16 }} /> {station.battery_pct}%
                          </span>
                        )}
                        <span className={`registry-status ${station.status === "ONLINE" ? "registry-status--active" : "registry-status--off"}`}>
                          {DEVICE_STATUS_LABELS[station.status] ?? "ไม่มีข้อมูล"}
                        </span>
                      </div>
                    </div>

                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))", gap: "var(--space-3)" }}>
                      <MetricCard
                        icon={Thermometer}
                        label="อุณหภูมิอากาศ"
                        value={station.metrics?.air_temperature?.value}
                        unit="°C"
                        color="#e0633b"
                        quality={station.metrics?.air_temperature?.quality}
                        deviceName={station.display_name}
                        active={isCharted("air_temperature", station.station_id)}
                        onClick={() => showChart("air_temperature", station.station_id)}
                      />
                      {calculatedCard("dew_point", station)}
                      <MetricCard
                        icon={Droplets}
                        label="ความชื้นอากาศ"
                        value={station.metrics?.air_relative_humidity?.value}
                        unit="%RH"
                        color="#1982c4"
                        quality={station.metrics?.air_relative_humidity?.quality}
                        deviceName={station.display_name}
                        active={isCharted("air_relative_humidity", station.station_id)}
                        onClick={() => showChart("air_relative_humidity", station.station_id)}
                      />
                      <MetricCard
                        icon={Sun}
                        label="ความเข้มแสง"
                        value={station.metrics?.illuminance?.value}
                        unit="lux"
                        color="#e89923"
                        quality={station.metrics?.illuminance?.quality}
                        deviceName={station.display_name}
                        active={isCharted("illuminance", station.station_id)}
                        onClick={() => showChart("illuminance", station.station_id)}
                      />
                      <MetricCard
                        icon={Wind}
                        label="ความเร็วลม"
                        value={station.metrics?.wind_speed_avg_5m?.value}
                        unit="m/s"
                        color="#6a7b82"
                        quality={station.metrics?.wind_speed_avg_5m?.quality}
                        deviceName={station.display_name}
                        active={isCharted("wind_speed_avg_5m", station.station_id)}
                        onClick={() => showChart("wind_speed_avg_5m", station.station_id)}
                      />
                      {calculatedCard("vpd_kpa", station)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Section 2: Soil Sensors Health & Multi-Depth Grid */}
          <section className="registry-surface" style={{ padding: "var(--space-5)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-4)", flexWrap: "wrap", gap: "var(--space-2)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                <Leaf style={{ color: "var(--brand-700)", width: 24, height: 24 }} />
                <div>
                  <h2 style={{ fontSize: 18, margin: 0 }}>สภาพดินและธาตุอาหาร ({filteredSensors.length} เซนเซอร์)</h2>
                  <span style={{ fontSize: 13, color: "var(--ink-600)" }}>
                    ค่าล่าสุดจากเซนเซอร์วัดดินในแต่ละแปลง
                  </span>
                </div>
              </div>
            </div>

            {filteredSensors.length === 0 ? (
              <div className="registry-empty" style={{ padding: "var(--space-6)" }}>
                <Cpu />
                <h3>แปลงนี้ยังไม่มีเซนเซอร์วัดดิน</h3>
                <p>ไปที่เมนู <Link href="/devices" style={{ color: "var(--brand-700)", textDecoration: "underline" }}>อุปกรณ์</Link> เพื่อเพิ่มเซนเซอร์และบันทึกการติดตั้ง</p>
              </div>
            ) : (
              <div style={{ display: "grid", gap: "var(--space-5)" }}>
                {filteredSensors.map((sensor) => {
                  const m = sensor.metrics;
                  const moisture = m.soil_moisture?.value;
                  const ph = m.soil_ph?.value;
                  const ec = m.soil_ec?.value;

                  return (
                    <div
                      key={sensor.sensor_id}
                      style={{
                        background: "var(--canvas-soft)",
                        border: "1px solid var(--line-strong)",
                        borderRadius: "var(--radius-sm)",
                        padding: "var(--space-4)",
                      }}
                    >
                      {/* Sensor Sub-header */}
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-3)", flexWrap: "wrap" }}>
                        <div>
                          <strong style={{ fontSize: 16, color: "var(--ink-900)" }}>{sensor.display_name}</strong>
                          <DeviceCaption plotName={sensor.plot_name} code={sensor.sensor_code} />
                        </div>
                        <LastMeasured at={sensor.last_seen} loadedAt={telemetry?.retrieved_at} />
                      </div>

                      {/* Sensor Metrics Row */}
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "var(--space-3)" }}>
                        <MetricCard
                          icon={Droplets}
                          label="ความชื้นดิน"
                          value={moisture}
                          unit="%"
                          color="#2563eb"
                          quality={m.soil_moisture?.quality}
                          badge={moisture != null ? (moisture < SOIL_MOISTURE_RANGE.min ? "ดินแห้ง" : moisture > SOIL_MOISTURE_RANGE.max ? "ดินแฉะ" : "เหมาะสม") : undefined}
                          deviceName={sensor.display_name}
                          active={isCharted("soil_moisture", sensor.sensor_id)}
                          onClick={() => showChart("soil_moisture", sensor.sensor_id)}
                        />
                        <MetricCard
                          icon={Sliders}
                          label="กรด-ด่าง (pH)"
                          value={ph}
                          unit="pH"
                          color="#10b981"
                          quality={m.soil_ph?.quality}
                          badge={ph != null ? (ph >= 5.5 && ph <= 6.5 ? "เหมาะสม" : ph < 5.5 ? "กรดจัด" : "สูงกว่าช่วงเหมาะสม") : undefined}
                          deviceName={sensor.display_name}
                          active={isCharted("soil_ph", sensor.sensor_id)}
                          onClick={() => showChart("soil_ph", sensor.sensor_id)}
                        />
                        <MetricCard
                          icon={Zap}
                          label="การนำไฟฟ้า (EC)"
                          value={ec}
                          unit="µS/cm"
                          color="#8b5cf6"
                          quality={m.soil_ec?.quality}
                          deviceName={sensor.display_name}
                          active={isCharted("soil_ec", sensor.sensor_id)}
                          onClick={() => showChart("soil_ec", sensor.sensor_id)}
                        />
                        <MetricCard
                          icon={Thermometer}
                          label="อุณหภูมิดิน"
                          value={m.soil_temperature?.value}
                          unit="°C"
                          color="#b36200"
                          quality={m.soil_temperature?.quality}
                          deviceName={sensor.display_name}
                          active={isCharted("soil_temperature", sensor.sensor_id)}
                          onClick={() => showChart("soil_temperature", sensor.sensor_id)}
                        />
                      </div>

                      {/* NPK Breakdown Row if 7-in-1 */}
                      {sensor.sensor_type === "SOIL_7_IN_1" && (
                        <div style={{ marginTop: "var(--space-3)", padding: "var(--space-2) var(--space-3)", background: "#fff", border: "1px solid var(--line)", borderRadius: "var(--radius-sm)", display: "flex", gap: "var(--space-4)", alignItems: "center", flexWrap: "wrap" }}>
                          <span style={{ fontSize: 13, fontWeight: 700, color: "var(--ink-700)" }}>ธาตุอาหารหลัก:</span>
                          <span style={{ fontSize: 13 }}>ไนโตรเจน (N): <strong>{m.soil_n?.value ?? "-"}</strong> mg/kg</span>
                          <span style={{ fontSize: 13 }}>ฟอสฟอรัส (P): <strong>{m.soil_p?.value ?? "-"}</strong> mg/kg</span>
                          <span style={{ fontSize: 13 }}>โพแทสเซียม (K): <strong>{m.soil_k?.value ?? "-"}</strong> mg/kg</span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Section 3: Interactive Time-Series Charts */}
          <section ref={chartRef} className="registry-surface" style={{ padding: "var(--space-5)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-4)", flexWrap: "wrap", gap: "var(--space-3)" }}>
              <div>
                <h2 style={{ fontSize: 18, margin: 0, display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                  <LineChart style={{ color: "var(--brand-700)", width: 22 }} />
                  กราฟย้อนหลัง: {isAirPair ? AIR_PAIR.label : METRIC_LABELS[selectedMetric]?.label || selectedMetric}
                </h2>
                {!plotHasNoDevice && (
                  <p style={{ fontSize: 14, fontWeight: 600, color: "var(--ink-900)", margin: "4px 0 0" }}>
                    ข้อมูลจาก: {chartDevice?.name ?? (isSoilMetric ? "เซนเซอร์วัดดินทุกตัวในสวนรวมกัน" : "สถานีตรวจอากาศทุกแห่งในสวนรวมกัน")}
                  </p>
                )}
                <p style={{ fontSize: 13, color: "var(--ink-600)", margin: "2px 0 0" }}>
                  {isAirPair ? AIR_PAIR.desc : METRIC_LABELS[selectedMetric]?.desc || ""}
                </p>
              </div>

              {/* Controls: Device, Metric, Downsample Interval, Time Range */}
              <div style={{ display: "flex", minWidth: 0, gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
                {chartDevices.length > 0 && (
                  <select
                    aria-label="อุปกรณ์ที่แสดงในกราฟ"
                    value={chartDeviceId ?? ""}
                    onChange={(e) => setSelectedDeviceId(e.target.value || null)}
                    style={{ fontWeight: 600, padding: "6px 12px", maxWidth: "100%" }}
                  >
                    {selectedPlotId === "all" && <option value="">ทุกตัวในสวนรวมกัน</option>}
                    {chartDevices.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                )}

                <select
                  value={selectedMetric}
                  onChange={(e) => setSelectedMetric(e.target.value)}
                  style={{ fontWeight: 600, padding: "6px 12px" }}
                >
                  {Object.entries(METRIC_LABELS).filter(([k]) => k !== AIR_PAIR.companion).map(([k, item]) => (
                    <option key={k} value={k}>{k === AIR_PAIR.metric ? AIR_PAIR.label : item.label} ({item.unit})</option>
                  ))}
                </select>

                <select
                  value={seriesInterval}
                  onChange={(e) => setSeriesInterval(e.target.value as "auto" | "raw" | "5m" | "15m" | "1h" | "1d")}
                  style={{ fontSize: 13, padding: "6px 10px" }}
                  title="แต่ละจุดบนกราฟเฉลี่ยจากช่วงเวลาเท่าไร"
                >
                  <option value="auto">ให้ระบบเลือกให้ (แนะนำ)</option>
                  <option value="15m">เฉลี่ยทุก 15 นาที (เหมาะกับ 24 ชม.)</option>
                  <option value="1h">เฉลี่ยทุก 1 ชั่วโมง (เหมาะกับ 7 วัน)</option>
                  <option value="1d">เฉลี่ยทุก 1 วัน (เหมาะกับ 30 วัน)</option>
                  <option value="5m">เฉลี่ยทุก 5 นาที</option>
                  <option value="raw">ทุกค่าที่วัดได้ (ไม่เฉลี่ย)</option>
                </select>

                <div className="button-group" style={{ display: "flex", border: "1px solid var(--line-strong)", borderRadius: "var(--radius-sm)", overflow: "hidden" }}>
                  {(["24h", "7d", "30d"] as const).map((r) => (
                    <button
                      key={r}
                      type="button"
                      onClick={() => setTimeRange(r)}
                      style={{
                        padding: "6px 12px",
                        border: 0,
                        background: timeRange === r ? "var(--brand-700)" : "#fff",
                        color: timeRange === r ? "#fff" : "var(--ink-800)",
                        cursor: "pointer",
                        fontWeight: 600,
                        fontSize: 13,
                      }}
                    >
                      {r === "24h" ? "24 ชม." : r === "7d" ? "7 วัน" : "30 วัน"}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Chart Area */}
            {plotHasNoDevice ? (
              <div style={{ height: 200, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-500)" }}>
                <p>แปลงนี้ยังไม่มี{isSoilMetric ? "เซนเซอร์วัดดิน" : "สถานีตรวจอากาศ"} จึงยังไม่มีกราฟให้แสดง</p>
              </div>
            ) : seriesLoading ? (
              <div style={{ width: "100%", minHeight: 240, aspectRatio: "860 / 295", display: "flex", alignItems: "center", justifyContent: "center" }}>
                <LoaderCircle className="is-spinning" />
              </div>
            ) : !seriesData || seriesData.points.length === 0 ? (
              <div style={{ height: 200, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: "var(--ink-500)" }}>
                <LineChart style={{ width: 40, height: 40, opacity: 0.3 }} />
                <p style={{ marginTop: "var(--space-2)", textAlign: "center" }}>{seriesError || "ไม่มีข้อมูลในช่วงเวลาที่เลือก"}</p>
              </div>
            ) : (
              <div>
                {seriesData.companion && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "4px var(--space-5)", marginBottom: "var(--space-2)", fontSize: 13, color: "var(--ink-700)" }}>
                    {[AIR_PAIR.metric, AIR_PAIR.companion].map((key) => (
                      <span key={key}>
                        <LineKey color={METRIC_LABELS[key].color} />
                        <strong>{METRIC_LABELS[key].label}</strong> · {METRIC_LABELS[key].desc}
                      </span>
                    ))}
                  </div>
                )}
                <SimpleSvgChart
                  points={seriesData.points}
                  interval={seriesData.interval}
                  from={seriesData.from}
                  to={seriesData.to}
                  unit={METRIC_LABELS[selectedMetric]?.unit || seriesData.unit}
                  color={METRIC_LABELS[selectedMetric]?.color || "#2563eb"}
                  digits={METRIC_LABELS[selectedMetric]?.digits}
                  companion={seriesData.companion && {
                    label: METRIC_LABELS[AIR_PAIR.companion].label,
                    color: METRIC_LABELS[AIR_PAIR.companion].color,
                    points: seriesData.companion.points,
                    interval: seriesData.companion.interval,
                  }}
                  label={METRIC_LABELS[selectedMetric]?.label}
                />

                {/* Min / Avg / Max Summary Footnotes */}
                <div style={{ display: "flex", gap: "var(--space-4)", marginTop: "var(--space-3)", paddingTop: "var(--space-3)", borderTop: "1px solid var(--line)", fontSize: 13, color: "var(--ink-700)", flexWrap: "wrap" }}>
                  {(() => {
                    const unit = METRIC_LABELS[selectedMetric]?.unit || seriesData.unit;
                    const digits = METRIC_LABELS[selectedMetric]?.digits ?? 1;
                    const main = summarize(seriesData.points);
                    if (!main) return null;
                    const shown = <span>แสดง <strong>{main.count}</strong> จุด ({intervalLabel(seriesData.interval)})</span>;

                    if (seriesData.companion) {
                      const { companion } = seriesData;
                      return (
                        <>
                          {shown}
                          {[seriesData, companion].map(({ metric_key, points }) => {
                            const sum = summarize(points);
                            return (
                              <span key={metric_key}>
                                <LineKey color={METRIC_LABELS[metric_key].color} />
                                {METRIC_LABELS[metric_key].label}:{" "}
                                {sum ? (
                                  <>
                                    ต่ำสุด <strong>{sum.min.toFixed(digits)}</strong> · เฉลี่ย <strong>{sum.avg.toFixed(digits)}</strong> · สูงสุด <strong>{sum.max.toFixed(digits)}</strong> {unit}
                                  </>
                                ) : "ไม่มีข้อมูล"}
                                {metric_key === companion.metric_key && companion.interval !== seriesData.interval && ` (${intervalLabel(companion.interval)})`}
                              </span>
                            );
                          })}
                        </>
                      );
                    }

                    return (
                      <>
                        {shown}
                        <span>ต่ำสุด: <strong style={{ color: "#2563eb" }}>{main.min.toFixed(digits)} {unit}</strong></span>
                        <span>เฉลี่ย: <strong>{main.avg.toFixed(digits)} {unit}</strong></span>
                        <span>สูงสุด: <strong style={{ color: "#e0633b" }}>{main.max.toFixed(digits)} {unit}</strong></span>
                      </>
                    );
                  })()}
                </div>
                {(seriesData.companion ?? seriesData).formula && (
                  <p style={{ margin: "var(--space-2) 0 0", fontSize: 13, color: "var(--ink-600)", overflowWrap: "anywhere" }}>
                    {seriesData.companion ? METRIC_LABELS[AIR_PAIR.companion].label : "ค่านี้"}ไม่ได้มาจากเซนเซอร์โดยตรง ระบบคำนวณจากอุณหภูมิอากาศ (T) และความชื้นอากาศ (RH) ที่สถานีเดียวกันวัดได้ ด้วยสูตร {(seriesData.companion ?? seriesData).formula}
                  </p>
                )}
              </div>
            )}
          </section>

        </div>
      )}
    </>
  );
}

function DeviceCaption({ plotName, code }: { plotName: string | null; code: string }) {
  return (
    <div style={{ fontSize: 13, color: "var(--ink-600)", marginTop: 2 }}>
      {plotName ? `ติดตั้งที่แปลง ${plotName}` : "ยังไม่ได้ระบุแปลง"} · รหัสอุปกรณ์ {code}
    </div>
  );
}

function MetricCard({
  icon: Icon,
  label,
  deviceName,
  value,
  unit,
  color,
  quality,
  badge,
  note,
  digits = 1,
  active = false,
  onClick,
}: {
  icon: typeof Thermometer;
  label: string;
  deviceName: string;
  value?: number | null;
  unit: string;
  color: string;
  quality?: string;
  badge?: string;
  note?: string;
  digits?: number;
  active?: boolean;
  onClick?: () => void;
}) {
  return (
    <div
      onClick={onClick}
      style={{
        background: "#fff",
        border: active ? `2px solid ${color}` : "1px solid var(--line)",
        borderRadius: "var(--radius-sm)",
        padding: "var(--space-3) var(--space-4)",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        cursor: onClick ? "pointer" : "default",
        transition: "box-shadow 0.15s, border-color 0.15s",
        boxShadow: active ? "0 4px 12px rgba(0,0,0,0.06)" : "none",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
        <span style={{ fontSize: 13, color: "var(--ink-600)", fontWeight: 600 }}>{label}</span>
        <Icon style={{ width: 18, height: 18, color }} />
      </div>

      <div style={{ display: "flex", alignItems: "baseline", gap: "6px", margin: "var(--space-2) 0 4px" }}>
        <strong style={{ fontSize: 24, color: "var(--ink-950)", fontFamily: "monospace" }}>
          {value != null ? value.toFixed(digits) : "--"}
        </strong>
        <span style={{ fontSize: 13, color: "var(--ink-600)" }}>{unit}</span>
      </div>

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 11 }}>
        {badge ? (
          <span style={{
            background: badge === "เหมาะสม" ? "var(--brand-100)" : "#fee2e2",
            color: badge === "เหมาะสม" ? "var(--brand-800)" : "#b91c1c",
            padding: "2px 6px",
            borderRadius: 4,
            fontWeight: 700,
          }}>
            {badge}
          </span>
        ) : quality && quality !== "valid" ? (
          <span style={{ color: quality === "calculated" ? "#2563eb" : "#d97706", fontWeight: 600 }}>
            {QUALITY_LABELS[quality] ?? "ควรตรวจสอบ"}
          </span>
        ) : (
          <span style={{ color: "var(--ink-500)" }}>{value == null ? "ไม่มีข้อมูล" : note ?? "วัดได้ปกติ"}</span>
        )}
        {/* No handler of its own: the click bubbles up to the card, and a real button adds keyboard access */}
        {onClick && (
          <button
            type="button"
            aria-label={`ดูกราฟ${label} ${deviceName}`}
            style={{
              padding: "4px 10px",
              border: "1px solid var(--brand-700)",
              borderRadius: 4,
              background: active ? "var(--brand-700)" : "#fff",
              color: active ? "#fff" : "var(--brand-700)",
              fontSize: 12,
              fontWeight: 700,
              cursor: "pointer",
            }}
          >
            ดูกราฟ &darr;
          </button>
        )}
      </div>
    </div>
  );
}

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const INTERVAL_MS: Record<string, number> = { "5m": HOUR / 12, "15m": HOUR / 4, "1h": HOUR, "1d": DAY };
// Same limit as the data gap count in the reports. A device that sends every ten minutes stays below it.
const SILENCE_MS = HOUR / 2;

const formatDay = (time: number) => new Date(time).toLocaleDateString("th-TH", { day: "numeric", month: "short" });

function formatMoment(time: number, interval: string): string {
  if (interval === "1d") return formatDay(time);
  return new Date(time).toLocaleString("th-TH", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

// At most eight round times, counted from midnight.
function timeTicks(start: number, end: number): Array<{ time: number; label: string }> {
  const steps = [HOUR / 12, HOUR / 4, HOUR / 2, HOUR, 2 * HOUR, 4 * HOUR, 12 * HOUR, DAY, 2 * DAY, 5 * DAY];
  const step = steps.find((candidate) => (end - start) / candidate <= 7) ?? 10 * DAY;
  const midnight = new Date(start).setHours(0, 0, 0, 0);
  const ticks = [];
  for (let time = midnight + Math.ceil((start - midnight) / step) * step; time <= end; time += step) {
    const isMidnight = new Date(time).getHours() === 0 && new Date(time).getMinutes() === 0;
    ticks.push({
      time,
      label: isMidnight
        ? formatDay(time)
        : new Date(time).toLocaleTimeString("th-TH", { hour: "2-digit", minute: "2-digit" }),
    });
  }
  return ticks;
}

const intervalLabel = (interval: string) =>
  interval === "15m" ? "เฉลี่ยทุก 15 นาที" :
  interval === "1h" ? "เฉลี่ยทุก 1 ชั่วโมง" :
  interval === "1d" ? "เฉลี่ยทุก 1 วัน" :
  interval === "5m" ? "เฉลี่ยทุก 5 นาที" : "ทุกค่าที่วัดได้";

function summarize(points: TimeSeriesPoint[]) {
  const values = points.map((p) => p.value).filter((v): v is number => v != null);
  if (values.length === 0) return null;
  return {
    count: values.length,
    min: Math.min(...values),
    max: Math.max(...values),
    avg: values.reduce((a, b) => a + b, 0) / values.length,
  };
}

function LineKey({ color }: { color: string }) {
  return (
    <span
      aria-hidden="true"
      style={{ display: "inline-block", width: 18, height: 3, borderRadius: 2, background: color, marginRight: 6, verticalAlign: "middle" }}
    />
  );
}

function measuredPoints(points: TimeSeriesPoint[], longestStep: number) {
  const measured = points.flatMap((p) => (p.value == null ? [] : [{ ...p, value: p.value, time: Date.parse(p.timestamp) }]));
  if (measured.length <= 40) return measured;
  // Rolling average over three neighbours for a calmer line, but never across a period without data
  return measured.map((p, idx) => {
    const prev = measured[idx - 1];
    const next = measured[idx + 1];
    if (!prev || !next || p.time - prev.time > longestStep || next.time - p.time > longestStep) return p;
    return { ...p, value: roundTo((prev.value + p.value * 2 + next.value) / 4, 2) };
  });
}

type ChartCoord = { x: number; y: number; point: ReturnType<typeof measuredPoints>[number] };

// The line stops where data is missing, so it never suggests values that nobody measured.
function unbrokenStretches(coords: ChartCoord[], longestStep: number): ChartCoord[][] {
  const stretches: ChartCoord[][] = [];
  coords.forEach((c, idx) => {
    const before = coords[idx - 1];
    if (before && c.point.time - before.point.time <= longestStep) stretches[stretches.length - 1].push(c);
    else stretches.push([c]);
  });
  return stretches;
}

function SimpleSvgChart({
  points,
  interval,
  from,
  to,
  unit,
  color,
  digits = 1,
  label,
  companion,
}: {
  points: TimeSeriesPoint[];
  interval: string;
  from: number;
  to: number;
  unit: string;
  color: string;
  digits?: number;
  label?: string;
  // A second line in the same unit. It has values only where the first line has them.
  companion?: { label: string; color: string; points: TimeSeriesPoint[]; interval: string } | null;
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const slotMs = INTERVAL_MS[interval] ?? 0; // 0: single readings
  const longestStep = Math.max(slotMs, SILENCE_MS);

  const validPoints = useMemo(() => measuredPoints(points, longestStep), [points, longestStep]);

  const companionData = companion?.points;
  const companionSlotMs = companion ? INTERVAL_MS[companion.interval] ?? 0 : 0;
  const companionStep = Math.max(companionSlotMs, SILENCE_MS);
  const companionPoints = useMemo(() => measuredPoints(companionData ?? [], companionStep), [companionData, companionStep]);

  if (validPoints.length < 2) {
    return (
      <div style={{ height: 160, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-500)" }}>
        {validPoints.length === 1
          ? `มีข้อมูลค่าเดียว (${validPoints[0]?.value} ${unit}) ยังวาดเป็นเส้นกราฟไม่ได้`
          : "ไม่มีข้อมูล"}
      </div>
    );
  }

  const values = [...validPoints, ...companionPoints].map((p) => p.value);
  const minVal = Math.min(...values);
  const maxVal = Math.max(...values);
  const paddingVal = (maxVal - minVal) * 0.12 || 1.0;
  const chartMin = minVal - paddingVal;
  const chartMax = maxVal + paddingVal;
  const valRange = chartMax - chartMin || 1;

  const width = 860;
  const height = 260;
  const padLeft = 48;
  const padRight = 24;
  const padTop = 20;
  const padBottom = 35;

  const chartW = width - padLeft - padRight;
  const chartH = height - padTop - padBottom;
  const yBottom = height - padBottom;

  // The axis covers the whole chosen period, also where nothing was measured. An averaged point stands at the
  // beginning of its hour or day; one of which hardly any time has passed yet counts only when it has data.
  const firstTime = validPoints[0].time;
  const lastTime = validPoints[validPoints.length - 1].time;
  const slotStart = (time: number) => (slotMs ? firstTime + Math.floor((time - firstTime) / slotMs) * slotMs : time);
  const axisStart = Math.min(firstTime, slotStart(slotMs ? from + SILENCE_MS : from));
  const axisEnd = Math.max(lastTime, slotStart(slotMs ? to - SILENCE_MS : to));
  const xFor = (time: number) => padLeft + ((time - axisStart) / (axisEnd - axisStart)) * chartW;

  const yFor = (value: number) => padTop + chartH - ((value - chartMin) / valRange) * chartH;

  const toCoord = (p: ChartCoord["point"]): ChartCoord => ({ x: xFor(Math.max(axisStart, p.time)), y: yFor(p.value), point: p });
  const coords = validPoints.map(toCoord);
  const companionCoords = companionPoints.map(toCoord);

  const segments = unbrokenStretches(coords, longestStep);
  const companionSegments = unbrokenStretches(companionCoords, companionStep);
  const gaps: Array<{ x: number; width: number; label: string }> = [];
  const addGap = (before: number, after: number) => {
    const x = Math.max(padLeft, xFor(before + slotMs / 2));
    const right = Math.min(padLeft + chartW, xFor(after - slotMs / 2));
    const start = formatMoment(before + slotMs, interval);
    const end = formatMoment(interval === "1d" ? after - DAY : Math.min(after, to), interval);
    gaps.push({ x, width: right - x, label: start === end ? start : `${start} ถึง ${end}` });
  };
  if (firstTime - axisStart + slotMs > longestStep) addGap(axisStart - slotMs, firstTime);
  segments.slice(1).forEach((s, idx) => {
    const before = segments[idx];
    addGap(before[before.length - 1].point.time, s[0].point.time);
  });
  if (axisEnd - lastTime + slotMs > longestStep) addGap(lastTime, axisEnd + slotMs);

  // Generate Smooth Catmull-Rom / Bézier Curve Path
  const makeSmoothPath = (pts: ChartCoord[]) => {
    if (pts.length === 0) return "";
    let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[Math.max(0, i - 1)];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = pts[Math.min(pts.length - 1, i + 2)];

      const cp1x = p1.x + (p2.x - p0.x) / 6;
      const cp1y = p1.y + (p2.y - p0.y) / 6;
      const cp2x = p2.x - (p3.x - p1.x) / 6;
      const cp2y = p2.y - (p3.y - p1.y) / 6;

      d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
    }
    return d;
  };

  const lines = segments.filter((s) => s.length > 1);
  const linePath = lines.map(makeSmoothPath).join(" ");
  const companionPath = companionSegments.filter((s) => s.length > 1).map(makeSmoothPath).join(" ");
  const areaPath = lines
    .map((s) => `${makeSmoothPath(s)} L ${s[s.length - 1].x.toFixed(1)} ${yBottom} L ${s[0].x.toFixed(1)} ${yBottom} Z`)
    .join(" ");
  const gradientId = `chart-gradient-${color.replace(/[^a-zA-Z0-9]/g, "")}`;

  // Handle Mouse Move over SVG
  const handleMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const svgX = ((e.clientX - rect.left) / rect.width) * width;
    if (gaps.some((gap) => svgX > gap.x && svgX < gap.x + gap.width)) {
      setHoverIndex(null);
      return;
    }

    // Find closest point by X coordinate
    let closestIdx = 0;
    let minDistance = Infinity;
    coords.forEach((c, idx) => {
      const dist = Math.abs(c.x - svgX);
      if (dist < minDistance) {
        minDistance = dist;
        closestIdx = idx;
      }
    });
    setHoverIndex(closestIdx);
  };

  const activeCoord = hoverIndex != null ? coords[hoverIndex] : null;
  // The averages can cover longer periods than the points of the first line, so take the period this moment lies in.
  const activeCompanion = activeCoord && companionCoords.find(({ point }) =>
    point.time <= activeCoord.point.time && activeCoord.point.time < point.time + Math.max(companionSlotMs, 1));

  // Sample point dots (spaced out if dense)
  const renderDots = (dots: ChartCoord[], stretches: ChartCoord[][], stroke: string, hovered: ChartCoord | null | undefined) => {
    const sampleInterval = Math.max(1, Math.floor(dots.length / 12));
    const lone = new Set(stretches.filter((s) => s.length === 1).map((s) => s[0]));
    return dots.map((c, idx) => {
      const isHovered = c === hovered;
      const isSample = idx === 0 || idx === dots.length - 1 || idx % sampleInterval === 0 || lone.has(c);
      if (!isSample && !isHovered) return null;
      return (
        <g key={idx}>
          <circle
            cx={c.x}
            cy={c.y}
            r={isHovered ? "6" : "3.5"}
            fill={isHovered ? stroke : "#ffffff"}
            stroke={stroke}
            strokeWidth={isHovered ? "3" : "2"}
            style={{ transition: "all 0.15s ease-out" }}
          />
          {isHovered && (
            <circle cx={c.x} cy={c.y} r="10" fill="none" stroke={stroke} strokeWidth="1.5" strokeOpacity="0.4" />
          )}
        </g>
      );
    });
  };

  return (
    <>
      <div style={{ width: "100%", position: "relative", overflowX: "auto" }}>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          style={{ width: "100%", height: "auto", minWidth: 480, cursor: "crosshair" }}
          onMouseMove={handleMouseMove}
          onMouseLeave={() => setHoverIndex(null)}
        >
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity="0.32" />
              <stop offset="70%" stopColor={color} stopOpacity="0.08" />
              <stop offset="100%" stopColor={color} stopOpacity="0.00" />
            </linearGradient>
            <filter id="glow" x="-20%" y="-20%" width="140%" height="140%">
              <feDropShadow dx="0" dy="2" stdDeviation="3" floodColor={color} floodOpacity="0.3" />
            </filter>
          </defs>

          {/* Periods without data */}
          {gaps.map((gap) => (
            <g key={gap.x}>
              <rect x={gap.x} y={padTop} width={gap.width} height={chartH} fill="#e9eeeb">
                <title>{`ไม่มีข้อมูล: ${gap.label}`}</title>
              </rect>
              {gap.width >= 72 && (
                <text x={gap.x + gap.width / 2} y={padTop + 18} textAnchor="middle" fontSize="12" fill="#405149" pointerEvents="none">
                  ไม่มีข้อมูล
                </text>
              )}
            </g>
          ))}

          {/* Horizontal Grid lines */}
          <line x1={padLeft} y1={yBottom} x2={width - padRight} y2={yBottom} stroke="#d1d5db" strokeWidth="1.2" />
          {[maxVal, (maxVal + minVal) / 2, minVal].map((value, idx) => (
            <g key={idx}>
              <line x1={padLeft} y1={yFor(value)} x2={width - padRight} y2={yFor(value)} stroke="#e5e7eb" strokeDasharray="4 4" />
              <text x={padLeft - 8} y={yFor(value) + 4} textAnchor="end" fontSize="11" fill="#4b5563">
                {value.toFixed(digits)}
              </text>
            </g>
          ))}

          {/* X-Axis Time Labels */}
          {timeTicks(axisStart, axisEnd).map((tick) => (
            <text key={tick.time} x={xFor(tick.time)} y={height - 12} textAnchor="middle" fontSize="11" fill="#6b7280">
              {tick.label}
            </text>
          ))}

          {/* Shaded Area Beneath Smooth Curve */}
          {!companion && <path d={areaPath} fill={`url(#${gradientId})`} />}

          {/* Smooth Curved Spline Line */}
          <path
            d={linePath}
            fill="none"
            stroke={color}
            strokeWidth="2.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            filter="url(#glow)"
          />

          {companion && (
            <path d={companionPath} fill="none" stroke={companion.color} strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
          )}

          {companion && renderDots(companionCoords, companionSegments, companion.color, activeCompanion)}
          {renderDots(coords, segments, color, activeCoord)}

          {/* Active Hover Crosshair Line */}
          {activeCoord && (
            <line
              x1={activeCoord.x}
              y1={padTop}
              x2={activeCoord.x}
              y2={yBottom}
              stroke={companion ? "#6b7280" : color}
              strokeWidth="1.2"
              strokeDasharray="3 3"
              strokeOpacity="0.7"
            />
          )}
        </svg>

        {/* Floating Hover Tooltip Box */}
        {activeCoord && (
          <div
            style={{
              position: "absolute",
              left: `${(activeCoord.x / width) * 100}%`,
              // With two values the box is too tall to fit above a point near the top.
              top: companion ? "4%" : `${(activeCoord.y / height) * 100}%`,
              transform: activeCoord.x > width * 0.65
                ? `translate(-105%, ${companion ? "0" : "-115%"})`
                : `translate(10%, ${companion ? "0" : "-115%"})`,
              background: "rgba(17, 24, 39, 0.94)",
              color: "#ffffff",
              padding: "8px 12px",
              borderRadius: "6px",
              fontSize: "12px",
              pointerEvents: "none",
              zIndex: 20,
              whiteSpace: "nowrap",
              boxShadow: "0 6px 18px rgba(0,0,0,0.22)",
              backdropFilter: "blur(4px)",
              border: "1px solid rgba(255,255,255,0.12)",
            }}
          >
            <div style={{ color: "#9ca3af", fontSize: "11px", marginBottom: "2px" }}>
              🕒 {new Date(activeCoord.point.timestamp).toLocaleString("th-TH", {
                day: "numeric",
                month: "short",
                ...(interval === "1d" ? {} : { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
              })}
            </div>
            {[
              { key: "main", name: label, stroke: color, coord: activeCoord as ChartCoord | null | undefined },
              ...(companion ? [{ key: "companion", name: companion.label, stroke: companion.color, coord: activeCompanion }] : []),
            ].map(({ key, name, stroke, coord }) => (
              <div key={key} style={{ display: "flex", alignItems: "baseline", gap: "6px" }}>
                {companion && <span style={{ width: 12, height: 3, borderRadius: 2, background: stroke, alignSelf: "center" }} />}
                <span style={{ fontSize: "15px", fontWeight: 700, color: "#ffffff", fontFamily: "monospace" }}>
                  {coord ? coord.point.value.toFixed(digits) : "--"}
                </span>
                <span style={{ color: "#d1d5db" }}>{unit}{companion && ` ${name}`}</span>
              </div>
            ))}
            {activeCompanion && (
              <div style={{ marginTop: "2px", color: "#d1d5db" }}>
                {/* From the rounded values, so that it matches the two numbers above it */}
                ห่างกัน {(roundTo(activeCoord.point.value, digits) - roundTo(activeCompanion.point.value, digits)).toFixed(digits)} {unit}
              </div>
            )}
            {activeCoord.point.quality && activeCoord.point.quality !== "valid" && (
              <div style={{ marginTop: "4px", fontSize: "10px", color: activeCoord.point.quality === "calculated" ? "#60a5fa" : "#f87171" }}>
                {QUALITY_LABELS[activeCoord.point.quality] ?? "ควรตรวจสอบ"}
              </div>
            )}
          </div>
        )}
      </div>
      {gaps.length > 0 && (
        <p style={{ margin: "var(--space-2) 0 0", fontSize: 13, color: "var(--ink-600)" }}>แถบสีเทาคือช่วงที่ไม่มีข้อมูล</p>
      )}
    </>
  );
}

// Short enough to share a card row with the chart button.
const QUALITY_LABELS: Record<string, string> = {
  calculated: "ปรับค่าแล้ว",
  calibrated: "ปรับค่าแล้ว",
  degraded: "อาจคลาดเคลื่อน",
  suspect: "ควรตรวจสอบ",
  out_of_bounds: "เกินช่วงที่วัดได้",
  missing: "ไม่มีข้อมูล",
  error: "อ่านค่าไม่ได้",
};

function roundTo(val: number, decimals: number): number {
  const factor = Math.pow(10, decimals);
  return Math.round(val * factor) / factor;
}

// Yesterday's 14:00 must not look like today's, so an older reading also shows its date.
function LastMeasured({ at, loadedAt }: { at: string | null; loadedAt?: string }) {
  if (!at) return null;
  const measured = new Date(at);
  const isToday = loadedAt != null && measured.toDateString() === new Date(loadedAt).toDateString();
  return (
    <span style={{ fontSize: 12, color: "var(--ink-500)" }}>
      วัดล่าสุด:{" "}
      {isToday
        ? measured.toLocaleTimeString("th-TH")
        : measured.toLocaleString("th-TH", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
    </span>
  );
}
