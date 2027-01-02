"use client";

import { useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { OwnerLink } from "./owner-link";

export type SuggestedLimit = { water_below: number; full_level: number; wettings: number };

type Limited = { plot_id: string | null; water_below: number | null; suggested_limit: SuggestedLimit | null };

/** For a plot without a limit for watering: the one its own sensor speaks for, to be accepted with one press. */
export function LimitSuggestion({ plot, canChange, onSaved }: { plot: Limited; canChange: boolean; onSaved: () => Promise<unknown> }) {
  const [used, setUsed] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { water_below: limit, suggested_limit: suggested } = plot;

  async function save(value: number | null) {
    setBusy(true);
    setError("");
    try {
      await apiFetch(`/plots/${plot.plot_id}`, { method: "PATCH", body: JSON.stringify({ water_below_pct: value }) });
      await onSaved();
      setUsed(value);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.body.message : "บันทึกไม่สำเร็จ กรุณาลองอีกครั้ง");
    } finally {
      setBusy(false);
    }
  }

  const failed = error && <p className="limit-hint__failed" role="alert">{error}</p>;

  if (limit !== null) {
    // Only right after it was taken over from here; later it is changed with the plot.
    return used !== limit ? null : (
      <div className="limit-hint limit-hint--used">
        <p role="status">
          ตั้งเกณฑ์ให้น้ำเป็น {limit}% แล้ว ระบบจะเตือนเมื่อดินแห้งกว่านี้{" "}
          <button type="button" className="limit-hint__undo" disabled={busy} onClick={() => save(null)}>เลิกทำ</button>
        </p>
        {failed}
      </div>
    );
  }
  if (!plot.plot_id) return <p>เซนเซอร์ตัวนี้ยังไม่ได้อยู่ในแปลง จึงยังตั้งเกณฑ์ไม่ได้ <OwnerLink href="/devices">เลือกแปลงให้เซนเซอร์</OwnerLink></p>;

  const byHand = canChange ? <OwnerLink href="/farms">ตั้งตัวเลขเอง</OwnerLink> : "ให้เจ้าของสวนเป็นคนตั้ง";
  if (!suggested) {
    return (
      <p>
        ระบบจะแนะนำตัวเลขให้เมื่อเห็นดินเปียกแล้วแห้งลงอย่างน้อย 3 ครั้ง โดยแต่ละครั้งเว้นน้ำและไม่มีฝนราว 2 วัน ถ้ารู้อยู่แล้วว่าปกติให้น้ำตอนความชื้นเท่าไร {byHand}
      </p>
    );
  }
  return (
    <div className="limit-hint">
      <p>
        <strong>ตัวเลขที่แนะนำคือ {suggested.water_below}%</strong> คิดจากเซนเซอร์ตัวนี้เอง หลังดินเปียก {suggested.wettings} ครั้งล่าสุด ความชื้นทรงอยู่ราว {suggested.full_level}% จึงควรให้น้ำเมื่อแห้งกว่านั้นเล็กน้อย ก่อนใช้ ลองจับดูว่าดินจริงแห้งตรงกับที่เซนเซอร์บอก
      </p>
      <div className="limit-hint__buttons">
        {canChange && <button type="button" className="button button--primary" disabled={busy} onClick={() => save(suggested.water_below)}>{busy ? "กำลังบันทึก..." : `ใช้ ${suggested.water_below}%`}</button>}
        <span>{byHand}</span>
      </div>
      {failed}
    </div>
  );
}
