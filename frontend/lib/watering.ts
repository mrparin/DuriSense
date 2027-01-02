// What a tree gets and needs, from backend/app/domains/telemetry/watering.py. Null where the plot lacks the number for it.
export type WateringPlan = {
  needs_litres_a_day: number | null;
  give_litres_a_day: number | null;
  minutes: number | null;
  litres: number | null;
  lasts_days: number | null;
  every_days: number | null;
  should_take_minutes: number | null;
  first_litres_low: number | null;
  first_litres_high: number | null;
  first_minutes_low: number | null;
  first_minutes_high: number | null;
};

const A_DAY = 24 * 60;

export const everyText = (days: number) => (days === 1 ? "ทุกวัน" : `ทุก ${days} วัน`);

export function durationText(minutes: number): string {
  if (minutes > A_DAY) return "เกิน 24 ชั่วโมง";
  return minutes < 120 ? `ราว ${Math.max(1, Math.round(minutes))} นาที` : `ราว ${Number((minutes / 60).toFixed(1))} ชั่วโมง`;
}

/** The advised time as a plot can keep it; null when there is none, or none that can be right. */
export function minutesToUse(plan: WateringPlan): number | null {
  const should = plan.should_take_minutes;
  return should && should <= A_DAY ? Math.max(1, Math.round(should)) : null;
}

/** How long the one watering takes that brings on the flowers. */
export function firstMinutesText({ first_minutes_low: low, first_minutes_high: high }: WateringPlan): string | null {
  return low !== null && high !== null && high <= A_DAY ? `${durationText(low)} ถึง ${durationText(high).replace("ราว ", "")}` : null;
}

// Said before the stage is saved, as it stops warnings that people may count on.
export const HOLDING_BACK = "ระบบจะไม่เตือนให้น้ำ และเตือนให้ดูใบเมื่อครบ 10 วัน แต่เวลาเปิดปิดปั๊มและการแจ้งเตือนที่ตั้งเองยังทำงานตามเดิม";
