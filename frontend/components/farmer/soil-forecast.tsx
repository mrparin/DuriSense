"use client";

import { CheckCircle2, Clock3, Droplets, DropletOff, Flower2, Leaf, LoaderCircle, TriangleAlert, WifiOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { OwnerLink } from "./owner-link";
import { GROWTH_STAGES, type GrowthStage } from "@/lib/growth-stages";

type Expected = { at: string; value: number; low: number; high: number };

type Advice =
  | "WATER_NOW" | "WATER_BY_TOMORROW" | "CHECK_TOMORROW" | "NOT_YET" | "SOIL_WET"
  | "WITHHELD" | "LOOK_AT_LEAVES" | "FIRST_WATERING" | "WAIT_FOR_BUDS" | "LOOK_FOR_BUDS"
  | "CHECK_READING" | "CHECK_SENSOR";

type AirPull = "LOW" | "NORMAL" | "HIGH" | "VERY_HIGH";

type SensorForecast = {
  sensor_id: string;
  sensor_code: string;
  display_name: string;
  plot_id: string | null;
  plot_name: string | null;
  status: "READY" | "SOIL_WET" | "COLLECTING" | "NO_NEW_DATA" | "DOUBTFUL";
  measured_at: string | null;
  current: number | null;
  expected: Expected | null;
  last_wetting_at: string | null;
  advice: Advice | null;
  advice_by_soil_alone: Advice | null;
  air: { vpd_kpa: number; level: AirPull } | null;
  confidence: "HIGH" | "MEDIUM" | "LOW" | null;
  water_below: number;
  water_below_is_default: boolean;
  water_below_today: number;
  watering: {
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
  } | null;
  rain: { rain: "ENOUGH" | "UNSURE" | "TOO_LITTLE" | "NONE"; can_wait: boolean; message: string } | null;
  growth_stage: GrowthStage | null;
  growth_stage_since: string | null;
  stage_days_from: string | null;
  pump_schedules_on: number;
  auto_watering: boolean;
  hours_measured: number;
  hours_needed: number;
  track_record: {
    days: number;
    checked: number;
    mean_error: number;
    unchanged_error: number;
    in_range: number;
    wetted: number;
  } | null;
  measured: Array<{ timestamp: string; value: number | null }>;
  expected_line: Expected[];
};

type ForecastData = {
  farm_id: string;
  air_from_hour: number;
  air_until_hour: number;
  air_levels: Array<{ level: AirPull; from_kpa: number; default_limit_becomes: number }>;
  sensors: SensorForecast[];
};

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
// The forecast changes once an hour, when the average of the next hour is there.
const RELOAD_MS = HOUR / 6;

const AIR_LABELS: Record<AirPull, { name: string; meaning: string }> = {
  LOW: { name: "อากาศชื้น", meaning: "ใบเสียน้ำน้อย" },
  NORMAL: { name: "ปกติ", meaning: "ใบเสียน้ำตามปกติ" },
  HIGH: { name: "อากาศแห้ง", meaning: "ใบเสียน้ำเร็ว และอาจเริ่มหรี่ปากใบ" },
  VERY_HIGH: { name: "อากาศแห้งมาก", meaning: "ใบมักหรี่ปากใบเพื่อกันน้ำออก ต้นไม้จึงดูดน้ำไม่ได้มากขึ้นตามอากาศ" },
};

// How dry the air is, not what to do: the advice has its own colour.
type Tone = "info" | "success" | "warning" | "danger";
const AIR_TONES: Record<AirPull, Tone> = { LOW: "info", NORMAL: "success", HIGH: "warning", VERY_HIGH: "danger" };

const AIR_MEANS: Record<AirPull, string> = {
  LOW: "ใบเสียน้ำน้อย ให้น้ำตามเกณฑ์ความชื้นดินที่ตั้งไว้",
  NORMAL: "ใบเสียน้ำตามปกติ ให้น้ำตามเกณฑ์ความชื้นดินที่ตั้งไว้",
  HIGH: "ใบเสียน้ำเร็วและอาจเริ่มหรี่ปากใบ ระบบจะเตือนให้น้ำเร็วขึ้น แต่ไม่ต้องเพิ่มน้ำต่อครั้ง",
  VERY_HIGH: "ใบมักหรี่ปากใบเพื่อกันน้ำออก ระบบจะเตือนให้น้ำเร็วขึ้น แต่ไม่ต้องเพิ่มน้ำต่อครั้ง",
};

// From the Department of Agriculture's guide of 2567 on durian and natural disasters, 5.2.2.4. It cools the leaves and is no
// watering of the roots, but it wets the plot, so it is left out while water is withheld.
const MIST_ADVICE = "ถ้ามีหัวพ่นหมอกหรือมินิสปริงเกอร์แรงดันสูง ช่วงแดดแรงให้พ่นละอองน้ำใต้ทรงพุ่ม ช่วยลดความร้อนและเพิ่มความชื้นในอากาศได้ (คำแนะนำของกรมวิชาการเกษตร)";

// 5.5-6.5 is the provisional range for durian used on this page; 7.3 is where the USDA calls soil alkaline.
export function acidityLevel(ph: number): { name: string; tone: Tone; meaning: string } {
  const check = "ก่อนใส่อะไรเพื่อปรับดิน ควรส่งดินตรวจยืนยัน";
  if (ph < 5.5) return { name: "ดินเป็นกรดจัด", tone: "danger", meaning: `ต่ำกว่าช่วงที่เหมาะสม 5.5-6.5 ${check}` };
  if (ph <= 6.5) return { name: "เหมาะสม", tone: "success", meaning: "อยู่ในช่วงที่เหมาะสม 5.5-6.5" };
  if (ph <= 7.3) return { name: "ดินใกล้กลาง", tone: "warning", meaning: `สูงกว่าช่วงที่เหมาะสม 5.5-6.5 ${check}` };
  return { name: "ดินเป็นด่าง", tone: "danger", meaning: `สูงกว่าช่วงที่เหมาะสม 5.5-6.5 มาก ${check}` };
}

export type Acidity = { ph: number; at: string };
export type AirNow = { kpa: number; at: string };

const CONFIDENCE_LABELS = { HIGH: "สูง", MEDIUM: "ปานกลาง", LOW: "ต่ำ" };

const percent = (value: number) => `${value.toFixed(1)}%`;
const limitText = (value: number) => `${Number(value.toFixed(1))}%`;

function formatTime(time: number): string {
  return `${new Date(time).toLocaleTimeString("th-TH", { hour: "2-digit", minute: "2-digit" })} น.`;
}

function formatDay(time: number): string {
  const midnight = (at: number) => new Date(at).setHours(0, 0, 0, 0);
  const days = Math.round((midnight(time) - midnight(Date.now())) / DAY);
  if (days === 0) return "วันนี้";
  if (days === 1) return "พรุ่งนี้";
  if (days === -1) return "เมื่อวาน";
  return new Date(time).toLocaleDateString("th-TH", { day: "numeric", month: "short" });
}

const formatMoment = (at: string) => `${formatDay(Date.parse(at))} ${formatTime(Date.parse(at))}`;

export function SoilForecast({ farmId, plotId, reloads, acidity, airNow }: {
  farmId: string; plotId: string; reloads: number; acidity: Record<string, Acidity>; airNow: Record<string, AirNow>;
}) {
  const [data, setData] = useState<ForecastData | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    const load = () => apiFetch<ForecastData>(`/farms/${farmId}/soil-moisture/forecast`)
      .then((result) => { if (active) { setData(result); setFailed(false); } })
      .catch(() => { if (active) setFailed(true); });
    load();
    const timer = setInterval(load, RELOAD_MS);
    return () => { active = false; clearInterval(timer); };
  }, [farmId, reloads]);

  const shown = data?.farm_id === farmId ? data : null;
  const sensors = shown?.sensors.filter((sensor) => plotId === "all" || sensor.plot_id === plotId) ?? [];
  // The section with the sensors themselves already says that there are none.
  if (shown && sensors.length === 0) return null;

  return (
    <section className="registry-surface soil-forecast" aria-labelledby="soil-forecast-title">
      <div className="soil-forecast__heading">
        <Droplets aria-hidden="true" />
        <div>
          <h2 id="soil-forecast-title">พยากรณ์ความชื้นดินและการให้น้ำ</h2>
          <p>คาดล่วงหน้า 24 ชั่วโมงจากข้อมูลที่ผ่านมาของเซนเซอร์แต่ละตัว ตัวเลขหมายถึงกรณีที่ไม่มีฝนและไม่ได้ให้น้ำ ส่วนคำแนะนำดูความชื้นดินคู่กับแรงดึงระเหยน้ำของอากาศ (VPD) และเมื่อถึงเวลาให้น้ำ จะบอกด้วยว่ารอฝนได้ไหม</p>
        </div>
      </div>
      {!shown ? (
        <div className="soil-forecast__loading" role="status">
          {failed ? "โหลดพยากรณ์ไม่สำเร็จ กรุณากด “โหลดข้อมูลใหม่”" : <><LoaderCircle className="is-spinning" aria-hidden="true" />กำลังคำนวณพยากรณ์</>}
        </div>
      ) : (
        <>
          {sensors.map((sensor) => <SensorCard key={sensor.sensor_id} sensor={sensor} acidity={acidity[sensor.sensor_id]} airNow={airNow[sensor.sensor_id]} airHours={`${shown.air_from_hour}:00-${shown.air_until_hour}:00 น.`} />)}
          <AirLevels data={shown} newest={new Set(sensors.flatMap((sensor) => sensor.air?.level ?? []))} />
        </>
      )}
    </section>
  );
}

