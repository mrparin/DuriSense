import {
  Cloud, CloudDrizzle, CloudFog, CloudLightning, CloudRain, CloudRainWind, CloudSun, Cloudy, type LucideIcon, Snowflake, Sun,
  ThermometerSnowflake, ThermometerSun,
} from "lucide-react";

/** What the API calls the weather of a day or an hour. */
export const SKIES: Record<string, { label: string; icon: LucideIcon; tone: "sun" | "cloud" | "rain" | "storm" }> = {
  CLEAR: { label: "แจ่มใส", icon: Sun, tone: "sun" },
  PARTLY_CLOUDY: { label: "มีเมฆบางส่วน", icon: CloudSun, tone: "sun" },
  MOSTLY_CLOUDY: { label: "เมฆเป็นส่วนมาก", icon: Cloud, tone: "cloud" },
  OVERCAST: { label: "มีเมฆมาก", icon: Cloudy, tone: "cloud" },
  FOG: { label: "มีหมอก", icon: CloudFog, tone: "cloud" },
  LIGHT_RAIN: { label: "ฝนเล็กน้อย", icon: CloudDrizzle, tone: "rain" },
  RAIN: { label: "ฝนปานกลาง", icon: CloudRain, tone: "rain" },
  HEAVY_RAIN: { label: "ฝนหนัก", icon: CloudRainWind, tone: "storm" },
  THUNDERSTORM: { label: "ฝนฟ้าคะนอง", icon: CloudLightning, tone: "storm" },
  VERY_COLD: { label: "หนาวจัด", icon: Snowflake, tone: "cloud" },
  COLD: { label: "หนาว", icon: ThermometerSnowflake, tone: "cloud" },
  COOL: { label: "อากาศเย็น", icon: ThermometerSnowflake, tone: "cloud" },
  VERY_HOT: { label: "ร้อนจัด", icon: ThermometerSun, tone: "sun" },
};

export const rainText = (mm: number) => `${mm >= 10 || Number.isInteger(mm) ? Math.round(mm) : mm.toFixed(1)}\u00a0มม.`;
