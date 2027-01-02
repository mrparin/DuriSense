import { BASE_PATH } from "./base-path";

export type ApiErrorBody = {
  code: string;
  message: string;
  field_errors?: Record<string, string[]> | null;
  request_id?: string;
};

// Pages show these messages as they are, but the API writes most of them in English.
const ERROR_MESSAGES: Record<string, string> = {
  ACCOUNT_LOCKED: "ใส่รหัสผ่านผิดหลายครั้ง กรุณารอสักครู่แล้วลองใหม่",
  ACCOUNT_PENDING_VERIFICATION: "บัญชีนี้ยังไม่ได้ยืนยันอีเมล กรุณากดลิงก์ในอีเมลก่อน",
  ACCOUNT_REJECTED: "บัญชีนี้ไม่ได้รับอนุมัติ กรุณาติดต่อผู้ดูแลระบบ",
  ACCOUNT_SUSPENDED: "บัญชีนี้ถูกระงับ กรุณาติดต่อผู้ดูแลระบบ",
  ACCOUNT_STATUS_CHANGED: "สถานะของบัญชีนี้เปลี่ยนไปแล้ว กรุณาโหลดหน้าใหม่",
  ACCOUNT_UNAVAILABLE: "บัญชีนี้ใช้งานไม่ได้ในขณะนี้ กรุณาติดต่อผู้ดูแลระบบ",
  ACTIVITY_NOT_FOUND: "ไม่พบบันทึกกิจกรรมนี้ อาจถูกลบไปแล้ว",
  ADMIN_DELETION_FORBIDDEN: "บัญชีผู้ดูแลระบบลบไม่ได้ ต้องให้ผู้ดูแลระบบคนอื่นนำสิทธิ์ผู้ดูแลออกก่อน",
  ADMIN_REQUIRED: "เฉพาะผู้ดูแลระบบเท่านั้นที่ทำรายการนี้ได้",
  ALERT_EVENT_NOT_FOUND: "ไม่พบการแจ้งเตือนนี้",
  ALERT_RULE_NOT_FOUND: "ไม่พบเงื่อนไขแจ้งเตือนนี้ อาจถูกลบไปแล้ว",
  ASSIGNMENT_INVALID: "เซนเซอร์และสถานีต้องยังใช้งานอยู่และอยู่ในสวนเดียวกัน",
  ASSIGNMENT_OVERLAP: "เวลาเริ่มติดตั้งต้องอยู่หลังการติดตั้งครั้งก่อน",
  AUTH_REQUIRED: "กรุณาเข้าสู่ระบบก่อน",
  AUTO_WATERING_CHANNEL_IN_USE: "ระบบใช้ช่องนี้ให้น้ำแปลงอื่นอยู่แล้ว กรุณาเลือกช่องอื่น",
  AUTO_WATERING_HAS_SCHEDULES: "ช่องนี้มีเวลาเปิดปิดที่ใช้อยู่ กรุณาพักหรือลบเวลานั้นก่อน ปั๊มจะได้ไม่เปิดซ้ำ",
  AUTO_WATERING_INCOMPLETE: "แปลงนี้ยังไม่มีเซนเซอร์วัดดิน หรือยังกรอกเกณฑ์ให้น้ำ หัวจ่ายน้ำ ความกว้างของพุ่มใบ และรอบให้น้ำไม่ครบ",
  AUTO_WATERING_NEEDS_NO: "ให้ระบบสั่งปั๊มได้เฉพาะช่องที่ต่อขั้ว NO เพราะขั้ว NC ทำให้ปั๊มทำงานตอนที่สั่งปิด",
  AUTO_WATERING_PUMP_UNCONFIRMED: "ช่องนี้ยังไม่ยืนยันว่าปิดแล้ว กรุณาตรวจปั๊มและปิดการแจ้งเตือนเรื่องนั้นก่อน",
  AUTO_WATERING_SIMULATED_ONLY: "ตอนนี้ให้ระบบสั่งปั๊มได้เฉพาะสวนที่ใช้ข้อมูลจำลอง เพราะยังไม่ได้ทดสอบกับบอร์ดรีเลย์จริง",
  CALIBRATION_INVALID: "บันทึกการสอบเทียบได้เฉพาะเซนเซอร์วัดดินที่ยังใช้งานอยู่",
  CREDENTIAL_NOT_FOUND: "สถานีนี้ไม่มีรหัสเชื่อมต่อที่ใช้อยู่แล้ว",
  CREDENTIAL_UNAVAILABLE: "สร้างรหัสเชื่อมต่อได้เฉพาะสถานีที่ยังใช้งานอยู่",
  CSRF_INVALID: "หน้านี้เปิดค้างไว้นานเกินไป กรุณาโหลดหน้าใหม่แล้วลองอีกครั้ง",
  DELETION_ALREADY_REQUESTED: "คุณส่งคำขอลบบัญชีไว้แล้ว",
  DELETION_FARM_IN_USE: "สวนของบัญชีนี้ยังมีสมาชิกคนอื่นใช้อยู่ ต้องนำสมาชิกออกจากสวนก่อน",
  DELETION_NOT_REQUESTED: "ไม่พบคำขอลบบัญชีนี้ อาจถูกยกเลิกไปแล้ว",
  DEVICE_ALREADY_DECOMMISSIONED: "อุปกรณ์นี้เลิกใช้ไปแล้ว",
  DEVICE_CODE_EXISTS: "รหัสอุปกรณ์นี้มีอยู่แล้ว กรุณาใช้รหัสอื่น",
  DEVICE_INACTIVE: "อุปกรณ์นี้เลิกใช้แล้ว จึงติดตั้งไม่ได้",
  DEVICE_NOT_FOUND: "ไม่พบอุปกรณ์นี้ หรือบัญชีของคุณไม่มีสิทธิ์ดู",
  ELIGIBLE_USER_NOT_FOUND: "ไม่พบอีเมลนี้ในองค์กรของคุณ หรือบัญชียังไม่เปิดใช้งาน",
  EXPORT_TOO_LARGE: "ข้อมูลมากเกินไปสำหรับหนึ่งไฟล์ กรุณาเลือกช่วงเวลาสั้นลง หรือเลือกเป็นค่าเฉลี่ย",
  FARM_ALREADY_ARCHIVED: "สวนนี้ปิดไปแล้ว",
  FARM_ARCHIVED: "สวนนี้เลิกใช้แล้ว จึงให้ใช้ข้อมูลเพื่องานวิจัยไม่ได้",
  FARM_MANAGER_REQUIRED: "เฉพาะเจ้าของสวนหรือผู้จัดการเท่านั้นที่ทำรายการนี้ได้",
  FARM_MEMBERSHIP_EXISTS: "ผู้ใช้นี้เป็นสมาชิกของสวนอยู่แล้ว",
  FARM_NAME_EXISTS: "มีสวนชื่อนี้อยู่แล้ว หรือเคยใช้กับสวนที่เลิกใช้ไป กรุณาใช้ชื่ออื่น",
  FARM_NOT_ARCHIVED: "สวนนี้เปิดใช้งานอยู่แล้ว",
  FARM_NOT_FOUND: "ไม่พบสวนนี้ หรือบัญชีของคุณไม่มีสิทธิ์ดู",
  FARM_OWNER_IMMUTABLE: "เปลี่ยนสิทธิ์ของเจ้าของสวนไม่ได้",
  FARM_OWNER_REQUIRED: "เฉพาะเจ้าของสวนเท่านั้นที่ทำรายการนี้ได้",
  FARM_ROLE_INVALID: "ไม่มีหน้าที่นี้ในระบบ กรุณาเลือกใหม่",
  INVALID_CREDENTIALS: "อีเมลหรือรหัสผ่านไม่ถูกต้อง",
  MEMBERSHIP_SELF_CHANGE_FORBIDDEN: "เปลี่ยนสิทธิ์ของตัวเองไม่ได้",
  ORIGIN_REJECTED: "ระบบไม่รับคำขอจากที่อยู่เว็บนี้ กรุณาเข้าใช้งานจากเว็บ DuriSense",
  OWNER_TRANSFER_REQUIRED: "เพิ่มเจ้าของสวนจากหน้านี้ไม่ได้",
  PASSWORD_INCORRECT: "รหัสผ่านไม่ถูกต้อง",
  PASSWORD_NOT_SET: "บัญชีนี้ยังไม่มีรหัสผ่าน กรุณาตั้งรหัสผ่านก่อน ที่หัวข้อวิธีเข้าสู่ระบบ",
  PLOT_NAME_EXISTS: "มีแปลงชื่อนี้อยู่แล้ว กรุณาใช้ชื่ออื่น",
  PLOT_NOT_FOUND: "ไม่พบแปลงนี้ในสวน",
  PUMP_STILL_RUNNING: "ยังมีปั๊มหรือวาล์วเปิดอยู่ กรุณาสั่งปิดก่อน",
  RATE_LIMITED: "ส่งคำขอถี่เกินไป กรุณารอสักครู่แล้วลองใหม่",
  REGISTRATION_UNAVAILABLE: "ใช้ข้อมูลนี้สมัครไม่ได้ ถ้าเคยสมัครแล้ว ให้เลือก “มีบัญชี DuriSense อยู่แล้ว”",
  SOCIAL_ADMIN_FORBIDDEN: "ผู้ดูแลระบบใช้บัญชีอื่นเข้าสู่ระบบไม่ได้ ต้องใช้รหัสผ่านกับรหัส 6 หลัก",
  SOCIAL_EXPIRED: "หมดเวลาแล้ว กรุณาเริ่มใหม่อีกครั้ง",
  SOCIAL_IN_USE: "ผูกไม่ได้ บัญชีนั้นใช้กับสมาชิกคนอื่นอยู่ หรือบัญชี DuriSense นี้ผูกกับผู้ให้บริการรายนี้ไว้แล้ว",
  SOCIAL_NOT_LINKED: "ไม่ได้ผูกบัญชีนี้ไว้แล้ว กรุณาโหลดหน้าใหม่",
  SOCIAL_UNAVAILABLE: "ตอนนี้ใช้วิธีนี้เข้าสู่ระบบไม่ได้",
  STATION_REQUIRED: "กำหนดจำนวนเซนเซอร์ได้เฉพาะสถานีตรวจอากาศ",
  STATION_SENSORS_FULL: "สถานีนี้มีเซนเซอร์วัดดินครบจำนวนที่รับได้แล้ว",
  STATION_SENSOR_LIMIT_TOO_LOW: "สถานีนี้มีเซนเซอร์วัดดินติดตั้งอยู่มากกว่าจำนวนที่กรอก",
  STATION_OFFLINE: "สถานีนี้ขาดการติดต่อ จึงยังสั่งเปิดไม่ได้ กรุณาตรวจไฟเลี้ยงและสัญญาณของสถานี",
  RELAY_CHANNEL_NOT_FOUND: "ไม่พบช่องควบคุมนี้ หรือบัญชีของคุณไม่มีสิทธิ์ดู",
  RELAY_NEVER_REPORTED: "กล่องควบคุมยังไม่เคยแจ้งสถานะ จึงยังสั่งเปิดไม่ได้ กรุณาตรวจไฟเลี้ยงและการเชื่อมต่อของกล่อง",
  RELAY_SCHEDULE_AUTO_WATERING: "ระบบใช้ช่องนี้ให้น้ำอยู่ กรุณาเปลี่ยนแปลงนั้นเป็น “คนสั่งเอง” ก่อนตั้งเวลา",
  RELAY_SCHEDULE_NOT_FOUND: "ไม่พบเวลาที่ตั้งไว้นี้ อาจถูกลบไปแล้ว",
  RELAY_SCHEDULE_OVERLAP: "ช่วงเวลานี้ซ้อนกับเวลาอื่นของช่องเดียวกัน กรุณาเปลี่ยนเวลา หรือพักเวลาเดิมไว้ก่อน",
  RESEARCHER_NOT_ELIGIBLE: "ไม่พบบัญชีที่ใช้อีเมลนี้ หรือบัญชียังไม่เปิดใช้งาน",
  RESEARCHER_REQUIRED: "เฉพาะผู้วิจัยเท่านั้นที่ทำรายการนี้ได้",
  RESEARCH_ACCESS_EXPIRED: "หมดเวลาที่อนุมัติไว้แล้ว กรุณาส่งคำขอใหม่หากยังต้องใช้ข้อมูล",
  RESEARCH_CONSENT_CHANGED: "มีเจ้าของสวนเพิ่งหยุดให้ใช้ข้อมูล กรุณากดดาวน์โหลดอีกครั้ง",
  RESEARCH_DATASET_NOT_FOUND: "ไม่พบคำขอนี้ อาจถูกยกเลิกไปแล้ว",
  RESEARCH_DATASET_STATE_INVALID: "คำขอนี้มีการตัดสินไปแล้ว กรุณาโหลดหน้าใหม่",
  RESEARCH_DATASET_TOO_LARGE: "ข้อมูลมากเกินไปสำหรับหนึ่งไฟล์ กรุณาขอใหม่โดยเลือกช่วงเวลาสั้นลง ข้อมูลน้อยลง หรือค่าเฉลี่ยที่หยาบขึ้น",
  RESEARCH_EXCEL_TOO_LARGE: "ข้อมูลมากเกินไปสำหรับไฟล์ Excel กรุณาดาวน์โหลดเป็นไฟล์ CSV แทน",
  RESEARCH_NOT_APPROVED: "คำขอนี้ยังไม่ได้รับอนุมัติ หรือถูกยกเลิกสิทธิ์แล้ว",
  RESEARCH_NO_DATA: "ยังไม่มีข้อมูลจากสวนที่อนุญาตในช่วงเวลานี้",
  RESEARCH_PERIOD_TOO_EARLY: "ช่วงเวลานี้อยู่ก่อนวันแรกที่ใช้ข้อมูลเพื่องานวิจัยได้",
  RESEARCH_SELF_APPROVAL_FORBIDDEN: "อนุมัติคำขอของตัวเองไม่ได้ ต้องให้ผู้ดูแลระบบคนอื่นอนุมัติ",
  RESEARCH_TERMS_CHANGED: "เงื่อนไขมีการเปลี่ยนแปลง กรุณาโหลดหน้าใหม่แล้วอ่านอีกครั้ง",
  RESOURCE_NOT_FOUND: "ไม่พบข้อมูลนี้ หรือบัญชีของคุณไม่มีสิทธิ์ดู",
  SENSOR_REQUIRED: "กรุณาเลือกเซนเซอร์วัดดิน",
  SERIES_TOO_LARGE: "ช่วงเวลานี้มีค่าที่วัดได้มากเกินกว่าจะแสดงทีละค่า กรุณาเลือกช่วงเวลาสั้นลง หรือเลือกดูเป็นค่าเฉลี่ย",
  SESSION_INVALID: "หมดเวลาการเข้าสู่ระบบ กรุณาเข้าสู่ระบบใหม่",
  TERMS_CHANGED: "เงื่อนไขการใช้งานมีการเปลี่ยนแปลง กรุณาโหลดหน้าใหม่แล้วอ่านอีกครั้ง",
  VALIDATION_ERROR: "ข้อมูลบางช่องไม่ถูกต้อง กรุณาตรวจสอบแล้วลองอีกครั้ง",
};

