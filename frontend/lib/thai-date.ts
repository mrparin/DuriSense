const TIME_ZONE = "Asia/Bangkok";

/** A calendar day such as "2026-12-26", without a time that could move it to the day before. */
export function formatDay(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("th-TH", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" });
}

export function formatMoment(iso: string): string {
  const date = new Date(iso);
  const day = date.toLocaleDateString("th-TH", { timeZone: TIME_ZONE, day: "numeric", month: "short", year: "numeric" });
  return `${day} เวลา ${date.toLocaleTimeString("th-TH", { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit" })} น.`;
}
