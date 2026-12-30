"use client";

import { AlertTriangle, CalendarClock, Pencil, Plus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";

export type RelaySchedule = {
  id: string;
  channel_id: string;
  /** Farm-local "HH:MM". An end at or before the start is on the next day. */
  start_time: string;
  end_time: string;
  /** 0 = Monday ... 6 = Sunday */
  days: number[];
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_run_ok: boolean | null;
  last_run_error: string | null;
};

const DAYS = [
  { short: "จ.", name: "จันทร์" },
  { short: "อ.", name: "อังคาร" },
  { short: "พ.", name: "พุธ" },
  { short: "พฤ.", name: "พฤหัสบดี" },
  { short: "ศ.", name: "ศุกร์" },
  { short: "ส.", name: "เสาร์" },
  { short: "อา.", name: "อาทิตย์" },
];

function describeDays(days: number[]): string {
  return days.length === 7 ? "ทุกวัน" : days.map((day) => DAYS[day].short).join(" ");
}

function minuteOfDay(value: string): number {
  const [hours, minutes] = value.split(":").map(Number);
  return hours * 60 + minutes;
}

function describeLength(start: string, end: string): string {
  const total = (minuteOfDay(end) - minuteOfDay(start) + 1440) % 1440;
  const hours = Math.floor(total / 60);
  const minutes = total % 60;
  return [hours > 0 && `${hours} ชม.`, minutes > 0 && `${minutes} นาที`].filter(Boolean).join(" ");
}

export function formatMoment(iso: string, timeZone: string): string {
  const calendarDay = (date: Date) => date.toLocaleDateString("en-CA", { timeZone });
  const at = new Date(iso);
  const day = [
    { label: "เมื่อวาน", offset: -1 },
    { label: "วันนี้", offset: 0 },
    { label: "พรุ่งนี้", offset: 1 },
  ].find(({ offset }) => calendarDay(at) === calendarDay(new Date(Date.now() + offset * 86_400_000)));
  const label = day?.label ?? at.toLocaleDateString("th-TH", { timeZone, weekday: "short", day: "numeric", month: "short" });
  return `${label} ${at.toLocaleTimeString("th-TH", { timeZone, hour: "2-digit", minute: "2-digit" })} น.`;
}

function ScheduleForm({
  url,
  schedule,
  onDone,
  onCancel,
}: {
  url: string;
  schedule: RelaySchedule | null;
  onDone: (message: string) => void;
  onCancel: () => void;
}) {
  const [start, setStart] = useState(schedule?.start_time ?? "06:00");
  const [end, setEnd] = useState(schedule?.end_time ?? "06:30");
  const [days, setDays] = useState<number[]>(schedule?.days ?? DAYS.map((_, day) => day));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const problem = !start || !end
    ? "กรุณาใส่ทั้งเวลาเปิดและเวลาปิด"
    : start === end
      ? "เวลาเปิดและเวลาปิดต้องไม่ใช่เวลาเดียวกัน"
      : days.length === 0
        ? "กรุณาเลือกอย่างน้อยหนึ่งวัน"
        : "";

  const submit = async (request: () => Promise<unknown>, message: string) => {
    setSaving(true);
    setError("");
    try {
      await request();
      onDone(message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "บันทึกไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
      setSaving(false);
    }
  };

  const save = (event: FormEvent) => {
    event.preventDefault();
    if (problem) return;
    void submit(
      () =>
        apiFetch(schedule ? `${url}/${schedule.id}` : url, {
          method: schedule ? "PUT" : "POST",
          body: JSON.stringify({ start_time: start, end_time: end, days, enabled: schedule?.enabled ?? true }),
        }),
      `เปิด ${start} ปิด ${end} น. ${describeDays(days)}`
    );
  };

  const remove = () => {
    if (!schedule || !window.confirm(`ลบเวลา ${schedule.start_time}–${schedule.end_time} น. ใช่ไหม`)) return;
    void submit(() => apiFetch(`${url}/${schedule.id}`, { method: "DELETE" }), `ลบเวลา ${schedule.start_time}–${schedule.end_time} น. แล้ว`);
  };

  return (
    <form
      onSubmit={save}
      onKeyDown={(event) => {
        if (event.key === "Escape") onCancel();
      }}
      className="relay-schedule-form"
    >
      <div className="relay-schedule-form__times">
        <label>
          เวลาเปิด
          <input type="time" value={start} onChange={(event) => setStart(event.target.value)} required />
        </label>
        <label>
          เวลาปิด
          <input type="time" value={end} onChange={(event) => setEnd(event.target.value)} required />
        </label>
      </div>
      <fieldset>
        <legend>วันที่ใช้</legend>
        {DAYS.map((day, index) => {
          const selected = days.includes(index);
          return (
            <button
              key={day.name}
              type="button"
              aria-pressed={selected}
              aria-label={`วัน${day.name}`}
              onClick={() =>
                setDays(selected ? days.filter((item) => item !== index) : [...days, index].sort((a, b) => a - b))
              }
            >
              {day.short}
            </button>
          );
        })}
      </fieldset>
      <p role="status" className={problem ? "is-problem" : undefined}>
        {problem ||
          `เปิด ${start} ปิด ${end} น.${minuteOfDay(end) < minuteOfDay(start) ? " ของวันถัดไป" : ""} นาน ${describeLength(start, end)}`}
      </p>
      {error && <p role="alert" className="is-problem">{error}</p>}
      <div className="relay-schedule-form__actions">
        <button className="button button--primary" type="submit" disabled={saving || problem !== ""}>
          {saving ? "กำลังบันทึก..." : "บันทึกเวลา"}
        </button>
        <button className="button button--secondary" type="button" onClick={onCancel} disabled={saving}>ยกเลิก</button>
        {schedule && (
          <button className="button button--danger" type="button" onClick={remove} disabled={saving}>ลบเวลานี้</button>
        )}
      </div>
    </form>
  );
}

export function RelaySchedules({
  farmId,
  channelId,
  schedules,
  timeZone,
  canControl,
  onChanged,
  onError,
}: {
  farmId: string;
  channelId: string;
  schedules: RelaySchedule[];
  timeZone: string;
  canControl: boolean;
  onChanged: (message: string) => void;
  onError: (message: string) => void;
}) {
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [switchingId, setSwitchingId] = useState<string | null>(null);
  const url = `/farms/${farmId}/relays/${channelId}/schedules`;

  const finish = (message: string) => {
    setEditing(null);
    onChanged(message);
  };

  const toggle = async (schedule: RelaySchedule) => {
    const enabled = !schedule.enabled;
    setSwitchingId(schedule.id);
    try {
      await apiFetch(`${url}/${schedule.id}`, {
        method: "PUT",
        body: JSON.stringify({
          start_time: schedule.start_time,
          end_time: schedule.end_time,
          days: schedule.days,
          enabled,
        }),
      });
      onChanged(enabled
          ? `ปั๊มหรือวาล์วจะทำงานตามเวลา ${schedule.start_time}–${schedule.end_time} น.`
          : `พักเวลา ${schedule.start_time}–${schedule.end_time} น. ไว้ชั่วคราว`);
    } catch (err) {
      onError(err instanceof ApiError ? err.message : "กรุณาลองใหม่อีกครั้ง");
    } finally {
      setSwitchingId(null);
    }
  };

  if (schedules.length === 0 && !canControl) return null;

  return (
    <section className="relay-schedules" aria-label="เวลาเปิดปิดอัตโนมัติ">
      <header>
        <span><CalendarClock size={15} /> เปิดปิดตามเวลา</span>
        {canControl && editing === null && (
          <button type="button" onClick={() => setEditing("new")}><Plus size={14} /> เพิ่มเวลา</button>
        )}
      </header>

      {schedules.map((schedule) =>
        editing === schedule.id ? (
          <ScheduleForm key={schedule.id} url={url} schedule={schedule} onDone={finish} onCancel={() => setEditing(null)} />
        ) : (
          <div key={schedule.id} className={`relay-schedule${schedule.enabled ? "" : " is-off"}`}>
            <div className="relay-schedule__main">
              <strong>{schedule.start_time}–{schedule.end_time} น.</strong>
              <span>{describeDays(schedule.days)}</span>
            </div>
            {canControl && (
              <>
                <button
                  type="button"
                  onClick={() => setEditing(schedule.id)}
                  aria-label={`แก้ไขเวลา ${schedule.start_time}–${schedule.end_time} น.`}
                  title="แก้ไขเวลานี้"
                >
                  <Pencil size={14} />
                </button>
                <label>
                  <input
                    type="checkbox"
                    checked={schedule.enabled}
                    disabled={switchingId === schedule.id}
                    onChange={() => toggle(schedule)}
                    aria-label={`ทำงานตามเวลา ${schedule.start_time}–${schedule.end_time} น.`}
                  />
                  {schedule.enabled ? "ทำงานตามเวลานี้" : "พักไว้ชั่วคราว"}
                </label>
              </>
            )}
            {!canControl && !schedule.enabled && <p>พักไว้ชั่วคราว</p>}
            {schedule.next_run_at && <p>ครั้งต่อไป {formatMoment(schedule.next_run_at, timeZone)}</p>}
            {schedule.last_run_at && schedule.last_run_ok !== null && (
              <p className={schedule.last_run_ok ? undefined : "is-problem"}>
                {!schedule.last_run_ok && <AlertTriangle size={13} />}
                <span>
                  ครั้งล่าสุด {formatMoment(schedule.last_run_at, timeZone)}{" "}
                  {schedule.last_run_ok ? "เปิดแล้ว" : `เปิดตามเวลาไม่สำเร็จ: ${schedule.last_run_error || "อุปกรณ์ไม่ยืนยันคำสั่ง"}`}
                </span>
              </p>
            )}
          </div>
        )
      )}

      {editing === "new" && <ScheduleForm url={url} schedule={null} onDone={finish} onCancel={() => setEditing(null)} />}
    </section>
  );
}