function errorText(body: ApiErrorBody): string {
  if (/[ก-๙]/.test(body.message ?? "")) return body.message;
  return ERROR_MESSAGES[body.code] ?? "ทำรายการไม่สำเร็จ กรุณาลองใหม่อีกครั้ง";
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: ApiErrorBody,
  ) {
    super(errorText(body));
    this.body = { ...body, message: this.message };
  }
}

/** Raised on window when a request shows that nobody is signed in any more. */
export const SIGNED_OUT_EVENT = "durisense:signed-out";
const SIGNED_OUT_CODES = ["AUTH_REQUIRED", "SESSION_INVALID"];

function toError(status: number, body: ApiErrorBody, path: string): ApiError {
  // Whoever signs out is on the way to the sign-in page already.
  if (status === 401 && SIGNED_OUT_CODES.includes(body.code) && path !== "/auth/logout") {
    window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  }
  return new ApiError(status, body);
}

function cookieValue(name: string): string | undefined {
  if (typeof document === "undefined") return undefined;
  return document.cookie
    .split("; ")
    .find((entry) => entry.startsWith(`${name}=`))
    ?.split("=")
    .slice(1)
    .join("=");
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = init.method?.toUpperCase() ?? "GET";
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = cookieValue("durisense_csrf");
    if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
  }
  const response = await fetch(`${BASE_PATH}/api/v1${path}`, {
    ...init,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });
  if (response.status === 204) {
    if (!response.ok) throw new ApiError(response.status, { code: "HTTP_ERROR", message: "Request failed" });
    return undefined as unknown as T;
  }
  const body = await response.json();
  if (!response.ok) throw toError(response.status, body as ApiErrorBody, path);
  return body as T;
}

export async function apiDownload(path: string, fallbackFilename: string): Promise<string> {
  const response = await fetch(`${BASE_PATH}/api/v1${path}`, {
    method: "GET",
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok) {
    let errBody: ApiErrorBody = { code: "EXPORT_FAILED", message: "ดาวน์โหลดไฟล์ไม่สำเร็จ" };
    try {
      errBody = (await response.json()) as ApiErrorBody;
    } catch {
      // keep fallback error body
    }
    throw toError(response.status, errBody, path);
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = disposition.match(/filename="([^"]+)"/i);
  const filename = match?.[1] || fallbackFilename;
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(objectUrl);
  return filename;
}
