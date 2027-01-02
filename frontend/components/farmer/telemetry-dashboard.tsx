"use client";

import {
  Battery,
  CloudRain,
  CircleAlert,
  CloudSun,
  Cpu,
  Droplets,
  LandPlot,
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
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { farmLabel, farmToOpen, rememberFarm } from "@/lib/farms";
import { DEVICE_STATUS_LABELS } from "./device-labels";
import { OtherFarm } from "./owner-link";
import { SimulatedNotice } from "./simulated-notice";
import { acidityLevel, SoilForecast, useSoilForecast } from "./soil-forecast";
import { WeatherBanner } from "./weather-banner";
import { WeatherForecast } from "./weather-forecast";

type Farm = { id: string; name: string; simulated: boolean; membership_role?: "OWNER" | "MANAGER" | "MEMBER" | "TECHNICIAN" };
type Plot = { id: string; name: string; water_below_pct: number | null };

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
  rain: StationRain | null;
};

// In mm. Null where the station said nothing about rain in that time.
type StationRain = {
  last_hour_mm: number | null;
  today_mm: number | null;
  yesterday_mm: number | null;
  week_mm: number | null;
  today_quality: string;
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

type ChartData = { request: string; farmId: string; chart: string; deviceId: string | null; from: number; to: number; series: TimeSeriesData[] };

// Used by both the card badge and the chart text, and by the watering advice of the API (telemetry/forecast.py).
// Provisional until a durian specialist confirms it. A plot can have its own lower limit.
const SOIL_MOISTURE_RANGE = { min: 45, max: 60 };

type MetricLabel = {
  label: string;
  unit: string;
  icon: typeof Thermometer;
  color: string;
  desc: string;
  digits?: number;
  // What a calculated value follows from, for the note below its chart.
  from?: string;
  // What one point of the chart says about its hour or day: the average unless told otherwise.
  per?: "sum" | "max";
};

const AIR_READINGS = "อุณหภูมิอากาศ (T) และความชื้นอากาศ (RH)";

const METRIC_LABELS: Record<string, MetricLabel> = {
  air_temperature: { label: "อุณหภูมิอากาศ", unit: "°C", icon: Thermometer, color: "#e0633b", desc: "ช่วงเหมาะสม 24-34°C" },
  air_relative_humidity: { label: "ความชื้นอากาศ", unit: "%RH", icon: Droplets, color: "#1982c4", desc: "ช่วงเหมาะสม 60-85%RH" },
  illuminance: { label: "ความเข้มแสง", unit: "lux", icon: Sun, color: "#e89923", desc: "แสงที่ใบใช้สร้างอาหาร" },
  solar_radiation_est: { label: "พลังงานแสงอาทิตย์ (ค่าประมาณ)", unit: "W/m²", icon: Sun, color: "#be123c", desc: "พลังงานแสงแดดที่ตกถึงเซนเซอร์ ถ้าเซนเซอร์อยู่ในร่มหรือมีฝาครอบ ค่าจะต่ำกว่ากลางแจ้ง", from: "ความเข้มแสง (lux)" },
  wind_speed_avg_5m: { label: "ความเร็วลมเฉลี่ย", unit: "m/s", icon: Wind, color: "#6a7b82", desc: "ช่วยให้อากาศในพุ่มใบถ่ายเท" },
  wind_gust: { label: "ลมกระโชกแรงสุด", unit: "m/s", icon: Wind, color: "#475569", desc: "ลมแรงชั่วขณะ อาจทำให้กิ่งหักหรือผลร่วง", per: "max" },
  uv_index: { label: "ดัชนีรังสียูวี (UV)", unit: "", icon: Sun, color: "#a16207", desc: "ตั้งแต่ 8 ขึ้นไปถือว่าแรงมาก ควรป้องกันผิวหนังเมื่อทำงานกลางแจ้ง" },
  rainfall_mm: { label: "ปริมาณน้ำฝน", unit: "มม.", icon: CloudRain, color: "#0369a1", desc: "ฝน 1 มม. เท่ากับน้ำ 1 ลิตรต่อพื้นที่ 1 ตารางเมตร", per: "sum" },
  vpd_kpa: { label: "แรงดึงระเหยน้ำของอากาศ (VPD)", unit: "kPa", icon: CloudSun, color: "#c2410c", desc: "ยิ่งสูง อากาศยิ่งดึงน้ำออกจากใบมาก", digits: 2, from: AIR_READINGS },
  dew_point: { label: "อุณหภูมิจุดน้ำค้าง", unit: "°C", icon: Droplets, color: "#4f46e5", desc: "เมื่ออากาศเย็นลงถึงอุณหภูมินี้ น้ำค้างจะเริ่มเกาะใบ", from: AIR_READINGS },
  soil_temperature: { label: "อุณหภูมิดิน", unit: "°C", icon: Thermometer, color: "#b36200", desc: "ช่วงเหมาะสม 25-30°C" },
  soil_moisture: { label: "ความชื้นดิน", unit: "%", icon: Droplets, color: "#2563eb", desc: `ช่วงเหมาะสม ${SOIL_MOISTURE_RANGE.min}-${SOIL_MOISTURE_RANGE.max}%` },
  soil_ec: { label: "การนำไฟฟ้าของดิน (EC)", unit: "µS/cm", icon: Zap, color: "#8b5cf6", desc: "ช่วงเหมาะสม 800-1500 µS/cm" },
  soil_ph: { label: "ความเป็นกรด-ด่างของดิน (pH)", unit: "pH", icon: Sliders, color: "#10b981", desc: "ช่วงเหมาะสม 5.5-6.5" },
  soil_n: { label: "ไนโตรเจน (N)", unit: "mg/kg", icon: Leaf, color: "#059669", desc: "ช่วยบำรุงใบและยอด" },
  soil_p: { label: "ฟอสฟอรัส (P)", unit: "mg/kg", icon: Leaf, color: "#d97706", desc: "ช่วยให้รากแข็งแรงและสร้างตาดอก" },
  soil_k: { label: "โพแทสเซียม (K)", unit: "mg/kg", icon: Leaf, color: "#7c3aed", desc: "ช่วยขยายผลและเพิ่มความหวาน" },
};

// Shown together because they explain each other. Humidity has its own scale below the temperatures: its unit is another one.
const AIR_CHART = {
  metric: "air_temperature",
  plots: [["air_temperature", "dew_point"], ["air_relative_humidity"]],
  label: "อุณหภูมิ จุดน้ำค้าง และความชื้นอากาศ",
  units: "°C, %RH",
  desc: "โดยทั่วไปเมื่ออุณหภูมิสูงขึ้น ความชื้นอากาศจะลดลง และยิ่งอุณหภูมิเข้าใกล้จุดน้ำค้าง น้ำค้างยิ่งมีโอกาสเกาะใบ",
};

const plotsFor = (chart: string) => (chart === AIR_CHART.metric ? AIR_CHART.plots : [[chart]]);
const chartFor = (metricKey: string) => (AIR_CHART.plots.flat().includes(metricKey) ? AIR_CHART.metric : metricKey);

/** With `viewed`, an administrator looks at the farm of somebody else: that one farm, and nothing to change. */
export function TelemetryDashboard({ viewed, about }: { viewed?: Farm; about?: string }) {
  const [farms, setFarms] = useState<Farm[]>(viewed ? [viewed] : []);
  const [farmsState, setFarmsState] = useState<"loading" | "ready" | "failed">(viewed ? "ready" : "loading");
  const [farmsTry, setFarmsTry] = useState(0);
  const [farmId, setFarmId] = useState(viewed?.id ?? "");
  // With the farm they belong to, like the readings: another farm must not show them for a moment.
  const [loadedPlots, setLoadedPlots] = useState<{ farmId: string; items: Plot[] } | null>(null);
  const [selectedPlotId, setSelectedPlotId] = useState<string>("all");

  const [latest, setLatest] = useState<LatestTelemetry | null>(null);
  const [failures, setFailures] = useState<{ farmId: string; count: number } | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);
  const [forecastReloads, setForecastReloads] = useState(0);

  // Time Series States
  const [chosenChart, setChosenChart] = useState<{ metric: string; farmId: string; plotId: string } | null>(null);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [timeRange, setTimeRange] = useState<"24h" | "7d" | "30d">("24h");
  const [seriesInterval, setSeriesInterval] = useState<"auto" | "raw" | "5m" | "15m" | "1h" | "1d">("auto");
  const [seriesData, setSeriesData] = useState<ChartData | null>(null);
  const [seriesFailure, setSeriesFailure] = useState<{ request: string; message: string } | null>(null);
  const chartRef = useRef<HTMLElement>(null);

  const plotsHere = loadedPlots?.farmId === farmId ? loadedPlots.items : null;
  const plots = useMemo(() => plotsHere ?? [], [plotsHere]);
  const telemetry = latest?.farm_id === farmId ? latest : null;
  // One failed refresh is no news: the next one follows within seconds.
  const notLoaded = failures?.farmId === farmId && failures.count >= 2;
  const forecast = useSoilForecast(farmId, forecastReloads);

  // Load farms
  useEffect(() => {
    if (viewed) return;
    let cancelled = false;
    apiFetch<Farm[]>("/farms")
      .then((items) => {
        if (cancelled) return;
        setFarms(items);
        setFarmId(farmToOpen(items));
        setFarmsState("ready");
      })
      .catch(() => {
        if (!cancelled) setFarmsState("failed");
      });
    return () => { cancelled = true; };
  }, [viewed, farmsTry]);

  // Load plots when farmId changes
  useEffect(() => {
    if (!farmId) return;
    let active = true;
    apiFetch<Plot[]>(`/farms/${farmId}/plots`)
      .then((items) => { if (active) setLoadedPlots({ farmId, items }); })
      .catch(() => {}); // what was known stays, and the next reload tries again
    return () => { active = false; };
  }, [farmId, forecastReloads]);

  // Load the latest readings, and again every ten seconds
  useEffect(() => {
    if (!farmId) return;
    let active = true;
    // Somebody waits for the first answer, so its failure is told at once.
    const load = (awaited: boolean) => apiFetch<LatestTelemetry>(`/farms/${farmId}/telemetry/latest`)
      .then((data) => {
        if (!active) return;
        setLatest(data);
        setFailures(null);
      })
      .catch(() => {
        if (!active) return;
        setFailures((known) => ({ farmId, count: (known?.farmId === farmId ? known.count : 0) + (awaited ? 2 : 1) }));
      });
    load(true);
    const timer = autoRefresh
      ? setInterval(() => {
        load(false);
        setRefreshTick((t) => t + 1);
      }, 10_000)
      : undefined;
    return () => { active = false; clearInterval(timer); };
  }, [farmId, autoRefresh, forecastReloads]);

  const reload = () => {
    setRefreshTick((t) => t + 1);
    setForecastReloads((n) => n + 1);
  };
  const reloadFarms = () => {
    setFarmsState("loading");
    setFarmsTry((n) => n + 1);
  };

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

  // Start with a chart that has something to show. A soil value chosen here is kept, one chosen in another place is not.
  const onlyAirHere = telemetry?.farm_id === farmId && filteredStations.length > 0 && filteredSensors.length === 0;
  const chosenHere = chosenChart?.farmId === farmId && chosenChart.plotId === selectedPlotId;
  const chosenMetric = chosenChart && (chosenHere || !onlyAirHere || !chosenChart.metric.startsWith("soil_")) ? chosenChart.metric : null;
  const selectedMetric = chosenMetric ?? (onlyAirHere ? AIR_CHART.metric : "soil_moisture");
  const setSelectedMetric = (metric: string) => setChosenChart({ metric, farmId, plotId: selectedPlotId });

  // Determine effective downsample interval
  const isRainChart = selectedMetric === "rainfall_mm";
  const effectiveInterval = useMemo(() => {
    if (seriesInterval !== "auto") return seriesInterval;
    // Growers think of rain per hour and per day.
    if (timeRange === "24h") return isRainChart ? "1h" : "15m";
    if (timeRange === "7d") return isRainChart ? "1d" : "1h";
    return "1d";
  }, [seriesInterval, timeRange, isRainChart]);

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

  const seriesRequest = [farmId, selectedMetric, chartDeviceId, timeRange, effectiveInterval].join("|");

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
      return apiFetch<TimeSeriesData>(`/farms/${farmId}/telemetry/series?${qs.toString()}`).then((data) => (
        METRIC_LABELS[metricKey]?.per === "max"
          ? { ...data, points: data.points.map((point) => ({ ...point, value: point.max_value ?? point.value })) }
          : data
      ));
    };

    Promise.all(plotsFor(selectedMetric).flat().map(loadSeries))
      .then((series) => {
        if (!active) return;
        setSeriesData({ request: seriesRequest, farmId, chart: selectedMetric, deviceId: chartDeviceId, from: fromTime.getTime(), to: now.getTime(), series });
        setSeriesFailure(null);
      })
      .catch((err) => {
        if (!active) return;
        // Only a refused request has a reason the grower can act on, such as too long a period.
        const refused = err instanceof ApiError && err.status < 500;
        setSeriesFailure({ request: seriesRequest, message: refused ? err.message : "" });
      });

    return () => { active = false; };
  }, [farmId, selectedMetric, chartDeviceId, plotHasNoDevice, timeRange, effectiveInterval, seriesRequest, refreshTick]);

  // Never draw one device's line under another device's name while the next one loads
  const seriesLoading =
    seriesData === null
    || (seriesData.farmId !== farmId || seriesData.chart !== selectedMetric || seriesData.deviceId !== chartDeviceId);
  const seriesFailed = seriesFailure?.request === seriesRequest ? seriesFailure : null;

  const placeHere = selectedPlotId === "all" ? "สวนนี้" : "แปลงนี้";
  const isAirChart = selectedMetric === AIR_CHART.metric;
  const selectedPer = METRIC_LABELS[selectedMetric]?.per;

  // The limits of the watering advice, so that the badge never says otherwise: dry air raises the one of today.
  const driestAllowed = (sensorId: string | null, plotId: string | null | undefined) => {
    const own = plots.find((plot) => plot.id === plotId)?.water_below_pct ?? SOIL_MOISTURE_RANGE.min;
    const advised = forecast.shown?.sensors.find((sensor) => sensor.sensor_id === sensorId);
    return {
      own: advised?.water_below ?? own,
      today: advised?.water_below_today ?? own,
      // Dry soil is what the grower wants then, so it is no reason for a red badge.
      heldBack: advised?.growth_stage === "FLOWER_INDUCTION" || advised?.growth_stage === "FIRST_WATERING",
    };
  };
  const moistureBadge = (sensor: SensorSummary): { badge?: string; badgeTone?: string } => {
    const moisture = sensor.metrics.soil_moisture?.value;
    // Not before the limit of today is known: a badge that changes its mind is worse than one that comes later.
    if (moisture == null || (!forecast.shown && !forecast.failed)) return {};
    const { own, today, heldBack } = driestAllowed(sensor.sensor_id, sensor.plot_id);
    if (moisture > SOIL_MOISTURE_RANGE.max) return { badge: "ดินแฉะ", badgeTone: "danger" };
    if (moisture >= today) return { badge: "เหมาะสม", badgeTone: "success" };
    return { badge: "ดินแห้ง", badgeTone: heldBack ? "info" : moisture < own ? "danger" : "warning" };
  };
  const acidity = Object.fromEntries(filteredSensors.flatMap(({ sensor_id: id, metrics: { soil_ph: ph } }) => (
    ph?.value != null && NORMAL_QUALITIES.includes(ph.quality) ? [[id, { ph: ph.value, at: ph.observed_at }]] : []
  )));
  // As in the watering advice: the air of the same plot, or else of the whole farm.
  const airNow = Object.fromEntries(filteredSensors.flatMap(({ sensor_id: id, plot_id: plotId }) => {
    const measured = (telemetry?.stations ?? []).flatMap((station) => {
      const vpd = station.calculated?.vpd_kpa;
      return vpd?.value != null ? [{ kpa: vpd.value, at: vpd.observed_at, here: plotId !== null && station.plot_id === plotId }] : [];
    }).sort((a, b) => Number(b.here) - Number(a.here) || Date.parse(b.at) - Date.parse(a.at));
    return measured.length > 0 ? [[id, measured[0]]] : [];
  }));
  const chartedPlotId = filteredSensors.find((sensor) => sensor.sensor_id === chartDeviceId)?.plot_id;
  const metricDesc = selectedMetric === "soil_moisture"
    ? `ช่วงเหมาะสม ${Number(driestAllowed(chartDeviceId, chartedPlotId).today.toFixed(1))}-${SOIL_MOISTURE_RANGE.max}%`
    : METRIC_LABELS[selectedMetric]?.desc || "";

  // Not every station has these sensors, so there is no empty card without them.
  const measuredCard = (key: string, station: StationSummary) => station.metrics?.[key] && (
    <MetricCard
      icon={METRIC_LABELS[key].icon}
      label={METRIC_LABELS[key].label}
      value={station.metrics[key].value}
      unit={METRIC_LABELS[key].unit}
      color={METRIC_LABELS[key].color}
      quality={station.metrics[key].quality}
      deviceName={station.display_name}
      active={isCharted(key, station.station_id)}
      onClick={() => showChart(key, station.station_id)}
    />
  );
  const calculatedCard = (key: string, station: StationSummary, note = "คำนวณจากค่าที่วัด") => (
    <MetricCard
      icon={METRIC_LABELS[key].icon}
      label={METRIC_LABELS[key].label}
      value={station.calculated?.[key]?.value}
      unit={METRIC_LABELS[key].unit}
      digits={METRIC_LABELS[key].digits}
      color={METRIC_LABELS[key].color}
      note={note}
      deviceName={station.display_name}
      active={isCharted(key, station.station_id)}
      onClick={() => showChart(key, station.station_id)}
    />
  );

  return (
    <OtherFarm value={viewed !== undefined}>
      <div className="workspace-heading">
        {viewed ? (
          <div>
            <p className="eyebrow">ผู้ดูแลระบบ · ดูอย่างเดียว</p>
            <h1>{viewed.name}</h1>
            <p>{about}</p>
          </div>
        ) : (
          <div>
            <p className="eyebrow">ข้อมูลล่าสุดจากสวน</p>
            <h1>สภาพอากาศและดินในสวน</h1>
            <p>ดูอากาศ ความชื้นดิน และธาตุอาหารในดินของแต่ละแปลง พร้อมกราฟย้อนหลัง</p>
          </div>
        )}
        {farmId && <div className="workspace-heading__actions" style={{ display: "flex", gap: "var(--space-2)", alignItems: "center" }}>
          <button
            className={`button ${autoRefresh ? "button--secondary" : "button--ghost-light"}`}
            onClick={() => setAutoRefresh((v) => !v)}
            title="กดเพื่อเปิดหรือหยุดการอัปเดตเองทุก 10 วินาที"
          >
            <Radio style={{ width: 16, color: autoRefresh ? "var(--brand-700)" : "inherit" }} />
            {autoRefresh ? "อัปเดตเองทุก 10 วินาที" : "หยุดอัปเดตอยู่"}
          </button>
          <button className="button button--secondary" onClick={reload}>
            <RefreshCw style={{ width: 16 }} />โหลดข้อมูลใหม่
          </button>
        </div>}
      </div>

      {/* Farm & Plot Selector Bar */}
      {farmId && <div className="registry-toolbar" style={{ flexWrap: "wrap", gap: "var(--space-3)" }}>
        {!viewed && <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          <label htmlFor="farm-select"><strong>สวน:</strong></label>
          <select
            id="farm-select"
            value={farmId}
            onChange={(e) => { setFarmId(e.target.value); rememberFarm(e.target.value); setSelectedPlotId("all"); }}
            style={{ fontWeight: 600 }}
          >
            {farms.map((f) => <option key={f.id} value={f.id}>{farmLabel(f)}</option>)}
          </select>
        </div>}

        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          <label htmlFor="plot-select"><strong>แปลง:</strong></label>
          <select
            id="plot-select"
            value={selectedPlotId}
            onChange={(e) => setSelectedPlotId(e.target.value)}
          >
            <option value="all">ทุกแปลงในสวน{plotsHere && ` (${plotsHere.length} แปลง)`}</option>
            {plots.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>

        <span style={{ marginLeft: "auto", fontSize: 13, color: "var(--ink-600)" }}>
          {telemetry?.retrieved_at ? `โหลดข้อมูลเมื่อ: ${new Date(telemetry.retrieved_at).toLocaleTimeString("th-TH")}` : ""}
        </span>
      </div>}

      {telemetry && notLoaded && (
        <div className="form-status form-status--warning form-status--action" role="status">
          <CircleAlert aria-hidden="true" />
          <div>
            <strong>โหลดค่าใหม่ไม่สำเร็จ</strong>
            <span>ค่าที่เห็นโหลดไว้เมื่อ {loadedText(telemetry.retrieved_at)} {autoRefresh ? "ระบบกำลังลองใหม่ให้เอง" : "ตรวจสัญญาณอินเทอร์เน็ตแล้วลองใหม่"}</span>
          </div>
          <button type="button" className="button button--secondary" onClick={reload}>ลองอีกครั้ง</button>
        </div>
      )}
      <SimulatedNotice farms={farms} farmId={farmId} />
      <WeatherBanner farmId={farmId} reloads={forecastReloads} />

      {farmsState === "failed" ? (
        <NothingToShow icon={CircleAlert} danger title="โหลดรายชื่อสวนไม่สำเร็จ" detail="ตรวจสัญญาณอินเทอร์เน็ต แล้วลองอีกครั้ง">
          <button type="button" className="button button--primary" onClick={reloadFarms}>ลองอีกครั้ง</button>
        </NothingToShow>
      ) : farmsState === "ready" && !farmId ? (
        <NothingToShow icon={LandPlot} title="ยังไม่มีสวนในบัญชีนี้" detail="เพิ่มสวนก่อน แล้วค่าจากอุปกรณ์ในสวนจะแสดงที่หน้านี้">
          <Link className="button button--primary" href="/farms">ไปเพิ่มสวน</Link>
        </NothingToShow>
      ) : !telemetry && notLoaded ? (
        <NothingToShow icon={CircleAlert} danger title="โหลดค่าล่าสุดของสวนไม่สำเร็จ" detail={`ไม่ได้แปลว่าอุปกรณ์เสีย ${autoRefresh ? "ระบบกำลังลองใหม่ให้เอง" : "ตรวจสัญญาณอินเทอร์เน็ต แล้วลองอีกครั้ง"}`}>
          <button type="button" className="button button--primary" onClick={reload}>ลองอีกครั้ง</button>
        </NothingToShow>
      ) : !telemetry ? (
        <NothingToShow icon={LoaderCircle} spinning title="กำลังโหลดข้อมูล..." />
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
                <p>{placeHere}ยังไม่มีสถานีตรวจอากาศ</p>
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
                        <span className={`registry-status ${station.status === "ONLINE" ? "registry-status--active" : station.status === "NEVER_SEEN" ? "" : "registry-status--off"}`}>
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
                      {station.metrics?.illuminance && calculatedCard("solar_radiation_est", station, "ประมาณจากความเข้มแสง")}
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
                      {measuredCard("wind_gust", station)}
                      {measuredCard("uv_index", station)}
                      {calculatedCard("vpd_kpa", station)}
                      {station.rain && (
                        <MetricCard
                          icon={CloudRain}
                          label="ฝนวันนี้"
                          value={station.rain.today_mm}
                          unit="มม."
                          color={METRIC_LABELS.rainfall_mm.color}
                          quality={station.rain.today_quality}
                          note="นับตั้งแต่เที่ยงคืน"
                          detail={`1 ชม. ล่าสุด ${millimetres(station.rain.last_hour_mm)} · เมื่อวาน ${millimetres(station.rain.yesterday_mm)} · 7 วัน ${millimetres(station.rain.week_mm)}`}
                          deviceName={station.display_name}
                          active={isCharted("rainfall_mm", station.station_id)}
                          onClick={() => showChart("rainfall_mm", station.station_id)}
                        />
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <WeatherForecast farmId={farmId} reloads={forecastReloads} />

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
                <h3>{placeHere}ยังไม่มีเซนเซอร์วัดดิน</h3>
                {!viewed && <p>ไปที่เมนู <Link href="/devices" style={{ color: "var(--brand-700)", textDecoration: "underline" }}>อุปกรณ์</Link> เพื่อเพิ่มเซนเซอร์และบันทึกการติดตั้ง</p>}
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
                          {...moistureBadge(sensor)}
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
                          badgeTone={ph != null ? acidityLevel(ph).tone : undefined}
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

          <SoilForecast
            forecast={forecast}
            plotId={selectedPlotId}
            canChange={!viewed && ["OWNER", "MANAGER"].includes(farms.find((farm) => farm.id === farmId)?.membership_role ?? "")}
            acidity={acidity}
            airNow={airNow}
          />

          {/* Section 3: Interactive Time-Series Charts */}
          <section ref={chartRef} className="registry-surface" style={{ padding: "var(--space-5)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-4)", flexWrap: "wrap", gap: "var(--space-3)" }}>
              <div>
                <h2 style={{ fontSize: 18, margin: 0, display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                  <LineChart style={{ color: "var(--brand-700)", width: 22 }} />
                  กราฟย้อนหลัง: {isAirChart ? AIR_CHART.label : METRIC_LABELS[selectedMetric]?.label || selectedMetric}
                </h2>
                {!plotHasNoDevice && (
                  <p style={{ fontSize: 14, fontWeight: 600, color: "var(--ink-900)", margin: "4px 0 0" }}>
                    ข้อมูลจาก: {chartDevice?.name ?? (isSoilMetric ? "เซนเซอร์วัดดินทุกตัวในสวนรวมกัน" : "สถานีตรวจอากาศทุกแห่งในสวนรวมกัน")}
                  </p>
                )}
                <p style={{ fontSize: 13, color: "var(--ink-600)", margin: "2px 0 0" }}>
                  {isAirChart ? AIR_CHART.desc : metricDesc}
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
                  style={{ fontWeight: 600, padding: "6px 12px", maxWidth: "100%" }}
                >
                  {Object.entries(METRIC_LABELS).filter(([k]) => chartFor(k) === k).map(([k, item]) => (
                    <option key={k} value={k}>
                      {k === AIR_CHART.metric ? `${AIR_CHART.label} (${AIR_CHART.units})` : item.unit ? `${item.label} (${item.unit})` : item.label}
                    </option>
                  ))}
                </select>

                <select
                  value={seriesInterval}
                  onChange={(e) => setSeriesInterval(e.target.value as "auto" | "raw" | "5m" | "15m" | "1h" | "1d")}
                  style={{ fontSize: 13, padding: "6px 10px" }}
                  title={isRainChart ? "แต่ละแท่งบนกราฟรวมฝนจากช่วงเวลาเท่าไร" : "แต่ละจุดบนกราฟเฉลี่ยจากช่วงเวลาเท่าไร"}
                >
                  <option value="auto">ให้ระบบเลือกให้ (แนะนำ)</option>
                  <option value="15m">{intervalLabel("15m", selectedPer)}{!isRainChart && " (เหมาะกับ 24 ชม.)"}</option>
                  <option value="1h">{intervalLabel("1h", selectedPer)} (เหมาะกับ {isRainChart ? "24 ชม." : "7 วัน"})</option>
                  <option value="1d">{intervalLabel("1d", selectedPer)} (เหมาะกับ {isRainChart ? "7 และ 30 วัน" : "30 วัน"})</option>
                  <option value="5m">{intervalLabel("5m", selectedPer)}</option>
                  {/* Rain is worked out from two readings, so there is none for a single one */}
                  {(!isRainChart || seriesInterval === "raw") && <option value="raw">ทุกค่าที่วัดได้ (ไม่เฉลี่ย)</option>}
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
            ) : seriesFailed && seriesData?.request !== seriesRequest ? (
              <div role="alert" style={{ minHeight: 200, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: "var(--space-3)", textAlign: "center", color: "var(--ink-700)" }}>
                <CircleAlert aria-hidden="true" style={{ width: 32, height: 32, color: "var(--danger)" }} />
                <p style={{ margin: 0 }}>
                  <strong>โหลดกราฟไม่สำเร็จ</strong><br />
                  {seriesFailed.message || `ไม่ได้แปลว่าไม่มีข้อมูล ${autoRefresh ? "ระบบกำลังลองใหม่ให้เอง" : "ตรวจสัญญาณอินเทอร์เน็ต แล้วลองอีกครั้ง"}`}
                </p>
                <button type="button" className="button button--secondary" onClick={reload}>ลองอีกครั้ง</button>
              </div>
            ) : seriesLoading ? (
              <div style={{ width: "100%", minHeight: 240, aspectRatio: "860 / 295", display: "flex", alignItems: "center", justifyContent: "center" }}>
                <LoaderCircle className="is-spinning" />
              </div>
            ) : seriesData.series.every((item) => item.points.length === 0) ? (
              <div style={{ height: 200, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: "var(--ink-500)" }}>
                <LineChart style={{ width: 40, height: 40, opacity: 0.3 }} />
                <p style={{ marginTop: "var(--space-2)", textAlign: "center" }}>ไม่มีข้อมูลในช่วงเวลาที่เลือก</p>
              </div>
            ) : (
              <div>
                {seriesFailed && <p className="soil-forecast__old" role="status">โหลดกราฟใหม่ไม่สำเร็จ ที่เห็นเป็นกราฟเดิม</p>}
                {isAirChart && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "4px var(--space-5)", marginBottom: "var(--space-2)", fontSize: 13, color: "var(--ink-700)" }}>
                    {seriesData.series.map(({ metric_key }) => (
                      <span key={metric_key}>
                        <LineKey color={METRIC_LABELS[metric_key].color} />
                        <strong>{METRIC_LABELS[metric_key].label}</strong> · {METRIC_LABELS[metric_key].desc}
                      </span>
                    ))}
                  </div>
                )}
                <SeriesChart data={seriesData} />

                {/* Min / Avg / Max Summary Footnotes */}
                <div style={{ display: "flex", gap: "var(--space-2) var(--space-4)", marginTop: "var(--space-3)", paddingTop: "var(--space-3)", borderTop: "1px solid var(--line)", fontSize: 13, color: "var(--ink-700)", flexWrap: "wrap" }}>
                  <SeriesSummary series={seriesData.series} />
                </div>
                {seriesData.series.filter((item) => item.formula).map((item) => (
                  <p key={item.metric_key} style={{ margin: "var(--space-2) 0 0", fontSize: 13, color: "var(--ink-600)", overflowWrap: "anywhere" }}>
                    {isAirChart ? METRIC_LABELS[item.metric_key].label : "ค่านี้"}ไม่ได้มาจากเซนเซอร์โดยตรง ระบบคำนวณจาก{METRIC_LABELS[item.metric_key]?.from ?? "ค่าอื่น"} ที่สถานีเดียวกันวัดได้ ด้วยสูตร {item.formula}
                  </p>
                ))}
              </div>
            )}
          </section>

        </div>
      )}
    </OtherFarm>
  );
}

