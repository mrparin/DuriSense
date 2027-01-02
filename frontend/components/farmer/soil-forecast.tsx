"use client";

import { CheckCircle2, ChevronDown, CircleAlert, Clock3, Droplets, DropletOff, Flower2, Leaf, LoaderCircle, TriangleAlert, WifiOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { OwnerLink } from "./owner-link";
import { WateringNow } from "./watering-now";
import type { GrowthStage } from "@/lib/growth-stages";
import { firstMinutesText, type WateringPlan } from "@/lib/watering";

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
  watering: WateringPlan | null;
  watering_by_stage: Record<GrowthStage, WateringPlan>;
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
  sensors: SensorForecast[];
};

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
// The forecast changes once an hour, when the average of the next hour is there.
const RELOAD_MS = HOUR / 6;
const RETRY_MS = 30_000;

const AIR_LABELS: Record<AirPull, { name: string; meaning: string }> = {
  LOW: { name: "อากาศชื้น", meaning: "ใบเสียน้ำน้อย" },
  NORMAL: { name: "ปกติ", meaning: "ใบเสียน้ำตามปกติ" },
  HIGH: { name: "อากาศแห้ง", meaning: "ใบเสียน้ำเร็ว และอาจเริ่มหรี่ปากใบ" },
  VERY_HIGH: { name: "อากาศแห้งมาก", meaning: "ใบมักหรี่ปากใบเพื่อกันน้ำออก ต้นไม้จึงดูดน้ำไม่ได้มากขึ้นตามอากาศ" },
};

type Tone = "info" | "success" | "warning" | "danger";

const AIR_MEANS: Record<AirPull, string> = {
  LOW: "ใบเสียน้ำน้อย ให้น้ำตามเกณฑ์ความชื้นดินที่ตั้งไว้",
  NORMAL: "ใบเสียน้ำตามปกติ ให้น้ำตามเกณฑ์ความชื้นดินที่ตั้งไว้",
  HIGH: "ใบเสียน้ำเร็วและอาจเริ่มหรี่ปากใบ ระบบจึงเตือนให้น้ำเร็วขึ้น แต่ไม่ต้องเพิ่มน้ำต่อครั้ง",
  VERY_HIGH: "ใบมักหรี่ปากใบเพื่อกันน้ำออก ระบบจึงเตือนให้น้ำเร็วขึ้น แต่ไม่ต้องเพิ่มน้ำต่อครั้ง",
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
// An old time alone would look like one of today.
const formatMeasured = (at: string) => (formatDay(Date.parse(at)) === "วันนี้" ? formatTime(Date.parse(at)) : formatMoment(at));

/** Loaded by the page and not by the cards below: the badge of the soil moisture needs the limit of today as well. */
export function useSoilForecast(farmId: string, reloads: number) {
  const [data, setData] = useState<ForecastData | null>(null);
  const [failed, setFailed] = useState(false);

  const fetchForecast = useCallback(() => apiFetch<ForecastData>(`/farms/${farmId}/soil-moisture/forecast`), [farmId]);

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = () => fetchForecast()
      .then((result) => { if (active) { setData(result); setFailed(false); } return RELOAD_MS; })
      .catch(() => { if (active) setFailed(true); return RETRY_MS; })
      .then((wait) => { if (active) timer = setTimeout(load, wait); });
    load();
    return () => { active = false; clearTimeout(timer); };
  }, [farmId, fetchForecast, reloads]);

  return { shown: data?.farm_id === farmId ? data : null, failed, reload: () => fetchForecast().then(setData) };
}

type SoilSensor = { sensor_id: string; display_name: string; plot_id: string | null; plot_name: string | null; last_seen: string | null };

// What has to be done today comes first.
const RANKS: Partial<Record<Advice, number>> = {
  WATER_NOW: 0, FIRST_WATERING: 0, CHECK_SENSOR: 1, CHECK_READING: 1, WATER_BY_TOMORROW: 2, LOOK_AT_LEAVES: 2, LOOK_FOR_BUDS: 2, CHECK_TOMORROW: 3,
};
const NO_WATER_TODAY = new Set<Advice>(["WATER_BY_TOMORROW", "CHECK_TOMORROW", "NOT_YET", "SOIL_WET", "WITHHELD", "WAIT_FOR_BUDS"]);

