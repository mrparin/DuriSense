# Phase 2C Delivery: Export & Summary Reports

**วันที่ส่งมอบ**: 5 ธันวาคม 2026  
**โครงการ**: DuriSense Portal  
**สถานะ**: ส่งมอบเสร็จสมบูรณ์ 100% (Passed Pytest 26/26, 0 Warnings & Frontend Lint/Typecheck 0 Errors)

---

## 1. ขอบเขตการส่งมอบ (Delivered Scope)

Phase 2C ปิดงานหมวด **Phase 2: Field Operations** โดยส่งมอบระบบสร้างรายงานสรุปภาพรวมสวนทุเรียนอัตโนมัติ (รายวัน / รายสัปดาห์ / รายเดือน / กำหนดช่วงเวลาเอง) และระบบส่งออกชุดข้อมูลเป็นไฟล์ **Excel (`.xlsx` แบบหลายชีต)** และ **CSV (`UTF-8 BOM`)** พร้อมการแยกสิทธิ์รายสวน การป้องกัน Formula Injection และการบันทึก Audit Log ทุกครั้งที่ส่งออกข้อมูล

### 1.1 Database Model & Alembic Migration
- **โมเดล `ExportJob` (`backend/app/domains/reports/models.py`)** และ **Alembic Migration `20260825_12_export_jobs.py`**:
  - บันทึกประวัติและสถานะรายการส่งออก (`QUEUED`, `READY`, `FAILED`)
  - เก็บขอบเขต `tenant_id`, `farm_id`, `plot_id`, `device_id`, `dataset_type` (`TELEMETRY`, `SUMMARY`, `ACTIVITIES`, `ALERTS`), `file_format` (`CSV`, `XLSX`), `interval_bucket` (`raw`, `5m`, `15m`, `1h`, `1d`), `metric_keys`, `start_date`, `end_date`, `timezone`, `row_count`, และ `file_size_bytes`

### 1.2 CSV & OpenXML `.xlsx` Multi-Sheet Export Engine (`backend/app/domains/reports/exporters.py`)
- **OpenXML `.xlsx` Workbook Builder**:
  - สร้างไฟล์มาตรฐาน Microsoft Excel (`.xlsx`) โดยไม่พึ่งไลบรารีภายนอก รองรับหลายเวิร์กชีตในไฟล์เดียว การจัดรูปแบบหัวตารางสีเขียว DuriSense (`#0B5137`), เส้นตาราง, รูปแบบตัวเลขทศนิยม และการคำนวณความกว้างคอลัมน์อัตโนมัติ
  - ส่งออกรายงานสรุปภาพรวมสวนเป็น **4 ชีต**: `ภาพรวมสวน (KPIs)`, `สถิติค่าเซนเซอร์`, `เปรียบเทียบรายแปลง`, และ `แนวโน้มตามช่วงเวลา`
  - ส่งออกข้อมูลเซนเซอร์เป็น **2 ชีต**: `ข้อมูลอ้างอิง (Metadata)` (ระบุสวน แปลง อุปกรณ์ โซนเวลา และช่วงเวลา UTC/Local) และ `ข้อมูลเซนเซอร์ (Telemetry)`
- **UTF-8 BOM CSV Builder**:
  - ใส่ Byte Order Mark (`\ufeff`) อัตโนมัติเพื่อให้เปิดอ่านภาษาไทยใน Microsoft Excel บน Windows ได้ทันทีโดยตัวอักษรไม่เพี้ยน
- **Spreadsheet Formula Injection Protection**:
  - ป้องกันอักขระอันตรายนำหน้าข้อความ (`=`, `+`, `-`, `@` ที่ไม่ใช่ตัวเลขติดลบจริง) ก่อนเขียนลงเซลล์ทั้งใน CSV และ XLSX

### 1.3 Summary Reports & VPD Analytics Service (`backend/app/domains/reports/service.py`)
- **รายงานสรุปภาพรวม (`daily` / `weekly` / `monthly` / `custom`)**:
  - คำนวณ **Executive KPIs**: จำนวนข้อมูลตรวจวัดทั้งหมด, สัดส่วนข้อมูลคุณภาพปกติ (%), ความสมบูรณ์ของข้อมูลต่อเนื่อง (`Data Completeness %`), จำนวนสัญญาณขาดช่วง (`Data Gaps`), ปริมาณการให้น้ำรวม (ลิตร), ปริมาณปุ๋ยรวม (กก.), น้ำหนักผลผลิตเก็บเกี่ยว (กก.), สถิติคำสั่งรีเลย์ และสรุปเหตุการณ์แจ้งเตือน
  - คำนวณสถิติรายตัวแปร (**Min / Avg / Max / Latest / Sample Count / Missing-Suspect Count**) ครอบคลุมสภาพอากาศ เซนเซอร์ดิน 7-in-1 และค่าคำนวณเชิงเกษตร **VPD (Vapor Pressure Deficit, kPa)** ด้วยสมการ Tetens (v1.0)
  - ตารางเปรียบเทียบรายแปลง (`plots_summary`) และข้อมูลแนวโน้มตามช่วงเวลา (`1h` สำหรับรายวัน, `1d` สำหรับรายสัปดาห์/รายเดือน)
