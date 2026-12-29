export const DEVICE_STATUS_LABELS: Record<string, string> = {
  ONLINE: "ทำงานปกติ",
  DEGRADED: "ควรตรวจสอบ",
  OFFLINE: "ขาดการติดต่อ",
  NEVER_SEEN: "ยังไม่เคยส่งข้อมูล",
};

// Grey for a device that never sent anything: it is new, not broken.
const DEVICE_STATUS_COLORS: Record<string, { background: string; color: string; border: string; dot: string }> = {
  ONLINE: { background: "#dcfce7", color: "#166534", border: "#86efac", dot: "#16a34a" },
  DEGRADED: { background: "#fef3c7", color: "#92400e", border: "#fde68a", dot: "#d97706" },
  OFFLINE: { background: "#fee2e2", color: "#991b1b", border: "#fca5a5", dot: "#dc2626" },
  NEVER_SEEN: { background: "#f1f5f9", color: "#475569", border: "#cbd5e1", dot: "#94a3b8" },
};

export const statusColors = (status: string) => DEVICE_STATUS_COLORS[status] ?? DEVICE_STATUS_COLORS.OFFLINE;

export const SENSOR_TYPE_LABELS: Record<string, string> = {
  SOIL_TH: "วัดอุณหภูมิและความชื้น",
  SOIL_7_IN_1: "วัด 7 ค่า รวมธาตุอาหาร N P K",
};