const needsWater = ({ advice, rain }: SensorForecast) => advice === "FIRST_WATERING" || (advice === "WATER_NOW" && !rain?.can_wait);

function rankOf(sensor?: SensorForecast): number {
  if (!sensor?.advice) return 4;
  return sensor.advice === "WATER_NOW" && sensor.rain?.can_wait ? 2 : RANKS[sensor.advice] ?? 4;
}

function toneOf(sensor: SensorForecast): Tone {
  // Red is for soil that really is below the limit of the plot.
  if (sensor.advice === "WATER_NOW" && (sensor.advice_by_soil_alone !== "WATER_NOW" || sensor.rain?.can_wait)) return "warning";
  return sensor.advice ? ADVICE[sensor.advice].tone : "info";
}

function headingFor(advised: SensorForecast[], sensors: SoilSensor[], plotCount: number): string {
  const places = (items: Array<{ sensor_id: string; plot_id: string | null }>) => new Set(items.map((item) => item.plot_id ?? item.sensor_id)).size;
  const [all, thirsty] = [places(sensors), places(advised.filter(needsWater))];
  if (thirsty > 0) return all === 1 ? "วันนี้ควรให้น้ำ" : `วันนี้ ${thirsty} ใน ${all} แปลง${plotCount > all ? "ที่มีเซนเซอร์" : ""}ควรให้น้ำ`;
  const sure = advised.length === sensors.length && advised.every(({ advice }) => advice && NO_WATER_TODAY.has(advice));
  return sure ? "วันนี้ยังไม่ต้องให้น้ำ" : "การให้น้ำวันนี้";
}