- **Audit Trail & Tenant Isolation**:
  - บังคับตรวจสิทธิ์ `check_farm_access` ทุก Endpoint (คืนค่า `404` เมื่อบัญชีอื่นพยายามเข้าถึงข้ามสวน)
  - บันทึก `AuditLog` (`REPORT_EXPORT_CREATED`, `REPORT_EXPORT_DOWNLOADED`, `DIRECT_DATA_EXPORTED`) พร้อม `request_id`

### 1.4 REST API Endpoints (`backend/app/api/reports.py`)
- `GET /api/v1/farms/{farm_id}/reports/summary`: ดึงรายงานสรุปรายวัน/สัปดาห์/เดือน หรือช่วงเวลาที่กำหนด รองรับตัวกรอง `plot_id`
- `POST /api/v1/farms/{farm_id}/exports`: สร้างรายการส่งออกไฟล์ CSV / XLSX (ตรวจ CSRF)
- `GET /api/v1/farms/{farm_id}/exports`: ดูประวัติรายการส่งออกข้อมูลย้อนหลังและกรองตามสถานะ
- `GET /api/v1/exports/{export_id}/download`: ดาวน์โหลดไฟล์จากรายการประวัติการส่งออก
- `GET /api/v1/farms/{farm_id}/telemetry/export` และ `GET /api/v1/telemetry/export`: ดาวน์โหลดไฟล์ส่งออกโดยตรงตาม API Contract

### 1.5 Frontend User Interface (`/reports`)
- เพิ่มเมนู **"รายงานและส่งออก"** ใน `FarmerShell` (`frontend/components/farmer/farmer-shell.tsx`)
- พัฒนา `ReportsCenter` (`frontend/components/farmer/reports-center.tsx`) และหน้า `/reports` (`frontend/app/reports/page.tsx`):
  - **แท็บ 1 — รายงานสรุปภาพรวมสวน**: สลับดูรายวัน / รายสัปดาห์ / รายเดือน / กำหนดเอง, ปุ่มลัดส่งออกรายงานสรุป `.XLSX` และ `.CSV`, การ์ด KPI 4 ด้าน, กราฟ SVG เปรียบเทียบแนวโน้มความชื้นดินและอุณหภูมิอากาศ, ตารางสถิติ Min/Avg/Max/Latest แยกหมวดหมู่, ตารางเปรียบเทียบรายแปลง และสรุปกิจกรรม/แจ้งเตือน
  - **แท็บ 2 — ส่งออกข้อมูล CSV / XLSX และประวัติไฟล์**: เลือกชุดข้อมูล (`Telemetry`, `Summary`, `Activities`, `Alerts`), รูปแบบไฟล์ (`XLSX` / `CSV`), กรองตามแปลง อุปกรณ์ ความละเอียดเวลา (`raw`, `5m`, `15m`, `1h`, `1d`), เลือกตัวแปรเซนเซอร์รายตัว และตารางประวัติการสร้างไฟล์พร้อมปุ่มดาวน์โหลดซ้ำ

---

## 2. การตรวจสอบและทดสอบคุณภาพ (Verification & Testing)

1. **Automated Backend Tests (`backend/tests/test_reports.py` + Full Suite)**:
   - ทดสอบโครงสร้างไฟล์ `.xlsx` (ZIP / Workbook / Multi-sheet XML) และ `.csv` (UTF-8 BOM + Formula Injection Protection)
   - ทดสอบสูตรคำนวณ `calculate_vpd_kpa`
   - ทดสอบ Integration ครบวงจรสำหรับ Summary Reports (`daily`, `weekly`, `monthly`, `plot_id`), การสร้างและดาวน์โหลด Export Jobs, การบันทึก `AuditLog` และการป้องกันเข้าถึงข้อมูลข้ามสวน (`404` Cross-Tenant Isolation)
   - ผลลัพธ์รวมทั้งโปรเจกต์: **26 passed, 0 failed, 0 warnings**
2. **Database Migration**:
   - `alembic upgrade head` อัปเกรดถึง `20260825_12` สำเร็จบน PostgreSQL 17
