# Phase 2A Delivery: Alert Rules Engine & Intelligent Notifications

**วันที่ส่งมอบ**: 10 ตุลาคม 2026  
**โครงการ**: DuriSense Portal  
**สถานะ**: ส่งมอบเสร็จสมบูรณ์ 100% (Passed Alembic Migrations, Pytest & Frontend Lint/Typecheck 0 Errors)

---

## 1. ขอบเขตการส่งมอบ (Scope Delivered)

Phase 2A มุ่งเน้นการพัฒนาระบบตรวจจับความผิดปกติของเซนเซอร์ภาคสนาม (Alert Rules Engine) และการแจ้งเตือนอัจฉริยะ (Intelligent Notifications) ตามข้อกำหนดใน `prompt.md` (หัวข้อ 4.6)

### 1.1 Database & Domain Models (`backend/app/domains/alerts/`)
- **SQLAlchemy Models**:
  - `AlertRule`: กฎการแจ้งเตือน (ความชื้นดิน, อุณหภูมิ, ความเค็ม EC, กรดด่าง pH, ออฟไลน์, รองรับ `duration_seconds` และ `hysteresis` กันค่าแกว่ง)
  - `AlertEvent`: บันทึกเหตุการณ์แจ้งเตือน พร้อมวงจรชีวิต `OPEN` ➔ `ACKNOWLEDGED` ➔ `RESOLVED` และบันทึกผู้รับทราบพร้อมหมายเหตุ
  - `NotificationPreference`: การตั้งค่ารับแจ้งเตือนรายบุคคล (In-App, Email, ระดับความรุนแรงขั้นต่ำ, และ Quiet Hours)
- **Alembic Migration**: `20260824_11_alerts_and_notifications.py` สร้าง ENUM (`alertseverity`, `alertstate`) และตารางลง PostgreSQL เรียบร้อยแล้ว (Head)

### 1.2 Backend API Routes (`backend/app/api/alerts.py`)
- `GET /api/v1/farms/{farm_id}/alerts/rules`: ดึงรายการกฎแจ้งเตือนของสวน
- `POST /api/v1/farms/{farm_id}/alerts/rules`: สร้างกฎแจ้งเตือนใหม่
- `PUT /api/v1/farms/{farm_id}/alerts/rules/{rule_id}`: อัปเดตกฎ / สลับสถานะเปิด-ปิด
- `DELETE /api/v1/farms/{farm_id}/alerts/rules/{rule_id}`: ลบกฎแจ้งเตือน
- `GET /api/v1/farms/{farm_id}/alerts/events`: ดึงประวัติเหตุการณ์แจ้งเตือน (กรองตามสถานะ OPEN, ACKNOWLEDGED, RESOLVED)
- `POST /api/v1/farms/{farm_id}/alerts/events/{event_id}/acknowledge`: กดรับทราบเหตุการณ์พร้อมบันทึกหมายเหตุหน้างาน
- `POST /api/v1/farms/{farm_id}/alerts/events/{event_id}/resolve`: กดปิดเหตุการณ์เป็นแก้ไขแล้ว
- `GET /api/v1/farms/{farm_id}/alerts/summary`: ดึงสรุปตัวเลข KPI (Open, Critical, Acknowledged, Active Rules)
- `GET /api/v1/notifications/inbox`: ดึงรายการแจ้งเตือนด่วนสำหรับ Notification Bell
- `GET /api/v1/notifications/preferences`: ดึงการตั้งค่าการแจ้งเตือนของผู้ใช้
- `PUT /api/v1/notifications/preferences`: อัปเดตการตั้งค่าการแจ้งเตือน

