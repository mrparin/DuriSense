"use client";

import { Droplets, LoaderCircle, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { formatMoment, type RelaySchedule } from "@/components/farmer/relay-schedules";
import { ApiError, apiFetch } from "@/lib/api";
import { GROWTH_STAGES, type GrowthStage } from "@/lib/growth-stages";

type Missing = "SOIL_SENSOR" | "EMITTERS" | "CANOPY_WIDTH" | "WATERING_INTERVAL" | "WATER_LIMIT";

type StageWatering = {
  stage: GrowthStage;
  /** 0: no water in this stage. Low and high differ only for the first watering after the drought. */
  minutes_low: number;
  minutes_high: number;
  litres_low: number;
  litres_high: number;
};

type PlotMode = {
  plot_id: string;
  plot_name: string;
  mode: "MANUAL" | "AUTO";
  growth_stage: GrowthStage | null;
  missing: Missing[];
  minutes_now: number | null;
  every_days: number | null;
  stages: StageWatering[];
  channel_id: string | null;
  max_minutes: number | null;
  stop_reason: string | null;
  stopped_at: string | null;
  last_run_at: string | null;
  last_run_state: "OPENING" | "SOAKING" | "WETTED" | "FAILED" | "LEFT" | null;
  last_run_minutes: number | null;
  last_run_from_pct: number | null;
  last_run_to_pct: number | null;
};

type Modes = { auto_available: boolean; can_control: boolean; plots: PlotMode[] };

type Channel = {
  id: string;
  channel_number: number;
  display_name: string;
  station_code: string;
  plot_id: string | null;
  schedules: RelaySchedule[];
};

const RELOAD_MS = 15_000;
const MAX_MINUTES = 240; // Same limit as the API.
const DAY_MINUTES = 24 * 60; // Longer than this, the figures of the emitters must be wrong.

const MISSING_LABELS: Record<Missing, string> = {
  SOIL_SENSOR: "เซนเซอร์วัดดินในแปลง",
  EMITTERS: "จำนวนและอัตราจ่ายของหัวจ่ายน้ำ",
  CANOPY_WIDTH: "ความกว้างของพุ่มใบ",
  WATERING_INTERVAL: "ให้น้ำทุกกี่วัน",
  WATER_LIMIT: "เกณฑ์ความชื้นดินที่ต้องให้น้ำ",
};

// In these stages water is given by the look of the tree, so the system leaves the pump alone.
const STAGES_LEFT_TO_PEOPLE: Partial<Record<GrowthStage, string>> = {
  FLOWER_INDUCTION: "ช่วงกักโศกระบบจะไม่สั่งปั๊ม",
  FIRST_WATERING: "ช่วงชักนำตาดอกระบบจะไม่สั่งปั๊ม ให้ดูใบและตาดอกแล้วเปิดน้ำเอง",
};

const wholeMinutes = (value: number) => Math.max(1, Math.round(value));

function minutesText(low: number, high: number): string {
  const [from, to] = [wholeMinutes(low), wholeMinutes(high)];
  if (from !== to) return `${from}-${to} นาที`;
  if (from < 120) return `${from} นาที`;
  return [`${Math.floor(from / 60)} ชม.`, from % 60 > 0 && `${from % 60} นาที`].filter(Boolean).join(" ");
}

function litresText(low: number, high: number): string {
  const [from, to] = [low, high].map((value) => Math.round(value).toLocaleString("th-TH"));
  return from === to ? `${from} ลิตร` : `${from}-${to} ลิตร`;
}

function StageMinutes({ plot, onUse }: { plot: PlotMode; onUse?: (minutes: number) => void }) {
  const now = plot.stages.find((item) => item.stage === plot.growth_stage);
  // Without a stage the amount goes by the month.
  const byMonth = plot.growth_stage === null && plot.minutes_now !== null ? plot.minutes_now : null;
  const every = plot.every_days === 1 ? "ทุกวัน" : `ทุก ${plot.every_days} วัน`;
  const minutes = now ? now.minutes_low : byMonth;
  const isUsable = minutes !== null && minutes > 0 && minutes <= DAY_MINUTES;

  if (!now && byMonth === null) return null;
  return (
    <div className="watering-mode__time">
      <p>
        {minutes === 0
          ? <><strong>งดให้น้ำ</strong> 10-14 วัน จนใบที่ปลายกิ่งเริ่มตก</>
          : !isUsable
            ? <>คำนวณได้นานเกิน 24 ชั่วโมงต่อครั้ง <Link href="/farms">ตรวจตัวเลขของหัวจ่ายน้ำ</Link></>
            : now?.stage === "FIRST_WATERING"
              ? <>ให้น้ำครั้งเดียว <strong>{minutesText(now.minutes_low, now.minutes_high)}</strong> (ต้นละ {litresText(now.litres_low, now.litres_high)}) แล้วงดน้ำต่อ 4-5 วันเพื่อรอดูตาดอก ต้นเล็กให้น้อยลง</>
              : <>ให้น้ำ{every} ครั้งละ <strong>{minutesText(minutes!, minutes!)}</strong>{now ? ` (ต้นละ ${litresText(now.litres_low, now.litres_high)})` : <> คิดตามเดือนนี้ <Link href="/farms">เลือกระยะของต้น</Link> เพื่อให้ตรงขึ้น</>}</>}
        {isUsable && onUse && (
          <>{" "}<button type="button" onClick={() => onUse(wholeMinutes(minutes!))}>ใช้เวลา {minutesText(minutes!, minutes!)}ตอนกดเปิด</button></>
        )}
      </p>
      {plot.stages.length > 2 && (
        <details>
          <summary>เวลาให้น้ำของทุกระยะ</summary>
          <table>
            <thead><tr><th scope="col">ระยะของต้น</th><th scope="col">เปิดครั้งละ</th><th scope="col">น้ำต่อต้น</th></tr></thead>
            <tbody>
              {plot.stages.map((item) => (
                <tr key={item.stage} aria-current={item.stage === plot.growth_stage ? "true" : undefined}>
                  <th scope="row">{GROWTH_STAGES[item.stage]}{item.stage === plot.growth_stage && <em>ตอนนี้</em>}</th>
                  {item.minutes_high === 0
                    ? <td colSpan={2}>งดให้น้ำ</td>
                    : <><td>{item.minutes_high > DAY_MINUTES ? "เกิน 24 ชั่วโมง" : minutesText(item.minutes_low, item.minutes_high)}{item.stage === "FIRST_WATERING" && " ครั้งเดียว"}</td><td>{litresText(item.litres_low, item.litres_high)}</td></>}
                </tr>
              ))}
            </tbody>
          </table>
          <p>คิดจากหัวจ่ายน้ำ ความกว้างของพุ่มใบ และการให้น้ำ{every}ที่กรอกไว้ ตามอากาศของเดือนนี้ <Link href="/farms">แก้ไขข้อมูลแปลง</Link></p>
        </details>
      )}
    </div>
  );
}

function describeLastRun(plot: PlotMode, timeZone: string): string {
  if (!plot.last_run_at) return "";
  const when = formatMoment(plot.last_run_at, timeZone);
  const run = `${when} นาน ${plot.last_run_minutes} นาที`;
  switch (plot.last_run_state) {
    case "OPENING": return `กำลังสั่งเปิดปั๊ม ${plot.last_run_minutes} นาที รออุปกรณ์ยืนยัน`;
    case "SOAKING": return `ระบบให้น้ำ ${run} กำลังดูว่าดินเปียกขึ้นหรือไม่`;
    case "WETTED": return `ให้น้ำล่าสุด ${run} ความชื้นดินเพิ่มจาก ${plot.last_run_from_pct?.toFixed(1)}% เป็น ${plot.last_run_to_pct?.toFixed(1)}%`;
    case "FAILED": return `รอบล่าสุดที่ระบบสั่ง ${when} ไม่สำเร็จ`;
    case "LEFT": return `รอบล่าสุดที่ระบบสั่ง ${when} มีคนเข้ามาสั่งปั๊มเองระหว่างนั้น`;
    default: return "";
  }
}

function AutoForm({
  farmId,
  plot,
  channels,
  usedElsewhere,
  onSaved,
  onCancel,
}: {
  farmId: string;
  plot: PlotMode;
  channels: Channel[];
  usedElsewhere: Set<string>;
  onSaved: (modes: Modes, message: string) => void;
  onCancel: () => void;
}) {
  const [channelId, setChannelId] = useState(plot.channel_id ?? "");
  const calculated = plot.minutes_now === null ? null : Math.max(1, Math.round(plot.minutes_now));
  const [minutes, setMinutes] = useState(String(plot.max_minutes ?? Math.min(MAX_MINUTES, calculated ?? 30)));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const limit = /^\d+$/.test(minutes) ? Number(minutes) : 0;
  const isLimitUsable = limit >= 1 && limit <= MAX_MINUTES;

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!isLimitUsable) return;
    setSaving(true);
    setError("");
    try {
      onSaved(
        await apiFetch<Modes>(`/farms/${farmId}/plots/${plot.plot_id}/watering-mode`, {
          method: "PUT",
          body: JSON.stringify({ mode: "AUTO", channel_id: channelId, max_minutes: limit }),
        }),
        `ระบบจะเปิดปั๊มเองเมื่อดินแห้งกว่าเกณฑ์ ครั้งละไม่เกิน ${limit} นาที`
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "บันทึกไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
      setSaving(false);
    }
  };

  return (
    <form
      className="watering-mode__form"
      onSubmit={save}
      onKeyDown={(event) => {
        if (event.key === "Escape") onCancel();
      }}
    >
      <div className="form-field">
        <label htmlFor={`auto-channel-${plot.plot_id}`}>ปั๊มหรือวาล์วที่ให้น้ำแปลงนี้</label>
        <select id={`auto-channel-${plot.plot_id}`} value={channelId} onChange={(event) => setChannelId(event.target.value)} required>
          <option value="">เลือกช่อง</option>
          {channels.map((channel) => {
            const why = usedElsewhere.has(channel.id)
              ? " (ระบบใช้กับแปลงอื่นอยู่)"
              : channel.schedules.some((schedule) => schedule.enabled)
                ? " (ต้องพักเวลาเปิดปิดของช่องนี้ก่อน)"
                : "";
            return (
              <option key={channel.id} value={channel.id} disabled={why !== ""}>
                {channel.station_code} ช่อง {channel.channel_number}: {channel.display_name}{why}
              </option>
            );
          })}
        </select>
      </div>
      <div className="form-field">
        <label htmlFor={`auto-minutes-${plot.plot_id}`}>เปิดครั้งละไม่เกิน (นาที)</label>
        <input
          id={`auto-minutes-${plot.plot_id}`}
          inputMode="numeric"
          autoComplete="off"
          maxLength={3}
          value={minutes}
          onChange={(event) => setMinutes(event.target.value.trim())}
          aria-invalid={!isLimitUsable}
          aria-describedby={`auto-minutes-hint-${plot.plot_id}`}
          required
        />
        <p id={`auto-minutes-hint-${plot.plot_id}`} className={isLimitUsable ? "form-field__hint" : "is-problem"}>
          {!isLimitUsable
            ? `ใส่ตัวเลข 1 ถึง ${MAX_MINUTES} นาที`
            : calculated === null
              ? "ถ้าคำนวณได้นานกว่านี้ ระบบจะเปิดแค่เท่าที่ตั้งไว้"
              : `วันนี้คำนวณได้ครั้งละราว ${calculated} นาที${calculated > limit ? " แต่ระบบจะเปิดแค่เท่าที่ตั้งไว้ น้ำอาจไม่พอ" : ""}`}
        </p>
      </div>
      <p className="watering-mode__rules">
        ระบบเปิดปั๊มไม่เกินวันละ 1 ครั้ง ระหว่าง 05:00-18:00 น. และแจ้งที่กระดิ่งทุกครั้ง
        ถ้าปั๊มไม่ตอบ ดินไม่เปียกขึ้น หรือมีคนสั่งปั๊มเองระหว่างนั้น ระบบจะหยุดแล้วเปลี่ยนกลับเป็นคนสั่งเอง
      </p>
      {error && <p role="alert" className="is-problem">{error}</p>}
      <div className="watering-mode__actions">
        <button className="button button--primary" type="submit" disabled={saving || !isLimitUsable || channelId === ""}>
          {saving ? "กำลังบันทึก..." : plot.mode === "AUTO" ? "บันทึก" : "ให้ระบบสั่งปั๊ม"}
        </button>
        <button className="button button--secondary" type="button" onClick={onCancel} disabled={saving}>ยกเลิก</button>
      </div>
    </form>
  );
}

