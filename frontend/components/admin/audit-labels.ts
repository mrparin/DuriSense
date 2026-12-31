import { SENSOR_TYPE_LABELS } from "@/components/farmer/device-labels";

export type Person = { id: string; full_name: string; email: string };

export type AuditEntry = {
  id: string;
  created_at: string;
  action: string;
  actor: Person | null;
  resource_type: string;
  resource_name: string | null;
  farm_name: string | null;
  person: Person | null;
  detail: Record<string, unknown> | null;
};

export const AUDIT_GROUPS: [string, string][] = [
  ["", "ทุกเรื่อง"],
  ["ACCOUNT", "บัญชีและการเข้าสู่ระบบ"],
  ["ADMIN", "งานของผู้ดูแลระบบ"],
  ["REGISTRY", "สวน แปลง และอุปกรณ์"],
  ["RELAY", "ปั๊ม วาล์ว และการให้น้ำ"],
  ["RESEARCH", "ข้อมูลเพื่องานวิจัย"],
  ["EXPORT", "การดาวน์โหลดรายงาน"],
];

const ACTIONS: Record<string, string> = {
  "admin.account_deleted": "ลบบัญชีตามที่สมาชิกขอ",
  "admin.device_decommissioned": "เลิกใช้อุปกรณ์แทนเจ้าของสวน",
  "admin.farm_archived": "ปิดสวน",
  "admin.farm_restored": "เปิดสวนกลับมาใช้",
  "admin.sign_in_method_removed": "ยกเลิกบัญชีที่สมาชิกใช้เข้าสู่ระบบ",
  "admin.user_approved": "เปิดใช้งานบัญชี",
  "admin.user_rejected": "ไม่อนุมัติบัญชี",
  "admin.user_roles_changed": "เปลี่ยนสิทธิ์ของสมาชิก",
  "admin.user_suspended": "ระงับบัญชี",
  "identity.data_copied": "ดาวน์โหลดข้อมูลส่วนตัวของตัวเอง",
  "identity.deletion_cancelled": "ยกเลิกคำขอลบบัญชี",
  "identity.deletion_requested": "ขอลบบัญชี",
  "identity.email_changed": "เปลี่ยนอีเมลที่ใช้เข้าสู่ระบบ",
  "identity.email_verified": "ยืนยันอีเมล",
  "identity.login": "เข้าสู่ระบบ",
  "identity.logout": "ออกจากระบบ",
  "identity.mfa_recovery_codes_rotated": "สร้างรหัสกู้คืนชุดใหม่",
  "identity.mfa_rotated": "ตั้งค่าแอปยืนยันตัวตนใหม่",
  "identity.password_reset": "ตั้งรหัสผ่านใหม่",
  "identity.profile_updated": "แก้ไขข้อมูลส่วนตัว",
  "identity.registered": "สมัครสมาชิก",
  "identity.sign_in_method_added": "ผูกบัญชีอื่นไว้เข้าสู่ระบบ",
  "identity.sign_in_method_removed": "ยกเลิกบัญชีที่ผูกไว้",
  "operations.relay_channel_renamed": "แก้ไขชื่อหรือรายละเอียดของช่องควบคุม",
  "operations.relay_command_issued": "สั่งเปิดหรือปิดอุปกรณ์",
  "operations.relay_schedule_created": "ตั้งเวลาเปิดปิด",
  "operations.relay_schedule_deleted": "ลบเวลาเปิดปิด",
  "operations.relay_schedule_updated": "แก้ไขเวลาเปิดปิด",
  "operations.watering_mode_changed": "เปลี่ยนผู้สั่งให้น้ำของแปลง",
  "registry.device_credential_revoked": "ยกเลิกรหัสเชื่อมต่อของสถานี",
  "registry.device_credential_rotated": "สร้างรหัสเชื่อมต่อของสถานี",
  "registry.device_decommissioned": "เลิกใช้อุปกรณ์",
  "registry.device_updated": "แก้ไขข้อมูลอุปกรณ์",
  "registry.farm_archived": "ปิดสวน",
  "registry.farm_created": "เพิ่มสวน",
  "registry.farm_membership_added": "เพิ่มสมาชิกในสวน",
  "registry.farm_membership_revoked": "นำสมาชิกออกจากสวน",
  "registry.farm_membership_role_changed": "เปลี่ยนหน้าที่ของสมาชิกในสวน",
  "registry.farm_updated": "แก้ไขข้อมูลสวน",
  "registry.plot_archived": "เลิกใช้แปลง",
  "registry.plot_created": "เพิ่มแปลง",
  "registry.plot_updated": "แก้ไขข้อมูลแปลง",
  "registry.sensor_assigned": "ติดตั้งเซนเซอร์วัดดิน",
  "registry.sensor_calibrated": "บันทึกการสอบเทียบเซนเซอร์",
  "registry.soil_sensor_created": "เพิ่มเซนเซอร์วัดดิน",
  "registry.weather_station_created": "เพิ่มสถานีตรวจอากาศ",
  "research.consent_given": "อนุญาตให้ใช้ข้อมูลเพื่องานวิจัย",
  "research.consent_withdrawn": "หยุดให้ใช้ข้อมูลเพื่องานวิจัย",
  "research.dataset_approved": "อนุมัติคำขอข้อมูลวิจัย",
  "research.dataset_cancelled": "ยกเลิกคำขอข้อมูลวิจัย",
  "research.dataset_downloaded": "ดาวน์โหลดข้อมูลวิจัย",
  "research.dataset_rejected": "ไม่อนุมัติคำขอข้อมูลวิจัย",
  "research.dataset_requested": "ขอใช้ข้อมูลเพื่องานวิจัย",
  "research.dataset_revoked": "ยกเลิกสิทธิ์ข้อมูลวิจัย",
  "research.researcher_added": "ให้สิทธิ์ผู้วิจัย",
  "research.researcher_removed": "นำสิทธิ์ผู้วิจัยออก",
  DIRECT_DATA_EXPORTED: "ดาวน์โหลดข้อมูลของสวน",
  REPORT_EXPORT_CREATED: "สร้างไฟล์รายงาน",
  REPORT_EXPORT_DOWNLOADED: "ดาวน์โหลดไฟล์รายงาน",
};