### 1.3 Rule Evaluation Engine (`backend/app/domains/alerts/service.py`)
- รองรับการประเมินค่าเซนเซอร์ตามเงื่อนไข: `LESS_THAN`, `GREATER_THAN`, `OUT_OF_RANGE`, `OFFLINE_TIMEOUT`
- มีระบบ **Hysteresis / Deadband**: ป้องกันการแจ้งเตือนติดๆ ดับๆ (Flapping) โดยต้องให้ค่าฟื้นตัวพ้นระยะ Deadband ก่อนจะ Auto-Resolve เหตุการณ์

- **ปรับปรุง 25 ธันวาคม 2026** — เดิม engine มีโค้ดแต่ไม่ถูกเรียกใช้ จึงไม่มีแจ้งเตือนจากค่าเซนเซอร์จริง ปัจจุบัน:
  - `mqtt-ingestor` เรียก `evaluate_readings` หลังบันทึก telemetry ทุกข้อความ และตรวจ `OFFLINE_TIMEOUT` ทุก 30 วินาทีตาม `duration_seconds` ของแต่ละกฎ
  - ตั้งแต่ 2 มกราคม 2027 สวนใหม่ทุกสวนเริ่มต้นพร้อมกฎ `OFFLINE_TIMEOUT` 30 นาที แจ้งทั้งกระดิ่งและอีเมล (`backend/app/domains/alerts/defaults.py`)
  - `duration_seconds` ทำงานจริง: ค่าต้องผิดปกติต่อเนื่องครบเวลา จึงไม่แจ้งจากค่า spike ครั้งเดียว
  - เหตุการณ์แยกตามกฎและอุปกรณ์ต้นทาง (`alert_events.source_device_id`, migration `20260826_13`) แปลงที่ปกติจึงไม่ปิดแจ้งเตือนของแปลงที่ผิดปกติ
  - ข้ามค่าที่คุณภาพไม่น่าเชื่อถือ (`out_of_bounds`, `error`, `missing`, `suspect`) และข้อความที่มาช้ากว่าค่าล่าสุด
  - API ปฏิเสธกฎที่ไม่มีเกณฑ์ตรงกับเงื่อนไข เช่น `GREATER_THAN` ที่ไม่ระบุ `threshold_max`

### 1.4 Frontend UI Components & Farmer Shell Integration
- **Alerts Operations Manager (`/alerts`)**:
  - การ์ดสรุป KPI ด้านบน (🚨 เหตุการณ์เปิดอยู่, ⚠️ วิกฤต, 👀 รับทราบแล้ว, 📻 กฎที่ทำงานอยู่)
  - แท็บ 1: **บันทึกเหตุการณ์แจ้งเตือน**: ฟิลเตอร์ตามสถานะ, ปุ่มกดรับทราบ (Acknowledge Modal), ปุ่มกดแก้ไขแล้ว (Resolve Modal)
  - แท็บ 2: **จัดการกฎการแจ้งเตือน**: ดูรายการกฎ, สวิตช์เปิด-ปิด, ปุ่มและ Modal สร้างกฎใหม่, ปุ่มลบกฎ
  - แท็บ 3: **ตั้งค่าช่องทางแจ้งเตือน**: เปิด-ปิด In-App / Email, กำหนดระดับความรุนแรงขั้นต่ำ, กำหนดช่วงเวลาห้ามรบกวน (Quiet Hours)
- **Header Notification Bell (`farmer-shell.tsx`)**:
  - ไอคอนกระดิ่ง 🔔 พร้อม Badge ตัวเลขสีแดงบอกจำนวนเหตุการณ์ `OPEN`
  - Dropdown Drawer เปิดดูแจ้งเตือน 5 รายการล่าสุดได้ทันทีจากทุกหน้าจอ
  - เมนูนำทางด้านข้างเพิ่ม **"การแจ้งเตือน (/alerts)"**

---

## 2. การทดสอบและการตรวจสอบคุณภาพ (Verification & Testing)

