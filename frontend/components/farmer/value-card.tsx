"use client";

import type { LucideIcon } from "lucide-react";

export type CardNote = { text: string; tone?: "success" | "info" | "warning" | "danger" };

/** One measured value with the icon and the colour of its line in the chart. The whole card is the button that opens that chart. */
export function ValueCard({ icon: Icon, color, label, value, unit, detail, note, active, onClick }: {
  icon: LucideIcon; color: string; label: string; value: string | null; unit?: string; detail?: string; note?: CardNote | null; active: boolean; onClick: () => void;
}) {
  return (
    <button type="button" className="value-card" style={{ "--metric": color } as React.CSSProperties} aria-pressed={active} onClick={onClick}>
      <span className="value-card__label">{label}<Icon aria-hidden="true" /></span>
      <span className="value-card__value"><strong>{value ?? "--"}</strong>{unit && ` ${unit}`}</span>
      {detail && <span className="value-card__detail">{detail}</span>}
      <span className="value-card__foot">
        <span className={`value-card__note${note?.tone ? ` value-card__note--${note.tone}` : ""}`}>{note?.text ?? (value === null ? "ไม่มีข้อมูล" : "วัดได้ปกติ")}</span>
        <span className="value-card__open">ดูกราฟ <span aria-hidden="true">&darr;</span></span>
      </span>
    </button>
  );
}
