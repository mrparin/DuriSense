"use client";

import {
  AlertCircle,
  AlertTriangle,
  Bell,
  Check,
  CheckCircle2,
  Clock,
  Eye,
  Filter,
  LoaderCircle,
  Plus,
  Radio,
  Settings,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { farmLabel, farmToOpen, rememberFarm } from "@/lib/farms";
import { ALERT_SEVERITY_LABELS, ALERT_STATE_LABELS } from "./alert-labels";
import { WeatherWarnings } from "./weather-warnings";

type Farm = { id: string; name: string; simulated: boolean };

type AlertSeverity = "INFO" | "WARNING" | "CRITICAL";
type AlertState = "OPEN" | "ACKNOWLEDGED" | "RESOLVED";

type AlertRule = {
  id: string;
  tenant_id: string;
  farm_id: string;
  plot_id: string | null;
  station_id: string | null;
  name: string;
  metric_type: string;
  operator: string;
  threshold_min: number | null;
  threshold_max: number | null;
  duration_seconds: number;
  hysteresis: number;
  severity: AlertSeverity;
  is_active: boolean;
  notify_channels: string[];
  created_at: string;
};

type AlertEvent = {
  id: string;
  tenant_id: string;
  farm_id: string;
  /** Null when a planned relay run raised the alert instead of a rule. */
  rule_id: string | null;
  rule_name: string | null;
  station_id: string | null;
  plot_id: string | null;
  severity: AlertSeverity;
  state: AlertState;
  triggered_value: number | null;
  title: string;
  message: string;
  acknowledged_by_id: string | null;
  acknowledged_by_name: string | null;
  acknowledged_at: string | null;
  acknowledge_note: string | null;
  resolved_at: string | null;
  resolve_reason: string | null;
  created_at: string;
};

type AlertMetricsSummary = {
  open_count: number;
  acknowledged_count: number;
  critical_count: number;
  warning_count: number;
  active_rules_count: number;
};

type NotificationPreference = {
  id: string | null;
  user_id: string;
  email_enabled: boolean;
  email_info: boolean;
  in_app_enabled: boolean;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  min_severity: AlertSeverity;
};

type ToastNotification = {
  id: string;
  type: "success" | "error";
  title: string;
  detail: string;
};

const tabStyle = (active: boolean): React.CSSProperties => ({
  padding: "0.75rem 1.25rem",
  fontSize: "1rem",
  fontWeight: 700,
  whiteSpace: "nowrap",
  color: active ? "#059669" : "#6b7280",
  borderStyle: "solid",
  borderWidth: "0 0 3px",
  borderColor: active ? "#059669" : "transparent",
  background: "none",
  cursor: "pointer",
  display: "flex",
  alignItems: "center",
  gap: "0.5rem",
});

const METRIC_LABELS: Record<string, string> = {
  SOIL_MOISTURE: "ความชื้นดิน (%)",
  AIR_TEMP: "อุณหภูมิอากาศ (°C)",
  AIR_HUMIDITY: "ความชื้นอากาศ (%RH)",
  SOIL_EC: "ความเค็มของดิน EC (µS/cm)",
  SOIL_PH: "ความเป็นกรด-ด่างของดิน (pH)",
  SOIL_TEMP: "อุณหภูมิดิน (°C)",
  OFFLINE_TIMEOUT: "สถานีขาดการติดต่อ",
};

const OPERATOR_LABELS: Record<string, string> = {
  LESS_THAN: "ต่ำกว่าค่าที่กำหนด",
  GREATER_THAN: "สูงกว่าค่าที่กำหนด",
  OUT_OF_RANGE: "อยู่นอกช่วงที่กำหนด",
  OFFLINE_TIMEOUT: "ไม่ส่งข้อมูลนานเกินกำหนด",
};

const durationText = (seconds: number) => (seconds % 60 === 0 ? `${seconds / 60} นาที` : `${seconds} วินาที`);

type Tab = "events" | "rules" | "settings";

export function AlertsManager({ firstTab = "events" }: { firstTab?: Tab }) {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [farmId, setFarmId] = useState("");
  const [activeTab, setActiveTab] = useState<Tab>(firstTab);
  const [eventFilter, setEventFilter] = useState<"ALL" | AlertState>("ALL");

  const [loading, setLoading] = useState(true);
  const [summary, setSummary] = useState<AlertMetricsSummary>({
    open_count: 0,
    acknowledged_count: 0,
    critical_count: 0,
    warning_count: 0,
    active_rules_count: 0,
  });

  const [events, setEvents] = useState<AlertEvent[]>([]);
  const [rules, setRules] = useState<AlertRule[]>([]);
  const [preference, setPreference] = useState<NotificationPreference | null>(null);

  // Modals state
  const [showCreateRuleModal, setShowCreateRuleModal] = useState(false);
  const [showAckModal, setShowAckModal] = useState<AlertEvent | null>(null);
  const [showResolveModal, setShowResolveModal] = useState<AlertEvent | null>(null);

  const [ackNote, setAckNote] = useState("");
  const [resolveReason, setResolveReason] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Form state for creating rule
  const [ruleName, setRuleName] = useState("");
  const [ruleMetric, setRuleMetric] = useState("SOIL_MOISTURE");
  const [ruleOperator, setRuleOperator] = useState("LESS_THAN");
  const [thresholdMin, setThresholdMin] = useState("35.0");
  const [thresholdMax, setThresholdMax] = useState("");
  const [durationSeconds, setDurationSeconds] = useState("300");
  const [hysteresis, setHysteresis] = useState("2.0");
  const [ruleSeverity, setRuleSeverity] = useState<AlertSeverity>("WARNING");
  const [emailNotify, setEmailNotify] = useState(true);

  // Toasts
  const [toasts, setToasts] = useState<ToastNotification[]>([]);
  const addToast = (type: "success" | "error", title: string, detail: string) => {
    const id = Math.random().toString(36).substring(2, 9);
    setToasts((prev) => [...prev, { id, type, title, detail }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  };

  // Load initial farms
  useEffect(() => {
    let cancelled = false;
    apiFetch<Farm[]>("/farms")
      .then((items) => {
        if (cancelled) return;
        setFarms(items);
        if (items.length > 0) {
          setFarmId(farmToOpen(items));
        } else {
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          addToast("error", "โหลดข้อมูลสวนไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Fetch farm data
  const fetchData = useCallback(async () => {
    if (!farmId) return;
    try {
      const [sumRes, evtsRes, rulesRes, prefRes] = await Promise.all([
        apiFetch<AlertMetricsSummary>(`/farms/${farmId}/alerts/summary`).catch(() => ({
          open_count: 0,
          acknowledged_count: 0,
          critical_count: 0,
          warning_count: 0,
          active_rules_count: 0,
        })),
        apiFetch<AlertEvent[]>(`/farms/${farmId}/alerts/events`),
        apiFetch<AlertRule[]>(`/farms/${farmId}/alerts/rules`),
        apiFetch<NotificationPreference>("/notifications/preferences").catch(() => null),
      ]);
      setSummary(sumRes);
      setEvents(evtsRes);
      setRules(rulesRes);
      setPreference(prefRes);
    } catch {
      addToast("error", "โหลดการแจ้งเตือนไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
    } finally {
      setLoading(false);
    }
  }, [farmId]);

  useEffect(() => {
    let cancelled = false;
    if (!farmId) return;

    Promise.all([
      apiFetch<AlertMetricsSummary>(`/farms/${farmId}/alerts/summary`).catch(() => ({
        open_count: 0,
        acknowledged_count: 0,
        critical_count: 0,
        warning_count: 0,
        active_rules_count: 0,
      })),
      apiFetch<AlertEvent[]>(`/farms/${farmId}/alerts/events`),
      apiFetch<AlertRule[]>(`/farms/${farmId}/alerts/rules`),
      apiFetch<NotificationPreference>("/notifications/preferences").catch(() => null),
    ])
      .then(([sumRes, evtsRes, rulesRes, prefRes]) => {
        if (cancelled) return;
        setSummary(sumRes);
        setEvents(evtsRes);
        setRules(rulesRes);
        setPreference(prefRes);
      })
      .catch(() => {
        if (!cancelled) {
          addToast("error", "โหลดการแจ้งเตือนไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [farmId]);

  // Create rule handler
  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ruleName.trim()) {
      addToast("error", "กรอกข้อมูลไม่ครบ", "กรุณาตั้งชื่อเงื่อนไขแจ้งเตือน");
      return;
    }
    if (ruleMetric !== "OFFLINE_TIMEOUT" && ruleOperator !== "OFFLINE_TIMEOUT") {
      const missing =
        ruleOperator === "LESS_THAN" && !thresholdMin
          ? "ค่าต่ำสุด"
          : ruleOperator === "GREATER_THAN" && !thresholdMax
            ? "ค่าสูงสุด"
            : ruleOperator === "OUT_OF_RANGE" && !thresholdMin && !thresholdMax
              ? "ค่าต่ำสุดหรือค่าสูงสุด"
              : null;
      if (missing) {
        addToast("error", "กรอกข้อมูลไม่ครบ", `กรุณาระบุ${missing} ไม่อย่างนั้นระบบจะไม่แจ้งเตือน`);
        return;
      }
    }
    setIsSubmitting(true);
    try {
      const channels = ["IN_APP"];
      if (emailNotify) channels.push("EMAIL");

      await apiFetch(`/farms/${farmId}/alerts/rules`, {
        method: "POST",
        body: JSON.stringify({
          name: ruleName.trim(),
          metric_type: ruleMetric,
          operator: ruleOperator,
          threshold_min: thresholdMin ? parseFloat(thresholdMin) : null,
          threshold_max: thresholdMax ? parseFloat(thresholdMax) : null,
          duration_seconds: parseInt(durationSeconds, 10) || 0,
          hysteresis: parseFloat(hysteresis) || 0,
          severity: ruleSeverity,
          is_active: true,
          notify_channels: channels,
        }),
      });

      addToast("success", "เพิ่มเงื่อนไขแจ้งเตือนแล้ว", `ระบบเริ่มตรวจ "${ruleName}" แล้ว`);
      setShowCreateRuleModal(false);
      setRuleName("");
      fetchData();
    } catch {
      addToast("error", "เพิ่มเงื่อนไขแจ้งเตือนไม่สำเร็จ", "กรุณาตรวจสอบข้อมูลแล้วลองใหม่");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Toggle rule status
  const handleToggleRule = async (rule: AlertRule) => {
    try {
      await apiFetch(`/farms/${farmId}/alerts/rules/${rule.id}`, {
        method: "PUT",
        body: JSON.stringify({ is_active: !rule.is_active }),
      });
      addToast("success", !rule.is_active ? "เปิดใช้เงื่อนไขแล้ว" : "ปิดเงื่อนไขแล้ว", rule.name);
      fetchData();
    } catch {
      addToast("error", "เปิดหรือปิดเงื่อนไขไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
    }
  };

  // Delete rule
  const handleDeleteRule = async (ruleId: string, ruleName: string) => {
    if (!window.confirm(`ลบเงื่อนไขแจ้งเตือน "${ruleName}" หรือไม่?`)) return;
    try {
      await apiFetch(`/farms/${farmId}/alerts/rules/${ruleId}`, { method: "DELETE" });
      addToast("success", "ลบเงื่อนไขแจ้งเตือนแล้ว", ruleName);
      fetchData();
    } catch {
      addToast("error", "ลบเงื่อนไขแจ้งเตือนไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
    }
  };

  // Acknowledge handler
  const handleAcknowledge = async () => {
    if (!showAckModal) return;
    setIsSubmitting(true);
    try {
      await apiFetch(`/farms/${farmId}/alerts/events/${showAckModal.id}/acknowledge`, {
        method: "POST",
        body: JSON.stringify({ note: ackNote.trim() || "รับทราบแล้ว กำลังแก้ไข" }),
      });
      addToast("success", "บันทึกแล้ว", "การแจ้งเตือนนี้เปลี่ยนเป็นรับทราบแล้ว");
      setShowAckModal(null);
      setAckNote("");
      fetchData();
    } catch {
      addToast("error", "บันทึกไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Resolve handler
  const handleResolve = async () => {
    if (!showResolveModal) return;
    setIsSubmitting(true);
    try {
      await apiFetch(`/farms/${farmId}/alerts/events/${showResolveModal.id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ reason: resolveReason.trim() || "ตรวจสอบและแก้ไขแล้ว" }),
      });
      addToast("success", "บันทึกแล้ว", "การแจ้งเตือนนี้เปลี่ยนเป็นแก้ไขแล้ว");
      setShowResolveModal(null);
      setResolveReason("");
      fetchData();
    } catch {
      addToast("error", "บันทึกไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Save Preferences
  const handleSavePreferences = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!preference) return;
    if (!preference.quiet_hours_start !== !preference.quiet_hours_end) {
      addToast("error", "กรอกช่วงเวลาไม่ครบ", "กรอกทั้งเวลาเริ่มและเวลาสิ้นสุด หรือเว้นว่างทั้งสองช่อง");
      return;
    }
    setIsSubmitting(true);
    try {
      const updated = await apiFetch<NotificationPreference>("/notifications/preferences", {
        method: "PUT",
        body: JSON.stringify({
          email_enabled: preference.email_enabled,
          email_info: preference.email_info,
          in_app_enabled: preference.in_app_enabled,
          quiet_hours_start: preference.quiet_hours_start,
          quiet_hours_end: preference.quiet_hours_end,
          min_severity: preference.min_severity,
        }),
      });
      setPreference(updated);
      addToast("success", "บันทึกแล้ว", "เก็บการตั้งค่าการแจ้งเตือนเรียบร้อย");
    } catch {
      addToast("error", "บันทึกการตั้งค่าไม่สำเร็จ", "กรุณาลองใหม่อีกครั้ง");
    } finally {
      setIsSubmitting(false);
    }
  };

  const filteredEvents = events.filter((e) => {
    if (eventFilter === "ALL") return true;
    return e.state === eventFilter;
  });

  return (
    <div className="telemetry-page" style={{ padding: "1.5rem", maxWidth: "1280px", margin: "0 auto" }}>
      {/* Header and Farm Selection */}
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "1rem", marginBottom: "1.5rem" }}>
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <ShieldAlert size={28} color="#059669" />
            <h1 style={{ fontSize: "1.75rem", fontWeight: "700", color: "#111827", margin: 0 }}>
              การแจ้งเตือน
            </h1>
          </div>
          <p style={{ color: "#6b7280", margin: "0.25rem 0 0 0", fontSize: "0.95rem" }}>
            แจ้งให้ทราบเมื่อถึงเวลาให้น้ำ คาดว่าจะมีฝนหนักหรือลมแรง อากาศหรือดินในแปลงผิดปกติ สถานีขาดการติดต่อ หรือปั๊มและวาล์วไม่เปิดตามเวลาที่ตั้งไว้
          </p>
        </div>

        {farms.length > 0 && (
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <label htmlFor="farm-select" style={{ fontSize: "0.9rem", fontWeight: 600, color: "#374151" }}>
              สวน:
            </label>
            <select
              id="farm-select"
              value={farmId}
              onChange={(e) => { setFarmId(e.target.value); rememberFarm(e.target.value); }}
              style={{
                padding: "0.5rem 1rem",
                borderRadius: "8px",
                border: "1px solid #d1d5db",
                backgroundColor: "#fff",
                fontSize: "0.95rem",
                fontWeight: 600,
                color: "#111827",
                cursor: "pointer",
              }}
            >
              {farms.map((f) => (
                <option key={f.id} value={f.id}>
                  {farmLabel(f)}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Summary KPI Cards */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
          gap: "1rem",
          marginBottom: "1.5rem",
        }}
      >
        <div style={{ background: "#fff", padding: "1.25rem", borderRadius: "12px", border: "1px solid #fee2e2", boxShadow: "0 1px 3px rgba(0,0,0,0.05)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: "0.9rem", color: "#b91c1c", fontWeight: 600 }}>รอตรวจสอบ</span>
            <AlertCircle size={22} color="#dc2626" />
          </div>
          <div style={{ fontSize: "2rem", fontWeight: 800, color: "#991b1b", marginTop: "0.5rem" }}>
            {summary.open_count}
          </div>
          <span style={{ fontSize: "0.8rem", color: "#ef4444" }}>ยังไม่มีใครรับเรื่อง</span>
        </div>

        <div style={{ background: "#fff", padding: "1.25rem", borderRadius: "12px", border: "1px solid #fef3c7", boxShadow: "0 1px 3px rgba(0,0,0,0.05)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: "0.9rem", color: "#b45309", fontWeight: 600 }}>เร่งด่วน</span>
            <AlertTriangle size={22} color="#d97706" />
          </div>
          <div style={{ fontSize: "2rem", fontWeight: 800, color: "#b45309", marginTop: "0.5rem" }}>
            {summary.critical_count}
          </div>
          <span style={{ fontSize: "0.8rem", color: "#f59e0b" }}>ควรเข้าดูก่อนเรื่องอื่น</span>
        </div>

        <div style={{ background: "#fff", padding: "1.25rem", borderRadius: "12px", border: "1px solid #e0e7ff", boxShadow: "0 1px 3px rgba(0,0,0,0.05)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: "0.9rem", color: "#4338ca", fontWeight: 600 }}>รับทราบแล้ว</span>
            <Eye size={22} color="#4f46e5" />
          </div>
          <div style={{ fontSize: "2rem", fontWeight: 800, color: "#3730a3", marginTop: "0.5rem" }}>
            {summary.acknowledged_count}
          </div>
          <span style={{ fontSize: "0.8rem", color: "#6366f1" }}>มีคนรับเรื่องแล้ว กำลังแก้ไข</span>
        </div>

        <div style={{ background: "#fff", padding: "1.25rem", borderRadius: "12px", border: "1px solid #d1fae5", boxShadow: "0 1px 3px rgba(0,0,0,0.05)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: "0.9rem", color: "#065f46", fontWeight: 600 }}>เงื่อนไขที่เปิดใช้</span>
            <Radio size={22} color="#059669" />
          </div>
          <div style={{ fontSize: "2rem", fontWeight: 800, color: "#065f46", marginTop: "0.5rem" }}>
            {summary.active_rules_count}
          </div>
          <span style={{ fontSize: "0.8rem", color: "#10b981" }}>จากทั้งหมด {rules.length} เงื่อนไข</span>
        </div>
      </div>

      {/* Tabs Bar */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          borderBottom: "2px solid #e5e7eb",
          marginBottom: "1.5rem",
          columnGap: "1rem",
        }}
      >
        <button
          type="button"
          onClick={() => setActiveTab("events")}
          style={tabStyle(activeTab === "events")}
        >
          <Bell size={18} />
          รายการแจ้งเตือน ({events.length})
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("rules")}
          style={tabStyle(activeTab === "rules")}
        >
          <Settings size={18} />
          เงื่อนไขแจ้งเตือน ({rules.length})
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("settings")}
          style={tabStyle(activeTab === "settings")}
        >
          <Filter size={18} />
          ตั้งค่าการแจ้งเตือน
        </button>
      </div>

      {loading ? (
        <div style={{ textAlign: "center", padding: "4rem 0", color: "#6b7280" }}>
          <LoaderCircle size={36} className="animate-spin" style={{ margin: "0 auto 1rem auto" }} />
          กำลังโหลดการแจ้งเตือน...
        </div>
      ) : activeTab === "events" ? (
        /* ==================== TAB 1: INCIDENTS LOG ==================== */
        <div>
          {/* Filters Bar */}
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem", flexWrap: "wrap", gap: "0.5rem" }}>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              {(["ALL", "OPEN", "ACKNOWLEDGED", "RESOLVED"] as const).map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setEventFilter(st)}
                  style={{
                    padding: "0.4rem 0.85rem",
                    borderRadius: "6px",
                    fontSize: "0.85rem",
                    fontWeight: 600,
                    border: "1px solid",
                    cursor: "pointer",
                    borderColor: eventFilter === st ? "#059669" : "#d1d5db",
                    backgroundColor: eventFilter === st ? "#ecfdf5" : "#fff",
                    color: eventFilter === st ? "#065f46" : "#4b5563",
                  }}
                >
                  {st === "ALL" && "ทั้งหมด"}
                  {st === "OPEN" && `🚨 ${ALERT_STATE_LABELS.OPEN}`}
                  {st === "ACKNOWLEDGED" && `👀 ${ALERT_STATE_LABELS.ACKNOWLEDGED}`}
                  {st === "RESOLVED" && `✅ ${ALERT_STATE_LABELS.RESOLVED}`}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={fetchData}
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.4rem",
                padding: "0.4rem 0.85rem",
                borderRadius: "6px",
                border: "1px solid #d1d5db",
                background: "#fff",
                fontSize: "0.85rem",
                cursor: "pointer",
                color: "#374151",
              }}
            >
              โหลดข้อมูลใหม่
            </button>
          </div>

          {filteredEvents.length === 0 ? (
            <div style={{ textAlign: "center", padding: "4rem 0", background: "#f9fafb", borderRadius: "12px", border: "1px dashed #d1d5db" }}>
              <CheckCircle2 size={42} color="#10b981" style={{ margin: "0 auto 0.75rem auto" }} />
              <h3 style={{ fontSize: "1.1rem", fontWeight: 700, color: "#111827", margin: 0 }}>ไม่มีการแจ้งเตือน</h3>
              <p style={{ color: "#6b7280", margin: "0.25rem 0 0 0", fontSize: "0.9rem" }}>
                ยังไม่มีรายการในกลุ่มที่เลือก
              </p>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
              {filteredEvents.map((evt) => {
                const isCrit = evt.severity === "CRITICAL";
                const isWarn = evt.severity === "WARNING";
                const borderColor = isCrit ? "#fca5a5" : isWarn ? "#fcd34d" : "#bfdbfe";
                const badgeBg = isCrit ? "#fee2e2" : isWarn ? "#fef3c7" : "#dbeafe";
                const badgeColor = isCrit ? "#991b1b" : isWarn ? "#92400e" : "#1e40af";

                return (
                  <div
                    key={evt.id}
                    style={{
                      background: "#fff",
                      border: `1px solid ${borderColor}`,
                      borderLeft: `5px solid ${isCrit ? "#dc2626" : isWarn ? "#d97706" : "#2563eb"}`,
                      borderRadius: "8px",
                      padding: "1rem 1.25rem",
                      display: "flex",
                      flexWrap: "wrap",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: "1rem",
                      boxShadow: "0 1px 2px rgba(0,0,0,0.03)",
                    }}
                  >
                    <div style={{ flex: "1 1 300px" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.35rem" }}>
                        <span
                          style={{
                            background: badgeBg,
                            color: badgeColor,
                            fontSize: "0.75rem",
                            fontWeight: 700,
                            padding: "0.2rem 0.5rem",
                            borderRadius: "4px",
                          }}
                        >
                          {ALERT_SEVERITY_LABELS[evt.severity] ?? evt.severity}
                        </span>

                        <span
                          style={{
                            fontSize: "0.8rem",
                            fontWeight: 600,
                            padding: "0.2rem 0.5rem",
                            borderRadius: "4px",
                            background: evt.state === "OPEN" ? "#fef2f2" : evt.state === "ACKNOWLEDGED" ? "#fffbeb" : "#f0fdf4",
                            color: evt.state === "OPEN" ? "#b91c1c" : evt.state === "ACKNOWLEDGED" ? "#b45309" : "#15803d",
                          }}
                        >
                          {evt.state === "OPEN" && `🚨 ${ALERT_STATE_LABELS.OPEN}`}
                          {evt.state === "ACKNOWLEDGED" && `👀 ${ALERT_STATE_LABELS.ACKNOWLEDGED}`}
                          {evt.state === "RESOLVED" && `✅ ${ALERT_STATE_LABELS.RESOLVED}`}
                        </span>

                        <span style={{ fontSize: "0.8rem", color: "#6b7280", display: "flex", alignItems: "center", gap: "0.25rem" }}>
                          <Clock size={14} />
                          {new Date(evt.created_at).toLocaleString("th-TH")}
                        </span>
                      </div>

                      <h3 style={{ fontSize: "1.05rem", fontWeight: 700, color: "#111827", margin: "0 0 0.25rem 0" }}>
                        {evt.title}
                      </h3>
                      <p style={{ fontSize: "0.9rem", color: "#4b5563", margin: 0 }}>
                        {evt.message}
                      </p>

                      {evt.acknowledge_note && (
                        <div style={{ marginTop: "0.5rem", background: "#f9fafb", padding: "0.4rem 0.75rem", borderRadius: "6px", fontSize: "0.85rem", color: "#374151" }}>
                          <strong>หมายเหตุ:</strong> {evt.acknowledge_note}
                          {evt.acknowledged_by_name && ` (โดย ${evt.acknowledged_by_name})`}
                        </div>
                      )}

                      {evt.resolve_reason && (
                        <div style={{ marginTop: "0.5rem", background: "#f0fdf4", padding: "0.4rem 0.75rem", borderRadius: "6px", fontSize: "0.85rem", color: "#166534" }}>
                          <strong>ผลการแก้ไข:</strong> {evt.resolve_reason}
                        </div>
                      )}
                    </div>

                    <div style={{ display: "flex", gap: "0.5rem" }}>
                      {evt.state === "OPEN" && (
                        <button
                          type="button"
                          onClick={() => {
                            setShowAckModal(evt);
                            setAckNote("");
                          }}
                          style={{
                            padding: "0.45rem 0.9rem",
                            borderRadius: "6px",
                            border: "1px solid #d97706",
                            background: "#fffbeb",
                            color: "#b45309",
                            fontSize: "0.85rem",
                            fontWeight: 700,
                            cursor: "pointer",
                            display: "flex",
                            alignItems: "center",
                            gap: "0.35rem",
                          }}
                        >
                          <Eye size={16} />
                          รับทราบ
                        </button>
                      )}

                      {evt.state !== "RESOLVED" && (
                        <button
                          type="button"
                          onClick={() => {
                            setShowResolveModal(evt);
                            setResolveReason("");
                          }}
                          style={{
                            padding: "0.45rem 0.9rem",
                            borderRadius: "6px",
                            border: "none",
                            background: "#059669",
                            color: "#fff",
                            fontSize: "0.85rem",
                            fontWeight: 700,
                            cursor: "pointer",
                            display: "flex",
                            alignItems: "center",
                            gap: "0.35rem",
                          }}
                        >
                          <Check size={16} />
                          แก้ไขแล้ว
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ) : activeTab === "rules" ? (
        /* ==================== TAB 2: ALERT RULES MANAGER ==================== */
        <div>
          <WeatherWarnings farmId={farmId} />
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
            <h2 style={{ fontSize: "1.15rem", fontWeight: 700, color: "#111827", margin: 0 }}>
              เงื่อนไขแจ้งเตือนทั้งหมด ({rules.length})
            </h2>

            <button
              type="button"
              onClick={() => setShowCreateRuleModal(true)}
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.4rem",
                padding: "0.55rem 1.1rem",
                background: "#059669",
                color: "#fff",
                border: "none",
                borderRadius: "8px",
                fontWeight: 700,
                fontSize: "0.9rem",
                cursor: "pointer",
              }}
            >
              <Plus size={18} />
              เพิ่มเงื่อนไขแจ้งเตือน
            </button>
          </div>

          {rules.length === 0 ? (
            <div style={{ textAlign: "center", padding: "4rem 0", background: "#f9fafb", borderRadius: "12px", border: "1px dashed #d1d5db" }}>
              <ShieldAlert size={42} color="#9ca3af" style={{ margin: "0 auto 0.75rem auto" }} />
              <h3 style={{ fontSize: "1.1rem", fontWeight: 700, color: "#111827", margin: 0 }}>ยังไม่มีเงื่อนไขแจ้งเตือน</h3>
              <p style={{ color: "#6b7280", margin: "0.25rem 0 1rem 0", fontSize: "0.9rem" }}>
                กดปุ่มด้านบนเพื่อกำหนดว่าจะให้เตือนเมื่อไร เช่น เมื่อดินแห้งหรืออากาศร้อนเกินไป
              </p>
            </div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))", gap: "1rem" }}>
              {rules.map((rule) => {
                const isCrit = rule.severity === "CRITICAL";
                const isWarn = rule.severity === "WARNING";

                return (
                  <div
                    key={rule.id}
                    style={{
                      background: "#fff",
                      border: "1px solid #e5e7eb",
                      borderRadius: "10px",
                      padding: "1.25rem",
                      boxShadow: "0 1px 3px rgba(0,0,0,0.04)",
                      display: "flex",
                      flexDirection: "column",
                      justifyContent: "space-between",
                    }}
                  >
                    <div>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "0.5rem" }}>
                        <span
                          style={{
                            fontSize: "0.75rem",
                            fontWeight: 700,
                            padding: "0.2rem 0.5rem",
                            borderRadius: "4px",
                            background: isCrit ? "#fee2e2" : isWarn ? "#fef3c7" : "#dbeafe",
                            color: isCrit ? "#991b1b" : isWarn ? "#92400e" : "#1e40af",
                          }}
                        >
                          {ALERT_SEVERITY_LABELS[rule.severity] ?? rule.severity}
                        </span>

                        <label style={{ display: "flex", alignItems: "center", gap: "0.35rem", cursor: "pointer", fontSize: "0.85rem", fontWeight: 600 }}>
                          <input
                            type="checkbox"
                            checked={rule.is_active}
                            onChange={() => handleToggleRule(rule)}
                            style={{ width: "16px", height: "16px", cursor: "pointer" }}
                          />
                          <span style={{ color: rule.is_active ? "#059669" : "#9ca3af" }}>
                            {rule.is_active ? "เปิดใช้อยู่" : "ปิดอยู่"}
                          </span>
                        </label>
                      </div>

                      <h3 style={{ fontSize: "1.05rem", fontWeight: 700, color: "#111827", margin: "0 0 0.4rem 0" }}>
                        {rule.name}
                      </h3>

                      <div style={{ fontSize: "0.85rem", color: "#4b5563", display: "flex", flexDirection: "column", gap: "0.25rem" }}>
                        <div>
                          <strong>ค่าที่ตรวจ:</strong> {METRIC_LABELS[rule.metric_type] || rule.metric_type}
                        </div>
                        <div>
                          <strong>เตือนเมื่อ:</strong> {OPERATOR_LABELS[rule.operator] || rule.operator}
                        </div>
                        <div>
                          <strong>ค่าที่กำหนด:</strong>{" "}
                          {rule.operator === "LESS_THAN" && `ต่ำกว่า ${rule.threshold_min}`}
                          {rule.operator === "GREATER_THAN" && `สูงกว่า ${rule.threshold_max}`}
                          {rule.operator === "OUT_OF_RANGE" && `ต่ำกว่า ${rule.threshold_min} หรือสูงกว่า ${rule.threshold_max}`}
                          {rule.operator === "OFFLINE_TIMEOUT" && `ไม่ส่งข้อมูลเกิน ${durationText(rule.duration_seconds)}`}
                        </div>
                        {rule.operator !== "OFFLINE_TIMEOUT" && (
                          <div>
                            <strong>ค่าเผื่อก่อนถือว่ากลับมาปกติ:</strong> {rule.hysteresis}
                          </div>
                        )}
                      </div>
                    </div>

                    <div style={{ borderTop: "1px solid #f3f4f6", paddingTop: "0.75rem", marginTop: "1rem", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <span style={{ fontSize: "0.75rem", color: "#9ca3af" }}>
                        {rule.notify_channels.includes("EMAIL") ? "แจ้งที่กระดิ่งบนเว็บและอีเมล" : "แจ้งที่กระดิ่งบนเว็บ"}
                      </span>

                      <button
                        type="button"
                        onClick={() => handleDeleteRule(rule.id, rule.name)}
                        style={{
                          background: "none",
                          border: "none",
                          color: "#ef4444",
                          cursor: "pointer",
                          padding: "0.25rem",
                          borderRadius: "4px",
                        }}
                        title="ลบเงื่อนไขนี้"
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        /* ==================== TAB 3: NOTIFICATION SETTINGS ==================== */
        <div style={{ maxWidth: "640px", background: "#fff", padding: "1.5rem", borderRadius: "12px", border: "1px solid #e5e7eb" }}>
          <h2 style={{ fontSize: "1.2rem", fontWeight: 700, color: "#111827", marginBottom: "1rem" }}>
            ตั้งค่าการรับแจ้งเตือน
          </h2>
          <p style={{ margin: "0 0 1rem", color: "#4b5563", fontSize: "0.9rem" }}>
            มีผลเฉพาะกับบัญชีของคุณ หน้าการแจ้งเตือนยังแสดงครบทุกเรื่องเสมอ
          </p>

          {!preference && (
            <div role="alert" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.75rem", color: "#991b1b" }}>
              <span>โหลดการตั้งค่าไม่สำเร็จ</span>
              <button
                type="button"
                onClick={fetchData}
                style={{ padding: "0.4rem 0.85rem", borderRadius: "6px", border: "1px solid #d1d5db", background: "#fff", cursor: "pointer", color: "#374151" }}
              >
                ลองใหม่
              </button>
            </div>
          )}

          {preference && (
            <form onSubmit={handleSavePreferences} style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                <label style={{ display: "flex", alignItems: "center", gap: "0.75rem", cursor: "pointer", fontSize: "0.95rem" }}>
                  <input
                    type="checkbox"
                    checked={preference.in_app_enabled}
                    onChange={(e) => setPreference({ ...preference, in_app_enabled: e.target.checked })}
                    style={{ width: "18px", height: "18px" }}
                  />
                  <span><strong>แจ้งบนเว็บ</strong> แสดงจำนวนที่กระดิ่งด้านบนของหน้าจอ</span>
                </label>

                <label style={{ display: "flex", alignItems: "center", gap: "0.75rem", cursor: "pointer", fontSize: "0.95rem" }}>
                  <input
                    type="checkbox"
                    checked={preference.email_enabled}
                    onChange={(e) => setPreference({ ...preference, email_enabled: e.target.checked })}
                    style={{ width: "18px", height: "18px" }}
                  />
                  <span><strong>แจ้งทางอีเมล</strong> ส่งไปยังอีเมลที่ใช้เข้าสู่ระบบ สำหรับเงื่อนไขที่เลือกให้แจ้งทางอีเมล คำเตือนฝนหนักและลมแรง และเรื่องอื่นที่ระบบตรวจให้เอง เช่น ถึงเวลาให้น้ำ หรือปั๊มไม่เปิดตามเวลา</span>
                </label>

                {preference.email_enabled && (
                  <div style={{ paddingLeft: "calc(18px + 0.75rem)", fontSize: "0.9rem", color: "#4b5563" }}>
                    <ul style={{ margin: "0 0 0.75rem", paddingLeft: "1.1rem", lineHeight: 1.7 }}>
                      <li><strong>เร่งด่วน</strong> ส่งทันที เรื่องเดิมไม่ส่งซ้ำภายใน 6 ชั่วโมง</li>
                      <li><strong>ควรระวัง</strong> ส่งรวมกันเป็นฉบับเดียว ห่างกันอย่างน้อย 6 ชั่วโมง ไม่ส่งช่วง 21:00-05:00 น.</li>
                      <li><strong>แจ้งให้ทราบ</strong> แสดงที่กระดิ่งบนเว็บอย่างเดียว เว้นแต่เลือกด้านล่าง</li>
                    </ul>
                    {preference.min_severity === "INFO" && (
                      <label style={{ display: "flex", alignItems: "center", gap: "0.75rem", cursor: "pointer" }}>
                        <input
                          type="checkbox"
                          checked={preference.email_info}
                          onChange={(e) => setPreference({ ...preference, email_info: e.target.checked })}
                          style={{ width: "18px", height: "18px", flexShrink: 0 }}
                        />
                        <span>ส่งเรื่องระดับแจ้งให้ทราบทางอีเมลด้วย</span>
                      </label>
                    )}
                  </div>
                )}
              </div>

              <div style={{ borderTop: "1px solid #e5e7eb", paddingTop: "1rem" }}>
                <h3 style={{ fontSize: "1rem", fontWeight: 600, color: "#111827", marginBottom: "0.5rem" }}>
                  ต้องการรับการแจ้งเตือนระดับใด
                </h3>
                <select
                  value={preference.min_severity}
                  onChange={(e) => setPreference({ ...preference, min_severity: e.target.value as AlertSeverity })}
                  style={{
                    padding: "0.5rem",
                    borderRadius: "6px",
                    border: "1px solid #d1d5db",
                    width: "100%",
                    fontSize: "0.95rem",
                  }}
                >
                  <option value="INFO">ทุกระดับ</option>
                  <option value="WARNING">เฉพาะควรระวังและเร่งด่วน</option>
                  <option value="CRITICAL">เฉพาะเร่งด่วน</option>
                </select>
              </div>

              <div style={{ borderTop: "1px solid #e5e7eb", paddingTop: "1rem" }}>
                <h3 style={{ fontSize: "1rem", fontWeight: 600, color: "#111827", marginBottom: "0.5rem" }}>
                  ช่วงเวลาที่ไม่ต้องการให้รบกวน
                </h3>
                <p style={{ fontSize: "0.85rem", color: "#6b7280", margin: "0 0 0.75rem 0" }}>
                  ระบบจะเก็บอีเมลไว้ส่งรวมเป็นฉบับเดียวเมื่อพ้นช่วงนี้ ส่วนกระดิ่งบนเว็บยังแสดงตามปกติ ถ้าไม่ต้องการใช้ให้เว้นว่างทั้งสองช่อง
                </p>
                <div style={{ display: "flex", gap: "1rem" }}>
                  <div style={{ flex: 1 }}>
                    <label style={{ display: "block", fontSize: "0.85rem", color: "#4b5563", marginBottom: "0.25rem" }}>
                      ตั้งแต่เวลา:
                    </label>
                    <input
                      type="time"
                      value={preference.quiet_hours_start || ""}
                      onChange={(e) => setPreference({ ...preference, quiet_hours_start: e.target.value || null })}
                      style={{ width: "100%", padding: "0.5rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                    />
                  </div>
                  <div style={{ flex: 1 }}>
                    <label style={{ display: "block", fontSize: "0.85rem", color: "#4b5563", marginBottom: "0.25rem" }}>
                      ถึงเวลา:
                    </label>
                    <input
                      type="time"
                      value={preference.quiet_hours_end || ""}
                      onChange={(e) => setPreference({ ...preference, quiet_hours_end: e.target.value || null })}
                      style={{ width: "100%", padding: "0.5rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                    />
                  </div>
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                style={{
                  padding: "0.75rem",
                  background: "#059669",
                  color: "#fff",
                  border: "none",
                  borderRadius: "8px",
                  fontWeight: 700,
                  fontSize: "1rem",
                  cursor: isSubmitting ? "not-allowed" : "pointer",
                  marginTop: "0.5rem",
                }}
              >
                {isSubmitting ? "กำลังบันทึก..." : "บันทึกการตั้งค่า"}
              </button>
            </form>
          )}
        </div>
      )}

      {/* ==================== CREATE RULE MODAL ==================== */}
      {showCreateRuleModal && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            background: "rgba(0,0,0,0.5)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 999,
            padding: "1rem",
          }}
        >
          <div
            style={{
              background: "#fff",
              borderRadius: "12px",
              maxWidth: "560px",
              width: "100%",
              maxHeight: "90vh",
              overflowY: "auto",
              padding: "1.5rem",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
              <h2 style={{ fontSize: "1.25rem", fontWeight: 700, margin: 0, color: "#111827" }}>
                เพิ่มเงื่อนไขแจ้งเตือน
              </h2>
              <button
                type="button"
                onClick={() => setShowCreateRuleModal(false)}
                style={{ background: "none", border: "none", cursor: "pointer", color: "#6b7280" }}
              >
                <X size={20} />
              </button>
            </div>

            <form onSubmit={handleCreateRule} style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <div>
                <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                  ชื่อเงื่อนไข *
                </label>
                <input
                  type="text"
                  placeholder="เช่น ดินแห้งเกินไป แปลง 1"
                  value={ruleName}
                  onChange={(e) => setRuleName(e.target.value)}
                  required
                  style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                />
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                    ค่าที่ตรวจ
                  </label>
                  <select
                    value={ruleMetric}
                    onChange={(e) => setRuleMetric(e.target.value)}
                    style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                  >
                    <option value="SOIL_MOISTURE">ความชื้นดิน (%)</option>
                    <option value="AIR_TEMP">อุณหภูมิอากาศ (°C)</option>
                    <option value="AIR_HUMIDITY">ความชื้นอากาศ (%RH)</option>
                    <option value="SOIL_EC">ความเค็มของดิน EC (µS/cm)</option>
                    <option value="SOIL_PH">ความเป็นกรด-ด่างของดิน (pH)</option>
                    <option value="OFFLINE_TIMEOUT">สถานีขาดการติดต่อ</option>
                  </select>
                </div>

                <div>
                  <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                    เตือนเมื่อ
                  </label>
                  <select
                    value={ruleOperator}
                    onChange={(e) => setRuleOperator(e.target.value)}
                    style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                  >
                    <option value="LESS_THAN">ต่ำกว่าค่าที่กำหนด</option>
                    <option value="GREATER_THAN">สูงกว่าค่าที่กำหนด</option>
                    <option value="OUT_OF_RANGE">อยู่นอกช่วงที่กำหนด</option>
                    <option value="OFFLINE_TIMEOUT">ไม่ส่งข้อมูลนานเกินกำหนด</option>
                  </select>
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                    ค่าต่ำสุด
                  </label>
                  <input
                    type="number"
                    step="any"
                    placeholder="เช่น 30.0"
                    value={thresholdMin}
                    onChange={(e) => setThresholdMin(e.target.value)}
                    style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                  />
                </div>

                <div>
                  <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                    ค่าสูงสุด
                  </label>
                  <input
                    type="number"
                    step="any"
                    placeholder="เช่น 45.0"
                    value={thresholdMax}
                    onChange={(e) => setThresholdMax(e.target.value)}
                    style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                  />
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                    นานเท่าไรจึงแจ้งเตือน (วินาที)
                  </label>
                  <input
                    type="number"
                    value={durationSeconds}
                    onChange={(e) => setDurationSeconds(e.target.value)}
                    placeholder="300"
                    style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                  />
                </div>

                <div>
                  <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                    ค่าเผื่อก่อนถือว่ากลับมาปกติ
                  </label>
                  <input
                    type="number"
                    step="any"
                    value={hysteresis}
                    onChange={(e) => setHysteresis(e.target.value)}
                    placeholder="2.0"
                    style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                  />
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <label style={{ display: "block", fontSize: "0.9rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                    ความสำคัญ
                  </label>
                  <select
                    value={ruleSeverity}
                    onChange={(e) => setRuleSeverity(e.target.value as AlertSeverity)}
                    style={{ width: "100%", padding: "0.55rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
                  >
                    <option value="INFO">{ALERT_SEVERITY_LABELS.INFO}</option>
                    <option value="WARNING">{ALERT_SEVERITY_LABELS.WARNING}</option>
                    <option value="CRITICAL">{ALERT_SEVERITY_LABELS.CRITICAL}</option>
                  </select>
                </div>

                <div style={{ display: "flex", alignItems: "center", paddingTop: "1.25rem" }}>
                  <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", cursor: "pointer", fontSize: "0.9rem" }}>
                    <input
                      type="checkbox"
                      checked={emailNotify}
                      onChange={(e) => setEmailNotify(e.target.checked)}
                      style={{ width: "16px", height: "16px" }}
                    />
                    <span>แจ้งทางอีเมลด้วย{ruleSeverity === "INFO" && <small style={{ display: "block", color: "#6b7280" }}>ระดับนี้ส่งเฉพาะคนที่เลือกรับไว้ในตั้งค่าการแจ้งเตือน</small>}</span>
                  </label>
                </div>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem", marginTop: "1rem" }}>
                <button
                  type="button"
                  onClick={() => setShowCreateRuleModal(false)}
                  style={{
                    padding: "0.55rem 1rem",
                    borderRadius: "6px",
                    border: "1px solid #d1d5db",
                    background: "#fff",
                    color: "#374151",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  ยกเลิก
                </button>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  style={{
                    padding: "0.55rem 1.25rem",
                    borderRadius: "6px",
                    border: "none",
                    background: "#059669",
                    color: "#fff",
                    fontWeight: 700,
                    cursor: isSubmitting ? "not-allowed" : "pointer",
                  }}
                >
                  {isSubmitting ? "กำลังบันทึก..." : "บันทึกเงื่อนไข"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ==================== ACKNOWLEDGE MODAL ==================== */}
      {showAckModal && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            background: "rgba(0,0,0,0.5)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 999,
            padding: "1rem",
          }}
        >
          <div style={{ background: "#fff", borderRadius: "12px", maxWidth: "480px", width: "100%", padding: "1.5rem" }}>
            <h2 style={{ fontSize: "1.2rem", fontWeight: 700, margin: "0 0 0.5rem 0", color: "#111827" }}>
              รับทราบการแจ้งเตือน
            </h2>
            <p style={{ fontSize: "0.9rem", color: "#4b5563", margin: "0 0 1rem 0" }}>
              {showAckModal.title} — {showAckModal.message}
            </p>

            <div style={{ marginBottom: "1rem" }}>
              <label style={{ display: "block", fontSize: "0.85rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                หมายเหตุ:
              </label>
              <textarea
                rows={3}
                placeholder="เช่น ทราบแล้ว กำลังไปเปิดวาล์วน้ำแปลง 1"
                value={ackNote}
                onChange={(e) => setAckNote(e.target.value)}
                style={{ width: "100%", padding: "0.5rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
              />
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
              <button
                type="button"
                onClick={() => setShowAckModal(null)}
                style={{ padding: "0.5rem 1rem", borderRadius: "6px", border: "1px solid #d1d5db", background: "#fff", cursor: "pointer" }}
              >
                ยกเลิก
              </button>
              <button
                type="button"
                onClick={handleAcknowledge}
                disabled={isSubmitting}
                style={{ padding: "0.5rem 1.2rem", borderRadius: "6px", border: "none", background: "#d97706", color: "#fff", fontWeight: 700, cursor: "pointer" }}
              >
                {isSubmitting ? "กำลังบันทึก..." : "รับทราบ"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ==================== RESOLVE MODAL ==================== */}
      {showResolveModal && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            background: "rgba(0,0,0,0.5)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 999,
            padding: "1rem",
          }}
        >
          <div style={{ background: "#fff", borderRadius: "12px", maxWidth: "480px", width: "100%", padding: "1.5rem" }}>
            <h2 style={{ fontSize: "1.2rem", fontWeight: 700, margin: "0 0 0.5rem 0", color: "#111827" }}>
              บันทึกว่าแก้ไขแล้ว
            </h2>
            <p style={{ fontSize: "0.9rem", color: "#4b5563", margin: "0 0 1rem 0" }}>
              {showResolveModal.title}
            </p>

            <div style={{ marginBottom: "1rem" }}>
              <label style={{ display: "block", fontSize: "0.85rem", fontWeight: 600, color: "#374151", marginBottom: "0.25rem" }}>
                แก้ไขอย่างไร:
              </label>
              <input
                type="text"
                placeholder="เช่น เปิดปั๊มน้ำรดแปลง 30 นาที ความชื้นกลับมาปกติแล้ว"
                value={resolveReason}
                onChange={(e) => setResolveReason(e.target.value)}
                style={{ width: "100%", padding: "0.5rem", borderRadius: "6px", border: "1px solid #d1d5db" }}
              />
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
              <button
                type="button"
                onClick={() => setShowResolveModal(null)}
                style={{ padding: "0.5rem 1rem", borderRadius: "6px", border: "1px solid #d1d5db", background: "#fff", cursor: "pointer" }}
              >
                ยกเลิก
              </button>
              <button
                type="button"
                onClick={handleResolve}
                disabled={isSubmitting}
                style={{ padding: "0.5rem 1.2rem", borderRadius: "6px", border: "none", background: "#059669", color: "#fff", fontWeight: 700, cursor: "pointer" }}
              >
                {isSubmitting ? "กำลังบันทึก..." : "บันทึก"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Floating Toast Notification */}
      <div
        style={{
          position: "fixed",
          bottom: "1.5rem",
          right: "1.5rem",
          zIndex: 9999,
          display: "flex",
          flexDirection: "column",
          gap: "0.5rem",
        }}
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            style={{
              background: toast.type === "success" ? "#065f46" : "#991b1b",
              color: "#fff",
              padding: "0.75rem 1rem",
              borderRadius: "8px",
              boxShadow: "0 4px 12px rgba(0,0,0,0.15)",
              display: "flex",
              alignItems: "center",
              gap: "0.5rem",
              minWidth: "260px",
            }}
          >
            {toast.type === "success" ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 700, fontSize: "0.85rem" }}>{toast.title}</div>
              <div style={{ fontSize: "0.8rem", opacity: 0.9 }}>{toast.detail}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