const ADVICE: Record<Advice, { title: string; tone: "danger" | "warning" | "success" | "info"; icon: typeof Droplets }> = {
  WATER_NOW: { title: "ควรให้น้ำวันนี้", tone: "danger", icon: Droplets },
  WATER_BY_TOMORROW: { title: "ควรให้น้ำภายในพรุ่งนี้", tone: "warning", icon: Droplets },
  CHECK_TOMORROW: { title: "ยังไม่ต้องให้น้ำ แต่ใกล้ถึงเกณฑ์แล้ว", tone: "warning", icon: Clock3 },
  NOT_YET: { title: "ยังไม่ต้องให้น้ำ", tone: "success", icon: CheckCircle2 },
  SOIL_WET: { title: "ไม่ต้องให้น้ำ ดินยังเปียกอยู่", tone: "info", icon: Droplets },
  WITHHELD: { title: "กำลังกักโศก งดให้น้ำ", tone: "info", icon: DropletOff },
  LOOK_AT_LEAVES: { title: "กักโศกครบ 10 วันแล้ว ดูใบที่ปลายกิ่ง", tone: "warning", icon: Leaf },
  FIRST_WATERING: { title: "ให้น้ำครั้งแรกเพื่อกระตุ้นตาดอก", tone: "warning", icon: Droplets },
  WAIT_FOR_BUDS: { title: "งดน้ำต่อ รอดูตาดอก", tone: "info", icon: DropletOff },
  LOOK_FOR_BUDS: { title: "ถึงเวลาดูตาดอกใต้ท้องกิ่ง", tone: "warning", icon: Flower2 },
  CHECK_READING: { title: "ค่าความชื้นดินผิดปกติ อย่าเพิ่งใช้ตัดสินใจให้น้ำ", tone: "danger", icon: TriangleAlert },
  CHECK_SENSOR: { title: "ไม่มีค่าใหม่จากเซนเซอร์", tone: "danger", icon: WifiOff },
};

