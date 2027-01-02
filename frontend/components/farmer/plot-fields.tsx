"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { GROWTH_STAGES, type GrowthStage } from "@/lib/growth-stages";
import { durationText, everyText, firstMinutesText, HOLDING_BACK, minutesToUse, type WateringPlan } from "@/lib/watering";

export type Plot = {
  id: string;
  name: string;
  area_rai?: number | null;
  crop_variety?: string | null;
  water_below_pct?: number | null;
  canopy_width_m?: number | null;
  emitters_per_tree?: number | null;
  emitter_lph?: number | null;
  watering_minutes?: number | null;
  watering_every_days?: number | null;
  growth_stage?: GrowthStage | null;
  growth_stage_since?: string | null;
  notes?: string | null;
  active: boolean;
};

type Watering = Pick<Plot, "canopy_width_m" | "emitters_per_tree" | "emitter_lph" | "watering_minutes" | "watering_every_days" | "growth_stage">;

export function plotDetails(form: FormData) {
  const number = (field: string) => (form.get(field) ? Number(form.get(field)) : null);
  return {
    name: form.get("name"),
    area_rai: number("area_rai"),
    crop_variety: form.get("crop_variety") || null,
    water_below_pct: number("water_below_pct"),
    canopy_width_m: number("canopy_width_m"),
    emitters_per_tree: number("emitters_per_tree"),
    emitter_lph: number("emitter_lph"),
    watering_minutes: number("watering_minutes"),
    watering_every_days: number("watering_every_days"),
    growth_stage: (form.get("growth_stage") || null) as GrowthStage | null,
    notes: form.get("notes") || null,
  };
}

export function emittersText(plot: Watering): string {
  return [
    plot.emitters_per_tree != null && `หัวจ่ายน้ำ ${plot.emitters_per_tree} หัวต่อต้น`,
    plot.emitter_lph != null && `หัวละ ${plot.emitter_lph.toLocaleString("th-TH")} ลิตรต่อชั่วโมง`,
    plot.canopy_width_m != null && `พุ่มใบกว้าง ${plot.canopy_width_m} เมตร`,
  ].filter(Boolean).join(" · ");
}