/** Every plot with a soil sensor once: what to do today, its values and, folded away, the reasons. */
export function PlotsToday({ forecast: { shown, failed, reload }, sensors, plotCount, canChange, acidity, valuesOf }: {
  forecast: ReturnType<typeof useSoilForecast>;
  sensors: SoilSensor[];
  plotCount: number;
  canChange: boolean;
  acidity: Record<string, number>;
  valuesOf: (sensorId: string) => React.ReactNode;
}) {
  // A card that somebody opened, closed or saved in keeps its place and stays that way for the day, whatever the advice becomes.
  const [kept, setKept] = useState<Record<string, { day: string; open: boolean; rank: number }>>({});
  const today = new Date().toDateString();
  const keep = (id: string, open: boolean, rank: number) => setKept((all) => ({ ...all, [id]: { day: today, open, rank } }));

  const cards = sensors.map((sensor) => {
    const advised = shown?.sensors.find((item) => item.sensor_id === sensor.sensor_id);
    const tone = advised && toneOf(advised);
    const mine = kept[sensor.sensor_id]?.day === today ? kept[sensor.sensor_id] : undefined;
    return {
      sensor,
      advised,
      tone,
      rank: mine?.rank ?? rankOf(advised),
      open: mine?.open ?? (sensors.length === 1 || tone === "warning" || tone === "danger" || (!shown && failed)),
      shared: !sensor.plot_id || sensors.filter((other) => other.plot_id === sensor.plot_id).length > 1,
    };
  }).sort((a, b) => a.rank - b.rank);
  const advised = cards.flatMap((card) => card.advised ?? []);

  return (
    <section className="farm-block" aria-labelledby="plots-today-title">
      <h2 id="plots-today-title">{headingFor(advised, sensors, plotCount)}</h2>
      {sensors.length > 1 && <p className="farm-block__about">แปลงที่ต้องทำอะไรอยู่บนสุด แตะชื่อแปลงเพื่อเปิดหรือปิด</p>}
      {shown && failed && <p className="not-renewed" role="status">โหลดคำแนะนำใหม่ไม่สำเร็จ ที่เห็นเป็นของเดิม ระบบจะลองใหม่ให้เอง</p>}
      <div className="plot-days">
        {cards.map(({ sensor, advised, tone, rank, open, shared }) => {
          const id = sensor.sensor_id;
          const advice = advised?.advice ? ADVICE[advised.advice] : null;
          const [Icon, title] = advice
            ? [advice.icon, `${advice.title}${advised?.rain?.can_wait ? " แต่รอดูฝนก่อนได้" : ""}`]
            : advised ? [Clock3, "กำลังเก็บข้อมูล ยังพยากรณ์ไม่ได้"]
              : shown ? [Clock3, "ยังไม่มีคำแนะนำ"]
                : failed ? [CircleAlert, "โหลดคำแนะนำไม่สำเร็จ"] : [LoaderCircle, "กำลังคำนวณคำแนะนำ"];
          return (
            <details key={id} className={`plot-day plot-day--${tone ?? "unknown"}`} open={open}>
              <summary onClick={(event) => { event.preventDefault(); keep(id, !open, rank); }}>
                <Icon className={`plot-day__icon${Icon === LoaderCircle ? " is-spinning" : ""}`} aria-hidden="true" />
                <h3>
                  <span className="plot-day__name">
                    {sensor.plot_name ?? "ยังไม่ได้ระบุแปลง"}{shared && ` · ${sensor.display_name}`}
                    {sensor.last_seen && <small>วัดเมื่อ {formatMeasured(sensor.last_seen)}</small>}
                  </span>
                  <span className="plot-day__advice">{title}</span>
                </h3>
                <ChevronDown className="plot-day__turn" aria-hidden="true" />
              </summary>
              {advised
                ? <AdviceText sensor={advised} canChange={canChange} />
                : failed && !shown && <div className="plot-day__reason"><p>ระบบจะลองใหม่ให้เอง ค่าที่วัดได้ยังดูได้ด้านล่าง</p></div>}
              {advised?.plot_id && advised.watering && (
                <WateringNow
                  plot={{ ...advised, plot_id: advised.plot_id, watering: advised.watering }}
                  canChange={canChange}
                  onSaved={() => { keep(id, true, rank); return reload(); }}
                />
              )}
              <div className="value-cards">{valuesOf(id)}</div>
              {advised && (
                <details className="plot-day__why">
                  <summary>ทำไมจึงแนะนำแบบนี้ และกราฟคาดการณ์<ChevronDown className="plot-day__turn" aria-hidden="true" /></summary>
                  <Reasons sensor={advised} ph={acidity[id]} airHours={`${shown?.air_from_hour}:00-${shown?.air_until_hour}:00 น.`} />
                </details>
              )}
            </details>
          );
        })}
      </div>
    </section>
  );
}

