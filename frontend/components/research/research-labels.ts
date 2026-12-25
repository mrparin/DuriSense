export type ResearchStatus = "PENDING" | "APPROVED" | "EXPIRED" | "REJECTED" | "REVOKED";

export type ResearchDataset = {
  id: string;
  title: string;
  purpose: string;
  metric_labels: string[];
  interval_bucket: string;
  start_date: string;
  end_date: string;
  status: ResearchStatus;
  created_at: string;
  decision_note: string | null;
  access_until: string | null;
  farm_count: number;
  small_group: boolean;
  download_count: number;
  last_downloaded_at: string | null;
};

export const STATUS_LABELS: Record<ResearchStatus, string> = {
  PENDING: "รออนุมัติ",
  APPROVED: "อนุมัติแล้ว",
  EXPIRED: "หมดอายุแล้ว",
  REJECTED: "ไม่อนุมัติ",
  REVOKED: "ถูกยกเลิกสิทธิ์",
};

export function statusClass(status: ResearchStatus): string {
  if (status === "APPROVED") return "registry-status registry-status--active";
  return status === "PENDING" ? "registry-status" : "registry-status registry-status--off";
}

export const INTERVAL_LABELS: Record<string, string> = {
  "15m": "ค่าเฉลี่ยทุก 15 นาที",
  "1h": "ค่าเฉลี่ยรายชั่วโมง",
  "1d": "ค่าเฉลี่ยรายวัน",
};