/** What changes with the season comes first. What is filled in once is folded away, but not for a new plot. */
export function PlotFields({ id, farmId, plot }: { id: string; farmId: string; plot?: Plot }) {
  const [now, setNow] = useState<Watering>(plot ?? {});
  const box = useRef<HTMLDivElement>(null);
  const minutes = useRef<HTMLInputElement>(null);
  const read = () => { const form = box.current?.closest("form"); if (form) setNow(plotDetails(new FormData(form))); };

  const watering = (
    <fieldset className="plot-part">
      <legend>การให้น้ำตอนนี้</legend>
      <div className="form-field">
        <label htmlFor={`${id}-stage`}>ระยะของต้น</label>
        <select id={`${id}-stage`} name="growth_stage" defaultValue={plot?.growth_stage ?? ""} aria-describedby={`${id}-stage-hint`}>
          <option value="">ยังไม่ระบุ</option>
          {Object.entries(GROWTH_STAGES).map(([stage, name]) => <option key={stage} value={stage}>{name}</option>)}
        </select>
        <span className="form-field__hint" id={`${id}-stage-hint`}>เปลี่ยนเมื่อต้นเข้าระยะใหม่</span>
      </div>
      <div className="form-field">
        <label htmlFor={`${id}-every`}>ให้น้ำทุกกี่วัน</label>
        <input id={`${id}-every`} name="watering_every_days" type="number" min="1" max="30" step="1" defaultValue={plot?.watering_every_days ?? ""} aria-describedby={`${id}-every-hint`} />
        <span className="form-field__hint" id={`${id}-every-hint`}>ให้ทุกวันกรอก 1 ให้วันเว้นวันกรอก 2</span>
      </div>
      <div className="form-field">
        <label htmlFor={`${id}-minutes`}>เปิดน้ำครั้งละ (นาที)</label>
        <input ref={minutes} id={`${id}-minutes`} name="watering_minutes" type="number" min="1" max="1440" step="1" defaultValue={plot?.watering_minutes ?? ""} aria-describedby={`${id}-minutes-hint`} />
        <span className="form-field__hint" id={`${id}-minutes-hint`}>เวลาที่ใช้จริง ไม่ได้ไปเปลี่ยนเวลาของปั๊ม</span>
      </div>
      <AdvisedMinutes farmId={farmId} now={now} onUse={(value) => { if (minutes.current) { minutes.current.value = String(value); read(); } }} />
    </fieldset>
  );

  const about = (
    <details
      className="plot-about"
      open={!plot}
      // The browser cannot point at a wrong field that is folded away.
      onInvalidCapture={(event) => { event.currentTarget.open = true; }}
    >
      <summary>ข้อมูลแปลงและหัวจ่ายน้ำ <span>{emittersText(now) || "ยังไม่ได้กรอกหัวจ่ายน้ำ"}</span></summary>
      <div className="plot-part">
        <div className="form-field"><label htmlFor={`${id}-name`}>ชื่อแปลง</label><input id={`${id}-name`} name="name" defaultValue={plot?.name} required /></div>
        <div className="form-field"><label htmlFor={`${id}-variety`}>พันธุ์ทุเรียน</label><input id={`${id}-variety`} name="crop_variety" placeholder="เช่น หมอนทอง" defaultValue={plot?.crop_variety ?? ""} /></div>
        <div className="form-field"><label htmlFor={`${id}-area`}>พื้นที่ (ไร่)</label><input id={`${id}-area`} name="area_rai" type="number" min="0" step="0.01" defaultValue={plot?.area_rai ?? ""} /></div>
        <div className="form-field">
          <label htmlFor={`${id}-emitters`}>จำนวนหัวต่อต้น</label>
          <input id={`${id}-emitters`} name="emitters_per_tree" type="number" min="1" max="50" step="1" defaultValue={plot?.emitters_per_tree ?? ""} />
        </div>
        <div className="form-field">
          <label htmlFor={`${id}-flow`}>น้ำที่ออกต่อหัว (ลิตรต่อชั่วโมง)</label>
          <input id={`${id}-flow`} name="emitter_lph" type="number" min="1" max="5000" step="any" defaultValue={plot?.emitter_lph ?? ""} aria-describedby={`${id}-flow-hint`} />
          <span className="form-field__hint" id={`${id}-flow-hint`}>ดูจากสเปกของหัว หรือรองน้ำจากหัวเดียว 1 นาที แล้วเอาจำนวนลิตรคูณ 60</span>
        </div>
        <div className="form-field">
          <label htmlFor={`${id}-canopy`}>ความกว้างของพุ่มใบ (เมตร)</label>
          <input id={`${id}-canopy`} name="canopy_width_m" type="number" min="0.5" max="30" step="0.1" defaultValue={plot?.canopy_width_m ?? ""} aria-describedby={`${id}-canopy-hint`} />
          <span className="form-field__hint" id={`${id}-canopy-hint`}>วัดจากปลายกิ่งด้านหนึ่งผ่านลำต้นไปถึงปลายกิ่งอีกด้าน ไม่ใช่ความกว้างของโคก ใช้ต้นขนาดกลาง ๆ ของแปลง</span>
        </div>
        <div className="form-field">
          <label htmlFor={`${id}-below`}>ให้น้ำเมื่อความชื้นดินต่ำกว่า (%)</label>
          <input id={`${id}-below`} name="water_below_pct" type="number" min="5" max="59.5" step="0.5" defaultValue={plot?.water_below_pct ?? ""} placeholder="ยังไม่ได้ตั้ง" aria-describedby={`${id}-below-hint`} />
          <span className="form-field__hint" id={`${id}-below-hint`}>แต่ละแปลงไม่เท่ากัน ดูตัวเลขที่แนะนำได้ที่หน้าอากาศและดิน ถ้าเว้นไว้ ระบบจะไม่เตือนให้น้ำ</span>
        </div>
        <div className="form-field plot-part__wide"><label htmlFor={`${id}-notes`}>หมายเหตุ</label><input id={`${id}-notes`} name="notes" defaultValue={plot?.notes ?? ""} /></div>
      </div>
    </details>
  );

  return <div ref={box} className="plot-fields" onChange={read}>{plot ? <>{watering}{about}</> : <>{about}{watering}</>}</div>;
}