export const ACCOUNT_ROLES: Record<string, string> = { ADMIN: "ผู้ดูแลระบบ", FARMER: "ชาวสวน", RESEARCHER: "ผู้วิจัย" };
const FARM_ROLES: Record<string, string> = { OWNER: "เจ้าของสวน", MANAGER: "ผู้จัดการ", MEMBER: "สมาชิก", TECHNICIAN: "ช่างเทคนิค" };
const PROVIDERS: Record<string, string> = { google: "Google", line: "LINE", facebook: "Facebook", simulated: "บัญชีจำลอง" };
const METRICS: Record<string, string> = { soil_moisture: "ความชื้นดิน", soil_ec: "ค่า EC", soil_ph: "ค่า pH" };
const DATASETS: Record<string, string> = { TELEMETRY: "ค่าที่วัดได้", SUMMARY: "สรุปรายงาน", ACTIVITIES: "บันทึกกิจกรรม", ALERTS: "การแจ้งเตือน" };

export function actionLabel(action: string): string {
  return ACTIONS[action] ?? action;
}

const text = (value: unknown) => (typeof value === "string" || typeof value === "number" ? String(value) : "");

/** The parts of an entry that a person can use, in words. Ids and field names stay out. */
export function auditDetails(entry: AuditEntry): string[] {
  const detail = entry.detail ?? {};
  const lines: string[] = [];
  const add = (label: string, value: string) => { if (value) lines.push(label ? `${label}: ${value}` : value); };

  if (entry.action === "operations.relay_command_issued") {
    const seconds = Number(detail.duration_seconds);
    lines.push(detail.target_state === "ON" ? `สั่งเปิด${seconds ? ` ${Math.round(seconds / 60)} นาที` : ""}` : "สั่งปิด");
  }
  if (entry.action === "operations.watering_mode_changed") lines.push(detail.mode === "AUTO" ? "ให้ระบบสั่งปั๊ม" : "ให้คนสั่งเอง");
  if (detail.start_time) add("เวลา", `${text(detail.start_time)}-${text(detail.end_time)} น.`);
  if (detail.previous_name && detail.previous_name !== detail.display_name) add("ชื่อเดิม", text(detail.previous_name));
  if (detail.contact_mode === "NC") lines.push("ต่อสายแบบ NC");
  if (detail.from_role) add("หน้าที่", `${FARM_ROLES[text(detail.from_role)] ?? ""} → ${FARM_ROLES[text(detail.to_role)] ?? ""}`);
  else if (detail.role) add("หน้าที่", FARM_ROLES[text(detail.role)] ?? "");
  if (Array.isArray(detail.roles)) add("สิทธิ์", detail.roles.map((role) => ACCOUNT_ROLES[text(role)] ?? text(role)).join(", "));
  add("", SENSOR_TYPE_LABELS[text(detail.sensor_type)] ?? "");
  add("ใช้บัญชี", PROVIDERS[text(detail.method)] ?? "");
  add("ค่าที่สอบเทียบ", METRICS[text(detail.metric_key)] ?? "");
  add("ชื่อคำขอ", text(detail.title));
  add("ข้อมูล", DATASETS[text(detail.dataset_type)] ?? "");
  add("ไฟล์", text(detail.file_format));
  if (typeof detail.stopped_schedules === "number" && detail.stopped_schedules > 0) add("ปิดการสั่งให้น้ำที่ตั้งไว้", `${detail.stopped_schedules} รายการ`);
  if (typeof detail.closed_farms === "number" && detail.closed_farms > 0) add("ปิดสวนไปด้วย", `${detail.closed_farms} สวน`);
  add("เหตุผล", text(detail.reason) || text(detail.note));
  return lines;
}

export const LOGIN_REASONS: Record<string, string> = {
  SUCCESS: "เข้าสู่ระบบได้",
  INVALID_CREDENTIALS: "อีเมลหรือรหัสผ่านไม่ถูกต้อง",
  LOCKED: "ใส่รหัสผ่านผิดหลายครั้งจนถูกพักการเข้าใช้",
  MFA_INVALID: "ไม่มีรหัสจากแอปยืนยันตัวตน หรือรหัสไม่ถูกต้อง",
  PENDING_VERIFICATION: "บัญชียังไม่ได้ยืนยันอีเมล",
  REJECTED: "บัญชีไม่ได้รับอนุมัติ",
  SUSPENDED: "บัญชีถูกระงับ",
  ADMIN_SOCIAL: "ผู้ดูแลระบบพยายามเข้าด้วยบัญชีอื่น ระบบไม่อนุญาต",
};
