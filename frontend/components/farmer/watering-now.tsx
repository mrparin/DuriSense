"use client";

import { useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { GROWTH_STAGES, type GrowthStage } from "@/lib/growth-stages";
import { durationText, everyText, firstMinutesText, HOLDING_BACK, minutesToUse, type WateringPlan } from "@/lib/watering";
import { OwnerLink } from "./owner-link";

type Plot = {
  sensor_id: string;
  plot_id: string;
  growth_stage: GrowthStage | null;
  growth_stage_since: string | null;
  stage_days_from: string | null;
  watering: WateringPlan;
  watering_by_stage: Record<GrowthStage, WateringPlan>;
  auto_watering: boolean;
};

type Changes = { growth_stage?: GrowthStage | null; growth_stage_since?: string | null; watering_minutes?: number | null };

/** The stage of the trees and how long to water, changed right where the advice is. Orders no pump. */
export function WateringNow({ plot, canChange, onSaved }: { plot: Plot; canChange: boolean; onSaved: () => Promise<unknown> }) {
  const [chosen, setChosen] = useState<GrowthStage | null>(null);
  const [saved, setSaved] = useState<{ text: string; back: Changes | null } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const stage = chosen ?? plot.growth_stage;
  const plan = chosen ? plot.watering_by_stage[chosen] : plot.watering;
  const { every_days: every, minutes: set } = plan;
  const use = minutesToUse(plan);
  const id = `stage-${plot.sensor_id}`;

  async function save(changes: Changes, text: string, back: Changes | null) {
    setBusy(true);
    setError("");
    setSaved(null);
    try {
      await apiFetch(`/plots/${plot.plot_id}`, { method: "PATCH", body: JSON.stringify(changes) });
      await onSaved();
      setChosen(null);
      setSaved({ text, back });
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.body.message : "บันทึกไม่สำเร็จ กรุณาลองอีกครั้ง");
    } finally {
      setBusy(false);
    }
  }

  function note(): string {
    const pump = plot.auto_watering ? " แปลงนี้ให้ระบบสั่งปั๊มเอง เวลาที่ระบบสั่งจะเปลี่ยนตามระยะด้วย" : "";
    if (chosen === "FLOWER_INDUCTION") return `ถ้าบันทึก ${HOLDING_BACK}`;
    if (chosen) return `เวลาที่แนะนำเป็นของระยะที่เลือก ยังไม่ได้บันทึก${pump}`;
    return `${canChange ? "เปลี่ยน" : "เจ้าของสวนเปลี่ยน"}เมื่อต้นเข้าระยะใหม่ เพราะแต่ละระยะใช้น้ำไม่เท่ากัน`;
  }

  function answer(): { title: string; detail: React.ReactNode } {
    if (stage === "FLOWER_INDUCTION") return { title: "งดน้ำ", detail: "รอจนใบที่ปลายกิ่งตก แล้วจึงให้น้ำครั้งแรก" };
    if (stage === "FIRST_WATERING") {
      // The soil has shown the first watering already.
      if (!chosen && plot.stage_days_from) return { title: "งดน้ำต่อ", detail: "ให้น้ำครั้งแรกแล้ว รอดูตาดอก" };
      const once = `ให้ครั้งเดียว ${plan.first_litres_low}-${plan.first_litres_high} ลิตรต่อต้น แล้วงดน้ำต่ออีก 4-5 วัน`;
      const time = firstMinutesText(plan);
      return time
        ? { title: time, detail: once }
        : { title: "ยังไม่รู้", detail: <>{once} <OwnerLink href="/farms" otherwise="ยังไม่ได้กรอกสเปกหัวจ่ายน้ำ">กรอกสเปกหัวจ่ายน้ำ</OwnerLink></> };
    }
    if (plan.should_take_minutes === null || every === null) {
      const missing = every === null ? "กรอกว่าให้น้ำทุกกี่วัน" : plan.needs_litres_a_day === null ? "กรอกความกว้างของพุ่มใบ" : "กรอกสเปกหัวจ่ายน้ำ";
      return { title: "ยังไม่รู้", detail: <OwnerLink href="/farms" otherwise={`ยังไม่ได้${missing}`}>{missing}</OwnerLink> };
    }
    if (use === null) {
      return { title: durationText(plan.should_take_minutes), detail: <OwnerLink href="/farms" otherwise="ตัวเลขของหัวจ่ายน้ำอาจไม่ถูกต้อง">ตรวจตัวเลขของหัวจ่ายน้ำอีกครั้ง</OwnerLink> };
    }
    return {
      title: `${use} นาที`,
      detail: `ถ้าให้น้ำ${everyText(every)} · ${set === null ? "ยังไม่ได้กรอกเวลาที่ใช้จริง" : `ตอนนี้ตั้งไว้ ${set} นาที`}`,
    };
  }

  const { title, detail } = answer();

  return (
    <div className="watering-now">
      <div className="watering-now__parts">
        <div>
          {canChange ? (
            <>
              <label htmlFor={id}>ระยะของต้นตอนนี้</label>
              <select
                id={id}
                value={stage ?? ""}
                disabled={busy}
                aria-describedby={`${id}-note`}
                onChange={(event) => {
                  const next = event.target.value as GrowthStage;
                  setChosen(next === plot.growth_stage ? null : next);
                  setSaved(null);
                  setError("");
                }}
              >
                {!plot.growth_stage && <option value="" disabled>ยังไม่ระบุ</option>}
                {Object.entries(GROWTH_STAGES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
              </select>
            </>
          ) : (
            <>
              <span className="watering-now__label">ระยะของต้นตอนนี้</span>
              <strong>{stage ? GROWTH_STAGES[stage] : "ยังไม่ระบุ"}</strong>
            </>
          )}
          {chosen && (
            <div className="watering-now__buttons">
              <button
                type="button"
                className="button button--primary"
                disabled={busy}
                onClick={() => save(
                  { growth_stage: chosen },
                  `บันทึกระยะ “${GROWTH_STAGES[chosen]}” แล้ว`,
                  { growth_stage: plot.growth_stage, growth_stage_since: plot.growth_stage_since },
                )}
              >
                {busy ? "กำลังบันทึก..." : "บันทึกระยะใหม่"}
              </button>
              <button type="button" className="button button--secondary" disabled={busy} onClick={() => { setChosen(null); setError(""); }}>ยกเลิก</button>
            </div>
          )}
          <p id={`${id}-note`}>{note()}</p>
        </div>
        <div>
          <span className="watering-now__label">ควรเปิดน้ำครั้งละ</span>
          <div className="watering-now__answer" aria-live="polite">
            <strong>{title}</strong>
            {canChange && !chosen && use !== null && (use === set
              ? <span className="watering-now__same">✓ ตรงกับที่ตั้งไว้</span>
              : (
                <button
                  type="button"
                  className="button button--primary"
                  disabled={busy}
                  onClick={() => save(
                    { watering_minutes: use },
                    `ตั้งเป็นครั้งละ ${use} นาทีแล้ว ค่านี้ใช้คิดคำแนะนำ ไม่ได้เปลี่ยนเวลาเปิดปิดปั๊ม`,
                    { watering_minutes: set },
                  )}
                >
                  ใช้ {use} นาที
                </button>
              ))}
          </div>
          <p>{detail}</p>
        </div>
      </div>
      {saved && (
        <p className="watering-now__saved" role="status">
          {saved.text}
          {saved.back && <button type="button" disabled={busy} onClick={() => save(saved.back!, "กลับไปใช้ค่าเดิมแล้ว", null)}>เลิกทำ</button>}
        </p>
      )}
      {error && <p className="watering-now__saved watering-now__saved--failed" role="alert">{error}</p>}
    </div>
  );
}
