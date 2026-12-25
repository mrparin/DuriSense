"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  LandPlot,
  LoaderCircle,
  Power,
  RefreshCw,
  Timer,
  X,
  Zap,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";

type Farm = { id: string; name: string };

type RelayState = "ON" | "OFF";

type RelayCommandState =
  | "PENDING"
  | "ACKNOWLEDGED"
  | "FAILED"
  | "TIMEOUT"
  | "EXPIRED"
  | "STATE_MISMATCH";

type RelayChannel = {
  id: string;
  farm_id: string;
  plot_id: string | null;
  plot_name: string | null;
  station_id: string;
  station_code: string;
  channel_number: number;
  display_name: string;
  gpio_pin: number | null;
  description: string | null;
  desired_state: "ON" | "OFF";
  reported_state: "ON" | "OFF";
  last_command_at: string | null;
  last_ack_at: string | null;
  active_duration_seconds: number | null;
  auto_off_at: string | null;
  remaining_seconds: number | null;
  command_id: string | null;
  command_state: RelayCommandState | null;
  failure_reason: string | null;
  /** false: reported_state is only the last known value, so show it as unknown. */
  state_confirmed: boolean;
  can_control: boolean;
  client_deadline_ms?: number | null;
};

type RelayCommandResponse = {
  id: string;
  state: RelayCommandState;
  created_at: string;
  expires_at: string;
};

type TrackedCommand = {
  commandId: string;
  targetState: RelayState;
  durationSeconds: number | null;
};

const DISPATCH_ERRORS: Record<string, string> = {
  RELAY_COMMAND_PENDING: "คำสั่งก่อนหน้ายังรออุปกรณ์ยืนยันอยู่ กรุณารอสักครู่",
  RELAY_CONTROL_FORBIDDEN: "บัญชีนี้ดูสถานะได้ แต่ไม่มีสิทธิ์สั่งงานรีเลย์ของสวนนี้",
  RELAY_DISPATCH_FAILED: "ส่งคำสั่งไปยังระบบสื่อสารอุปกรณ์ไม่ได้ รีเลย์ไม่ได้ถูกสั่งงาน",
};

type ToastNotification = {
  id: string;
  type: "success" | "error";
  title: string;
  detail: string;
};

function getNowMs(): number {
  return Date.now();
}

function attachClientDeadlines(items: RelayChannel[]): RelayChannel[] {
  const fetchedAt = getNowMs();
  return items.map((ch) => {
    if (ch.reported_state === "ON" && ch.active_duration_seconds != null) {
      if (ch.remaining_seconds != null) {
        return { ...ch, client_deadline_ms: fetchedAt + ch.remaining_seconds * 1000 };
      }
      if (ch.auto_off_at) {
        return { ...ch, client_deadline_ms: new Date(ch.auto_off_at).getTime() };
      }
    }
    return { ...ch, client_deadline_ms: null };
  });
}

function formatCountdown(totalSeconds: number): string {
  const secs = Math.max(0, Math.floor(totalSeconds));
  const hrs = Math.floor(secs / 3600);
  const mins = Math.floor((secs % 3600) / 60);
  const remSecs = secs % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  if (hrs > 0) {
    return `${pad(hrs)}:${pad(mins)}:${pad(remSecs)}`;
  }
  return `${pad(mins)}:${pad(remSecs)}`;
}

function formatDurationLabel(durationSeconds: number): string {
  if (durationSeconds >= 3600 && durationSeconds % 3600 === 0) {
    return `${durationSeconds / 3600} ชม.`;
  }
  if (durationSeconds >= 60) {
    return `${Math.round(durationSeconds / 60)} นาที`;
  }
  return `${durationSeconds} วินาที`;
}