const ADVICE: Record<Advice, { title: string; tone: Tone; icon: typeof Droplets }> = {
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

const litresText = (value: number) => `${Math.round(value).toLocaleString("th-TH")} ลิตร`;
const daysText = (days: number) => (days < 1 ? "ใช้ได้ไม่ถึง 1 วัน" : `พอใช้ราว ${days < 10 ? Number(days.toFixed(1)) : Math.round(days)} วัน`);

function WaterNeeds({ watering, stage }: { watering: WateringPlan; stage: GrowthStage | null }) {
  const { litres, minutes, lasts_days: days, needs_litres_a_day: needs, give_litres_a_day: give } = watering;
  return (
    <>
      {needs !== null && give !== null
        ? <>ต้นหนึ่งใช้ราว {litresText(needs)}ต่อวัน เผื่อน้ำสูญเสียเป็น {litresText(give)}{!stage && <> · <OwnerLink href="/farms" otherwise="ยังไม่ได้ระบุระยะของต้น">ระบุระยะของต้น</OwnerLink></>}</>
        : <OwnerLink href="/farms" otherwise="ยังไม่ได้กรอกความกว้างของพุ่มใบ">กรอกความกว้างของพุ่มใบ</OwnerLink>}
      <br />
      {litres !== null
        ? `เปิด ${minutes} นาทีได้ต้นละ ${litresText(litres)}${days !== null ? ` ${daysText(days)}` : ""}`
        : <OwnerLink href="/farms" otherwise="ยังไม่ได้กรอกสเปกหัวจ่ายน้ำและเวลาที่เปิด">กรอกสเปกหัวจ่ายน้ำและเวลาที่เปิด</OwnerLink>}
    </>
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
  const time = firstMinutesText(watering);
  return `ให้ครั้งเดียวราว ${watering.first_litres_low}-${watering.first_litres_high} ลิตรต่อต้น${time ? ` เปิดน้ำ${time}` : ""} แล้วงดน้ำต่ออีก 4-5 วัน ปริมาณนี้สำหรับต้นที่ให้ผลผลิตแล้ว ต้นเล็กให้น้อยลง`;
}

const BY_MOISTURE = new Set<Advice>(["WATER_NOW", "WATER_BY_TOMORROW", "CHECK_TOMORROW", "NOT_YET", "SOIL_WET"]);

// What the air changes in the advice; nothing when it changes nothing.
function airReasonFor(sensor: SensorForecast): string {
  const { advice, air } = sensor;
  if (!advice || !BY_MOISTURE.has(advice) || !air || sensor.water_below_today <= sensor.water_below) return "";
  if (advice === "SOIL_WET") return "แม้อากาศแห้งก็ไม่ควรเติมน้ำ เพราะรากต้องการอากาศในดินด้วย";
  return advice === sensor.advice_by_soil_alone ? "" : "ถ้าดูความชื้นดินอย่างเดียว ยังไม่ถึงขั้นนี้";
}

function daysSince(at: string): number {
  const midnight = (time: number) => new Date(time).setHours(0, 0, 0, 0);
  return Math.round((midnight(Date.now()) - midnight(Date.parse(at))) / DAY);
}

// Without the moisture itself: it stands right below, with the limit of today.
function reasonFor(sensor: SensorForecast): string {
  const { advice, expected } = sensor;
  const then = expected ? formatMoment(expected.at) : "";
  switch (advice) {
    case "WATER_NOW": return sensor.advice_by_soil_alone === "WATER_NOW" ? "ดินแห้งกว่าเกณฑ์แล้ว" : "ดินแห้งกว่าเกณฑ์ของวันนี้ ซึ่งสูงขึ้นเพราะอากาศแห้ง";
    case "WATER_BY_TOMORROW": return `${then} คาดว่าดินจะแห้งกว่าเกณฑ์`;
    case "CHECK_TOMORROW": return `${then} คาดว่ายังไม่แห้งกว่าเกณฑ์ แต่อาจลดลงถึง ${percent(expected?.low ?? 0)} ควรดูอีกครั้งก่อนตัดสินใจ`;
    case "NOT_YET": return `ดินยังชื้นกว่าเกณฑ์ และคาดว่า${then} ก็ยังไม่แห้งกว่าเกณฑ์`;
    case "SOIL_WET": return "ดินเพิ่งเปียก ค่าจะขึ้นลงเร็ว ระบบจะคาดเป็นตัวเลขเมื่อลดลงถึง 60%";
    case "WAIT_FOR_BUDS":
    case "LOOK_FOR_BUDS": return sensor.stage_days_from ? `ให้น้ำครั้งแรกเมื่อ${formatMoment(sensor.stage_days_from)}` : "";
    case "CHECK_READING": return "ค่าเปลี่ยนเร็วเกินกว่าที่ดินจะแห้งได้ หรือไม่ขยับเลยมา 2 วัน ตรวจว่าหัววัดยังฝังแน่นในดินและสายไม่หลุด";
    case "CHECK_SENSOR": return `ค่าล่าสุดวัดได้${sensor.measured_at ? ` ${formatMoment(sensor.measured_at)}` : "นานแล้ว"} ตรวจไฟเลี้ยงและสัญญาณของสถานีก่อนตัดสินใจเรื่องน้ำ`;
    case null: {
      const [measured, needed] = [Math.floor(sensor.hours_measured / 24), sensor.hours_needed / 24];
      return measured < needed
        ? `วัดได้แล้ว ${measured} วัน ต้องมีอย่างน้อย ${needed} วัน เพื่อให้ระบบรู้ว่าดินตรงนี้แห้งเร็วแค่ไหน`
        : "มีข้อมูลนานพอแล้ว แต่ยังมีวันที่ไม่มีฝนน้อยเกินไป ระบบจึงยังไม่รู้ว่าดินตรงนี้แห้งเร็วแค่ไหน";
    }
    default: return "";
  }
}

function StageAdvice({ sensor, canChange }: { sensor: SensorForecast; canChange: boolean }) {
  const { advice, stage_days_from: from } = sensor;
  const change = canChange ? "เปลี่ยนระยะของต้นด้านล่าง" : "เจ้าของสวนเปลี่ยนระยะของต้น";
  const days = from ? daysSince(from) : null;
  switch (advice) {
    case "WITHHELD": return <p>{days !== null && (days > 0 ? `กักโศกมา ${days} วันแล้ว ` : "เริ่มนับวันนี้ ")}ปกติงดน้ำ 10-14 วัน ถ้าดินเปียก ระบบจะเริ่มนับใหม่ เมื่อครบ 10 วันจะเตือนให้ดูใบ</p>;
    case "LOOK_AT_LEAVES": return <p>{days !== null && `กักโศกมา ${days} วันแล้ว `}ดูใบที่ปลายกิ่งช่วง 10:00 และ 14:30 น. ถ้าใบตกแล้ว ให้{change}เป็น “ชักนำตาดอก” ถ้าปล่อยให้แห้งนานเกินไป ต้นอาจโทรมและออกดอกน้อยลง</p>;
    case "FIRST_WATERING": return <p>{firstWateringText(sensor.watering)} ถ้าให้แล้วแต่ดินที่หัววัดไม่เปียก ระบบจะยังขึ้นข้อความนี้อยู่ ไม่ต้องให้ซ้ำ</p>;
    case "WAIT_FOR_BUDS": return <p>งดน้ำต่อให้ครบ 4-5 วัน แล้วดูใต้ท้องกิ่งว่ามีตาดอกหรือไม่</p>;
    case "LOOK_FOR_BUDS": return <p>ถ้ามีตาดอก ให้น้ำทีละน้อยแต่สม่ำเสมอ แล้ว{change}เป็น “ดอกกำลังพัฒนา” ถ้ายังไม่มี ให้เปลี่ยนกลับเป็น “กักโศก”</p>;
    default: return null;
  }
}

// Water is then given by the stage and not by the limit.
const byStage = ({ growth_stage: stage }: SensorForecast) => stage === "FLOWER_INDUCTION" || stage === "FIRST_WATERING";

function AdviceText({ sensor, canChange }: { sensor: SensorForecast; canChange: boolean }) {
  const { advice } = sensor;
  const reason = reasonFor(sensor);
  const handed = sensor.auto_watering && advice === "WATER_NOW";
  return (
    <div className="plot-day__reason">
      {reason && <p>{reason}</p>}
      <StageAdvice sensor={sensor} canChange={canChange} />
      {byStage(sensor) && sensor.pump_schedules_on > 0 && (
        <p><strong>แปลงนี้ยังเปิดใช้เวลาปั๊มอยู่ {sensor.pump_schedules_on} รายการ</strong> ปั๊มจะเปิดเองตามเวลา ถ้าเป็นปั๊มให้น้ำ <OwnerLink href="/relays" otherwise="เจ้าของสวนควรปิดเวลานั้นก่อน">ปิดเวลานั้นก่อน</OwnerLink></p>
      )}
      {handed
        ? <p>แปลงนี้ให้ระบบสั่งปั๊มเอง <OwnerLink href="/relays">ดูว่าให้น้ำแล้วหรือยัง</OwnerLink></p>
        : (advice === "WATER_NOW" || advice === "FIRST_WATERING") && <p>ตรวจดินจริงก่อนเปิดน้ำ ระบบไม่ได้สั่งปั๊มให้</p>}
      {sensor.rain && <p>{sensor.rain.message}</p>}
      {sensor.confidence === "LOW" && <p>ที่ผ่านมาพยากรณ์ของเซนเซอร์ตัวนี้ยังไม่แม่น ควรตรวจดินจริงประกอบ</p>}
    </div>
  );
}

function Reasons({ sensor, ph, airHours }: { sensor: SensorForecast; ph?: number; airHours: string }) {
  const { air, expected, track_record: record, watering } = sensor;
  const staged = byStage(sensor);
  const raised = sensor.water_below_today > sensor.water_below;
  const tip = sensor.growth_stage && STAGE_TIPS[sensor.growth_stage];
  const soil = ph === undefined ? null : acidityLevel(ph);
  return (
    <div className="plot-day__reasons">
      <dl>
        <dt>อากาศกลางวัน</dt>
        <dd>
          {air ? (
            <>
              <strong>{AIR_LABELS[air.level].name}</strong> VPD เฉลี่ยช่วง {airHours} {air.vpd_kpa.toFixed(2)} kPa{" "}
              {staged || sensor.advice === "CHECK_READING" ? AIR_LABELS[air.level].meaning : AIR_MEANS[air.level]} {airReasonFor(sensor)}
              {air.level === "VERY_HIGH" && !staged && <><br />{MIST_ADVICE}</>}
            </>
          ) : `ใน 24 ชั่วโมงล่าสุดมีค่าช่วง ${airHours} ไม่พอ คำแนะนำนี้จึงดูจากความชื้นดินอย่างเดียว`}
        </dd>
        <dt>เกณฑ์ให้น้ำ</dt>
        <dd>
          ต่ำกว่า {limitText(sensor.water_below_today)}
          {raised && ` ปรับจาก ${limitText(sensor.water_below)} เพราะ${AIR_LABELS[sensor.air?.level ?? "HIGH"].name}`}
          {staged && " ยังไม่ใช้ในระยะนี้"} · {sensor.water_below_is_default ? "ค่าเริ่มต้นของระบบ " : "ตั้งไว้สำหรับแปลงนี้ "}
          <OwnerLink href="/farms">{sensor.water_below_is_default ? "ตั้งให้ตรงกับแปลง" : "เปลี่ยน"}</OwnerLink>
        </dd>
        {watering && !staged && <><dt>น้ำที่ต้นต้องการ</dt><dd><WaterNeeds watering={watering} stage={sensor.growth_stage} /></dd></>}
        {tip && <><dt>การให้น้ำในระยะนี้</dt><dd>{tip} (คำแนะนำของกรมวิชาการเกษตร)</dd></>}
        {soil && soil.tone !== "success" && <><dt>ค่า pH</dt><dd><strong>{soil.name}</strong> {soil.meaning}</dd></>}
        {expected && (
          <>
            <dt>{formatMoment(expected.at)}</dt>
            <dd>
              ถ้าไม่มีฝนและไม่ให้น้ำ ความชื้นดินจะอยู่ราว {percent(expected.value)} (ช่วง {expected.low.toFixed(1)}-{percent(expected.high)})
              {sensor.confidence && ` ความมั่นใจ${CONFIDENCE_LABELS[sensor.confidence]}`}
            </dd>
          </>
        )}
        {record && (
          <>
            <dt>ที่ผ่านมาแม่นแค่ไหน</dt>
            <dd>
              ใน {record.days} วันล่าสุด เทียบค่าที่คาดกับค่าที่วัดได้จริง {record.checked} ครั้ง
              คลาดเคลื่อนเฉลี่ย {record.mean_error.toFixed(2)} จุด (ถ้าเดาว่าค่าไม่เปลี่ยนเลย จะคลาดเคลื่อน {record.unchanged_error.toFixed(2)} จุด)
              และค่าจริงอยู่ในช่วงที่คาดไว้ {record.in_range} ครั้ง
              {record.wetted > 0 && ` อีก ${record.wetted} ครั้งไม่ได้นำมานับ เพราะดินเปียกจากฝนหรือการให้น้ำ`}
            </dd>
          </>
        )}
      </dl>
      {sensor.expected_line.length > 1 && <ForecastChart sensor={sensor} />}
      <p>ระบบดูความชื้นดินเป็นหลัก ระดับของ VPD บอกว่าอากาศแห้งแค่ไหน ยังไม่พบงานวิจัยที่ยืนยันว่าทุเรียนเริ่มเครียดที่ VPD เท่าไร</p>
    </div>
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