function AirLevels({ data, newest }: { data: ForecastData; newest: Set<AirPull> }) {
  const { air_levels: levels } = data;
  return (
    <details className="soil-forecast__levels">
      <summary>เกณฑ์ VPD ที่ใช้ประกอบคำแนะนำ</summary>
      <table>
        <thead>
          <tr><th scope="col">VPD กลางวัน</th><th scope="col">ระดับและผลต่อต้นไม้</th><th scope="col">ผลต่อคำแนะนำ</th></tr>
        </thead>
        <tbody>
          {levels.map(({ level, from_kpa: from, default_limit_becomes: limit }, idx) => {
            const until = levels[idx + 1]?.from_kpa;
            return (
              <tr key={level} className={`air-tone--${AIR_TONES[level]}`}>
                <td>{idx === 0 ? `ต่ำกว่า ${until} kPa` : until === undefined ? `ตั้งแต่ ${from} kPa` : `${from} ถึงต่ำกว่า ${until} kPa`}</td>
                <td>
                  <strong>{AIR_LABELS[level].name}</strong> {AIR_LABELS[level].meaning}
                  {newest.has(level) && <span className="air-newest">ล่าสุดอยู่ระดับนี้</span>}
                </td>
                <td>{limit > levels[0].default_limit_becomes ? `เตือนเร็วขึ้น เช่น เกณฑ์ ${limitText(levels[0].default_limit_becomes)} จะเตือนที่ ${limitText(limit)}` : "ใช้เกณฑ์ที่ตั้งไว้"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p>
        VPD กลางวันคือค่าเฉลี่ยช่วง {data.air_from_hour}:00-{data.air_until_hour}:00 น. ใน 24 ชั่วโมงล่าสุด
        เมื่ออากาศแห้ง ให้น้ำเร็วขึ้นได้ แต่ไม่ต้องเพิ่มปริมาณน้ำต่อครั้ง
      </p>
      <p>
        ระดับเหล่านี้บอกว่าอากาศแห้งแค่ไหน โดยแบ่งใกล้เคียงกับสภาพอากาศที่พบในจันทบุรี ยังไม่พบงานวิจัยที่ยืนยันว่าทุเรียนเริ่มเครียดที่ VPD เท่าไร
        ระบบจึงดูความชื้นดินเป็นหลัก ส่วนช่วง 0.8-1.6 kPa ของกรมวิชาการเกษตรคิดจากอุณหภูมิใบ จึงนำมาเทียบกับ VPD ของอากาศในหน้านี้ไม่ได้
      </p>
    </details>
  );
}

const litresText = (value: number) => `${Math.round(value).toLocaleString("th-TH")} ลิตร`;
const daysText = (days: number) => (days < 1 ? "ใช้ได้ไม่ถึง 1 วัน" : `พอใช้ราว ${days < 10 ? Number(days.toFixed(1)) : Math.round(days)} วัน`);

const everyText = (days: number) => (days === 1 ? "ทุกวัน" : `ทุก ${days} วัน`);

function durationText(minutes: number): string {
  if (minutes > 24 * 60) return "เกิน 24 ชั่วโมง";
  return minutes < 120 ? `ราว ${Math.max(1, Math.round(minutes))} นาที` : `ราว ${Number((minutes / 60).toFixed(1))} ชั่วโมง`;
}

function WaterNumbers({ watering, stage }: { watering: NonNullable<SensorForecast["watering"]>; stage: GrowthStage | null }) {
  const { litres, minutes, lasts_days: days, needs_litres_a_day: needs, give_litres_a_day: give, every_days: every, should_take_minutes: should } = watering;
  const missing = every === null ? "กรอกว่าให้น้ำทุกกี่วัน" : needs === null ? "กรอกความกว้างของพุ่มใบ" : "กรอกสเปกหัวจ่ายน้ำ";
  return (
    <dl className="soil-forecast__numbers">
      <div>
        <dt>ควรให้น้ำต่อวัน</dt>
        <dd>{give !== null ? litresText(give) : "ยังไม่รู้"}</dd>
        <dd>
          {needs !== null && give !== null
            ? <>ต้นหนึ่งใช้ราว {litresText(needs)} เผื่อน้ำสูญเสียอีก {Math.round((give / needs - 1) * 100)}%{!stage && <> · <OwnerLink href="/farms" otherwise="ยังไม่ได้ระบุระยะของต้น">ระบุระยะของต้น</OwnerLink></>}</>
            : <OwnerLink href="/farms" otherwise="ยังไม่ได้กรอกความกว้างของพุ่มใบ">กรอกความกว้างของพุ่มใบ</OwnerLink>}
        </dd>
      </div>
      <div>
        <dt>ควรเปิดน้ำครั้งละ</dt>
        <dd>{should !== null ? durationText(should) : "ยังไม่รู้"}</dd>
        <dd>
          {should === null || every === null
            ? <OwnerLink href="/farms" otherwise={`ยังไม่ได้${missing}`}>{missing}</OwnerLink>
            : should > 24 * 60
              ? <OwnerLink href="/farms" otherwise="ตัวเลขของหัวจ่ายน้ำอาจไม่ถูกต้อง">ตรวจตัวเลขของหัวจ่ายน้ำอีกครั้ง</OwnerLink>
              : `ถ้าให้น้ำ${everyText(every)}${minutes !== null ? ` · ตอนนี้ตั้งไว้ ${minutes} นาที` : ""}`}
        </dd>
      </div>
      <div>
        <dt>น้ำที่หัวจ่ายให้ต่อครั้ง</dt>
        <dd>{litres !== null ? litresText(litres) : "ยังไม่รู้"}</dd>
        <dd>{litres !== null ? `ต่อต้น เมื่อเปิด ${minutes} นาที${days !== null ? ` · ${daysText(days)}` : ""}` : <OwnerLink href="/farms" otherwise="ยังไม่ได้กรอกสเปกหัวจ่ายน้ำและเวลาที่เปิด">กรอกสเปกหัวจ่ายน้ำและเวลาที่เปิด</OwnerLink>}</dd>
      </div>
    </dl>
  );
}

// From the Department of Agriculture's "การปลูกทุเรียน", pages 23-25, https://www.doa.go.th/share/attachment.php?aid=2973.
const STAGE_TIPS: Partial<Record<GrowthStage, string>> = {
  FLOWERING: "ค่อย ๆ เพิ่มน้ำทีละน้อย ถ้าให้มากเกินไป ตาดอกอาจกลายเป็นกิ่งแขนง และลดน้ำลงช่วง 4-7 วันก่อนดอกบาน",
  FRUIT_SET: "หลังดอกบานให้ค่อย ๆ เพิ่มน้ำ ถ้าให้มากเกินไป ผลอ่อนอาจร่วง",
  RIPENING: "งดน้ำอย่างน้อย 3-4 วันก่อนเก็บเกี่ยว",
};

// Once, after water was held back. An amount for a tree that bears fruit already.
function firstWateringText(watering: SensorForecast["watering"]): string {
  if (!watering || watering.first_litres_low === null) return "";
  const { first_litres_low: litres, first_litres_high: most, first_minutes_low: low, first_minutes_high: high } = watering;
  const minutes = low !== null && high !== null && high <= 24 * 60
    ? ` เปิดน้ำ${durationText(low)} ถึง ${durationText(high).replace("ราว ", "")}`
    : "";
  return `ให้ครั้งเดียวราว ${litres}-${most} ลิตรต่อต้น${minutes} แล้วงดน้ำต่ออีก 4-5 วัน ปริมาณนี้สำหรับต้นที่ให้ผลผลิตแล้ว ต้นเล็กให้น้อยลง`;
}

// How long to water, for the days on which the advice is to water.
function howLongFor(watering: SensorForecast["watering"]): string {
  if (!watering) return "";
  const { litres, minutes, lasts_days: days, every_days: every, should_take_minutes: should } = watering;
  if (should !== null && every !== null && should <= 24 * 60) {
    return `ถ้าให้น้ำ${everyText(every)} ควรเปิดครั้งละ${durationText(should)}${minutes !== null ? ` ตอนนี้ตั้งไว้ ${minutes} นาที` : ""}`;
  }
  if (litres === null) return "";
  return `เปิดน้ำครั้งละ ${minutes} นาทีตามที่ตั้งไว้ ต้นหนึ่งได้น้ำราว ${litresText(litres)}${days !== null ? ` ${daysText(days)}` : ""}`;
}

const BY_MOISTURE = new Set<Advice>(["WATER_NOW", "WATER_BY_TOMORROW", "CHECK_TOMORROW", "NOT_YET", "SOIL_WET"]);

// What the air adds to the reason; nothing when it changes nothing.
function airReasonFor(sensor: SensorForecast): string {
  const { advice, air } = sensor;
  if (!advice || !BY_MOISTURE.has(advice)) return "";
  if (!air) return "ไม่มีค่าอากาศช่วงกลางวันล่าสุด คำแนะนำนี้จึงดูจากความชื้นดินอย่างเดียว";
  if (sensor.water_below_today <= sensor.water_below) return "";
  const dry = `${AIR_LABELS[air.level].name} (VPD ${air.vpd_kpa.toFixed(2)} kPa)`;
  if (advice === "SOIL_WET") return `แม้${dry} ก็ไม่ควรเติมน้ำ เพราะรากต้องการอากาศในดินด้วย`;
  const earlier = `${dry} ระบบจึงเตือนเร็วขึ้น จากเกณฑ์ที่ตั้งไว้ ${limitText(sensor.water_below)} เป็น ${limitText(sensor.water_below_today)}`;
  return advice === sensor.advice_by_soil_alone ? earlier : `${earlier} ถ้าดูความชื้นดินอย่างเดียว ยังไม่ถึงขั้นนี้`;
}

function daysSince(at: string): number {
  const midnight = (time: number) => new Date(time).setHours(0, 0, 0, 0);
  return Math.round((midnight(Date.now()) - midnight(Date.parse(at))) / DAY);
}

function reasonFor(sensor: SensorForecast): string {
  const { advice, current, expected } = sensor;
  const limit = limitText(sensor.water_below_today);
  const now = current === null ? "" : `ความชื้นดินตอนนี้ ${percent(current)}`;
  const then = expected ? `${formatMoment(expected.at)} คาดว่าจะอยู่ที่ ${percent(expected.value)}` : "";
  switch (advice) {
    case "WATER_NOW": return `${now} ต่ำกว่าเกณฑ์ ${limit} แล้ว`;
    case "WATER_BY_TOMORROW": return `${then} ต่ำกว่าเกณฑ์ ${limit}`;
    case "CHECK_TOMORROW": return `${then} แต่อาจลดลงถึง ${percent(expected?.low ?? 0)} ซึ่งต่ำกว่าเกณฑ์ ${limit} ควรดูอีกครั้งก่อนตัดสินใจ`;
    case "NOT_YET": return `${then} ยังไม่ต่ำกว่าเกณฑ์ ${limit}`;
    case "SOIL_WET": return `${now} หลังดินเพิ่งเปียก ค่าจะขึ้นลงเร็ว ระบบจะคาดเป็นตัวเลขเมื่อลดลงถึง 60%`;
    case "WITHHELD":
    case "LOOK_AT_LEAVES":
    case "FIRST_WATERING": return now;
    case "WAIT_FOR_BUDS":
    case "LOOK_FOR_BUDS": return sensor.stage_days_from ? `ให้น้ำครั้งแรกเมื่อ${formatMoment(sensor.stage_days_from)} ${now}` : now;
    case "CHECK_READING": return `ค่าล่าสุด ${percent(current ?? 0)} เปลี่ยนเร็วเกินกว่าที่ดินจะแห้งได้ หรือไม่ขยับเลยมา 2 วัน ตรวจว่าหัววัดยังฝังแน่นในดินและสายไม่หลุด`;
    case "CHECK_SENSOR": return `ค่าล่าสุดวัดได้${sensor.measured_at ? ` ${formatMoment(sensor.measured_at)}` : "นานแล้ว"} ตรวจไฟเลี้ยงและสัญญาณของสถานีก่อนตัดสินใจเรื่องน้ำ`;
    default: return "";
  }
}

function StageAdvice({ sensor }: { sensor: SensorForecast }) {
  const { advice, stage_days_from: from } = sensor;
  const change = <OwnerLink href="/farms" otherwise="เจ้าของสวนเปลี่ยนระยะของต้น">เปลี่ยนระยะของต้น</OwnerLink>;
  const days = from ? daysSince(from) : null;
  switch (advice) {
    case "WITHHELD": return <span>{days !== null && (days > 0 ? `กักโศกมา ${days} วันแล้ว ` : "เริ่มนับวันนี้ ")}ปกติงดน้ำ 10-14 วัน ถ้าดินเปียก ระบบจะเริ่มนับใหม่ เมื่อครบ 10 วันจะเตือนให้ดูใบ</span>;
    case "LOOK_AT_LEAVES": return <span>{days !== null && `กักโศกมา ${days} วันแล้ว `}ดูใบที่ปลายกิ่งช่วง 10:00 และ 14:30 น. ถ้าใบตกแล้ว ให้{change}เป็น “ชักนำตาดอก” ถ้าปล่อยให้แห้งนานเกินไป ต้นอาจโทรมและออกดอกน้อยลง</span>;
    case "FIRST_WATERING": return <span>{firstWateringText(sensor.watering)} ถ้าให้แล้วแต่ดินที่หัววัดไม่เปียก ระบบจะยังขึ้นข้อความนี้อยู่ ไม่ต้องให้ซ้ำ</span>;
    case "WAIT_FOR_BUDS": return <span>งดน้ำต่อให้ครบ 4-5 วัน แล้วดูใต้ท้องกิ่งว่ามีตาดอกหรือไม่</span>;
    case "LOOK_FOR_BUDS": return <span>ถ้ามีตาดอก ให้น้ำทีละน้อยแต่สม่ำเสมอ แล้ว{change}เป็น “ดอกกำลังพัฒนา” ถ้ายังไม่มี ให้เปลี่ยนกลับเป็น “กักโศก”</span>;
    default: return null;
  }
}

function LevelCard({ about, title, level, value, tone, children }: { about: string; title: string; level: string; value?: string; tone?: Tone; children: React.ReactNode }) {
  return (
    <section className={`level-card air-tone--${tone ?? "unknown"}`}>
      <p className="level-card__about">{about}</p>
      <h3>{title}</h3>
      <p className="level-card__level"><strong>{level}</strong>{value && <span>{value}</span>}</p>
      <p>{children}</p>
    </section>
  );
}

function SensorCard({ sensor, acidity, airNow, airHours }: { sensor: SensorForecast; acidity?: Acidity; airNow?: AirNow; airHours: string }) {
  const { air } = sensor;
  // Without a level: the levels are for the average of the daytime, and at night every value would look harmless.
  const latestAir = airNow && `ล่าสุด ${airNow.kpa.toFixed(2)} kPa · วัด${formatMoment(airNow.at)}`;
  // Water is then given by the stage and not by the limit.
  const byStage = sensor.growth_stage === "FLOWER_INDUCTION" || sensor.growth_stage === "FIRST_WATERING";
  const tip = sensor.growth_stage && STAGE_TIPS[sensor.growth_stage];
  const soil = acidity && acidityLevel(acidity.ph);
  const advice = sensor.advice && ADVICE[sensor.advice];
  const { expected, track_record: record } = sensor;
  const AdviceIcon = advice?.icon ?? Clock3;
  const airReason = airReasonFor(sensor);
  const howLong = sensor.advice === "WATER_NOW" || sensor.advice === "WATER_BY_TOMORROW" ? howLongFor(sensor.watering) : "";
  const raised = sensor.water_below_today > sensor.water_below;
  // Red is for soil that really is below the limit of the plot.
  const tone = sensor.advice === "WATER_NOW" && (sensor.advice_by_soil_alone !== "WATER_NOW" || sensor.rain?.can_wait)
    ? "warning"
    : advice?.tone ?? "info";
  const daysMeasured = Math.floor(sensor.hours_measured / 24);
  const daysNeeded = sensor.hours_needed / 24;

  return (
    <article className="soil-forecast__sensor">
      <header>
        <strong>{sensor.display_name}</strong>
        <span>{sensor.plot_name ? `แปลง ${sensor.plot_name}` : "ยังไม่ได้ระบุแปลง"}{sensor.growth_stage && ` · ระยะ${GROWTH_STAGES[sensor.growth_stage]}`} · รหัสอุปกรณ์ {sensor.sensor_code}</span>
      </header>

      <div className={`form-status form-status--${tone}`}>
        <AdviceIcon aria-hidden="true" />
        <div>
          <strong>{advice?.title ?? "กำลังเก็บข้อมูล ยังพยากรณ์ไม่ได้"}{sensor.rain?.can_wait && " แต่รอดูฝนก่อนได้"}</strong>
          <span>
            {advice
              ? reasonFor(sensor)
              : daysMeasured < daysNeeded
                ? `วัดได้แล้ว ${daysMeasured} วัน ต้องมีอย่างน้อย ${daysNeeded} วัน เพื่อให้ระบบรู้ว่าดินตรงนี้แห้งเร็วแค่ไหน`
                : "มีข้อมูลนานพอแล้ว แต่ยังมีวันที่ไม่มีฝนน้อยเกินไป ระบบจึงยังไม่รู้ว่าดินตรงนี้แห้งเร็วแค่ไหน"}
          </span>
          <StageAdvice sensor={sensor} />
          {byStage && sensor.pump_schedules_on > 0 && (
            <span><strong>แปลงนี้ยังเปิดใช้เวลาปั๊มอยู่ {sensor.pump_schedules_on} รายการ</strong> ปั๊มจะเปิดเองตามเวลา ถ้าเป็นปั๊มให้น้ำ <OwnerLink href="/relays" otherwise="เจ้าของสวนควรปิดเวลานั้นก่อน">ปิดเวลานั้นก่อน</OwnerLink></span>
          )}
          {airReason && <span>{airReason}</span>}
          {sensor.rain && <span>{sensor.rain.message}</span>}
          {howLong && <span>{howLong}</span>}
          {sensor.auto_watering && sensor.advice === "WATER_NOW"
            ? <span>แปลงนี้ให้ระบบสั่งปั๊มเอง <OwnerLink href="/relays">ดูว่าให้น้ำแล้วหรือยัง</OwnerLink></span>
            : (sensor.advice === "WATER_NOW" || sensor.advice === "FIRST_WATERING") && <span>ตรวจดินจริงก่อนเปิดน้ำ ระบบไม่ได้สั่งปั๊มให้</span>}
          {sensor.confidence === "LOW" && <span>ที่ผ่านมาพยากรณ์ของเซนเซอร์ตัวนี้ยังไม่แม่น ควรตรวจดินจริงประกอบ</span>}
        </div>
      </div>

      <div className="level-cards">
        <LevelCard
          about="อากาศรอบพุ่มใบ"
          title="คำแนะนำจาก VPD"
          level={air ? AIR_LABELS[air.level].name : latestAir ? "รอค่าช่วงกลางวัน" : "ยังไม่มีค่า"}
          value={air ? `${air.vpd_kpa.toFixed(2)} kPa · เฉลี่ยช่วง ${airHours}` : latestAir}
          tone={air ? AIR_TONES[air.level] : undefined}
        >
          {air
            ? byStage || sensor.advice === "CHECK_READING" ? AIR_LABELS[air.level].meaning : AIR_MEANS[air.level]
            : `คำแนะนำดูจาก VPD เฉลี่ยช่วง ${airHours} ที่ต้นเสียน้ำมาก แต่ใน 24 ชั่วโมงล่าสุดมีค่าช่วงนั้นไม่พอ จึงยังบอกระดับไม่ได้`}
          {air?.level === "VERY_HIGH" && !byStage && <span className="level-card__tip">{MIST_ADVICE}</span>}
          {air && latestAir && <span className="level-card__latest">{latestAir}</span>}
        </LevelCard>
        <LevelCard about="ดินรอบราก" title="คำแนะนำจาก pH" level={soil?.name ?? "ยังไม่มีค่า"} value={acidity && `pH ${acidity.ph.toFixed(1)} · วัด${formatMoment(acidity.at)}`} tone={soil?.tone}>
          {soil?.meaning ?? "เซนเซอร์ตัวนี้ยังไม่ส่งค่า pH ที่เชื่อถือได้"}
        </LevelCard>
      </div>

      <dl className="soil-forecast__numbers">
        {sensor.current !== null && sensor.measured_at && (
          <div>
            <dt>ค่าล่าสุด</dt>
            <dd>{percent(sensor.current)}</dd>
            <dd>{formatMoment(sensor.measured_at)}</dd>
          </div>
        )}
        {expected && (
          <div>
            <dt>คาดการณ์</dt>
            <dd>{percent(expected.value)}</dd>
            <dd>{formatMoment(expected.at)} (ช่วง {expected.low.toFixed(1)}-{percent(expected.high)})</dd>
          </div>
        )}
        <div>
          <dt>{raised ? "เกณฑ์ให้น้ำวันนี้" : "เกณฑ์ให้น้ำ"}</dt>
          <dd>ต่ำกว่า {limitText(sensor.water_below_today)}</dd>
          <dd>
            {raised && `ปรับจาก ${limitText(sensor.water_below)} เพราะ${AIR_LABELS[sensor.air?.level ?? "HIGH"].name} · `}
            {byStage && "ยังไม่ใช้ในระยะนี้ · "}
            {sensor.water_below_is_default ? "ค่าเริ่มต้นของระบบ " : "ตั้งไว้สำหรับแปลงนี้ "}
            <OwnerLink href="/farms">{sensor.water_below_is_default ? "ตั้งให้ตรงกับแปลง" : "เปลี่ยน"}</OwnerLink>
          </dd>
        </div>
        {sensor.confidence && (
          <div>
            <dt>ความมั่นใจ</dt>
            <dd>{CONFIDENCE_LABELS[sensor.confidence]}</dd>
            <dd>ดูจากผลที่ผ่านมา</dd>
          </div>
        )}
      </dl>
      {sensor.watering && !byStage && <WaterNumbers watering={sensor.watering} stage={sensor.growth_stage} />}
      {tip && <p className="soil-forecast__record"><strong>การให้น้ำในระยะนี้:</strong> {tip} (คำแนะนำของกรมวิชาการเกษตร)</p>}

      {sensor.expected_line.length > 1 && <ForecastChart sensor={sensor} />}

      {record && (
        <p className="soil-forecast__record">
          <strong>ที่ผ่านมาแม่นแค่ไหน:</strong> ใน {record.days} วันล่าสุด ระบบเทียบค่าที่คาดกับค่าที่วัดได้จริง {record.checked} ครั้ง
          คลาดเคลื่อนเฉลี่ย {record.mean_error.toFixed(2)} จุด (ถ้าเดาว่าค่าไม่เปลี่ยนเลย จะคลาดเคลื่อน {record.unchanged_error.toFixed(2)} จุด)
          และค่าจริงอยู่ในช่วงที่คาดไว้ {record.in_range} ครั้ง
          {record.wetted > 0 && ` อีก ${record.wetted} ครั้งไม่ได้นำมานับ เพราะดินเปียกจากฝนหรือการให้น้ำ`}
        </p>
      )}
    </article>
  );
}

const COLORS = { measured: "#2563eb", expected: "#c2410c", limit: "#405149" };
const PAD = { left: 44, right: 14, top: 14, bottom: 28 };
const LABEL_HEIGHT = 22;
const PLOT_HEIGHT = 190;

type Spot = { time: number; value: number };

// The line stops where nothing was measured or expected.
function linePath(spots: Spot[], longestStep: number, x: (time: number) => number, y: (value: number) => number): string {
  return spots.map((spot, idx) => {
    const connected = idx > 0 && spot.time - spots[idx - 1].time <= longestStep;
    return `${connected ? "L" : "M"} ${x(spot.time).toFixed(1)} ${y(spot.value).toFixed(1)}`;
  }).join(" ");
}

function niceStep(range: number): number {
  return [0.5, 1, 2, 5, 10, 20].find((step) => range / step <= 5) ?? 25;
}

function ForecastChart({ sensor }: { sensor: SensorForecast }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [pointed, setPointed] = useState<number | null>(null);

  // Drawn at the size of the screen, so that the text stays readable on a phone.
  useEffect(() => {
    if (!box.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  const measured = sensor.measured.flatMap((p) => (p.value === null ? [] : [{ time: Date.parse(p.timestamp), value: p.value }]));
  const line = sensor.expected_line.map((p) => ({ ...p, time: Date.parse(p.at) }));
  const newest = measured[measured.length - 1]?.time ?? 0;
  const start = Math.min(measured[0]?.time ?? Infinity, line[0].time);
  const end = Math.max(newest, line[line.length - 1].time);

  const values = [...measured.map((p) => p.value), ...line.flatMap((p) => [p.low, p.high])];
  const limit = sensor.water_below_today;
  // Far away, the limit would flatten everything else.
  const showLimit = limit > Math.min(...values) - 4 && limit < Math.max(...values) + 4;
  if (showLimit) values.push(limit);
  const step = niceStep(Math.max(...values) - Math.min(...values));
  const low = Math.floor((Math.min(...values) - step * 0.1) / step) * step;
  const high = Math.ceil((Math.max(...values) + step * 0.1) / step) * step;

  const plotWidth = Math.max(0, width - PAD.left - PAD.right);
  // The newest forecast is named above the plot, where no line can run through the words.
  const { expected } = sensor;
  const expectedLabel = expected && `${formatMoment(expected.at)} คาดว่า`;
  const top = PAD.top + (expected ? LABEL_HEIGHT : 0);
  const bottom = top + PLOT_HEIGHT;
  const x = (time: number) => PAD.left + ((time - start) / (end - start)) * plotWidth;
  const y = (value: number) => bottom - ((value - low) / (high - low)) * PLOT_HEIGHT;

  const scale = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, idx) => low + idx * step);
  const days: number[] = [];
  for (let day = new Date(start).setHours(24, 0, 0, 0); day <= end; day += DAY) days.push(day);
  const everyDay = plotWidth / Math.max(1, days.length) >= 52 ? 1 : 2;

  const stretches = line.reduce<Array<typeof line>>((all, p) => {
    const last = all[all.length - 1];
    if (last && p.time - last[last.length - 1].time <= 3 * HOUR) last.push(p);
    else all.push([p]);
    return all;
  }, []);

  const near = <T extends { time: number }>(items: T[], time: number, within: number) => {
    const best = items.reduce<T | null>((found, p) => (!found || Math.abs(p.time - time) < Math.abs(found.time - time) ? p : found), null);
    return best && Math.abs(best.time - time) <= within ? best : null;
  };
  const moment = pointed === null ? null : near([...line, ...measured], pointed, 6 * HOUR)?.time ?? null;
  const pointedMeasured = moment === null ? null : near(measured, moment, HOUR / 2);
  const pointedExpected = moment === null ? null : near(line, moment, 1.5 * HOUR);

  const follow = (event: React.PointerEvent<SVGSVGElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left;
    setPointed(start + ((left - PAD.left) / plotWidth) * (end - start));
  };

  return (
    <figure className="soil-forecast__chart">
      <figcaption>
        <span><i style={{ background: COLORS.measured }} />ค่าที่วัดได้จริง</span>
        <span><i style={{ background: `repeating-linear-gradient(90deg, ${COLORS.expected} 0 5px, transparent 5px 8px)` }} />ค่าที่คาดไว้ล่วงหน้า 1 วัน แถบสีคือช่วงที่เป็นไปได้</span>
        {showLimit && <span><i style={{ background: COLORS.limit, height: 1 }} />เกณฑ์ให้น้ำ {limitText(limit)}</span>}
      </figcaption>
      <div ref={box} style={{ position: "relative", minHeight: bottom + PAD.bottom }}>
        {plotWidth > 0 && (
          <svg
            width={width}
            height={bottom + PAD.bottom}
            role="img"
            aria-label={`กราฟความชื้นดิน 7 วันล่าสุดของ ${sensor.display_name} เทียบกับค่าที่คาดไว้${expected ? ` ${expectedLabel} ${percent(expected.value)}` : ""}`}
            onPointerMove={follow}
            onPointerDown={follow}
            onPointerLeave={() => setPointed(null)}
          >
            {newest < end && <rect x={x(newest)} y={top} width={x(end) - x(newest)} height={PLOT_HEIGHT} fill="var(--canvas-muted)" />}
            {scale.map((value) => (
              <g key={value}>
                <line x1={PAD.left} x2={width - PAD.right} y1={y(value)} y2={y(value)} stroke="var(--line)" />
                <text x={PAD.left - 6} y={y(value) + 4} textAnchor="end">{Number(value.toFixed(1))}%</text>
              </g>
            ))}
            {days.filter((_, idx) => idx % everyDay === 0).map((day) => (
              <text key={day} x={x(day)} y={bottom + 18} textAnchor={x(day) > width - 40 ? "end" : "middle"}>
                {new Date(day).toLocaleDateString("th-TH", { day: "numeric", month: "short" })}
              </text>
            ))}
            {newest < end && plotWidth > 420 && (
              <text x={x(end) - 6} y={top + 14} textAnchor="end">24 ชั่วโมงข้างหน้า</text>
            )}
            {stretches.filter((s) => s.length > 1).map((s) => (
              <path
                key={s[0].time}
                d={`M ${s.map((p) => `${x(p.time).toFixed(1)} ${y(p.high).toFixed(1)}`).join(" L ")} L ${[...s].reverse().map((p) => `${x(p.time).toFixed(1)} ${y(p.low).toFixed(1)}`).join(" L ")} Z`}
                fill={COLORS.expected}
                fillOpacity="0.16"
              />
            ))}
            {showLimit && <line x1={PAD.left} x2={width - PAD.right} y1={y(limit)} y2={y(limit)} stroke={COLORS.limit} />}
            <path d={linePath(measured, HOUR, x, y)} fill="none" stroke={COLORS.measured} strokeWidth="2" strokeLinejoin="round" />
            <path d={linePath(line, 3 * HOUR, x, y)} fill="none" stroke={COLORS.expected} strokeWidth="2" strokeDasharray="5 3" strokeLinejoin="round" />
            {expected && (
              <g>
                <text x={width - PAD.right} y={PAD.top} textAnchor="end">{expectedLabel} <tspan fontWeight="700">{percent(expected.value)}</tspan></text>
                <line x1={x(Date.parse(expected.at))} x2={x(Date.parse(expected.at))} y1={PAD.top + 6} y2={y(expected.value)} stroke={COLORS.expected} />
                <circle cx={x(Date.parse(expected.at))} cy={y(expected.value)} r="4.5" fill={COLORS.expected} stroke="#fff" strokeWidth="2" />
              </g>
            )}
            {moment !== null && (
              <g pointerEvents="none">
                <line x1={x(moment)} x2={x(moment)} y1={top} y2={bottom} stroke="var(--ink-500)" />
                {pointedMeasured && <circle cx={x(pointedMeasured.time)} cy={y(pointedMeasured.value)} r="4.5" fill={COLORS.measured} stroke="#fff" strokeWidth="2" />}
                {pointedExpected && <circle cx={x(pointedExpected.time)} cy={y(pointedExpected.value)} r="4.5" fill={COLORS.expected} stroke="#fff" strokeWidth="2" />}
              </g>
            )}
          </svg>
        )}
        {moment !== null && (
          <div
            className="soil-forecast__tooltip"
            style={{ top, ...(x(moment) > width / 2 ? { right: width - x(moment) + 10 } : { left: x(moment) + 10 }) }}
          >
            <span>{new Date(moment).toLocaleString("th-TH", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span>
            {pointedMeasured && <span><i style={{ background: COLORS.measured }} />วัดได้ <strong>{percent(pointedMeasured.value)}</strong></span>}
            {pointedExpected && (
              <span><i style={{ background: COLORS.expected }} />คาดไว้ <strong>{percent(pointedExpected.value)}</strong> ({pointedExpected.low.toFixed(1)}-{percent(pointedExpected.high)})</span>
            )}
          </div>
        )}
      </div>
    </figure>
  );
}
