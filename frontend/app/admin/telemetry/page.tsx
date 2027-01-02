"use client";

import {
  AlertOctagon,
  Archive,
  CheckCircle2,
  CloudSun,
  Cpu,
  Database,
  LoaderCircle,
  Radio,
  RefreshCw,
  Server,
  Zap,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

type QuarantineLogItem = {
  id: string;
  topic: string;
  message_id: string | null;
  quarantine_reason: string | null;
  validation_status: string;
  received_at: string;
};

type BackupOverview = {
  state: "OK" | "WAITING" | "FAILING" | "SILENT";
  last_backup_at: string | null;
  last_test_at: string | null;
  failing_since: string | null;
  last_error: string | null;
};

type TmdOverview = {
  state: "OFF" | "OK" | "EXPIRING" | "EXPIRED" | "REFUSED" | "FAILING";
  expires_at: string | null;
  failing_since: string | null;
  last_error: string | null;
};

type AdminOverview = {
  active_stations_count: number;
  online_stations_count: number;
  total_readings_24h: number;
  quarantined_messages_24h: number;
  ingestion_rate_per_min: number;
  recent_quarantine_logs: QuarantineLogItem[];
  backup: BackupOverview;
  tmd: TmdOverview;
};

const BACKUP_STATES: Record<BackupOverview["state"], { label: string; color: string }> = {
  OK: { label: "ทำงานปกติ", color: "var(--brand-700)" },
  WAITING: { label: "กำลังรอผลการตรวจ", color: "var(--ink-600)" },
  FAILING: { label: "สำรองข้อมูลไม่สำเร็จ", color: "#b91c1c" },
  SILENT: { label: "บริการสำรองข้อมูลไม่ทำงาน", color: "#b91c1c" },
};

const TMD_STATES: Record<Exclude<TmdOverview["state"], "OFF">, { label: string; color: string }> = {
  OK: { label: "ทำงานปกติ", color: "var(--brand-700)" },
  EXPIRING: { label: "token ใกล้หมดอายุ", color: "#b45309" },
  EXPIRED: { label: "token หมดอายุแล้ว", color: "#b91c1c" },
  REFUSED: { label: "กรมอุตุนิยมวิทยาไม่รับ token", color: "#b91c1c" },
  FAILING: { label: "ขอพยากรณ์ไม่ได้", color: "#b91c1c" },
};

const moment = (value: string | null, missing: string) =>
  value ? new Date(value).toLocaleString("th-TH", { dateStyle: "medium", timeStyle: "short" }) : missing;

// The ingestor stores these reasons in English for its logs; the original stays as a tooltip.
const REJECT_REASONS: [RegExp, string][] = [
  [/^Invalid JSON/, "อ่านข้อความไม่ได้ เพราะรูปแบบไม่ถูกต้อง"],
  [/^Weather Station '(.*)' not found/, "ไม่พบสถานี $1 ในระบบ"],
  [/^Soil Sensor '(.*)' not found/, "ไม่พบเซนเซอร์ $1 ในระบบ"],
  [/^Relay command .* not found/, "อุปกรณ์ตอบกลับคำสั่งที่ไม่มีในระบบ"],
  [/^ACK does not match/, "อุปกรณ์ตอบกลับคำสั่งของสถานีหรือช่องอื่น"],
  [/does not match the topic/, "รหัสสถานีในข้อความไม่ตรงกับช่องทางที่ส่งมา"],
  [/^Invalid relay payload/, "ข้อความจากกล่องควบคุมไม่ครบหรือผิดรูปแบบ"],
];

function rejectReason(reason: string | null): string {
  if (!reason) return "ไม่ทราบสาเหตุ";
  const known = REJECT_REASONS.find(([pattern]) => pattern.test(reason));
  return known ? (reason.match(known[0])?.[0] ?? "").replace(known[0], known[1]) : reason;
}

export default function AdminTelemetryPage() {
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(true);

  const loadData = useCallback(async () => {
    try {
      const data = await apiFetch<AdminOverview>("/admin/telemetry/overview");
      setOverview(data);
      setError("");
    } catch {
      setError("โหลดสถานะระบบไม่สำเร็จ หน้านี้ดูได้เฉพาะผู้ดูแลระบบ");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch<AdminOverview>("/admin/telemetry/overview")
      .then((data) => {
        if (active) {
          setOverview(data);
          setError("");
          setLoading(false);
        }
      })
      .catch(() => {
        if (active) {
          setError("โหลดสถานะระบบไม่สำเร็จ หน้านี้ดูได้เฉพาะผู้ดูแลระบบ");
          setLoading(false);
        }
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!autoRefresh) return;
    const interval = setInterval(loadData, 10000);
    return () => clearInterval(interval);
  }, [autoRefresh, loadData]);

  return (
    <>
      <div className="workspace-heading">
        <div>
          <p className="eyebrow">ผู้ดูแลระบบ</p>
          <h1>สถานะการรับข้อมูล</h1>
          <p>ดูจำนวนสถานีที่ส่งข้อมูล ปริมาณข้อมูลที่เข้ามา และข้อความที่ระบบไม่รับจากทุกสวน</p>
        </div>
        <div className="workspace-heading__actions" style={{ display: "flex", gap: "var(--space-2)", alignItems: "center" }}>
          <button
            className={`button ${autoRefresh ? "button--secondary" : "button--ghost-light"}`}
            onClick={() => setAutoRefresh((v) => !v)}
          >
            <Radio style={{ width: 16, color: autoRefresh ? "var(--brand-700)" : "inherit" }} />
            {autoRefresh ? "อัปเดตเองทุก 10 วินาที" : "หยุดอัปเดตอยู่"}
          </button>
          <button className="button button--secondary" onClick={loadData}>
            <RefreshCw style={{ width: 16 }} />โหลดข้อมูลใหม่
          </button>
        </div>
      </div>

      {error && <div className="form-status form-status--danger">{error}</div>}

      {loading ? (
        <div className="workspace-state"><LoaderCircle className="is-spinning" /><h2>กำลังโหลดสถานะระบบ...</h2></div>
      ) : !overview ? null : (
        <div style={{ display: "grid", gap: "var(--space-6)" }}>

          {/* Key Platform Metric Cards */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "var(--space-4)" }}>
            <div className="registry-surface" style={{ padding: "var(--space-4)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <span style={{ fontSize: 13, color: "var(--ink-600)", fontWeight: 600 }}>สถานีตรวจอากาศทั้งหมด</span>
                <Cpu style={{ color: "var(--brand-700)", width: 20 }} />
              </div>
              <div style={{ margin: "var(--space-2) 0 4px", fontSize: 28, fontWeight: 800, color: "var(--ink-950)" }}>
                {overview.active_stations_count} <span style={{ fontSize: 14, fontWeight: 500, color: "var(--ink-600)" }}>สถานี</span>
              </div>
              <span style={{ fontSize: 12, color: overview.online_stations_count > 0 ? "var(--brand-700)" : "var(--ink-500)" }}>
                ส่งข้อมูลใน 25 นาทีที่ผ่านมา {overview.online_stations_count} สถานี
              </span>
            </div>

            <div className="registry-surface" style={{ padding: "var(--space-4)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <span style={{ fontSize: 13, color: "var(--ink-600)", fontWeight: 600 }}>รับข้อมูลเฉลี่ย</span>
                <Zap style={{ color: "#2563eb", width: 20 }} />
              </div>
              <div style={{ margin: "var(--space-2) 0 4px", fontSize: 28, fontWeight: 800, color: "var(--ink-950)" }}>
                {overview.ingestion_rate_per_min} <span style={{ fontSize: 14, fontWeight: 500, color: "var(--ink-600)" }}>ค่าต่อนาที</span>
              </div>
              <span style={{ fontSize: 12, color: "var(--ink-600)" }}>เฉลี่ยจาก 24 ชม. ที่ผ่านมา</span>
            </div>

            <div className="registry-surface" style={{ padding: "var(--space-4)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <span style={{ fontSize: 13, color: "var(--ink-600)", fontWeight: 600 }}>ข้อมูลที่ได้รับใน 24 ชม.</span>
                <Database style={{ color: "#10b981", width: 20 }} />
              </div>
              <div style={{ margin: "var(--space-2) 0 4px", fontSize: 28, fontWeight: 800, color: "var(--ink-950)" }}>
                {overview.total_readings_24h.toLocaleString("th-TH")} <span style={{ fontSize: 14, fontWeight: 500, color: "var(--ink-600)" }}>ค่า</span>
              </div>
              <span style={{ fontSize: 12, color: "var(--ink-600)" }}>บันทึกลงฐานข้อมูลแล้ว</span>
            </div>

            <div className="registry-surface" style={{ padding: "var(--space-4)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <span style={{ fontSize: 13, color: "var(--ink-600)", fontWeight: 600 }}>ข้อความที่ไม่รับใน 24 ชม.</span>
                <AlertOctagon style={{ color: overview.quarantined_messages_24h > 0 ? "#b91c1c" : "#10b981", width: 20 }} />
              </div>
              <div style={{ margin: "var(--space-2) 0 4px", fontSize: 28, fontWeight: 800, color: overview.quarantined_messages_24h > 0 ? "#b91c1c" : "var(--ink-950)" }}>
                {overview.quarantined_messages_24h} <span style={{ fontSize: 14, fontWeight: 500, color: "var(--ink-600)" }}>ข้อความ</span>
              </div>
              <span style={{ fontSize: 12, color: overview.quarantined_messages_24h === 0 ? "var(--brand-700)" : "#b91c1c" }}>
                {overview.quarantined_messages_24h === 0 ? "ไม่มีข้อความที่มีปัญหา" : "ดูสาเหตุในตารางด้านล่าง"}
              </span>
            </div>
          </div>

          {/* MQTT Broker Status Box */}
          <section className="registry-surface" style={{ padding: "var(--space-5)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", marginBottom: "var(--space-3)" }}>
              <Server style={{ color: "var(--brand-700)", width: 24, height: 24 }} />
              <div>
                <h2 style={{ fontSize: 18, margin: 0 }}>ช่องทางรับข้อมูลจากอุปกรณ์</h2>
                <span style={{ fontSize: 13, color: "var(--ink-600)" }}>
                  อุปกรณ์เชื่อมต่อผ่าน MQTT แบบเข้ารหัส (TLS) ที่พอร์ต 8883
                </span>
              </div>
            </div>
            <div style={{ display: "flex", gap: "var(--space-4)", flexWrap: "wrap", fontSize: 13, color: "var(--ink-800)", background: "var(--canvas-soft)", padding: "var(--space-3) var(--space-4)", borderRadius: "var(--radius-sm)" }}>
              {overview.online_stations_count > 0
                ? "มีข้อมูลเข้าระบบใน 25 นาทีที่ผ่านมา"
                : "ไม่มีข้อมูลเข้าระบบเกิน 25 นาทีแล้ว ควรตรวจสอบระบบรับข้อมูลและอุปกรณ์"}
            </div>
          </section>

          {/* Backups */}
          <section className="registry-surface" style={{ padding: "var(--space-5)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", marginBottom: "var(--space-3)" }}>
              <Archive style={{ color: BACKUP_STATES[overview.backup.state].color, width: 24, height: 24 }} />
              <div>
                <h2 style={{ fontSize: 18, margin: 0 }}>การสำรองข้อมูล</h2>
                <span style={{ fontSize: 13, fontWeight: 600, color: BACKUP_STATES[overview.backup.state].color }}>
                  {BACKUP_STATES[overview.backup.state].label}
                  {overview.backup.state === "FAILING" && ` ตั้งแต่ ${moment(overview.backup.failing_since, "-")}`}
                </span>
              </div>
            </div>
            <div style={{ display: "flex", gap: "var(--space-2) var(--space-6)", flexWrap: "wrap", fontSize: 13, color: "var(--ink-800)", background: "var(--canvas-soft)", padding: "var(--space-3) var(--space-4)", borderRadius: "var(--radius-sm)" }}>
              <span>สำรองล่าสุด: <strong>{moment(overview.backup.last_backup_at, "ยังไม่มี")}</strong></span>
              <span>ทดลองกู้คืนล่าสุด: <strong>{moment(overview.backup.last_test_at, "ยังไม่เคย")}</strong></span>
            </div>
            {(overview.backup.state === "FAILING" || overview.backup.state === "SILENT") && (
              <p style={{ fontSize: 13, color: "var(--ink-800)", margin: "var(--space-3) 0 0", overflowWrap: "anywhere" }}>
                ตรวจว่าดิสก์ที่เก็บข้อมูลสำรองยังต่ออยู่และมีที่ว่าง ระบบจะลองใหม่เองทุก 5 นาที
                {overview.backup.last_error && <> ข้อความจากระบบ: <code>{overview.backup.last_error}</code></>}
              </p>
            )}
          </section>

          {overview.tmd.state !== "OFF" && (
            <section className="registry-surface" style={{ padding: "var(--space-5)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", marginBottom: "var(--space-3)" }}>
                <CloudSun style={{ color: TMD_STATES[overview.tmd.state].color, width: 24, height: 24 }} />
                <div>
                  <h2 style={{ fontSize: 18, margin: 0 }}>พยากรณ์ของกรมอุตุนิยมวิทยา</h2>
                  <span style={{ fontSize: 13, fontWeight: 600, color: TMD_STATES[overview.tmd.state].color }}>
                    {TMD_STATES[overview.tmd.state].label}
                    {(overview.tmd.state === "REFUSED" || overview.tmd.state === "FAILING") && ` ตั้งแต่ ${moment(overview.tmd.failing_since, "-")}`}
                  </span>
                </div>
              </div>
              <div style={{ fontSize: 13, color: "var(--ink-800)", background: "var(--canvas-soft)", padding: "var(--space-3) var(--space-4)", borderRadius: "var(--radius-sm)" }}>
                token ใช้ได้ถึง: <strong>{moment(overview.tmd.expires_at, "token ไม่ได้ระบุไว้")}</strong>
              </div>
              {overview.tmd.state !== "OK" && (
                <p style={{ fontSize: 13, color: "var(--ink-800)", margin: "var(--space-3) 0 0", overflowWrap: "anywhere" }}>
                  {overview.tmd.state === "FAILING"
                    ? <>ระบบกำลังลองใหม่ทุก 30 นาที ระหว่างนี้ใช้พยากรณ์ของ Open-Meteo แทน ข้อความจากระบบ: <code>{overview.tmd.last_error}</code></>
                    : <>ขอ token ใหม่ที่ <a href="https://data.tmd.go.th/nwpapi/doc/" target="_blank" rel="noreferrer">data.tmd.go.th</a> แล้วสั่ง <code>./setup.sh tmd</code> บน server {overview.tmd.state === "EXPIRING" ? "เมื่อหมดอายุแล้วระบบจะ" : "ระหว่างนี้ระบบ"}ใช้พยากรณ์ของ Open-Meteo แทน</>}
                </p>
              )}
            </section>
          )}

          {/* Quarantine Logs Table */}
          <section className="registry-surface" style={{ padding: "var(--space-5)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-4)" }}>
              <div>
                <h2 style={{ fontSize: 18, margin: 0 }}>ข้อความที่ระบบไม่รับ (ล่าสุด 20 รายการ)</h2>
                <p style={{ fontSize: 13, color: "var(--ink-600)", margin: "2px 0 0" }}>
                  ข้อความที่ผิดรูปแบบ หรือมาจากอุปกรณ์ที่ไม่ได้เพิ่มไว้ในระบบ จะเก็บไว้ที่นี่เพื่อตรวจสอบ
                </p>
              </div>
            </div>

            {overview.recent_quarantine_logs.length === 0 ? (
              <div className="registry-empty" style={{ padding: "var(--space-5)" }}>
                <CheckCircle2 style={{ color: "var(--brand-700)" }} />
                <h3>ไม่มีข้อความที่มีปัญหา</h3>
                <p>ระบบรับและบันทึกข้อความทั้งหมดแล้ว</p>
              </div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                  <thead>
                    <tr style={{ borderBottom: "2px solid var(--line)", textAlign: "left" }}>
                      <th style={{ padding: "8px" }}>เวลาที่ได้รับ</th>
                      <th style={{ padding: "8px" }}>ช่องทางที่ส่งมา (topic)</th>
                      <th style={{ padding: "8px" }}>รหัสข้อความ</th>
                      <th style={{ padding: "8px" }}>สาเหตุที่ไม่รับ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.recent_quarantine_logs.map((item) => (
                      <tr key={item.id} style={{ borderBottom: "1px solid var(--line)" }}>
                        <td style={{ padding: "8px", whiteSpace: "nowrap", color: "var(--ink-600)" }}>
                          {new Date(item.received_at).toLocaleString("th-TH")}
                        </td>
                        <td style={{ padding: "8px", fontFamily: "monospace" }}>{item.topic}</td>
                        <td style={{ padding: "8px", fontFamily: "monospace" }}>{item.message_id || "-"}</td>
                        <td title={item.quarantine_reason ?? undefined} style={{ padding: "8px", color: "#b91c1c", fontWeight: 600 }}>{rejectReason(item.quarantine_reason)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

        </div>
      )}
    </>
  );
}