export function WateringModes({
  farmId,
  timeZone,
  channels,
  onUseMinutes,
  onChanged,
  onError,
}: {
  farmId: string;
  timeZone: string;
  channels: Channel[];
  /** Sets the time after which a pump that is switched on by hand closes. */
  onUseMinutes: (minutes: number) => void;
  onChanged: (title: string, message: string) => void;
  onError: (message: string) => void;
}) {
  const [modes, setModes] = useState<Modes | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [switching, setSwitching] = useState<string | null>(null);

  const load = useCallback(
    () => apiFetch<Modes>(`/farms/${farmId}/watering-modes`),
    [farmId]
  );

  useEffect(() => {
    let cancelled = false;
    const refresh = () => {
      load()
        .then((loaded) => {
          if (cancelled) return;
          setModes(loaded);
          setFailed(false);
        })
        .catch(() => {
          if (!cancelled) setFailed(true);
        });
    };
    refresh();
    const interval = setInterval(refresh, RELOAD_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [load]);

  const letPeopleOrder = async (plot: PlotMode) => {
    setSwitching(plot.plot_id);
    try {
      const wasRunning = plot.last_run_state === "OPENING" || plot.last_run_state === "SOAKING";
      setModes(await apiFetch<Modes>(`/farms/${farmId}/plots/${plot.plot_id}/watering-mode`, {
        method: "PUT",
        body: JSON.stringify({ mode: "MANUAL" }),
      }));
      setEditing(null);
      onChanged(
        `แปลง ${plot.plot_name}: คนสั่งเอง`,
        wasRunning ? "ถ้าปั๊มที่ระบบเปิดไว้ยังไม่ปิด ระบบส่งคำสั่งปิดให้แล้ว ดูสถานะที่ช่องของปั๊มด้านล่าง" : "ระบบจะแจ้งเมื่อถึงเวลาให้น้ำ แต่จะไม่สั่งปั๊ม"
      );
    } catch (err) {
      onError(err instanceof ApiError ? err.message : "กรุณาลองใหม่อีกครั้ง");
    } finally {
      setSwitching(null);
    }
  };

  if (modes === null) {
    return (
      <section className="watering-modes" aria-label="ใครสั่งให้น้ำ">
        <p className={failed ? "is-problem" : undefined}>
          {failed ? "โหลดไม่สำเร็จว่าแปลงไหนให้ใครสั่งน้ำ ระบบจะลองใหม่เอง" : <><LoaderCircle className="is-spinning" size={16} /> กำลังโหลด...</>}
        </p>
      </section>
    );
  }
  if (modes.plots.length === 0) return null;

  return (
    <section className="watering-modes" aria-labelledby="watering-modes-title">
      <header>
        <Droplets aria-hidden="true" />
        <div>
          <h2 id="watering-modes-title">ใครสั่งให้น้ำ</h2>
          <p><strong>คนสั่งเอง</strong> ระบบแจ้งว่าถึงเวลาให้น้ำและควรเปิดนานเท่าไร แล้วคุณเปิดปั๊มเอง</p>
          <p><strong>ระบบสั่งให้</strong> ระบบเปิดปั๊มเองเมื่อดินแห้งกว่าเกณฑ์ของแปลง</p>
        </div>
      </header>
      {!modes.auto_available && (
        <p className="watering-modes__note">
          สวนนี้ยังเลือก “ระบบสั่งให้” ไม่ได้ เพราะยังไม่เคยทดสอบกับบอร์ดรีเลย์จริง ตอนนี้ลองได้เฉพาะสวนที่ใช้ข้อมูลจำลอง
        </p>
      )}

      {modes.plots.map((plot) => {
        const isAuto = plot.mode === "AUTO";
        const pump = channels.find((channel) => channel.id === plot.channel_id);
        const canChooseAuto = modes.can_control && modes.auto_available && plot.missing.length === 0;
        const isEditing = editing === plot.plot_id && canChooseAuto;
        const lastRun = describeLastRun(plot, timeZone);
        const isTooShort = isAuto && !isEditing && plot.minutes_now !== null && plot.max_minutes !== null && wholeMinutes(plot.minutes_now) > plot.max_minutes;
        const stageNote = isAuto && plot.growth_stage ? STAGES_LEFT_TO_PEOPLE[plot.growth_stage] : undefined;
        return (
          <article key={plot.plot_id} className="watering-mode">
            <div className="watering-mode__plot">
              <strong>{plot.plot_name}</strong>
              {plot.growth_stage && <span>ระยะ{GROWTH_STAGES[plot.growth_stage]}</span>}
            </div>
            {modes.can_control ? (
              <div className="watering-mode__choice" role="group" aria-label={`ใครสั่งให้น้ำแปลง ${plot.plot_name}`}>
                <button
                  type="button"
                  aria-pressed={!isAuto}
                  disabled={switching === plot.plot_id}
                  onClick={() => (isAuto ? letPeopleOrder(plot) : setEditing(null))}
                >
                  คนสั่งเอง
                </button>
                <button
                  type="button"
                  aria-pressed={isAuto}
                  aria-expanded={isEditing}
                  disabled={!isAuto && !canChooseAuto}
                  onClick={() => setEditing(plot.plot_id)}
                >
                  ระบบสั่งให้
                </button>
              </div>
            ) : (
              <span className="watering-mode__fixed">{isAuto ? "ระบบสั่งให้" : "คนสั่งเอง"}</span>
            )}

            {plot.stop_reason && !isEditing && (
              <div className="watering-mode__stopped" role="status">
                <TriangleAlert aria-hidden="true" />
                <span>
                  <strong>ระบบหยุดสั่งปั๊มของแปลงนี้{plot.stopped_at && ` ${formatMoment(plot.stopped_at, timeZone)}`}</strong>
                  {plot.stop_reason} ตรวจที่สวนก่อนเปิดใช้อีกครั้ง
                </span>
              </div>
            )}
            {!isEditing && <StageMinutes plot={plot} onUse={modes.can_control && (!isAuto || stageNote) ? onUseMinutes : undefined} />}
            {isAuto && !isEditing && (
              <p>
                ระบบใช้ {pump ? `${pump.display_name} (${pump.station_code} ช่อง ${pump.channel_number})` : "ปั๊มที่เลือกไว้"} เปิดตามเวลาที่คำนวณ แต่ไม่เกิน {plot.max_minutes} นาที{" "}
                {canChooseAuto && <button type="button" onClick={() => setEditing(plot.plot_id)}>แก้ไข</button>}
              </p>
            )}
            {isTooShort && <p className="is-problem">ระบบจะเปิดแค่ {plot.max_minutes} นาที น้ำอาจไม่พอสำหรับระยะนี้ ถ้าต้องการให้ครบ ให้แก้เวลาที่เปิดได้นานสุด</p>}
            {stageNote && !isEditing && <p>{stageNote}</p>}
            {lastRun && !isEditing && !(plot.stop_reason && plot.last_run_state === "FAILED") && <p>{lastRun}</p>}
            {plot.missing.length > 0 && (modes.auto_available || isAuto) && (
              <p>
                {isAuto ? "ระบบยังสั่งปั๊มไม่ได้" : "ถ้าจะให้ระบบสั่ง"} ต้องมีข้อมูลนี้ก่อน: {plot.missing.map((name) => MISSING_LABELS[name]).join(", ")}{" "}
                <Link href={plot.missing[0] === "SOIL_SENSOR" ? "/devices" : "/farms"}>{plot.missing[0] === "SOIL_SENSOR" ? "เพิ่มเซนเซอร์" : "กรอกข้อมูลแปลง"}</Link>
              </p>
            )}
            {isEditing && (
              <AutoForm
                farmId={farmId}
                plot={plot}
                channels={channels}
                usedElsewhere={new Set(modes.plots.filter((other) => other.mode === "AUTO" && other.plot_id !== plot.plot_id && other.channel_id).map((other) => other.channel_id!))}
                onCancel={() => setEditing(null)}
                onSaved={(saved, message) => {
                  setModes(saved);
                  setEditing(null);
                  onChanged(`แปลง ${plot.plot_name}: ระบบสั่งให้`, message);
                }}
              />
            )}
          </article>
        );
      })}
    </section>
  );
}
