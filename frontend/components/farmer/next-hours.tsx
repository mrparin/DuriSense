"use client";

import { Cloud, CloudRain, Sun } from "lucide-react";
import { useState } from "react";
import { rainText, SKIES } from "./weather-skies";

type Hour = {
  starts_at: string;
  condition: string | null;
  temp_c: number | null;
  temp_source: "tmd" | "open_meteo";
  rain_mm: number | null;
  rain_chance_pct: number | null;
  wind_kmh: number | null;
};

type RainPeriod = { starts_at: string; ends_at: string; rain_mm: number; rain_chance_pct: number | null; likely: boolean };

export type NextHoursForecast = { source: "tmd" | "open_meteo"; second_source: "open_meteo" | null; rain: RainPeriod[]; hours: Hour[] };

const THAILAND = { timeZone: "Asia/Bangkok" } as const;
const HOUR = 3_600_000;
// Under this much rain in an hour, the bars would make a drizzle look like a downpour.
const FULL_BAR_MM = 5;

const clock = (at: string | number) => new Date(at).toLocaleTimeString("th-TH", { ...THAILAND, hour: "2-digit", minute: "2-digit" });
const dateOf = (at: string | number) => new Date(at).toLocaleDateString("sv-SE", THAILAND);
const isTomorrow = (at: string | number, hours: Hour[]) => dateOf(at) !== dateOf(hours[0].starts_at);
const percent = (value: number | null) => (value === null ? "-" : `${Math.round(value)}%`);
const degrees = (value: number | null) => (value === null ? "-" : `${Math.round(value)}°`);

function periodText({ starts_at, ends_at }: RainPeriod, hours: Hour[]): string {
  const begun = Date.parse(starts_at) <= Date.parse(hours[0].starts_at);
  const from = begun ? "ตอนนี้" : `${isTomorrow(starts_at, hours) ? "พรุ่งนี้" : "วันนี้"} ${clock(starts_at)}`;
  const crosses = !isTomorrow(starts_at, hours) && isTomorrow(ends_at, hours) && clock(ends_at) !== "00:00";
  const until = clock(ends_at) === "00:00" ? "เที่ยงคืน" : `${crosses ? "พรุ่งนี้ " : ""}${clock(ends_at)} น.`;
  return `${from} ถึง ${until}`;
}

function RainAhead({ forecast: { rain, hours } }: { forecast: NextHoursForecast }) {
  if (hours.every((hour) => hour.rain_mm === null && hour.rain_chance_pct === null)) return null;
  if (rain.length === 0) return <ul className="next-hours__rain next-hours__rain--none"><li><Sun aria-hidden="true" />ไม่น่ามีฝนใน 24 ชั่วโมงข้างหน้า</li></ul>;
  return (
    <ul className="next-hours__rain">
      {rain.map((period) => (
        <li key={period.starts_at}>
          <CloudRain aria-hidden="true" />
          <span>
            {period.likely ? "น่าจะมีฝน" : "อาจมีฝน"} {periodText(period, hours)}{" "}
            <small>
              {[
                period.rain_mm >= 0.1 && `ราว ${rainText(period.rain_mm)}`,
                period.rain_chance_pct !== null && `โอกาส ${percent(period.rain_chance_pct)}`,
              ].filter(Boolean).join(" · ")}
            </small>
          </span>
        </li>
      ))}
    </ul>
  );
}

const hoursText = (hour: Hour) => `${clock(hour.starts_at)}–${clock(Date.parse(hour.starts_at) + HOUR)} น.`;