3. **Frontend Typecheck & Linting**:
   - `npm run typecheck`: **0 errors**
   - `npm run lint`: **0 errors, 0 warnings**

---

## 3. การปรับปรุงเพิ่มเติมในรอบส่งมอบเดียวกัน (5 ธันวาคม 2026)

- **Relay Pulse Timer Live Countdown (`/relays`)**:
  - ขยาย API `GET /api/v1/farms/{farm_id}/relays` และ `POST /api/v1/farms/{farm_id}/relays/{channel_id}/command` ให้ส่งคืน `active_duration_seconds`, `auto_off_at` และ `remaining_seconds` พร้อมอัปเกรด Pydantic Schemas เป็น `ConfigDict(from_attributes=True)` (ลด Deprecation Warnings เหลือ 0)
  - เพิ่มกล่องแสดงเวลานับถอยหลังรายวินาที (`MM:SS` / `HH:MM:SS`), แถบความคืบหน้า (Progress Bar), การเปลี่ยนสีแจ้งเตือนเมื่อเหลือเวลา $\le 60$ วินาที, ป้ายสถานะโหมดเปิดค้างไว้ และการซิงก์ปิดสถานะอัตโนมัติทันทีที่ครบกำหนดเวลา พร้อมชุดทดสอบ `test_relay_pulse_timer_countdown_metadata` ใน `backend/tests/test_operations.py`

---

## 4. การแก้ไขวันที่ 26 ธันวาคม 2026

### 4.1 รายงานไม่นับค่าดินจากเซนเซอร์ที่สอบเทียบแล้ว

- **อาการ**: ความชื้นดิน EC และ pH ในรายงานสรุปและไฟล์แบบค่าเฉลี่ยว่าง ทั้งที่เซนเซอร์ส่งข้อมูลปกติ
- **สาเหตุ**: ตัวรับข้อมูลบันทึกคุณภาพของค่าที่ปรับแล้วเป็น `calculated` แต่รายงานไม่รู้จักค่านี้จึงข้ามไป
- **การแก้**: รายงานใช้กติกาเดียวกับระบบแจ้งเตือน คือไม่นับเฉพาะ `out_of_bounds`, `error`, `missing` และ `suspect`
- **ผลกับข้อมูลในเครื่อง**: 6 จาก 7 สวนไม่มีค่าดินในรายงานรายวันเลยก่อนแก้ หลังแก้แสดงครบทุกสวน เช่น บ้านสวนจริญ ความชื้นดิน 52.95% และ pH 6.48
- ไม่ต้องแก้ข้อมูลเดิม รายงานย้อนหลังถูกต้องด้วย แต่ไฟล์ที่ดาวน์โหลดไว้ก่อนหน้านี้ต้องสร้างใหม่

### 4.2 กราฟลากเส้นข้ามช่วงที่ไม่มีข้อมูล

- **อาการ**: เมื่อข้อมูลหายไป 13 ชั่วโมง กราฟบีบช่วงนั้นให้กว้างเท่า 1 ชั่วโมงและลากเส้นต่อกัน จึงดูเหมือนมีการวัดตลอด
- **การแก้**: วางจุดตามเวลาจริงตลอดช่วงของรายงาน ตัดเส้นเมื่อข้อมูลขาด และแสดงแถบสีเทา "ไม่มีข้อมูล" เมื่อวางเมาส์จะเห็นว่าขาดช่วงใด
- เปลี่ยนเฉพาะการแสดงผลใน `frontend/components/farmer/reports-center.tsx`

### 4.3 หน้ารายงานกว้างเกินจอมือถือ

- **อาการ**: บนจอกว้าง 390px เนื้อหาล้นออกด้านขวา 270-450px ทั้งสองแท็บ ปัญหานี้มีมาก่อน แต่การตรวจรอบก่อนมองไม่เห็น เพราะวัดเทียบกับความกว้างที่เบราว์เซอร์ขยายตามเนื้อหาแล้ว
- **การแก้**: หน้าพอดีกับจอ กราฟและตารางที่กว้างเลื่อนซ้ายขวาได้ในกรอบของตัวเอง

### 4.4 การตรวจสอบ

| รายการ | ผล |
| --- | --- |
| Backend tests ทั้งหมด หลังแก้ข้อ 4.1 | 111 passed รวมข้อใหม่สำหรับเซนเซอร์ที่สอบเทียบแล้ว |
| กราฟใน Chrome ขนาดคอมและมือถือ ด้วยข้อมูลตัวอย่าง | ผ่าน 5 แบบ: ขาดช่วง, ครบทุกชั่วโมง, รายวัน, มีค่าเดียว และไม่มีข้อมูล |
| Typecheck, lint และ production build | ผ่าน |