1. **Alembic Migration**: `docker compose exec -T api alembic upgrade head` ผ่านสมบูรณ์ (`20260824_11` applied)
2. **Backend Unit Tests (`backend/tests/test_alerts.py`)**: ผ่าน 100% (ทดสอบ Schema, Enum, Threshold, Hysteresis, Auto-Resolve)
3. **Frontend ESLint & Typecheck**:
   - `npm run lint`: `0 errors, 0 warnings`
   - `npm run typecheck`: `0 errors, 0 warnings`

---

## 3. แก้แท็บ "ตั้งค่าการแจ้งเตือน" (28 ธันวาคม 2026)

เดิมแท็บนี้ว่างเปล่าสำหรับทุกคน เพราะ API ใช้ `user.tenant_id` ซึ่งไม่มีใน `User` จึงตอบ HTTP 500

- เปิดและบันทึกได้แล้ว รวมถึงบัญชีที่ไม่ได้อยู่ในองค์กรใด เช่น ผู้ดูแลระบบ (migration `20261228_19` ให้ `notification_preferences.tenant_id` ว่างได้)
- การเปิดดูไม่สร้างแถวในฐานข้อมูล ผู้ใช้ที่ยังไม่เคยบันทึกจะเห็นค่าเริ่มต้น
- ลบช่วงเวลาที่ไม่ต้องการให้รบกวนได้ เดิม API ไม่บันทึกเมื่อล้างเวลา
- API ไม่รับเวลาที่ไม่ใช่ `HH:MM`
- ถ้าโหลดการตั้งค่าไม่สำเร็จ หน้าเว็บบอกและมีปุ่ม "ลองใหม่"
- ทดสอบใน `test_notification_settings_are_saved` (`backend/tests/test_alerts.py`)

การส่งอีเมลและการกรองตามค่าที่ตั้งไว้ ทำแล้วในข้อ 4

---

## 4. ส่งอีเมลแจ้งเตือน และใช้ค่าที่ผู้ใช้ตั้งไว้จริง (29 ธันวาคม 2026)

### 4.1 ใครได้รับ

- สมาชิกที่ยังใช้งานอยู่ของสวนนั้น
- เงื่อนไขที่เลือก "แจ้งทางอีเมลด้วย" และเรื่องที่ระบบแจ้งเองซึ่งส่งเสมอ: ปั๊มที่เปิดตามเวลาไม่สำเร็จหรือไม่ยืนยันว่าปิดแล้ว [การแจ้งเตือนให้น้ำ](../phase-3/03-phase-3b-soil-moisture-forecast.md) และแบตเตอรี่อ่อน (ข้อ 5)
- ระดับต้องไม่ต่ำกว่าที่ผู้รับตั้งไว้ และผู้รับไม่ได้ปิดอีเมล

### 4.2 ส่งเมื่อไร

- เรื่องที่เกิดใกล้กันรวมเป็นอีเมลฉบับเดียวต่อคน แต่ละเรื่องส่งครั้งเดียว
- ในช่วงเวลาห้ามรบกวน (ตามเขตเวลาของผู้ใช้) อีเมลจะรอจนพ้นช่วงนั้น ส่วนกระดิ่งยังขึ้นตามปกติ
- เรื่องที่เก่ากว่า 24 ชั่วโมงไม่ส่งย้อนหลัง และไม่ส่งอีเมลเมื่อเรื่องกลับมาปกติ
- กระดิ่งแสดงเฉพาะระดับที่ผู้ใช้เลือก และไม่แสดงถ้าปิดการแจ้งเตือนในเว็บ

### 4.3 แก้ไปพร้อมกัน

- อีเมลแจ้งว่าบัญชีเปิดใช้งานแล้ว บัญชีไม่ผ่าน สถานะการสมัคร และเปลี่ยนรหัสผ่าน ไม่เคยถูกส่งเลย เพราะโค้ดสร้างข้อความผิดพลาดทุกครั้ง
- ตัวส่งอีเมลหยุดถาวรเมื่อฐานข้อมูลขัดข้องครั้งเดียว ตอนนี้ลองใหม่เองในรอบถัดไป
- อีเมลที่ส่งไม่ได้นานเกิน 3 วันจะไม่ส่งอีก มิฉะนั้นอีเมลที่ค้างมาตั้งแต่เดือนสิงหาคมจะถูกส่งออกไปทันทีที่แก้ข้อแรก

