"use client";

import {
  Activity,
  AlertCircle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CloudSun,
  Copy,
  Cpu,
  Download,
  ExternalLink,
  History,
  Info,
  KeyRound,
  LoaderCircle,
  Pencil,
  Plus,
  RefreshCw,
  Sliders,
  Unplug,
} from "lucide-react";
import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { farmLabel, farmToOpen, rememberFarm } from "@/lib/farms";
import { formatDay } from "@/lib/thai-date";
import { SENSOR_TYPE_LABELS } from "./device-labels";

const CALIBRATED_METRICS: Record<string, string> = {
  soil_moisture: "ความชื้นดิน",
  soil_ec: "ค่า EC",
  soil_ph: "ค่า pH",
};

const CALIBRATION_LABELS: Record<string, string> = {
  LINEAR: "น้ำยา 2 ค่า",
  OFFSET_ONLY: "น้ำยา 1 ค่า",
  POLYNOMIAL: "พหุนาม",
};

type Farm = { id: string; name: string; simulated: boolean };
type Plot = { id: string; name: string };
type Device = {
  id: string;
  farm_id: string;
  plot_id?: string | null;
  device_code: string;
  display_name: string;
  kind: "WEATHER_STATION" | "SOIL_SENSOR";
  status: "ACTIVE" | "DECOMMISSIONED";
  firmware_version?: string | null;
  sensor_type?: "SOIL_TH" | "SOIL_7_IN_1" | null;
  modbus_address?: number | null;
  model?: string | null;
  serial_number?: string | null;
  max_soil_sensors?: number | null;
  calibration_due_on?: string | null;
  credential_created_at?: string | null;
};

type Assignment = {
  id: string;
  sensor_id: string;
  station_id: string;
  plot_id: string;
  valid_from: string;
  valid_to?: string | null;
  installation_depth_cm?: number | null;
  note?: string | null;
};

type Calibration = {
  id: string;
  sensor_id: string;
  calibrated_at: string;
  metric_key: string | null;
  formula_type?: string | null;
  offset_value?: number | null;
  scale_factor?: number | null;
  temperature_compensation: boolean;
  next_due_on?: string | null;
  notes?: string | null;
};

type Credential = {
  device_id: string;
  host: string;
  port: number;
  username: string;
  secret: string;
  topic_prefix: string;
  ca_certificate: string | null;
  created_at: string;
};
type ViewState = "loading" | "ready" | "unauthorized" | "error";

