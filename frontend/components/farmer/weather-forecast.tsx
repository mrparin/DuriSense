"use client";

import { CalendarDays, Cloud, CloudRain, LoaderCircle, Umbrella, Wind } from "lucide-react";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { NextHours, type NextHoursForecast } from "./next-hours";
import { OwnerLink } from "./owner-link";
import { rainText, SKIES } from "./weather-skies";

type Day = {
  day: string;
  condition: string | null;
  temp_max_c: number | null;
  temp_min_c: number | null;
  temp_source: "tmd" | "open_meteo";
  rain_mm: number | null;
  rain_chance_pct: number | null;
  wind_max_kmh: number | null;
  gust_max_kmh: number | null;
};

type Forecast = {
  status: "OFF" | "NO_ADDRESS" | "PREPARING" | "READY";
  province: string | null;
  district: string | null;
  subdistrict: string | null;
  source: "tmd" | "open_meteo" | null;
  second_source: "open_meteo" | null;
  fetched_at: string | null;
  days: Day[];
  next_hours: NextHoursForecast | null;
};

const RELOAD_MS = 30 * 60_000;

// A day has no time zone: read and written as UTC it stays the same day everywhere.
const dayText = (day: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${day}T00:00:00Z`).toLocaleDateString("th-TH", { ...options, timeZone: "UTC" });

function dayName(day: string): string {
  const inThailand = (time: number) => new Date(time).toLocaleDateString("sv-SE", { timeZone: "Asia/Bangkok" });
  if (day === inThailand(Date.now())) return "วันนี้";
  if (day === inThailand(Date.now() + 86_400_000)) return "พรุ่งนี้";
  return dayText(day, { weekday: "long" });
}

function rainAhead(days: Day[]): string {
  const known = days.filter((item) => item.rain_mm !== null);
  if (known.length === 0) return "";
  const total = known.reduce((sum, item) => sum + (item.rain_mm ?? 0), 0);
  if (total < 1) return `แทบไม่มีฝนตลอด ${known.length} วัน`;
  const most = known.reduce((best, item) => ((item.rain_mm ?? 0) > (best.rain_mm ?? 0) ? item : best));
  return `ฝนรวม ${known.length} วันราว ${rainText(total)} มากที่สุด${dayName(most.day)} ${rainText(most.rain_mm ?? 0)}`;
}

function DayCard({ item }: { item: Day }) {
  const sky = item.condition ? SKIES[item.condition] : undefined;
  const Icon = sky?.icon ?? Cloud;
  return (
    <li className="weather-forecast__day">
      <div className="weather-forecast__date">
        <strong>{dayName(item.day)}</strong>
        <span>{dayText(item.day, { day: "numeric", month: "short" })}</span>
      </div>
      <div className={`weather-forecast__sky weather-forecast__sky--${sky?.tone ?? "cloud"}`}>
        <Icon aria-hidden="true" />
        <span>{sky?.label ?? "ไม่ระบุสภาพฟ้า"}</span>
      </div>
      <div className="weather-forecast__temperature">
        <strong><span className="sr-only">สูงสุด </span>{item.temp_max_c === null ? "-" : `${Math.round(item.temp_max_c)}°`}</strong>
        <span><span className="sr-only">ต่ำสุด </span>{item.temp_min_c === null ? "-" : `${Math.round(item.temp_min_c)}°`}</span>
      </div>
      <dl>
        <div><dt><CloudRain aria-hidden="true" />ฝน</dt><dd>{item.rain_mm === null ? "-" : rainText(item.rain_mm)}</dd></div>
        <div><dt><Umbrella aria-hidden="true" />โอกาสฝน</dt><dd>{item.rain_chance_pct === null ? "-" : `${Math.round(item.rain_chance_pct)}%`}</dd></div>
        <div><dt><Wind aria-hidden="true" />ลมแรงสุด</dt><dd>
          {item.wind_max_kmh === null ? "-" : `${Math.round(item.wind_max_kmh)} กม./ชม.`}
          {item.gust_max_kmh !== null && <small>กระโชก {Math.round(item.gust_max_kmh)}</small>}
        </dd></div>
      </dl>
    </li>
  );
}

const OpenMeteo = () => <a href="https://open-meteo.com/" target="_blank" rel="noopener noreferrer">Weather data by Open-Meteo.com</a>;

function doubtfulDays({ days, source }: Forecast): string {
  const names = days.filter((item) => item.temp_source !== source).map((item) => dayName(item.day));
  return names.length === 0 ? "" : `อุณหภูมิของ${names.join(" ")} ใช้ของ Open-Meteo เพราะสองแหล่งบอกต่างกันเกิน 5 องศา`;
}

/** The weather of the coming days in the sub-district of the farm. */
export function WeatherForecast({ farmId, reloads }: { farmId: string; reloads: number }) {
  // With the farm it belongs to: another farm must not show it for a moment.
  const [loaded, setLoaded] = useState<{ farmId: string; forecast: Forecast | null } | null>(null);

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    const load = () => apiFetch<Forecast>(`/farms/${farmId}/weather-forecast`)
      .then((forecast) => { if (active) setLoaded({ farmId, forecast }); })
      .catch(() => { if (active) setLoaded((before) => (before?.farmId === farmId && before.forecast ? before : { farmId, forecast: null })); });
    load();
    const timer = setInterval(load, RELOAD_MS);
    return () => { active = false; clearInterval(timer); };
  }, [farmId, reloads]);

  const shown = loaded?.farmId === farmId ? loaded : null;
  const forecast = shown?.forecast;
  if (forecast?.status === "OFF") return null;
  const where = forecast?.district
    && `${forecast.subdistrict ? `ต.${forecast.subdistrict} ` : ""}อ.${forecast.district} จ.${forecast.province}`.replace("จ.กรุงเทพมหานคร", "กรุงเทพมหานคร");

  return (
    <section className="registry-surface weather-forecast" aria-labelledby="weather-forecast-title">
      <div className="weather-forecast__heading">
        <CalendarDays aria-hidden="true" />
        <div>
          <h2 id="weather-forecast-title">พยากรณ์อากาศ</h2>
          <p>{where ? `บริเวณ ${where}` : "ตามตำบลที่ตั้งของสวน"}</p>
        </div>
      </div>

      {!shown && <p className="weather-forecast__state"><LoaderCircle className="is-spinning" />กำลังโหลดพยากรณ์...</p>}
      {shown && !forecast && <p className="weather-forecast__state">โหลดพยากรณ์ไม่ได้ กด &ldquo;โหลดข้อมูลใหม่&rdquo; เพื่อลองอีกครั้ง</p>}
      {forecast?.status === "NO_ADDRESS" && (
        <p className="weather-forecast__state">
          <span>
            ยังไม่รู้ว่าสวนอยู่อำเภอไหน{" "}
            <OwnerLink href="/farms" otherwise="เจ้าของสวนเลือกที่ตั้งได้ในหน้าสวนของฉัน">เลือกที่ตั้งของสวน</OwnerLink>{" "}
            แล้วพยากรณ์จะขึ้นภายในไม่กี่นาที
          </span>
        </p>
      )}
      {forecast?.status === "PREPARING" && <p className="weather-forecast__state">ยังไม่ได้รับพยากรณ์ของพื้นที่นี้ ระบบกำลังขอข้อมูลและจะลองใหม่เอง</p>}

      {forecast?.status === "READY" && (
        <>
          {forecast.next_hours && <NextHours forecast={forecast.next_hours} />}
          <h3 className="weather-forecast__part">7 วันข้างหน้า</h3>
          <p className="weather-forecast__summary">{rainAhead(forecast.days)}</p>
          <ol className="weather-forecast__days">{forecast.days.map((item) => <DayCard key={item.day} item={item} />)}</ol>
          <p className="weather-forecast__source">
            {forecast.source === "tmd"
              ? <>ข้อมูลจาก <a href="https://www.tmd.go.th/" target="_blank" rel="noopener noreferrer">กรมอุตุนิยมวิทยา</a>{forecast.second_source && <> ส่วนโอกาสฝนและลมจาก <OpenMeteo /></>}</>
              : <>ข้อมูลจาก <OpenMeteo /></>}
            {forecast.fetched_at && ` · ได้รับเมื่อ ${new Date(forecast.fetched_at).toLocaleString("th-TH", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`}
            {forecast.next_hours && forecast.next_hours.source !== forecast.source && (
              <><br />รายชั่วโมงใช้ของ{forecast.next_hours.source === "tmd" ? "กรมอุตุนิยมวิทยา" : " Open-Meteo"}</>
            )}
            {doubtfulDays(forecast) && <><br />{doubtfulDays(forecast)}</>}
            <br />เป็นค่าคาดการณ์ของพื้นที่กว้างหลายกิโลเมตร ฝนในสวนจริงอาจต่างไป
          </p>
        </>
      )}
    </section>
  );
}