### 4.4 ข้อควรรู้

- อีเมลส่งผ่านบัญชีที่ตั้งใน `.env` (`DURISENSE_SMTP_*`) ถ้าเป็นบัญชีจริง สมาชิกของสวนจะได้รับอีเมลจริง **แม้ข้อมูลจะมาจาก simulator**
  ถ้าต้องการทดสอบโดยไม่ส่งออกไป ให้ใช้ค่าใน `.env.example` ซึ่งส่งเข้า Mailpit ในเครื่อง
- ก่อนส่งรหัสผ่านและอีเมล ระบบตรวจว่าใบรับรองของ server อีเมลออกโดยผู้ออกที่เชื่อถือได้และชื่อตรงกับ `DURISENSE_SMTP_HOST`
  ถ้าไม่ผ่านจะไม่ส่งอะไรออกไป เก็บเหตุผลไว้ใน `email_outbox.last_error` แล้วลองใหม่เองไม่เกิน 3 วัน (ตั้งแต่ 2 มกราคม 2027)
  ต้องใส่ชื่อของ server ไม่ใช่หมายเลข IP และ server อีเมลภายในที่เซ็นใบรับรองเองจะใช้ไม่ได้
- ไม่มี LINE และ SMS โดย SMS พักไว้เพราะมีค่าใช้จ่าย

### 4.5 โค้ดและการตรวจสอบ

- `backend/app/domains/alerts/emails.py`, `backend/app/services/email_delivery.py`, migration `20261229_21`
- `backend/tests/test_alert_emails.py` 8 ข้อ
- ทดสอบครบวงจรในระบบแยก: สถานีจำลองส่งค่า, เงื่อนไขทำงาน, อีเมลถึง Mailpit ใน 10.7 วินาที หนึ่งฉบับ และเงื่อนไขที่ไม่ได้เลือกอีเมลไม่ถูกส่ง

---

## 5. เตือนเมื่อแบตเตอรี่ของสถานีอ่อน (30 ธันวาคม 2026)

ระบบเฝ้าทุกสถานีที่รายงานแบตเตอรี่ ผู้ใช้ไม่ต้องตั้งเงื่อนไข

| เรื่อง | เกณฑ์ |
| --- | --- |
| เริ่มเตือน | `battery_pct` ต่ำกว่า 20 หรือ `battery_ok` เป็น `false` |
| ปิดเอง | `battery_pct` ตั้งแต่ 25 ขึ้นไป หรือ `battery_ok` เป็น `true` |
| ความรุนแรง | ควรระวัง (`WARNING`) ส่งทั้งกระดิ่งและอีเมล |

- แต่ละสถานีมีเรื่องที่ยังไม่ปิดได้ครั้งละหนึ่งเรื่อง
- ถ้าคนกดปิดเรื่องแล้ว ระบบไม่เตือนซ้ำจนกว่าแบตเตอรี่จะกลับมาปกติก่อน
- รายงานที่ส่งย้อนหลังไม่ทำให้เตือนหรือปิดเรื่อง
- สถานีที่ไม่ได้รายงานแบตเตอรี่จะไม่มีการเตือน สถานีที่ส่งผ่าน Node-RED ต้องใช้[โค้ดรุ่นใหม่](../../services/node-red/README.md#เปลี่ยนเป็นโค้ดรุ่นใหม่)
- โค้ด: `backend/app/domains/telemetry/battery_alerts.py` และ migration `20261230_31` ทดสอบใน `backend/tests/test_battery_alerts.py`