export function DeviceRegistry({ onSwitchToHealth }: { onSwitchToHealth?: () => void } = {}) {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [farmId, setFarmId] = useState("");
  const [plots, setPlots] = useState<Plot[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [state, setState] = useState<ViewState>("loading");
  const [showForm, setShowForm] = useState<"station" | "sensor" | null>(null);
  const [showAssignment, setShowAssignment] = useState(false);
  const [showDecommissioned, setShowDecommissioned] = useState(false);
  const [credential, setCredential] = useState<Credential | null>(null);
  const [editingDevice, setEditingDevice] = useState<Device | null>(null);
  const [calibrationSensor, setCalibrationSensor] = useState<Device | null>(null);
  const [showCalGuide, setShowCalGuide] = useState(true);
  const [calibrations, setCalibrations] = useState<Calibration[]>([]);
  const [calibrationsLoading, setCalibrationsLoading] = useState(false);
  const [historySensor, setHistorySensor] = useState<Device | null>(null);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [assignmentsLoading, setAssignmentsLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [workingId, setWorkingId] = useState<string | null>(null);

  const loadFarms = useCallback(async () => {
    setState("loading");
    try {
      const items = await apiFetch<Farm[]>("/farms");
      setFarms(items);
      setFarmId((current) => current && items.some((farm) => farm.id === current) ? current : farmToOpen(items));
      setState("ready");
    } catch (reason) { setState(reason instanceof ApiError && reason.status === 401 ? "unauthorized" : "error"); }
  }, []);

  const loadRegistry = useCallback(async (selected: string) => {
    if (!selected) { setPlots([]); setDevices([]); return; }
    try {
      const [plotItems, deviceItems] = await Promise.all([
        apiFetch<Plot[]>(`/farms/${selected}/plots`),
        apiFetch<Device[]>(`/devices?farm_id=${selected}&include_decommissioned=true`),
      ]);
      setPlots(plotItems);
      setDevices(deviceItems);
    } catch { setError("โหลดรายการอุปกรณ์ไม่สำเร็จ"); }
  }, []);

  useEffect(() => {
    let cancelled = false;
    apiFetch<Farm[]>("/farms")
      .then((items) => {
        if (cancelled) return;
        setFarms(items);
        setFarmId(farmToOpen(items));
        setState("ready");
      })
      .catch((reason) => {
        if (!cancelled) setState(reason instanceof ApiError && reason.status === 401 ? "unauthorized" : "error");
      });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!farmId) return;
    let cancelled = false;
    Promise.all([
      apiFetch<Plot[]>(`/farms/${farmId}/plots`),
      apiFetch<Device[]>(`/devices?farm_id=${farmId}&include_decommissioned=true`),
    ])
      .then(([plotItems, deviceItems]) => {
        if (cancelled) return;
        setPlots(plotItems);
        setDevices(deviceItems);
      })
      .catch(() => { if (!cancelled) setError("โหลดรายการอุปกรณ์ไม่สำเร็จ"); });
    return () => { cancelled = true; };
  }, [farmId]);

  async function createDevice(event: FormEvent<HTMLFormElement>, kind: "station" | "sensor") {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError("");
    const common = {
      farm_id: farmId,
      plot_id: form.get("plot_id") || null,
      device_code: form.get("device_code"),
      display_name: form.get("display_name"),
      firmware_version: form.get("firmware_version") || null,
    };
    try {
      const item = kind === "station"
        ? await apiFetch<Device>("/weather-stations", { method: "POST", body: JSON.stringify({ ...common, model: form.get("model") || null, serial_number: form.get("serial_number") || null, max_soil_sensors: numberOrNull(form.get("max_soil_sensors")) }) })
        : await apiFetch<Device>("/soil-sensors", { method: "POST", body: JSON.stringify({ ...common, sensor_type: form.get("sensor_type"), modbus_address: form.get("modbus_address") ? Number(form.get("modbus_address")) : null }) });
      setDevices((current) => [...current, item]);
      setShowForm(null);
      setNotice(`เพิ่ม “${item.display_name}” แล้ว`);
      formElement.reset();
    } catch (reason) { setError(reason instanceof ApiError ? reason.body.message : "เพิ่มอุปกรณ์ไม่สำเร็จ"); }
  }

  async function updateDevice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingDevice) return;
    const form = new FormData(event.currentTarget);
    setError("");
    try {
      const updated = await apiFetch<Device>(`/devices/${editingDevice.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          display_name: form.get("display_name"),
          plot_id: form.get("plot_id") || null,
          firmware_version: form.get("firmware_version") || null,
          ...(editingDevice.kind === "WEATHER_STATION" && { max_soil_sensors: numberOrNull(form.get("max_soil_sensors")) }),
        }),
      });
      setDevices((current) => current.map((d) => d.id === updated.id ? updated : d));
      setEditingDevice(null);
      setNotice(`แก้ไขข้อมูล “${updated.display_name}” แล้ว`);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.body.message : "แก้ไขข้อมูลอุปกรณ์ไม่สำเร็จ");
    }
  }

  async function assignSensor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError("");
    try {
      await apiFetch("/sensor-assignments", { method: "POST", body: JSON.stringify({
        sensor_id: form.get("sensor_id"), station_id: form.get("station_id"), plot_id: form.get("plot_id"),
        installation_depth_cm: form.get("installation_depth_cm") ? Number(form.get("installation_depth_cm")) : null,
        note: form.get("note") || null,
      }) });
      setNotice("บันทึกการติดตั้งเซนเซอร์แล้ว");
      setShowAssignment(false);
      await loadRegistry(farmId);
    } catch (reason) { setError(reason instanceof ApiError ? reason.body.message : "บันทึกการติดตั้งไม่สำเร็จ"); }
  }

  async function openCalibration(sensor: Device) {
    setCalibrationSensor(sensor);
    setCalibrationsLoading(true);
    try {
      const items = await apiFetch<Calibration[]>(`/soil-sensors/${sensor.id}/calibrations`);
      setCalibrations(items);
    } catch {
      setError("โหลดประวัติการสอบเทียบไม่สำเร็จ");
    } finally {
      setCalibrationsLoading(false);
    }
  }

  async function createCalibration(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!calibrationSensor) return;
    const form = new FormData(event.currentTarget);
    setError("");
    try {
      const cal = await apiFetch<Calibration>(`/soil-sensors/${calibrationSensor.id}/calibrations`, {
        method: "POST",
        body: JSON.stringify({
          metric_key: form.get("metric_key"),
          formula_type: form.get("formula_type") || "LINEAR",
          offset_value: form.get("offset_value") ? Number(form.get("offset_value")) : 0,
          scale_factor: form.get("scale_factor") ? Number(form.get("scale_factor")) : 1,
          temperature_compensation: form.get("temperature_compensation") === "true",
          next_due_on: form.get("next_due_on") || null,
          notes: form.get("notes") || null,
        }),
      });
      setCalibrations((current) => [cal, ...current]);
      void loadRegistry(farmId); // the date shown with the sensor
      setNotice(`บันทึกการสอบเทียบ${CALIBRATED_METRICS[cal.metric_key ?? ""] ?? ""}ของเซนเซอร์ “${calibrationSensor.display_name}” แล้ว`);
      (event.target as HTMLFormElement).reset();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.body.message : "บันทึกการสอบเทียบไม่สำเร็จ");
    }
  }

  async function openHistory(sensor: Device) {
    setHistorySensor(sensor);
    setAssignmentsLoading(true);
    try {
      const items = await apiFetch<Assignment[]>(`/sensor-assignments?sensor_id=${sensor.id}`);
      setAssignments(items);
    } catch {
      setError("โหลดประวัติการติดตั้งไม่สำเร็จ");
    } finally {
      setAssignmentsLoading(false);
    }
  }

  function setCredentialDate(deviceId: string, date: string | null) {
    setDevices((current) => current.map((item) => item.id === deviceId ? { ...item, credential_created_at: date } : item));
  }

  async function issueCredential(device: Device) {
    if (device.credential_created_at && !window.confirm(`สร้างรหัสใหม่ให้ “${device.display_name}” หรือไม่ รหัสเดิมจะใช้ไม่ได้ทันที และสถานีจะหยุดส่งข้อมูลจนกว่าจะใส่รหัสใหม่`)) return;
    setWorkingId(device.id);
    setCredential(null);
    setError("");
    try {
      const created = await apiFetch<Credential>(`/weather-stations/${device.id}/credentials`, { method: "POST" });
      setCredential(created);
      setCredentialDate(device.id, created.created_at);
    } catch (reason) { setError(reason instanceof ApiError ? reason.body.message : "สร้างรหัสเชื่อมต่อไม่สำเร็จ"); }
    finally { setWorkingId(null); }
  }

  async function revokeCredential(device: Device) {
    if (!window.confirm(`ยกเลิกรหัสเชื่อมต่อของ “${device.display_name}” หรือไม่ สถานีจะส่งข้อมูลและรับคำสั่งไม่ได้จนกว่าจะสร้างรหัสใหม่`)) return;
    setWorkingId(device.id);
    setError("");
    try {
      await apiFetch(`/weather-stations/${device.id}/credentials`, { method: "DELETE" });
      setCredential((current) => current?.device_id === device.id ? null : current);
      setCredentialDate(device.id, null);
      setNotice(`ยกเลิกรหัสเชื่อมต่อของ “${device.display_name}” แล้ว`);
    } catch (reason) { setError(reason instanceof ApiError ? reason.body.message : "ยกเลิกรหัสเชื่อมต่อไม่สำเร็จ"); }
    finally { setWorkingId(null); }
  }

  async function decommission(device: Device) {
    const reason = window.prompt(`เหตุผลที่เลิกใช้ “${device.display_name}” (อย่างน้อย 3 ตัวอักษร)`);
    if (!reason || reason.trim().length < 3) return;
    if (!window.confirm("เมื่อเลิกใช้แล้ว รหัสเชื่อมต่อของอุปกรณ์นี้จะใช้ไม่ได้อีก และการติดตั้งปัจจุบันจะสิ้นสุดลง ต้องการเลิกใช้หรือไม่")) return;
    setWorkingId(device.id);
    try {
      await apiFetch(`/devices/${device.id}`, { method: "DELETE", body: JSON.stringify({ reason }) });
      setCredential((current) => current?.device_id === device.id ? null : current);
      setNotice(`เลิกใช้ “${device.display_name}” แล้ว ประวัติเดิมยังอยู่`);
      await loadRegistry(farmId);
    } catch (reasonValue) { setError(reasonValue instanceof ApiError ? reasonValue.body.message : "เลิกใช้อุปกรณ์ไม่สำเร็จ"); }
    finally { setWorkingId(null); }
  }

  if (state === "loading") return <RegistryState icon={LoaderCircle} title="กำลังโหลดรายการอุปกรณ์" spinning />;
  if (state === "unauthorized") return <RegistryState icon={AlertCircle} title="กรุณาเข้าสู่ระบบ" action={<Link className="button button--primary" href="/login">เข้าสู่ระบบ</Link>} danger />;
  if (state === "error") return <RegistryState icon={AlertCircle} title="โหลดรายการอุปกรณ์ไม่สำเร็จ" action={<button className="button button--secondary" onClick={loadFarms}><RefreshCw />ลองอีกครั้ง</button>} danger />;

  const activeStations = devices.filter((item) => item.kind === "WEATHER_STATION" && item.status === "ACTIVE");
  const activeSensors = devices.filter((item) => item.kind === "SOIL_SENSOR" && item.status === "ACTIVE");
  const decommissionedDevices = devices.filter((item) => item.status === "DECOMMISSIONED");

  return (
    <>
      <div className="workspace-heading">
        <div><p className="eyebrow">อุปกรณ์ในสวน</p><h1>จัดการอุปกรณ์</h1><p>เพิ่มสถานีตรวจอากาศและเซนเซอร์วัดดิน กำหนดแปลงที่ติดตั้ง สอบเทียบค่า และเลิกใช้อุปกรณ์ที่ไม่ต้องการแล้ว</p></div>
        <div className="workspace-heading__actions">
          {onSwitchToHealth && (
            <button className="button button--secondary" type="button" onClick={onSwitchToHealth}>
              <Activity />ดูสถานะอุปกรณ์
            </button>
          )}
          <button className="button button--secondary" onClick={() => { setShowForm("sensor"); setEditingDevice(null); }}><Plus />เพิ่มเซนเซอร์</button>
          <button className="button button--primary" onClick={() => { setShowForm("station"); setEditingDevice(null); }}><Plus />เพิ่มสถานี</button>
        </div>
      </div>

      <div className="registry-toolbar">
        <label htmlFor="device-farm">สวน</label>
        <select id="device-farm" value={farmId} onChange={(event) => { setFarmId(event.target.value); rememberFarm(event.target.value); setShowDecommissioned(false); setCredential(null); setEditingDevice(null); setCalibrationSensor(null); setHistorySensor(null); }}>
          {farms.map((farm) => <option value={farm.id} key={farm.id}>{farmLabel(farm)}</option>)}
        </select>
        <span>{activeStations.length} สถานี · {activeSensors.length} เซนเซอร์</span>
        {decommissionedDevices.length > 0 && (
          <button className="button button--secondary registry-history-toggle" type="button" aria-expanded={showDecommissioned} aria-controls="decommissioned-devices" onClick={() => setShowDecommissioned((value) => !value)}>
            <History aria-hidden="true" />{showDecommissioned ? "ซ่อนอุปกรณ์ที่เลิกใช้" : `ดูอุปกรณ์ที่เลิกใช้ (${decommissionedDevices.length})`}
          </button>
        )}
      </div>

      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 /><div><strong>{notice}</strong></div></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle /><div><strong>{error}</strong></div></div>}

      {showForm && <DeviceForm kind={showForm} plots={plots} onSubmit={createDevice} onCancel={() => setShowForm(null)} />}

      {editingDevice && (
        <form className="registry-form" key={editingDevice.id} onSubmit={updateDevice}>
          <div className="registry-form__heading">
            <div>
              <p className="eyebrow">แก้ไขอุปกรณ์</p>
              <h2>แก้ไขข้อมูล “{editingDevice.display_name}” ({editingDevice.device_code})</h2>
            </div>
            <button className="text-action" type="button" onClick={() => setEditingDevice(null)}>ปิด</button>
          </div>
          <div className="registry-form__grid">
            <div className="form-field"><label htmlFor="edit-device-name">ชื่ออุปกรณ์</label><input id="edit-device-name" name="display_name" defaultValue={editingDevice.display_name} required /></div>
            <div className="form-field"><label htmlFor="edit-device-plot">แปลงที่ติดตั้ง</label><select id="edit-device-plot" name="plot_id" defaultValue={editingDevice.plot_id || ""}><option value="">ยังไม่กำหนด</option>{plots.map((plot) => <option key={plot.id} value={plot.id}>{plot.name}</option>)}</select></div>
            <div className="form-field"><label htmlFor="edit-firmware">เวอร์ชันเฟิร์มแวร์</label><input id="edit-firmware" name="firmware_version" defaultValue={editingDevice.firmware_version || ""} /></div>
            {editingDevice.kind === "WEATHER_STATION" && <SensorLimitField id="edit-sensor-limit" value={editingDevice.max_soil_sensors} />}
          </div>
          <div className="registry-form__actions">
            <button className="button button--primary" type="submit">บันทึกการแก้ไข</button>
            <button className="button button--secondary" type="button" onClick={() => setEditingDevice(null)}>ยกเลิก</button>
          </div>
        </form>
      )}

      {calibrationSensor && (
        <section className="registry-form" style={{ marginTop: "var(--space-6)" }}>
          <div className="registry-form__heading">
            <div>
              <p className="eyebrow">สอบเทียบเซนเซอร์</p>
              <h2>การสอบเทียบเซนเซอร์: {calibrationSensor.display_name} ({calibrationSensor.device_code})</h2>
              <p style={{ color: "var(--ink-600)", margin: "4px 0 0" }}>ปรับค่าที่เซนเซอร์อ่านได้ให้ตรงกับค่าจริงของสารมาตรฐาน บันทึกแยกทีละค่า ผลของค่าหนึ่งไม่มีผลกับค่าอื่น</p>
            </div>
            <button className="text-action" type="button" onClick={() => setCalibrationSensor(null)}>ปิด</button>
          </div>

          {/* Collapsible calibration guide box */}
          <div style={{ padding: "var(--space-4)", background: "var(--canvas-soft)", border: "1px solid var(--line-strong)", borderRadius: "var(--radius-sm)", marginBottom: "var(--space-5)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", cursor: "pointer" }} onClick={() => setShowCalGuide((v) => !v)}>
              <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", fontWeight: 750, color: "var(--brand-800)" }}>
                <Info style={{ width: 18 }} />
                <span>วิธีเลือกสูตรและคำนวณค่า</span>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                <Link href="/guide#calibration" target="_blank" rel="noopener noreferrer" style={{ display: "flex", alignItems: "center", gap: "4px", fontSize: 13, color: "var(--brand-700)", textDecoration: "underline" }} onClick={(e) => e.stopPropagation()}>
                  <BookOpen style={{ width: 14 }} />อ่านคู่มือฉบับเต็ม <ExternalLink style={{ width: 12 }} />
                </Link>
                <button type="button" style={{ border: 0, background: "transparent", cursor: "pointer", padding: "2px" }} aria-label={showCalGuide ? "ซ่อนวิธีคำนวณ" : "แสดงวิธีคำนวณ"}>
                  {showCalGuide ? <ChevronUp style={{ width: 18 }} /> : <ChevronDown style={{ width: 18 }} />}
                </button>
              </div>
            </div>

            {showCalGuide && (
              <div style={{ marginTop: "var(--space-3)", fontSize: 14, lineHeight: 1.6, color: "var(--ink-800)", borderTop: "1px solid var(--line)", paddingTop: "var(--space-3)" }}>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "var(--space-4)" }}>
                  <div style={{ background: "#fff", padding: "var(--space-3)", border: "1px solid var(--line)", borderRadius: "var(--radius-sm)" }}>
                    <strong style={{ color: "var(--brand-800)" }}>1. ทดสอบกับน้ำยา 1 ค่า</strong>
                    <p style={{ margin: "4px 0", color: "var(--ink-600)" }}>ใช้เมื่อเซนเซอร์อ่านเพี้ยนไปเท่า ๆ กันทุกค่า เช่น ทดสอบกับน้ำยา pH 7.00 หรือ EC 1413 µS/cm</p>
                    <ul style={{ margin: "4px 0 0", paddingLeft: "var(--space-4)" }}>
                      <li><strong>สูตร:</strong> <code>y = x + b</code> (ตัวคูณ a = 1)</li>
                      <li><strong>ค่าชดเชย (b):</strong> <code>ค่าน้ำยา - ค่าที่อ่านได้</code></li>
                      <li><em>ตัวอย่าง:</em> น้ำยา pH 7.00 เซนเซอร์อ่านได้ 6.80 &rarr; ใส่ค่าชดเชย <code>0.20</code></li>
                    </ul>
                  </div>

                  <div style={{ background: "#fff", padding: "var(--space-3)", border: "1px solid var(--line)", borderRadius: "var(--radius-sm)" }}>
                    <strong style={{ color: "var(--brand-800)" }}>2. ทดสอบกับน้ำยา 2 ค่า</strong>
                    <p style={{ margin: "4px 0", color: "var(--ink-600)" }}>แม่นยำกว่าตลอดช่วงการวัด เช่น ทดสอบกับน้ำยา pH 4.01 และ pH 7.00</p>
                    <ul style={{ margin: "4px 0 0", paddingLeft: "var(--space-4)" }}>
                      <li><strong>ตัวคูณ (a):</strong> <code>(ค่าน้ำยา2 - ค่าน้ำยา1) / (ค่าอ่าน2 - ค่าอ่าน1)</code></li>
                      <li><strong>ค่าชดเชย (b):</strong> <code>ค่าน้ำยา1 - (a × ค่าอ่าน1)</code></li>
                      <li><strong>สูตร:</strong> <code>y = ax + b</code></li>
                    </ul>
                  </div>
                </div>
              </div>
            )}
          </div>

          <form className="registry-form registry-form--nested" onSubmit={createCalibration} style={{ marginBottom: "var(--space-6)" }}>
            <div className="registry-form__grid">
              <div className="form-field"><label htmlFor="cal-metric">ค่าที่สอบเทียบ</label><select id="cal-metric" name="metric_key" required defaultValue=""><option value="" disabled>เลือกค่าที่วัด</option>{Object.entries(CALIBRATED_METRICS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></div>
              <div className="form-field"><label htmlFor="formula-type">สูตรสอบเทียบ</label><select id="formula-type" name="formula_type"><option value="LINEAR">น้ำยา 2 ค่า (y = ax + b)</option><option value="OFFSET_ONLY">น้ำยา 1 ค่า (y = x + b)</option><option value="POLYNOMIAL">พหุนาม</option></select></div>
              <div className="form-field"><label htmlFor="scale-factor">ตัวคูณ (a) <small style={{ color: "var(--ink-500)" }}>(ปกติใช้ 1)</small></label><input id="scale-factor" name="scale_factor" type="number" step="0.0001" defaultValue="1.0" /></div>
              <div className="form-field"><label htmlFor="offset-value">ค่าชดเชย (b) <small style={{ color: "var(--ink-500)" }}>(ค่าน้ำยา - ค่าที่อ่านได้)</small></label><input id="offset-value" name="offset_value" type="number" step="0.0001" defaultValue="0.0" /></div>
              <div className="form-field"><label htmlFor="temp-comp">เซนเซอร์ชดเชยอุณหภูมิ</label><select id="temp-comp" name="temperature_compensation"><option value="false">ไม่ชดเชย</option><option value="true">ชดเชยแล้ว</option></select></div>
              <div className="form-field"><label htmlFor="cal-next">ครั้งต่อไปควรสอบเทียบวันที่ <span>(ไม่บังคับ)</span></label><input id="cal-next" name="next_due_on" type="date" min={today()} /></div>
              <div className="form-field registry-form__wide"><label htmlFor="cal-notes">น้ำยามาตรฐานที่ใช้หรือหมายเหตุ</label><input id="cal-notes" name="notes" placeholder="เช่น น้ำยา pH 7.00 ล็อต 2026/08" /></div>
            </div>
            <button className="button button--primary" type="submit">บันทึกผลการสอบเทียบ</button>
          </form>

          <div>
            <h3>ประวัติการสอบเทียบ</h3>
            {calibrationsLoading ? (
              <p style={{ color: "var(--ink-600)" }}>กำลังโหลดประวัติ...</p>
            ) : calibrations.length === 0 ? (
              <p style={{ color: "var(--ink-600)" }}>ยังไม่มีประวัติการสอบเทียบสำหรับเซนเซอร์นี้</p>
            ) : (
              <div style={{ display: "grid", gap: "var(--space-2)", marginTop: "var(--space-3)" }}>
                {calibrations.map((cal) => (
                  <div key={cal.id} style={{ padding: "var(--space-3) var(--space-4)", background: "var(--canvas-soft)", border: "1px solid var(--line)", borderRadius: "var(--radius-sm)", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <div>
                      <strong>{new Date(cal.calibrated_at).toLocaleString("th-TH")}</strong> — {cal.metric_key ? CALIBRATED_METRICS[cal.metric_key] ?? cal.metric_key : "ความชื้นดิน EC และ pH พร้อมกัน"} · {CALIBRATION_LABELS[cal.formula_type || "LINEAR"] ?? cal.formula_type} (ตัวคูณ {cal.scale_factor ?? 1}, ค่าชดเชย {cal.offset_value ?? 0})
                      {cal.next_due_on && <p style={{ margin: "2px 0 0", color: "var(--ink-600)", fontSize: 13 }}>ครั้งต่อไป {formatDay(cal.next_due_on)}</p>}
                      {cal.notes && <p style={{ margin: "2px 0 0", color: "var(--ink-600)", fontSize: 13 }}>{cal.notes}</p>}
                    </div>
                    {cal.temperature_compensation && <span className="registry-status registry-status--active" style={{ fontSize: 12 }}>ชดเชยอุณหภูมิแล้ว</span>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {historySensor && (
        <section className="registry-form" style={{ marginTop: "var(--space-6)" }}>
          <div className="registry-form__heading">
            <div>
              <p className="eyebrow">ประวัติอุปกรณ์</p>
              <h2>ประวัติการติดตั้ง: {historySensor.display_name} ({historySensor.device_code})</h2>
            </div>
            <button className="text-action" type="button" onClick={() => setHistorySensor(null)}>ปิด</button>
          </div>
          {assignmentsLoading ? (
            <p style={{ color: "var(--ink-600)" }}>กำลังโหลดประวัติการติดตั้ง...</p>
          ) : assignments.length === 0 ? (
            <p style={{ color: "var(--ink-600)" }}>ยังไม่มีประวัติการติดตั้ง</p>
          ) : (
            <div style={{ display: "grid", gap: "var(--space-2)" }}>
              {assignments.map((item) => {
                const p = plots.find((x) => x.id === item.plot_id)?.name || "ไม่ทราบแปลง";
                const st = devices.find((x) => x.id === item.station_id)?.display_name || "ไม่ทราบสถานี";
                return (
                  <div key={item.id} style={{ padding: "var(--space-3) var(--space-4)", background: "var(--canvas-soft)", border: "1px solid var(--line)", borderRadius: "var(--radius-sm)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong>สถานี: {st} · แปลง: {p}</strong>
                      <span className={`registry-status${item.valid_to ? "" : " registry-status--active"}`}>
                        {item.valid_to ? "สิ้นสุดแล้ว" : "ติดตั้งอยู่"}
                      </span>
                    </div>
                    <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--ink-600)" }}>
                      ตั้งแต่ {new Date(item.valid_from).toLocaleString("th-TH")} {item.valid_to ? `ถึง ${new Date(item.valid_to).toLocaleString("th-TH")}` : ""} {item.installation_depth_cm != null ? `· ความลึก ${item.installation_depth_cm} ซม.` : ""}
                    </p>
                    {item.note && <small style={{ color: "var(--ink-700)" }}>{item.note}</small>}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {credential && <CredentialDetails credential={credential} station={devices.find((item) => item.id === credential.device_id)?.display_name ?? "สถานี"} />}

      <section className="device-section" aria-labelledby="stations-title">
        <div className="device-section__heading"><div><h2 id="stations-title">สถานีตรวจอากาศ</h2></div></div>
        <DeviceList
          devices={activeStations}
          plots={plots}
          workingId={workingId}
          onCredential={issueCredential}
          onRevokeCredential={revokeCredential}
          onDecommission={decommission}
          onEdit={(dev) => { setEditingDevice(dev); setCalibrationSensor(null); setHistorySensor(null); }}
          emptyTitle="ยังไม่มีสถานีตรวจอากาศ"
        />
      </section>

      <section className="device-section" aria-labelledby="sensors-title">
        <div className="device-section__heading">
          <div><h2 id="sensors-title">เซนเซอร์วัดดิน</h2></div>
          {activeStations.length > 0 && activeSensors.length > 0 && plots.length > 0 && (
            <button className="button button--secondary" onClick={() => setShowAssignment((value) => !value)}>กำหนดการติดตั้ง</button>
          )}
        </div>
        {showAssignment && (
          <form className="assignment-form" onSubmit={assignSensor}>
            <div className="form-field"><label htmlFor="assign-sensor">เซนเซอร์</label><select id="assign-sensor" name="sensor_id" required>{activeSensors.map((item) => <option key={item.id} value={item.id}>{item.display_name}</option>)}</select></div>
            <div className="form-field"><label htmlFor="assign-station">สถานี</label><select id="assign-station" name="station_id" required>{activeStations.map((item) => <option key={item.id} value={item.id}>{item.display_name}</option>)}</select></div>
            <div className="form-field"><label htmlFor="assign-plot">แปลง</label><select id="assign-plot" name="plot_id" required>{plots.map((plot) => <option key={plot.id} value={plot.id}>{plot.name}</option>)}</select></div>
            <div className="form-field"><label htmlFor="depth">ความลึก (ซม.)</label><input id="depth" name="installation_depth_cm" type="number" min="0" max="500" step="0.1" /></div>
            <div className="form-field assignment-form__note"><label htmlFor="assign-note">หมายเหตุ</label><input id="assign-note" name="note" /></div>
            <button className="button button--primary" type="submit">บันทึกการติดตั้ง</button>
          </form>
        )}
        <DeviceList
          devices={activeSensors}
          plots={plots}
          workingId={workingId}
          onCredential={issueCredential}
          onDecommission={decommission}
          onEdit={(dev) => { setEditingDevice(dev); setCalibrationSensor(null); setHistorySensor(null); }}
          onCalibrate={openCalibration}
          onHistory={openHistory}
          emptyTitle="ยังไม่มีเซนเซอร์วัดดิน"
        />
      </section>

      <section className="device-section device-section--history" id="decommissioned-devices" aria-labelledby="decommissioned-title" hidden={!showDecommissioned}>
        <div className="device-section__heading"><div><h2 id="decommissioned-title">อุปกรณ์ที่เลิกใช้แล้ว</h2><p>เก็บไว้ให้ดูย้อนหลัง อุปกรณ์เหล่านี้เชื่อมต่อกับระบบไม่ได้แล้ว</p></div></div>
        <DeviceList devices={decommissionedDevices} plots={plots} workingId={workingId} onCredential={issueCredential} onDecommission={decommission} />
      </section>
    </>
  );
}

const numberOrNull = (value: FormDataEntryValue | null) => (value ? Number(value) : null);

/** Today in Thailand, as "2026-12-31". */
const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Bangkok" });

function SensorLimitField({ id, value }: { id: string; value?: number | null }) {
  return (
    <div className="form-field">
      <label htmlFor={id}>รับเซนเซอร์วัดดินได้กี่ตัว <span>(ไม่บังคับ)</span></label>
      <input id={id} name="max_soil_sensors" type="number" min={1} max={247} step={1} defaultValue={value ?? ""} />
      <span className="form-field__hint">เว้นว่างถ้าไม่ทราบ ระบบจะไม่จำกัดจำนวน</span>
    </div>
  );
}

function CalibrationDue({ day }: { day: string }) {
  const due = day <= today();
  return <span className={due ? "device-row__label device-row__label--due" : "device-row__label"}>{due ? `ถึงกำหนดสอบเทียบแล้ว (${formatDay(day)})` : `สอบเทียบครั้งต่อไป ${formatDay(day)}`}</span>;
}

function DeviceForm({ kind, plots, onSubmit, onCancel }: { kind: "station" | "sensor"; plots: Plot[]; onSubmit: (event: FormEvent<HTMLFormElement>, kind: "station" | "sensor") => void; onCancel: () => void }) {
  return <form className="registry-form" onSubmit={(event) => onSubmit(event, kind)}>
    <div className="registry-form__heading"><div><h2>เพิ่ม{kind === "station" ? "สถานีตรวจอากาศ" : "เซนเซอร์วัดดิน"}</h2></div><button className="text-action" type="button" onClick={onCancel}>ยกเลิก</button></div>
    <div className="registry-form__grid">
      <div className="form-field"><label htmlFor="device-code">รหัสอุปกรณ์</label><input id="device-code" name="device_code" pattern="[A-Za-z0-9._-]+" title="ใช้ได้เฉพาะตัวอักษรอังกฤษ ตัวเลข และเครื่องหมาย . _ -" required placeholder={kind === "station" ? "WS-001" : "SOIL-001"} /></div>
      <div className="form-field"><label htmlFor="display-name">ชื่ออุปกรณ์</label><input id="display-name" name="display_name" required /></div>
      <div className="form-field"><label htmlFor="device-plot">แปลงที่ติดตั้ง</label><select id="device-plot" name="plot_id"><option value="">ยังไม่กำหนด</option>{plots.map((plot) => <option key={plot.id} value={plot.id}>{plot.name}</option>)}</select></div>
      <div className="form-field"><label htmlFor="firmware">เวอร์ชันเฟิร์มแวร์</label><input id="firmware" name="firmware_version" placeholder="เช่น 2.0.0" /></div>
      {kind === "station" ? <><div className="form-field"><label htmlFor="model">รุ่น</label><input id="model" name="model" /></div><div className="form-field"><label htmlFor="serial">หมายเลขเครื่อง (Serial number)</label><input id="serial" name="serial_number" /></div><SensorLimitField id="sensor-limit" /></> : <><div className="form-field"><label htmlFor="sensor-type">ชนิดเซนเซอร์</label><select id="sensor-type" name="sensor_type">{Object.entries(SENSOR_TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div><div className="form-field"><label htmlFor="modbus">หมายเลข Modbus (1–247)</label><input id="modbus" name="modbus_address" type="number" min="1" max="247" /></div></>}
    </div>
    <button className="button button--primary" type="submit">บันทึกอุปกรณ์</button>
  </form>;
}

function CredentialDetails({ credential, station }: { credential: Credential; station: string }) {
  const settings = [
    ["เซิร์ฟเวอร์", credential.host],
    ["พอร์ต (เชื่อมต่อแบบเข้ารหัส TLS)", String(credential.port)],
    ["ชื่อผู้ใช้", credential.username],
    ["รหัสผ่าน", credential.secret],
    ["หัวข้อขึ้นต้น (MQTT topic)", credential.topic_prefix],
  ];
  function downloadCertificate() {
    const url = URL.createObjectURL(new Blob([credential.ca_certificate ?? ""], { type: "application/x-pem-file" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "durisense-ca.crt";
    link.click();
    URL.revokeObjectURL(url);
  }
  return (
    <div className="credential-result" role="status">
      <KeyRound />
      <div>
        <strong>ค่าที่ต้องใส่ในบอร์ดของ “{station}”</strong>
        <p>คัดลอกเก็บไว้ตอนนี้ ระบบแสดงรหัสผ่านเพียงครั้งเดียว ถ้าทำหายต้องสร้างใหม่ รหัสนี้เริ่มใช้ได้ภายในไม่กี่วินาที</p>
        <dl>{settings.map(([label, value]) => <div key={label}><dt>{label}</dt><dd><code>{value}</code></dd></div>)}</dl>
      </div>
      <div className="credential-result__actions">
        <button className="button button--secondary" type="button" onClick={() => navigator.clipboard.writeText(settings.map(([label, value]) => `${label}: ${value}`).join("\n"))}><Copy />คัดลอกทั้งหมด</button>
        {credential.ca_certificate && <button className="button button--secondary" type="button" onClick={downloadCertificate}><Download />ดาวน์โหลดใบรับรองเซิร์ฟเวอร์</button>}
      </div>
    </div>
  );
}

function DeviceList({
  devices,
  plots,
  workingId,
  onCredential,
  onRevokeCredential,
  onDecommission,
  onEdit,
  onCalibrate,
  onHistory,
  emptyTitle = "ยังไม่มีอุปกรณ์",
}: {
  devices: Device[];
  plots: Plot[];
  workingId: string | null;
  onCredential: (device: Device) => void;
  onRevokeCredential?: (device: Device) => void;
  onDecommission: (device: Device) => void;
  onEdit?: (device: Device) => void;
  onCalibrate?: (device: Device) => void;
  onHistory?: (device: Device) => void;
  emptyTitle?: string;
}) {
  if (devices.length === 0) return <div className="registry-empty"><Cpu /><h3>{emptyTitle}</h3><p>เมื่อเพิ่มอุปกรณ์แล้ว รายการจะแสดงที่นี่</p></div>;
  return (
    <div className="device-table" role="list">
      {devices.map((device) => {
        const Icon = device.kind === "WEATHER_STATION" ? CloudSun : Cpu;
        const plotName = plots.find((plot) => plot.id === device.plot_id)?.name;
        return (
          <article className="device-row" key={device.id} role="listitem">
            <Icon aria-hidden="true" />
            <div className="device-row__identity">
              <strong>{device.display_name}</strong>
              <code>{device.device_code}</code>
              {device.status === "ACTIVE" && device.calibration_due_on && <CalibrationDue day={device.calibration_due_on} />}
            </div>
            <div>
              <span className="device-row__label">แปลงที่ติดตั้ง</span>
              <strong>{plotName || "ยังไม่กำหนด"}</strong>
            </div>
            <div>
              <span className="device-row__label">รายละเอียด</span>
              <strong>{device.kind === "SOIL_SENSOR" ? `${SENSOR_TYPE_LABELS[device.sensor_type ?? ""] ?? "ไม่ระบุชนิด"}${device.modbus_address ? ` · Modbus ${device.modbus_address}` : ""}` : device.model || "ไม่ระบุรุ่น"}</strong>
              {device.max_soil_sensors && <span className="device-row__label">รับเซนเซอร์วัดดินได้ {device.max_soil_sensors} ตัว</span>}
              {device.kind === "WEATHER_STATION" && device.status === "ACTIVE" && (
                <span className="device-row__label">{device.credential_created_at ? `สร้างรหัสเชื่อมต่อเมื่อ ${new Date(device.credential_created_at).toLocaleDateString("th-TH", { day: "numeric", month: "short", year: "numeric" })}` : "ยังไม่ได้สร้างรหัสเชื่อมต่อ"}</span>
              )}
            </div>
            <span className={`registry-status${device.status === "ACTIVE" ? " registry-status--active" : " registry-status--off"}`}>{device.status === "ACTIVE" ? "ใช้งานอยู่" : "เลิกใช้แล้ว"}</span>
            <div className="device-row__actions" style={{ display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" }}>
              {device.status === "ACTIVE" && onEdit && (
                <button className="button button--secondary" style={{ minHeight: 38, padding: "4px 8px" }} onClick={() => onEdit(device)} title="แก้ไข">
                  <Pencil style={{ width: 14 }} />
                </button>
              )}
              {device.kind === "SOIL_SENSOR" && device.status === "ACTIVE" && onCalibrate && (
                <button className="button button--secondary" style={{ minHeight: 38, padding: "4px 8px" }} onClick={() => onCalibrate(device)} title="สอบเทียบ">
                  <Sliders style={{ width: 14 }} />
                </button>
              )}
              {device.kind === "SOIL_SENSOR" && onHistory && (
                <button className="button button--secondary" style={{ minHeight: 38, padding: "4px 8px" }} onClick={() => onHistory(device)} title="ประวัติการติดตั้ง">
                  <History style={{ width: 14 }} />
                </button>
              )}
              {device.kind === "WEATHER_STATION" && device.status === "ACTIVE" && (
                <button className="button button--secondary" disabled={workingId === device.id} onClick={() => onCredential(device)}>
                  <KeyRound />{device.credential_created_at ? "สร้างรหัสเชื่อมต่อใหม่" : "สร้างรหัสเชื่อมต่อ"}
                </button>
              )}
              {device.credential_created_at && onRevokeCredential && (
                <button className="button button--secondary" disabled={workingId === device.id} onClick={() => onRevokeCredential(device)}>ยกเลิกรหัส</button>
              )}
              {device.status === "ACTIVE" && (
                <button className="button button--danger" disabled={workingId === device.id} onClick={() => onDecommission(device)}>
                  <Unplug />เลิกใช้
                </button>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}

function RegistryState({ icon: Icon, title, action, danger = false, spinning = false }: { icon: typeof Cpu; title: string; action?: React.ReactNode; danger?: boolean; spinning?: boolean }) {
  return <div className={`workspace-state${danger ? " workspace-state--danger" : ""}`}><Icon className={spinning ? "is-spinning" : undefined} /><h2>{title}</h2>{action}</div>;
}