function NothingToShow({ icon: Icon, title, detail, danger = false, spinning = false, children }: {
  icon: typeof Thermometer; title: string; detail?: string; danger?: boolean; spinning?: boolean; children?: React.ReactNode;
}) {
  return (
    <div className={`workspace-state${danger ? " workspace-state--danger" : ""}`} role={danger ? "alert" : "status"}>
      <Icon className={spinning ? "is-spinning" : undefined} aria-hidden="true" />
      <h2>{title}</h2>
      {detail && <p>{detail}</p>}
      {children}
    </div>
  );
}

// With the day once it is another one: an old time alone would look like one of today.
function loadedText(at: string): string {
  const then = new Date(at);
  return then.toDateString() === new Date().toDateString()
    ? `${then.toLocaleTimeString("th-TH", { hour: "2-digit", minute: "2-digit" })} น.`
    : `${then.toLocaleString("th-TH", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} น.`;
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
  badgeTone = badge === "เหมาะสม" ? "success" : "danger",
  note,
  detail,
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
  badgeTone?: string;
  note?: string;
  detail?: string;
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
      {detail && <p style={{ margin: "0 0 var(--space-2)", fontSize: 13, color: "var(--ink-600)" }}>{detail}</p>}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 11 }}>
        {badge ? (
          <span style={{
            background: `var(--${badgeTone}-soft)`,
            color: `var(--${badgeTone})`,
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

const millimetres = (value: number | null) => (value === null ? "--" : value.toFixed(1));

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

const INTERVAL_NAMES: Record<string, string> = { "5m": "5 นาที", "15m": "15 นาที", "1h": "1 ชั่วโมง", "1d": "1 วัน" };
const intervalLabel = (interval: string, per?: MetricLabel["per"]) =>
  INTERVAL_NAMES[interval]
    ? `${per === "sum" ? "รวมทุก" : per === "max" ? "ค่าสูงสุดในทุก" : "เฉลี่ยทุก"} ${INTERVAL_NAMES[interval]}`
    : "ทุกค่าที่วัดได้";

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

function SeriesSummary({ series }: { series: TimeSeriesData[] }) {
  const measured = series.map((item) => ({
    ...item,
    label: METRIC_LABELS[item.metric_key]?.label ?? item.metric_key,
    color: METRIC_LABELS[item.metric_key]?.color,
    unit: METRIC_LABELS[item.metric_key]?.unit || item.unit,
    digits: METRIC_LABELS[item.metric_key]?.digits ?? 1,
    per: METRIC_LABELS[item.metric_key]?.per,
    sum: summarize(item.points),
  }));
  const first = measured.find((item) => item.sum);
  if (!first?.sum) return null;
  const { sum, unit, digits } = first;
  const shown = <span>แสดง <strong>{sum.count}</strong> จุด ({intervalLabel(first.interval, first.per)})</span>;

  if (first.per === "sum") {
    const amounts = first.points.flatMap((point) => point.value ?? []);
    return (
      <>
        <span>ฝนรวมในกราฟ: <strong>{amounts.reduce((total, mm) => total + mm, 0).toFixed(digits)} {unit}</strong></span>
        <span>มากที่สุดใน {INTERVAL_NAMES[first.interval]}: <strong>{sum.max.toFixed(digits)} {unit}</strong></span>
      </>
    );
  }
  if (first.per === "max") {
    return (
      <>
        {shown}
        <span>สูงสุด: <strong style={{ color: "#e0633b" }}>{sum.max.toFixed(digits)} {unit}</strong></span>
      </>
    );
  }
  if (series.length === 1) {
    return (
      <>
        {shown}
        <span>ต่ำสุด: <strong style={{ color: "#2563eb" }}>{sum.min.toFixed(digits)} {unit}</strong></span>
        <span>เฉลี่ย: <strong>{sum.avg.toFixed(digits)} {unit}</strong></span>
        <span>สูงสุด: <strong style={{ color: "#e0633b" }}>{sum.max.toFixed(digits)} {unit}</strong></span>
      </>
    );
  }
  return (
    <>
      {shown}
      {measured.map((item) => (
        <span key={item.metric_key}>
          <LineKey color={item.color} />
          {item.label}:{" "}
          {item.sum ? (
            <>
              ต่ำสุด <strong>{item.sum.min.toFixed(item.digits)}</strong> · เฉลี่ย <strong>{item.sum.avg.toFixed(item.digits)}</strong> · สูงสุด <strong>{item.sum.max.toFixed(item.digits)}</strong> {item.unit}
            </>
          ) : "ไม่มีข้อมูล"}
          {item.interval !== first.interval && ` (${intervalLabel(item.interval, item.per)})`}
        </span>
      ))}
    </>
  );
}

function LineKey({ color }: { color: string }) {
  return (
    <span
      aria-hidden="true"
      style={{ display: "inline-block", width: 18, height: 3, borderRadius: 2, background: color, marginRight: 6, verticalAlign: "middle" }}
    />
  );
}

function measuredPoints(points: TimeSeriesPoint[], longestStep: number, isAverage: boolean) {
  const measured = points.flatMap((p) => (p.value == null ? [] : [{ ...p, value: p.value, time: Date.parse(p.timestamp) }]));
  if (measured.length <= 40 || !isAverage) return measured;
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

const CHART_WIDTH = 860;
const PAD = { left: 48, right: 24, top: 20, bottom: 35 };
const CHART_W = CHART_WIDTH - PAD.left - PAD.right;
const PLOT_HEIGHTS = [205, 130];
const PLOT_SPACING = 44; // room for the name of the lower plot

// Smooth Catmull-Rom / Bézier curve
function smoothPath(pts: ChartCoord[]): string {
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
}

// Every plot has its own scale but the same time axis. In a plot, the first line has a value wherever the others do.
function layoutChart({ chart, from, to, series }: ChartData) {
  const measured = plotsFor(chart).map((keys) => keys.flatMap((key) => {
    const item = series.find(({ metric_key }) => metric_key === key);
    if (!item) return [];
    const slotMs = INTERVAL_MS[item.interval] ?? 0; // 0: single readings
    const longestStep = Math.max(slotMs, SILENCE_MS);
    const { label = key, color = "#2563eb", unit = item.unit, digits = 1, per } = METRIC_LABELS[key] ?? {};
    return [{ key, label, color, unit, digits, slotMs, longestStep, points: measuredPoints(item.points, longestStep, !per) }];
  }));

  const { slotMs } = measured[0][0];
  const { interval } = series[0];
  const times = measured.flatMap(([first]) => first.points.map((p) => p.time));
  const firstTime = Math.min(...times);
  const lastTime = Math.max(...times);
  // Amounts are drawn as bars around their time. One is enough for a chart, but not for a line.
  const isBars = METRIC_LABELS[series[0].metric_key]?.per === "sum";
  if (isBars ? times.length === 0 : !(lastTime > firstTime)) return null;

  // The axis covers the whole chosen period, also where nothing was measured. An averaged point stands at the
  // beginning of its hour or day; one of which hardly any time has passed yet counts only when it has data.
  const slotStart = (time: number) => (slotMs ? firstTime + Math.floor((time - firstTime) / slotMs) * slotMs : time);
  const axisStart = Math.min(firstTime, slotStart(slotMs ? from + SILENCE_MS : from));
  const axisEnd = Math.max(lastTime, slotStart(slotMs ? to - SILENCE_MS : to));
  // The first and the last bar need half a bar of room.
  const room = isBars ? slotMs / 2 : 0;
  const xFor = (time: number) => PAD.left + ((time - axisStart + room) / (axisEnd - axisStart + 2 * room)) * CHART_W;
  const barWidth = isBars ? Math.max(1.5, Math.min(48, (xFor(axisStart + slotMs) - xFor(axisStart)) * 0.72)) : 0;

  const plots = measured.map((lines, plotIdx) => {
    const top = PAD.top + PLOT_HEIGHTS.slice(0, plotIdx).reduce((sum, height) => sum + height + PLOT_SPACING, 0);
    const height = PLOT_HEIGHTS[plotIdx];
    const bottom = top + height;

    const values = lines.flatMap((line) => line.points.map((p) => p.value));
    // Bars stand on zero, and a millimetre of rain must not look like a flood.
    const minVal = isBars ? 0 : Math.min(...values);
    const maxVal = isBars ? Math.max(4, ...values) : Math.max(...values);
    const paddingVal = (maxVal - minVal) * 0.12 || 1.0;
    const below = isBars ? 0 : paddingVal;
    const yFor = (value: number) => bottom - ((value - minVal + below) / (maxVal - minVal + paddingVal + below)) * height;

    const drawn = lines.map((line) => {
      const coords = line.points.map((p): ChartCoord => ({ x: xFor(Math.max(axisStart, p.time)), y: yFor(p.value), point: p }));
      const stretches = unbrokenStretches(coords, line.longestStep);
      const curves = stretches.filter((s) => s.length > 1);
      return {
        ...line,
        coords,
        stretches,
        path: curves.map(smoothPath).join(" "),
        area: curves
          .map((s) => `${smoothPath(s)} L ${s[s.length - 1].x.toFixed(1)} ${bottom} L ${s[0].x.toFixed(1)} ${bottom} Z`)
          .join(" "),
        lone: new Set(stretches.filter((s) => s.length === 1).map((s) => s[0])),
      };
    });

    // Periods without data: from the last point before to the first point after
    const { stretches, longestStep } = drawn[0];
    const gaps: Array<{ x: number; width: number; label: string }> = [];
    const addGap = (before: number, after: number) => {
      const x = Math.max(PAD.left, xFor(before + slotMs / 2));
      const right = Math.min(PAD.left + CHART_W, xFor(after - slotMs / 2));
      const start = formatMoment(before + slotMs, interval);
      const end = formatMoment(interval === "1d" ? after - DAY : Math.min(after, to), interval);
      gaps.push({ x, width: right - x, label: start === end ? start : `${start} ถึง ${end}` });
    };
    const edges = [
      axisStart - slotMs,
      ...stretches.flatMap((s) => [s[0].point.time, s[s.length - 1].point.time]),
      axisEnd + slotMs,
    ];
    for (let i = 0; i < edges.length; i += 2) {
      if (edges[i + 1] - edges[i] > longestStep) addGap(edges[i], edges[i + 1]);
    }

    return {
      top,
      height,
      bottom,
      gaps,
      lines: drawn,
      scale: values.length ? [maxVal, (maxVal + minVal) / 2, minVal].map((value) => ({ value, y: yFor(value) })) : [],
    };
  });

  return { plots, interval, xFor, barWidth, ticks: timeTicks(axisStart, axisEnd), bottom: plots[plots.length - 1].bottom };
}

type ChartLine = NonNullable<ReturnType<typeof layoutChart>>["plots"][number]["lines"][number];

function closest(coords: ChartCoord[], distance: (coord: ChartCoord) => number): ChartCoord | undefined {
  let best: ChartCoord | undefined;
  let shortest = Infinity;
  for (const coord of coords) {
    const current = distance(coord);
    if (current < shortest) {
      shortest = current;
      best = coord;
    }
  }
  return best;
}

// An average counts for its whole period. Single readings belong together when they are at most a minute apart.
function coordAt({ coords, slotMs }: ChartLine, time: number): ChartCoord | undefined {
  if (slotMs) return coords.find(({ point }) => point.time <= time && time < point.time + slotMs);
  const nearest = closest(coords, ({ point }) => Math.abs(point.time - time));
  return nearest && Math.abs(nearest.point.time - time) <= HOUR / 60 ? nearest : undefined;
}

function SeriesChart({ data }: { data: ChartData }) {
  const [hoverTime, setHoverTime] = useState<number | null>(null);
  const layout = useMemo(() => layoutChart(data), [data]);

  if (!layout) {
    const single = data.series.find((item) => item.points.some((p) => p.value != null));
    const value = single?.points.find((p) => p.value != null)?.value;
    return (
      <div style={{ height: 160, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--ink-500)" }}>
        {single
          ? `มีข้อมูลค่าเดียว (${value} ${METRIC_LABELS[single.metric_key]?.unit || single.unit}) ยังวาดเป็นเส้นกราฟไม่ได้`
          : "ไม่มีข้อมูล"}
      </div>
    );
  }

  const { plots, interval, xFor, barWidth, ticks } = layout;
  const height = layout.bottom + PAD.bottom;
  const allLines = plots.flatMap((plot) => plot.lines);
  const onlyLine = allLines.length === 1 ? allLines[0] : null;

  // Every plot follows the pointer, wherever it is, so the values of one moment can be read together
  const handleMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const svgX = ((e.clientX - rect.left) / rect.width) * CHART_WIDTH;
    const distance = (coord: ChartCoord) => Math.abs(coord.x - svgX);
    const candidates = plots
      .filter((plot) => !plot.gaps.some((gap) => svgX > gap.x && svgX < gap.x + gap.width))
      .flatMap((plot) => closest(plot.lines[0].coords, distance) ?? []);
    setHoverTime(closest(candidates, distance)?.point.time ?? null);
  };

  const active = hoverTime === null ? null : plots.map((plot) => plot.lines.map((line) => coordAt(line, hoverTime)));
  // Gone when newer data no longer holds the moment that was pointed at
  const activeCoord = active?.flat().find(Boolean);

  return (
    <>
      <div style={{ width: "100%", position: "relative", overflowX: "auto" }}>
        <svg
          viewBox={`0 0 ${CHART_WIDTH} ${height}`}
          style={{ width: "100%", height: "auto", minWidth: 480, cursor: "crosshair" }}
          onMouseMove={handleMouseMove}
          onMouseLeave={() => setHoverTime(null)}
        >
          {plots.map((plot, plotIdx) => {
            const [first] = plot.lines;
            const gradientId = `chart-gradient-${first.key}`;
            const glowId = plotIdx === 0 ? "glow" : `glow-${first.key}`;
            return (
              <g key={first.key}>
                <defs>
                  <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={first.color} stopOpacity="0.32" />
                    <stop offset="70%" stopColor={first.color} stopOpacity="0.08" />
                    <stop offset="100%" stopColor={first.color} stopOpacity="0.00" />
                  </linearGradient>
                  <filter id={glowId} x="-20%" y="-20%" width="140%" height="140%">
                    <feDropShadow dx="0" dy="2" stdDeviation="3" floodColor={first.color} floodOpacity="0.3" />
                  </filter>
                </defs>

                {plots.length > 1 && (
                  <text x={PAD.left} y={plot.top - 8} fontSize="12" fontWeight="600" fill="#405149">
                    {plot.lines.map((line) => line.label).join(" และ")} ({first.unit})
                  </text>
                )}

                {/* Periods without data */}
                {plot.gaps.map((gap) => (
                  <g key={gap.x}>
                    <rect x={gap.x} y={plot.top} width={gap.width} height={plot.height} fill="#e9eeeb">
                      <title>{`ไม่มีข้อมูล: ${gap.label}`}</title>
                    </rect>
                    {gap.width >= 72 && (
                      <text x={gap.x + gap.width / 2} y={plot.top + 18} textAnchor="middle" fontSize="12" fill="#405149" pointerEvents="none">
                        ไม่มีข้อมูล
                      </text>
                    )}
                  </g>
                ))}

                {/* Scale */}
                <line x1={PAD.left} y1={plot.bottom} x2={CHART_WIDTH - PAD.right} y2={plot.bottom} stroke="#d1d5db" strokeWidth="1.2" />
                {plot.scale.map(({ value, y }, idx) => (
                  <g key={idx}>
                    <line x1={PAD.left} y1={y} x2={CHART_WIDTH - PAD.right} y2={y} stroke="#e5e7eb" strokeDasharray="4 4" />
                    <text x={PAD.left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#4b5563">
                      {value.toFixed(first.digits)}
                    </text>
                  </g>
                ))}

                {barWidth > 0 && first.coords.map((coord) => (
                  <RainBar key={coord.point.time} coord={coord} bottom={plot.bottom} width={barWidth} color={first.color} hovered={coord === active?.[plotIdx][0]} />
                ))}
                {barWidth === 0 && plot.lines.length === 1 && <path d={first.area} fill={`url(#${gradientId})`} />}
                {barWidth === 0 && plot.lines.map((line) => (
                  <path
                    key={line.key}
                    d={line.path}
                    fill="none"
                    stroke={line.color}
                    strokeWidth="2.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    filter={line === first ? `url(#${glowId})` : undefined}
                  />
                ))}
                {barWidth === 0 && plot.lines.map((line, lineIdx) => (
                  <LineDots key={line.key} line={line} hovered={active?.[plotIdx][lineIdx]} />
                ))}
              </g>
            );
          })}

          {/* X-Axis Time Labels */}
          {ticks.map((tick) => (
            <text key={tick.time} x={xFor(tick.time)} y={height - 12} textAnchor="middle" fontSize="11" fill="#6b7280">
              {tick.label}
            </text>
          ))}

          {/* Active Hover Crosshair Line */}
          {activeCoord && barWidth === 0 && (
            <line
              x1={activeCoord.x}
              y1={PAD.top}
              x2={activeCoord.x}
              y2={layout.bottom}
              stroke={onlyLine?.color ?? "#6b7280"}
              strokeWidth="1.2"
              strokeDasharray="3 3"
              strokeOpacity="0.7"
            />
          )}
        </svg>

        {/* Floating Hover Tooltip Box */}
        {active && activeCoord && (
          <div
            style={{
              position: "absolute",
              left: `${(activeCoord.x / CHART_WIDTH) * 100}%`,
              // With several values the box is too tall to fit above a point; near the top, even a small one is.
              top: onlyLine ? `${(activeCoord.y / height) * 100}%` : "4%",
              transform: `translate(${activeCoord.x > CHART_WIDTH * 0.65 ? "-105%" : "10%"}, ${!onlyLine ? "0" : activeCoord.y > 90 ? "-115%" : "15%"})`,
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
            {plots.map((plot, plotIdx) => {
              const coords = active[plotIdx];
              const { unit, digits } = plot.lines[0];
              const [upper, lower] = coords;
              return (
                <div key={plot.lines[0].key}>
                  {plot.lines.map((line, lineIdx) => {
                    const point = coords[lineIdx]?.point;
                    return (
                      <div key={line.key}>
                        <div style={{ display: "flex", alignItems: "baseline", gap: "6px" }}>
                          {!onlyLine && <span style={{ width: 12, height: 3, borderRadius: 2, background: line.color, alignSelf: "center" }} />}
                          <span style={{ fontSize: "15px", fontWeight: 700, color: "#ffffff", fontFamily: "monospace" }}>
                            {point ? point.value.toFixed(digits) : "--"}
                          </span>
                          <span style={{ color: "#d1d5db" }}>{unit}{!onlyLine && ` ${line.label}`}</span>
                        </div>
                        {point?.quality && point.quality !== "valid" && (
                          <div style={{ marginTop: "4px", fontSize: "10px", color: point.quality === "calculated" ? "#60a5fa" : "#f87171" }}>
                            {QUALITY_LABELS[point.quality] ?? "ควรตรวจสอบ"}
                          </div>
                        )}
                      </div>
                    );
                  })}
                  {upper && lower && (
                    <div style={{ margin: "2px 0", color: "#d1d5db" }}>
                      {/* From the rounded values, so that it matches the two numbers above it */}
                      ห่างกัน {(roundTo(upper.point.value, digits) - roundTo(lower.point.value, digits)).toFixed(digits)} {unit}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
      {plots.some((plot) => plot.gaps.length > 0) && (
        <p style={{ margin: "var(--space-2) 0 0", fontSize: 13, color: "var(--ink-600)" }}>แถบสีเทาคือช่วงที่ไม่มีข้อมูล</p>
      )}
      {allLines.some((line) => line.points.some((point) => point.quality === "rain_late")) && (
        <p style={{ margin: "var(--space-2) 0 0", fontSize: 13, color: "var(--ink-600)" }}>
          แท่งสีจางคือฝนที่มีบางส่วนตกระหว่างสถานีขาดการติดต่อ จึงรู้ว่าตกเท่าไร แต่ไม่รู้ว่าตกตอนไหน
        </p>
      )}
      {allLines.some((line) => line.points.some((point) => point.quality === "rain_incomplete")) && (
        <p style={{ margin: "var(--space-2) 0 0", fontSize: 13, color: "var(--ink-600)" }}>
          ตัวนับฝนของสถานีเริ่มนับใหม่ในช่วงนี้ เช่น หลังเปลี่ยนแบตเตอรี่หรือเปลี่ยนเครื่อง ฝนบางส่วนจึงอาจไม่ถูกนับ
        </p>
      )}
    </>
  );
}

// Rounded at the top only: a bar stands on zero.
function RainBar({ coord, bottom, width, color, hovered }: { coord: ChartCoord; bottom: number; width: number; color: string; hovered: boolean }) {
  const height = bottom - coord.y;
  if (height <= 0) return null;
  const left = coord.x - width / 2;
  const radius = Math.min(4, width / 2, height);
  return (
    <path
      d={`M ${left} ${bottom} v ${-(height - radius)} q 0 ${-radius} ${radius} ${-radius} h ${width - 2 * radius} q ${radius} 0 ${radius} ${radius} v ${height - radius} Z`}
      fill={color}
      fillOpacity={coord.point.quality === "rain_late" ? 0.4 : hovered ? 1 : 0.85}
      stroke={hovered ? "#0c4a6e" : "none"}
      strokeWidth="1.5"
    />
  );
}

// Sample points, spaced out if there are many
function LineDots({ line, hovered }: { line: ChartLine; hovered: ChartCoord | undefined }) {
  const { coords, color, lone } = line;
  const sampleInterval = Math.max(1, Math.floor(coords.length / 12));
  return coords.map((c, idx) => {
    const isHovered = c === hovered;
    const isSample = idx === 0 || idx === coords.length - 1 || idx % sampleInterval === 0 || lone.has(c);
    if (!isSample && !isHovered) return null;
    return (
      <g key={idx}>
        <circle
          cx={c.x}
          cy={c.y}
          r={isHovered ? "6" : "3.5"}
          fill={isHovered ? color : "#ffffff"}
          stroke={color}
          strokeWidth={isHovered ? "3" : "2"}
          style={{ transition: "all 0.15s ease-out" }}
        />
        {isHovered && <circle cx={c.x} cy={c.y} r="10" fill="none" stroke={color} strokeWidth="1.5" strokeOpacity="0.4" />}
      </g>
    );
  });
}

// As in the API (telemetry/models.py): "calculated" is a value corrected with the calibration of its sensor.
const NORMAL_QUALITIES = ["valid", "calculated"];

// Short enough to share a card row with the chart button.
const QUALITY_LABELS: Record<string, string> = {
  calculated: "ปรับค่าแล้ว",
  calibrated: "ปรับค่าแล้ว",
  degraded: "อาจคลาดเคลื่อน",
  suspect: "ควรตรวจสอบ",
  out_of_bounds: "เกินช่วงที่วัดได้",
  missing: "ไม่มีข้อมูล",
  error: "อ่านค่าไม่ได้",
  rain_late: "บางส่วนไม่รู้เวลาที่ตก",
  rain_incomplete: "ฝนบางส่วนอาจไม่ถูกนับ",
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
