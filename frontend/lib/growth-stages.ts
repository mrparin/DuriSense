// In the order of the year. The amount of water of each stage is in backend/app/domains/telemetry/watering.py,
// and so are the names used in alerts.
export const GROWTH_STAGES = {
  BRANCH: "แตกใบและบำรุงต้น",
  FLOWER_INDUCTION: "กักโศก (งดน้ำก่อนออกดอก)",
  FIRST_WATERING: "ชักนำตาดอก (เริ่มให้น้ำหลังกักโศก)",
  FLOWERING: "ดอกกำลังพัฒนา",
  FRUIT_SET: "ดอกบานและติดผล",
  YOUNG_FRUIT: "ผลอ่อน",
  FRUIT_GROWTH: "ขยายผล",
  RIPENING: "ผลใกล้แก่",
} as const;

export type GrowthStage = keyof typeof GROWTH_STAGES;