export function RelayControlCenter() {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [farmId, setFarmId] = useState("");
  const [channels, setChannels] = useState<RelayChannel[]>([]);
  const [loading, setLoading] = useState(true);
  const [actionLoadingId, setActionLoadingId] = useState<string | null>(null);
  const [selectedDuration, setSelectedDuration] = useState<number | null>(900); // Default 15 mins (900s)
  const [toasts, setToasts] = useState<ToastNotification[]>([]);
  const [nowMs, setNowMs] = useState<number>(getNowMs);
  const expirySyncGuardRef = useRef<number>(0);
  const trackedCommandsRef = useRef<Map<string, TrackedCommand>>(new Map());

  // Toast Helper
  const addToast = useCallback((type: "success" | "error", title: string, detail: string) => {
    const id = Math.random().toString(36).substring(2, 9);
    setToasts((prev) => [...prev, { id, type, title, detail }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  const removeToast = (id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  };

  // Show server state, and announce the outcome of commands sent from this screen
  const receiveChannels = useCallback(
    (items: RelayChannel[]) => {
      for (const ch of items) {
        const tracked = trackedCommandsRef.current.get(ch.id);
        if (!tracked || ch.command_id !== tracked.commandId || ch.command_state === "PENDING") continue;
        trackedCommandsRef.current.delete(ch.id);
        const verb = tracked.targetState === "ON" ? "เปิด" : "ปิด";
        const label = `${ch.display_name} [${ch.plot_name || "ทุกโซน"}]`;
        if (ch.command_state === "ACKNOWLEDGED") {
          const durationText =
            tracked.targetState === "OFF"
              ? ""
              : tracked.durationSeconds
                ? ` (ปิดอัตโนมัติใน ${formatDurationLabel(tracked.durationSeconds)})`
                : " (เปิดค้างไว้ต่อเนื่อง)";
          addToast("success", `อุปกรณ์ยืนยันการ${verb}แล้ว`, `แชนเนล: ${label}${durationText}`);
        } else {
          addToast("error", `สั่ง${verb}ไม่สำเร็จ`, `${label}: ${ch.failure_reason || "อุปกรณ์ไม่ยืนยันคำสั่ง"}`);
        }
      }
      setChannels(attachClientDeadlines(items));
      setNowMs(getNowMs());
    },
    [addToast]
  );

  // Load farms
  useEffect(() => {
    let cancelled = false;
    apiFetch<Farm[]>("/farms")
      .then((items) => {
        if (cancelled) return;
        setFarms(items);
        if (items.length > 0) {
          setFarmId(items[0].id);
        } else {
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          addToast("error", "เกิดข้อผิดพลาด", "ไม่สามารถโหลดข้อมูลสวนได้ กรุณาตรวจสอบการเข้าสู่ระบบ");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [addToast]);

  // Load relay channels callback for manual refresh & auto-expiry sync
  const loadRelayChannels = useCallback(async () => {
    if (!farmId) return;
    try {
      const items = await apiFetch<RelayChannel[]>(`/farms/${farmId}/relays`);
      receiveChannels(items);
    } catch {
      addToast("error", "เกิดข้อผิดพลาด", "ไม่สามารถดึงข้อมูลแชนเนลรีเลย์ของสวนนี้ได้");
    } finally {
      setLoading(false);
    }
  }, [farmId, addToast, receiveChannels]);

  const hasPendingCommand = channels.some((ch) => ch.command_state === "PENDING");

  useEffect(() => {
    let cancelled = false;
    if (!farmId) return;

    apiFetch<RelayChannel[]>(`/farms/${farmId}/relays`)
      .then((items) => {
        if (!cancelled) receiveChannels(items);
      })
      .catch(() => {
        if (!cancelled) addToast("error", "เกิดข้อผิดพลาด", "ไม่สามารถดึงข้อมูลแชนเนลรีเลย์ของสวนนี้ได้");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    const interval = setInterval(() => {
      apiFetch<RelayChannel[]>(`/farms/${farmId}/relays`)
        .then((items) => {
          if (!cancelled) receiveChannels(items);
        })
        .catch(() => {});
    }, hasPendingCommand ? 1000 : 8000);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [farmId, hasPendingCommand, addToast, receiveChannels]);

  // Live 1-second ticker when at least one channel has an active countdown timer
  const hasActiveCountdown = useMemo(
    () => channels.some((ch) => ch.reported_state === "ON" && ch.state_confirmed && ch.client_deadline_ms != null),
    [channels]
  );

  useEffect(() => {
    if (!hasActiveCountdown) return;
    const ticker = setInterval(() => {
      const current = getNowMs();
      setNowMs(current);

      const anyJustExpired = channels.some(
        (ch) =>
          ch.reported_state === "ON" &&
          ch.state_confirmed &&
          ch.client_deadline_ms != null &&
          current >= ch.client_deadline_ms
      );
      if (anyJustExpired && current - expirySyncGuardRef.current > 2500) {
        expirySyncGuardRef.current = current;
        loadRelayChannels();
      }
    }, 1000);

    return () => clearInterval(ticker);
  }, [hasActiveCountdown, channels, loadRelayChannels]);

  // Group channels by Plot / Zone / Station
  const groupedChannels = useMemo(() => {
    const map = new Map<
      string,
      {
        plotId: string | null;
        plotName: string;
        stationId: string;
        stationCode: string;
        channels: RelayChannel[];
      }
    >();

    for (const ch of channels) {
      const key = ch.plot_id || ch.station_id || "general";
      if (!map.has(key)) {
        map.set(key, {
          plotId: ch.plot_id,
          plotName: ch.plot_name || "แปลงทั่วไป",
          stationId: ch.station_id,
          stationCode: ch.station_code,
          channels: [],
        });
      }
      map.get(key)!.channels.push(ch);
    }

    const groups = Array.from(map.values());
    for (const g of groups) {
      g.channels.sort((a, b) => a.channel_number - b.channel_number);
    }
    groups.sort((a, b) => a.plotName.localeCompare(b.plotName));
    return groups;
  }, [channels]);

  // The relay only counts as switched once the device confirms, so this just marks the command PENDING.
  const sendRelayCommand = async (channel: RelayChannel, targetState: RelayState) => {
    const durationSeconds = targetState === "ON" ? selectedDuration : null;
    setActionLoadingId(channel.id);
    try {
      const res = await apiFetch<RelayCommandResponse>(
        `/farms/${farmId}/relays/${channel.id}/command`,
        {
          method: "POST",
          body: JSON.stringify({ target_state: targetState, duration_seconds: durationSeconds }),
        }
      );
      trackedCommandsRef.current.set(channel.id, { commandId: res.id, targetState, durationSeconds });
      setChannels((prev) =>
        prev.map((c) =>
          c.id === channel.id
            ? { ...c, desired_state: targetState, command_id: res.id, command_state: res.state, failure_reason: null }
            : c
        )
      );
    } catch (error) {
      const code = error instanceof ApiError ? error.body.code : "";
      addToast("error", "สั่งงานไม่สำเร็จ", DISPATCH_ERRORS[code] ?? "ไม่สามารถส่งคำสั่งได้ กรุณาลองใหม่อีกครั้ง");
      loadRelayChannels();
    } finally {
      setActionLoadingId(null);
    }
  };

  return (
    <>
      {/* Toast Notification Container */}
      <div
        style={{
          position: "fixed",
          bottom: 24,
          right: 24,
          zIndex: 9999,
          display: "flex",
          flexDirection: "column",
          gap: 10,
          pointerEvents: "none",
        }}
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            style={{
              pointerEvents: "auto",
              background: t.type === "success" ? "#065f46" : "#991b1b",
              color: "#fff",
              padding: "12px 18px",
              borderRadius: "8px",
              boxShadow: "0 10px 25px -5px rgba(0, 0, 0, 0.3)",
              display: "flex",
              alignItems: "flex-start",
              gap: 12,
              minWidth: 300,
              maxWidth: 420,
              animation: "fadeIn 0.2s ease-in-out",
            }}
          >
            <CheckCircle2 style={{ width: 20, height: 20, flexShrink: 0, marginTop: 2 }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 700, fontSize: 14 }}>{t.title}</div>
              <div style={{ fontSize: 12.5, opacity: 0.92, marginTop: 2 }}>{t.detail}</div>
            </div>
            <button
              type="button"
              onClick={() => removeToast(t.id)}
              style={{
                background: "transparent",
                border: 0,
                color: "#fff",
                cursor: "pointer",
                padding: 0,
                opacity: 0.7,
              }}
            >
              <X style={{ width: 16 }} />
            </button>
          </div>
        ))}
      </div>

      {/* Page Header */}
      <div className="registry-header" style={{ marginBottom: "var(--space-4)" }}>
        <div>
          <span className="farmer-badge">Real-Time Actuator & Pump Control</span>
          <h1 style={{ margin: "var(--space-2) 0", fontSize: "1.75rem", fontWeight: 700 }}>
            ศูนย์ควบคุมรีเลย์ปั๊มน้ำและวาล์ว
          </h1>
          <p className="registry-subtitle">
            สั่งงานเปิด-ปิดปั๊มน้ำ สปริงเกลอร์ และวาล์วจ่ายปุ๋ยภาคสนามแยกตามแปลงอย่างเป็นระเบียบ พร้อมระบบแจ้งยืนยันสถานะ ACK
          </p>
        </div>
        <button
          type="button"
          className="farmer-button"
          onClick={loadRelayChannels}
          disabled={loading}
          style={{ gap: "var(--space-2)" }}
        >
          <RefreshCw className={loading ? "is-spinning" : ""} style={{ width: 16 }} />
          รีเฟรชสถานะ
        </button>
      </div>

      {/* Farm Selector & Pulse Duration Toolbar */}
      <div className="registry-toolbar" style={{ flexWrap: "wrap", gap: "var(--space-3)", marginBottom: "var(--space-5)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
          <label htmlFor="farm-select"><strong>สวน:</strong></label>
          <select
            id="farm-select"
            value={farmId}
            onChange={(e) => setFarmId(e.target.value)}
            style={{ fontWeight: 600 }}
          >
            {farms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
        </div>

        {/* Pulse Duration Preset Selector */}
        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", marginLeft: "auto", flexWrap: "wrap" }}>
          <span style={{ fontSize: 13, color: "var(--ink-700)", fontWeight: 600, display: "flex", alignItems: "center", gap: "4px" }}>
            <Clock style={{ width: 15 }} /> ตั้งเวลาปิดอัตโนมัติ (Pulse Timer):
          </span>
          <div className="button-group" style={{ display: "flex", border: "1px solid var(--line-strong)", borderRadius: "var(--radius-sm)", overflow: "hidden" }}>
            {[
              { label: "5 นาที", val: 300 },
              { label: "15 นาที", val: 900 },
              { label: "30 นาที", val: 1800 },
              { label: "1 ชั่วโมง", val: 3600 },
              { label: "เปิดค้างไว้", val: null },
            ].map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => setSelectedDuration(p.val)}
                style={{
                  padding: "6px 12px",
                  border: 0,
                  background: selectedDuration === p.val ? "var(--brand-700)" : "#fff",
                  color: selectedDuration === p.val ? "#fff" : "var(--ink-800)",
                  cursor: "pointer",
                  fontWeight: 600,
                  fontSize: 12.5,
                }}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {loading ? (
        <div className="workspace-state"><LoaderCircle className="is-spinning" /><h2>กำลังเชื่อมต่ออุปกรณ์ควบคุม...</h2></div>
      ) : groupedChannels.length === 0 ? (
        <div className="workspace-state">
          <Zap style={{ width: 36, height: 36, color: "var(--ink-400)", margin: "0 auto var(--space-2)" }} />
          <h2>ไม่พบแชนเนลรีเลย์ในสวนนี้</h2>
          <p>กรุณาตรวจสอบการลงทะเบียนสถานีตรวจอากาศและโมดูลรีเลย์</p>
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "1.75rem" }}>
          {/* Grouped by Plot / Zone / Station */}
          {groupedChannels.map((grp) => {
            const activeCount = grp.channels.filter((c) => c.state_confirmed && c.reported_state === "ON").length;
            const unknownCount = grp.channels.filter((c) => !c.state_confirmed).length;

            return (
              <div
                key={grp.plotId || grp.stationCode}
                style={{
                  background: "#fff",
                  borderRadius: "14px",
                  border: "1px solid var(--line-strong)",
                  boxShadow: "0 2px 8px rgba(0,0,0,0.04)",
                  padding: "1.25rem 1.5rem",
                }}
              >
                {/* Group Header: Plot Name & Station Info */}
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: "0.75rem",
                    marginBottom: "1.25rem",
                    paddingBottom: "0.75rem",
                    borderBottom: "1px solid #f3f4f6",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
                    <div
                      style={{
                        width: "38px",
                        height: "38px",
                        borderRadius: "10px",
                        background: "#ecfdf5",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        color: "#059669",
                      }}
                    >
                      <LandPlot size={22} />
                    </div>
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
                        <h2 style={{ fontSize: "1.25rem", fontWeight: 700, color: "#111827", margin: 0 }}>
                          แปลง: {grp.plotName}
                        </h2>
                        <span
                          style={{
                            fontSize: "0.8rem",
                            color: "#4b5563",
                            background: "#f3f4f6",
                            padding: "2px 8px",
                            borderRadius: "6px",
                            fontWeight: 600,
                          }}
                        >
                          สถานี: {grp.stationCode}
                        </span>
                      </div>
                      <span style={{ fontSize: "0.85rem", color: "#6b7280" }}>
                        ชุดควบคุมรีเลย์ประจำแปลง 4 ช่องสัญญาณ (แชนเนล 1 - 4)
                      </span>
                    </div>
                  </div>

                  {/* Active status pill */}
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
                    {unknownCount > 0 && (
                      <span
                        style={{
                          fontSize: "0.85rem",
                          fontWeight: 700,
                          padding: "0.35rem 0.85rem",
                          borderRadius: "20px",
                          background: "#fffbeb",
                          color: "#b45309",
                          border: "1px solid #fde68a",
                          display: "flex",
                          alignItems: "center",
                          gap: "6px",
                        }}
                      >
                        <AlertTriangle size={14} /> ไม่ทราบสถานะ {unknownCount} ช่อง
                      </span>
                    )}
                    <span
                      style={{
                        fontSize: "0.85rem",
                        fontWeight: 700,
                        padding: "0.35rem 0.85rem",
                        borderRadius: "20px",
                        background: activeCount > 0 ? "#ecfdf5" : "#f9fafb",
                        color: activeCount > 0 ? "#059669" : "#6b7280",
                        border: `1px solid ${activeCount > 0 ? "#a7f3d0" : "#e5e7eb"}`,
                        display: "flex",
                        alignItems: "center",
                        gap: "6px",
                      }}
                    >
                      {activeCount > 0 ? (
                        <>
                          <span
                            style={{
                              width: "8px",
                              height: "8px",
                              borderRadius: "50%",
                              background: "#10b981",
                              display: "inline-block",
                              boxShadow: "0 0 8px #10b981",
                            }}
                          />
                          กำลังเปิดทำงาน {activeCount} / {grp.channels.length} ช่อง
                        </>
                      ) : (
                        <>
                          <span style={{ width: "8px", height: "8px", borderRadius: "50%", background: "#9ca3af", display: "inline-block" }} />
                          {unknownCount > 0
                            ? "ไม่มีช่องที่ยืนยันว่าเปิดอยู่"
                            : `ปิดอยู่ทั้งหมด (0/${grp.channels.length})`}
                        </>
                      )}
                    </span>
                  </div>
                </div>

                {/* 4 Channels Grid for this Plot */}
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
                    gap: "1rem",
                  }}
                >
                  {grp.channels.map((ch) => {
                    const isUnknown = !ch.state_confirmed;
                    const isOn = !isUnknown && ch.reported_state === "ON";
                    const isPending = ch.command_state === "PENDING";
                    const isBusy = isPending || actionLoadingId === ch.id;
                    // With an unknown state the only safe command is OFF.
                    const nextState: RelayState = isOn || isUnknown ? "OFF" : "ON";
                    const isDisabled = isBusy || !ch.can_control;
                    const lastCommandFailed =
                      ch.command_state != null && ch.command_state !== "PENDING" && ch.command_state !== "ACKNOWLEDGED";

                    const hasPulseTimer =
                      isOn && ch.active_duration_seconds != null && ch.client_deadline_ms != null;
                    const liveRemainingSec = hasPulseTimer
                      ? Math.max(0, Math.ceil((ch.client_deadline_ms! - nowMs) / 1000))
                      : null;
                    const isClosingSoon = liveRemainingSec != null && liveRemainingSec <= 60;
                    const progressPct =
                      hasPulseTimer && ch.active_duration_seconds
                        ? Math.max(
                            0,
                            Math.min(100, (liveRemainingSec! / ch.active_duration_seconds) * 100)
                          )
                        : 0;

                    return (
                      <div
                        key={ch.id}
                        style={{
                          background: "#fff",
                          border: isOn ? "2px solid #10b981" : "1px solid var(--line-strong)",
                          borderRadius: "var(--radius-md)",
                          padding: "1.1rem 1.25rem",
                          boxShadow: isOn ? "0 6px 20px rgba(16, 185, 129, 0.12)" : "0 2px 6px rgba(0,0,0,0.03)",
                          transition: "all 0.2s ease-in-out",
                          position: "relative",
                          display: "flex",
                          flexDirection: "column",
                          justifyContent: "space-between",
                        }}
                      >
                        {/* Top: Channel No. & Status */}
                        <div>
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                            <span
                              style={{
                                background: "var(--canvas-soft)",
                                border: "1px solid var(--line-strong)",
                                color: "var(--ink-700)",
                                padding: "2px 8px",
                                borderRadius: "12px",
                                fontSize: "12px",
                                fontWeight: 700,
                              }}
                            >
                              แชนเนล {ch.channel_number} {ch.gpio_pin != null ? `(GPIO ${ch.gpio_pin})` : ""}
                            </span>

                            {/* Status Indicator */}
                            <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                              {isPending ? (
                                <span style={{ display: "flex", alignItems: "center", gap: "4px", color: "#d97706", fontSize: 12, fontWeight: 700 }}>
                                  <LoaderCircle className="is-spinning" style={{ width: 14 }} /> รออุปกรณ์ยืนยัน...
                                </span>
                              ) : isUnknown ? (
                                <span style={{ display: "flex", alignItems: "center", gap: "4px", color: "#b45309", fontSize: 12, fontWeight: 700 }}>
                                  <AlertTriangle style={{ width: 14 }} /> ไม่ทราบสถานะ
                                </span>
                              ) : isOn ? (
                                <span style={{ display: "flex", alignItems: "center", gap: "4px", color: "#10b981", fontSize: 12, fontWeight: 700 }}>
                                  <span style={{ width: 8, height: 8, borderRadius: "50%", background: "#10b981", display: "inline-block", boxShadow: "0 0 8px #10b981" }} /> 🟢 ทำงาน (ON)
                                </span>
                              ) : (
                                <span style={{ display: "flex", alignItems: "center", gap: "4px", color: "#6b7280", fontSize: 12, fontWeight: 600 }}>
                                  <span style={{ width: 8, height: 8, borderRadius: "50%", background: "#9ca3af", display: "inline-block" }} /> ⚪ ปิดอยู่ (OFF)
                                </span>
                              )}
                            </div>
                          </div>

                          {/* Channel Details */}
                          <h3 style={{ fontSize: "1.05rem", fontWeight: 700, margin: "0 0 4px", color: "var(--ink-950)" }}>
                            {ch.display_name}
                          </h3>
                          <p style={{ fontSize: "0.85rem", color: "var(--ink-600)", margin: "0 0 0.85rem", minHeight: 36 }}>
                            {ch.description || `ควบคุมระบบสำหรับแปลง ${ch.plot_name || "ส่วนกลาง"}`}
                          </p>

                          {/* Unknown state or failed command */}
                          {(isUnknown || lastCommandFailed) && !isPending && (
                            <div
                              role="status"
                              style={{
                                marginBottom: "0.85rem",
                                padding: "0.5rem 0.75rem",
                                borderRadius: "8px",
                                background: "#fffbeb",
                                border: "1px solid #fde68a",
                                fontSize: "0.78rem",
                                fontWeight: 600,
                                color: "#92400e",
                              }}
                            >
                              {lastCommandFailed && (
                                <div>คำสั่งล่าสุดไม่สำเร็จ: {ch.failure_reason || "อุปกรณ์ไม่ยืนยันคำสั่ง"}</div>
                              )}
                              {isUnknown && (
                                <div>
                                  {ch.auto_off_at && "ครบเวลาปิดแล้วแต่อุปกรณ์ยังไม่ยืนยัน "}
                                  สถานะล่าสุดที่ทราบ: {ch.reported_state} กรุณาตรวจสอบที่หน้างาน
                                </div>
                              )}
                            </div>
                          )}

                          {/* Live Auto-Off Countdown Banner when ON */}
                          {isOn && hasPulseTimer && liveRemainingSec != null && (
                            <div
                              role="timer"
                              aria-live="off"
                              style={{
                                marginBottom: "0.85rem",
                                padding: "0.6rem 0.75rem",
                                borderRadius: "8px",
                                background: isClosingSoon ? "#fffbeb" : "#ecfdf5",
                                border: `1px solid ${isClosingSoon ? "#fde68a" : "#a7f3d0"}`,
                              }}
                            >
                              <div
                                style={{
                                  display: "flex",
                                  justifyContent: "space-between",
                                  alignItems: "center",
                                  gap: "0.5rem",
                                }}
                              >
                                <span
                                  style={{
                                    display: "inline-flex",
                                    alignItems: "center",
                                    gap: "5px",
                                    fontSize: "0.8rem",
                                    fontWeight: 700,
                                    color: isClosingSoon ? "#b45309" : "#065f46",
                                  }}
                                >
                                  <Timer size={15} />
                                  <span>{isClosingSoon ? "ใกล้ครบเวลาปิด:" : "ปิดอัตโนมัติใน:"}</span>
                                </span>
                                <span
                                  style={{
                                    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
                                    fontVariantNumeric: "tabular-nums",
                                    fontSize: "1.05rem",
                                    fontWeight: 800,
                                    color: isClosingSoon ? "#b45309" : "#047857",
                                    letterSpacing: "0.5px",
                                  }}
                                >
                                  {formatCountdown(liveRemainingSec)}
                                </span>
                              </div>

                              {/* Countdown Progress Bar */}
                              <div
                                style={{
                                  marginTop: "0.45rem",
                                  height: "6px",
                                  borderRadius: "999px",
                                  background: isClosingSoon ? "#fef3c7" : "#d1fae5",
                                  overflow: "hidden",
                                }}
                              >
                                <div
                                  style={{
                                    width: `${progressPct}%`,
                                    height: "100%",
                                    borderRadius: "999px",
                                    background: isClosingSoon ? "#f59e0b" : "#10b981",
                                    transition: "width 0.9s linear",
                                  }}
                                />
                              </div>

                              <div
                                style={{
                                  marginTop: "0.35rem",
                                  display: "flex",
                                  justifyContent: "space-between",
                                  fontSize: "0.73rem",
                                  color: isClosingSoon ? "#92400e" : "#065f46",
                                  opacity: 0.9,
                                }}
                              >
                                <span>ตั้งไว้ {formatDurationLabel(ch.active_duration_seconds!)}</span>
                                {ch.auto_off_at && (
                                  <span>
                                    ปิดเวลา {new Date(ch.auto_off_at).toLocaleTimeString("th-TH")}
                                  </span>
                                )}
                              </div>
                            </div>
                          )}

                          {/* Continuous ON indicator when turned ON without Pulse Timer */}
                          {isOn && !hasPulseTimer && (
                            <div
                              style={{
                                marginBottom: "0.85rem",
                                padding: "0.5rem 0.75rem",
                                borderRadius: "8px",
                                background: "#f0fdf4",
                                border: "1px dashed #86efac",
                                fontSize: "0.78rem",
                                fontWeight: 600,
                                color: "#166534",
                                display: "flex",
                                alignItems: "center",
                                gap: "6px",
                              }}
                            >
                              <Clock size={14} />
                              <span>เปิดค้างไว้ต่อเนื่อง (ไม่มีเวลาปิดอัตโนมัติ)</span>
                            </div>
                          )}
                        </div>

                        {/* Power Button & Timestamp */}
                        <div>
                          <button
                            type="button"
                            disabled={isDisabled}
                            onClick={() => sendRelayCommand(ch, nextState)}
                            style={{
                              width: "100%",
                              padding: "11px 14px",
                              borderRadius: "var(--radius-sm)",
                              border: 0,
                              background: nextState === "OFF" ? "#ef4444" : "var(--brand-700)",
                              color: "#fff",
                              fontWeight: 700,
                              fontSize: 14,
                              cursor: isDisabled ? "not-allowed" : "pointer",
                              opacity: isDisabled ? 0.6 : 1,
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              gap: "var(--space-2)",
                              boxShadow: nextState === "OFF" ? "0 4px 14px rgba(239, 68, 68, 0.25)" : "0 4px 14px rgba(37, 99, 235, 0.2)",
                              transition: "transform 0.1s, background 0.15s",
                            }}
                          >
                            {isBusy ? (
                              <LoaderCircle className="is-spinning" style={{ width: 17 }} />
                            ) : (
                              <Power style={{ width: 17 }} />
                            )}
                            {!ch.can_control
                              ? "ดูสถานะได้อย่างเดียว"
                              : isBusy
                                ? "รออุปกรณ์ยืนยัน..."
                                : isUnknown
                                  ? "สั่งปิดเพื่อความปลอดภัย (TURN OFF)"
                                  : isOn
                                    ? "กดเพื่อปิดการทำงาน (TURN OFF)"
                                    : "กดเพื่อเปิดการทำงาน (TURN ON)"}
                          </button>

                          <div style={{ marginTop: "0.6rem", paddingTop: "0.4rem", borderTop: "1px solid var(--line)", fontSize: 11, color: "var(--ink-500)", display: "flex", justifyContent: "space-between" }}>
                            <span>แชนเนล {ch.channel_number}</span>
                            <span>{ch.last_ack_at ? `อุปกรณ์รายงาน: ${new Date(ch.last_ack_at).toLocaleTimeString("th-TH")}` : "ยังไม่มีประวัติ"}</span>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}

          {/* Information & Safety Interlock Banner */}
          <div className="registry-surface" style={{ padding: "var(--space-4)", background: "var(--canvas-soft)", borderRadius: "10px" }}>
            <div style={{ display: "flex", alignItems: "flex-start", gap: "var(--space-3)" }}>
              <Zap style={{ color: "var(--brand-700)", width: 22, height: 22, marginTop: 2 }} />
              <div>
                <h4 style={{ margin: "0 0 4px", fontSize: 14 }}>ระบบความปลอดภัยและการสั่งการ (Safety Interlocks)</h4>
                <p style={{ margin: 0, fontSize: 13, color: "var(--ink-700)" }}>
                  การสั่งงานเปิดรีเลย์จะส่งสัญญาณคำสั่งผ่าน MQTT Protocol ไปยังกล่องควบคุมภาคสนามโดยตรง หากเลือกตั้งเวลา (Pulse Timer) กล่องฮาร์ดแวร์จะนับถอยหลังและปิดการทำงานให้อัตโนมัติแม้การเชื่อมต่ออินเทอร์เน็ตจะขาดหายไป
                </p>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