const PLAN_FIELDS = ["canopy_width_m", "emitters_per_tree", "emitter_lph", "watering_minutes", "watering_every_days", "growth_stage"] as const;

/** The advised time for the numbers in the form, before anything is saved. */
function AdvisedMinutes({ farmId, now, onUse }: { farmId: string; now: Watering; onUse: (minutes: number) => void }) {
  const [answer, setAnswer] = useState<{ query: string; plan: WateringPlan | null } | null>(null);
  const query = new URLSearchParams(PLAN_FIELDS.flatMap((field) => (now[field] ? [[field, String(now[field])]] : []))).toString();

  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      apiFetch<WateringPlan>(`/farms/${farmId}/watering-plan?${query}`)
        .then((plan) => { if (active) setAnswer({ query, plan }); })
        .catch(() => { if (active) setAnswer({ query, plan: null }); });
    }, 300);
    return () => { active = false; clearTimeout(timer); };
  }, [farmId, query]);

  // While the next answer is on its way the last one stays, but it cannot be used.
  const plan = answer?.plan ?? null;
  const use = plan && minutesToUse(plan);
  const missing = [
    !now.watering_every_days && "ให้น้ำทุกกี่วัน",
    !now.emitters_per_tree && "จำนวนหัวต่อต้น",
    !now.emitter_lph && "น้ำที่ออกต่อหัว",
    !now.canopy_width_m && "ความกว้างของพุ่มใบ",
  ].filter(Boolean);

  let text: React.ReactNode;
  let detail = "";
  if (now.growth_stage === "FLOWER_INDUCTION") {
    text = "ช่วงกักโศกงดน้ำ";
    detail = HOLDING_BACK;
  } else if (now.growth_stage === "FIRST_WATERING") {
    const time = plan && firstMinutesText(plan);
    text = <>ให้น้ำครั้งเดียว 300-400 ลิตรต่อต้น{time && <> เปิด<strong>{time}</strong></>}</>;
    detail = "แล้วงดน้ำต่ออีก 4-5 วัน เพื่อรอดูตาดอก";
  } else if (missing.length > 0) {
    text = "ระบบยังแนะนำเวลาไม่ได้";
    detail = `ยังไม่ได้กรอก${missing.join(", ")}`;
  } else if (!answer) {
    text = "กำลังคำนวณเวลาที่แนะนำ...";
  } else if (!plan || plan.should_take_minutes === null) {
    text = "คำนวณเวลาที่แนะนำไม่ได้";
    detail = "ตรวจตัวเลขที่กรอก แล้วลองอีกครั้ง";
  } else if (use === null) {
    text = <>เวลาที่คำนวณได้{durationText(plan.should_take_minutes)}</>;
    detail = "ตรวจตัวเลขของหัวจ่ายน้ำอีกครั้ง";
  } else {
    text = <>ระบบแนะนำครั้งละ <strong>{use} นาที</strong> ถ้าให้น้ำ{everyText(plan.every_days!)}</>;
    detail = plan.minutes === null || plan.lasts_days === null
      ? "ยังไม่ได้กรอกเวลาที่ใช้จริง"
      : `${plan.minutes} นาทีที่กรอกไว้ ${plan.lasts_days < 1 ? "ใช้ได้ไม่ถึง 1 วัน" : `พอใช้ราว ${Number(plan.lasts_days.toFixed(1))} วัน`}`;
  }
  const usable = use !== null && missing.length === 0 && use !== now.watering_minutes
    && now.growth_stage !== "FLOWER_INDUCTION" && now.growth_stage !== "FIRST_WATERING";

  return (
    <div className="plot-advice" aria-live="polite">
      <p>{text}{detail && <small>{detail}</small>}</p>
      {usable && <button type="button" className="button button--secondary" disabled={answer?.query !== query} onClick={() => onUse(use)}>ใช้ {use} นาที</button>}
    </div>
  );
}