/** The next 24 hours, mainly to see when it rains. */
export function NextHours({ forecast }: { forecast: NextHoursForecast }) {
  const [pointed, setPointed] = useState<number | null>(null);
  const { hours } = forecast;
  if (hours.length === 0) return null;

  const wettest = Math.max(FULL_BAR_MM, ...hours.map((hour) => hour.rain_mm ?? 0));
  const everyThird = hours.filter((_, index) => index % 3 === 0);
  // Flat rows say nothing that the sentence above does not say already.
  const chances = hours.some((hour) => (hour.rain_chance_pct ?? 0) >= 10);
  const amounts = hours.some((hour) => (hour.rain_mm ?? 0) >= 0.1);
  const shown = pointed === null ? undefined : hours[pointed];
  const follow = (event: React.PointerEvent<HTMLDivElement>) => {
    const row = event.currentTarget.querySelector(".next-hours__row")?.getBoundingClientRect();
    if (row) setPointed(Math.min(hours.length - 1, Math.max(0, Math.floor(((event.clientX - row.left) / row.width) * 24))));
  };
  const bar = (index: number, height: number) => (
    <div key={index} className={`next-hours__bar${index === pointed ? " is-pointed" : ""}`}>
      {height > 0 && <i style={{ height: `${Math.max(height * 100, 4)}%` }} />}
    </div>
  );

  return (
    <div className="next-hours">
      <h3 className="weather-forecast__part">24 ชั่วโมงข้างหน้า</h3>
      <RainAhead forecast={forecast} />
      {/* The table below has the same for those who cannot see or point. */}
      <div className="next-hours__chart" aria-hidden="true" onPointerMove={follow} onPointerDown={follow}>
        <div className="next-hours__row">
          {everyThird.map((hour, index) => {
            // The sky of the wettest of the three, or a shower between two pictures would not be seen.
            const { condition } = hours.slice(index * 3, index * 3 + 3).reduce((wet, next) => ((next.rain_mm ?? 0) > (wet.rain_mm ?? 0) ? next : wet));
            const sky = condition ? SKIES[condition] : undefined;
            const Icon = sky?.icon ?? Cloud;
            return (
              <div key={hour.starts_at} className={`next-hours__sky weather-forecast__sky--${sky?.tone ?? "cloud"}`}><Icon />{degrees(hour.temp_c)}</div>
            );
          })}
        </div>
        {chances && (
          <>
            <p className="next-hours__name">โอกาสฝน สูงสุด {percent(Math.max(...hours.map((hour) => hour.rain_chance_pct ?? 0)))}</p>
            <div className="next-hours__row next-hours__bars next-hours__bars--chance">
              {hours.map((hour, index) => bar(index, (hour.rain_chance_pct ?? 0) / 100))}
            </div>
          </>
        )}
        {amounts && (
          <>
            <p className="next-hours__name">ปริมาณฝน สูงสุดชั่วโมงละ {rainText(Math.max(...hours.map((hour) => hour.rain_mm ?? 0)))}</p>
            <div className="next-hours__row next-hours__bars next-hours__bars--amount">
              {hours.map((hour, index) => bar(index, (hour.rain_mm ?? 0) / wettest))}
            </div>
          </>
        )}
        <div className="next-hours__row">
          {everyThird.map((hour, index) => (
            <div key={hour.starts_at} className="next-hours__time">
              {clock(hour.starts_at)}
              {(index === 0 || isTomorrow(hour.starts_at, hours) !== isTomorrow(everyThird[index - 1].starts_at, hours)) && (
                <strong>{isTomorrow(hour.starts_at, hours) ? "พรุ่งนี้" : "วันนี้"}</strong>
              )}
            </div>
          ))}
        </div>
        <p className="next-hours__pointed">
          {shown
            ? <><strong>{hoursText(shown)}</strong> {shown.condition && SKIES[shown.condition]?.label} {degrees(shown.temp_c)} · ฝน {shown.rain_mm === null ? "-" : rainText(shown.rain_mm)} · โอกาส {percent(shown.rain_chance_pct)} · ลม {shown.wind_kmh === null ? "-" : `${Math.round(shown.wind_kmh)} กม./ชม.`}</>
            : "แตะหรือชี้ในกรอบนี้ เพื่อดูค่าของแต่ละชั่วโมง"}
        </p>
      </div>
      <details>
        <summary>ดูทุกชั่วโมงเป็นตาราง</summary>
        <table>
          <thead><tr><th scope="col">เริ่ม</th><th scope="col">ฟ้า</th><th scope="col">อากาศ</th><th scope="col">ฝน</th><th scope="col">โอกาส</th><th scope="col">ลม<span className="sr-only"> (กม./ชม.)</span></th></tr></thead>
          <tbody>
            {hours.map((hour) => {
              const sky = hour.condition ? SKIES[hour.condition] : undefined;
              const Icon = sky?.icon ?? Cloud;
              return (
                <tr key={hour.starts_at}>
                  <td>{clock(hour.starts_at)}{isTomorrow(hour.starts_at, hours) && <span className="sr-only"> พรุ่งนี้</span>}</td>
                  <td className={`weather-forecast__sky--${sky?.tone ?? "cloud"}`}><Icon aria-hidden="true" /><span className="sr-only">{sky?.label ?? "ไม่ระบุ"}</span></td>
                  <td>{degrees(hour.temp_c)}</td>
                  <td>{hour.rain_mm === null ? "-" : rainText(hour.rain_mm)}</td>
                  <td>{percent(hour.rain_chance_pct)}</td>
                  <td>{hour.wind_kmh === null ? "-" : Math.round(hour.wind_kmh)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </details>
    </div>
  );
}
