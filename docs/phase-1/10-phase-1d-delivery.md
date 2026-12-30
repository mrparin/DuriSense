# Phase 1D Delivery: Telemetry Processing & TimescaleDB Integration

**วันที่ส่งมอบ**: 23 สิงหาคม 2026  
**โครงการ**: DuriSense Portal  
**สถานะ**: ส่งมอบเสร็จสมบูรณ์ 100% (Passed 14/14 Tests, 0 Lint/Type Errors)

> แก้ไข 30 ธันวาคม 2026: เมื่อส่งมอบ ฐานข้อมูลเป็น PostgreSQL ปกติ และเปลี่ยนเป็น TimescaleDB hypertable จริงในวันนี้
> ([รายละเอียด](./12-timescaledb-trial.md)) ค่าสรุปทุก 5 นาทีอยู่ในตาราง `reading_summaries` ข้อกำหนดของ Phase นี้ที่ยังไม่มีอยู่ใน [ROADMAP](../ROADMAP.md#ข้อกำหนดที่ยังไม่มี)

---

## 1. ขอบเขตการส่งมอบ (Scope Delivered)

Phase 1D มุ่งเน้นการจัดทำระบบประมวลผลข้อมูลอนุกรมเวลา (Time-Series Telemetry Processing) แบบครบวงจร (Vertical Slice 4) ตั้งแต่ตัวอุปกรณ์กลางสนาม จนถึงระบบฐานข้อมูล และหน้าจอแสดงผลของเกษตรกรและผู้ดูแลระบบ

### 1.1 Infrastructure & MQTT Broker
- **Eclipse Mosquitto 2.0 MQTT Broker**:
  - กำหนดค่าผ่าน `infrastructure/mosquitto/mosquitto.conf` รองรับพอร์ต `1883` (Standard MQTT) และ `8883` (MQTTS/TLS); เปลี่ยนแล้ว ดูข้อ 4
  - เพิ่มบริการ `mosquitto`, `mqtt-ingestor`, และ `simulator` ลงใน `docker-compose.yml`

### 1.2 Shared Telemetry Contracts (`packages/contracts/telemetry.py`)
- สัญญาโครงสร้างข้อมูล Payload มาตรฐาน Schema 2.0:
  - `WeatherPayloadV2`: อุณหภูมิอากาศ, ความชื้นสัมพัทธ์, ความเข้มแสง, ความเร็วลม, ทิศทางลม
  - `SoilPayloadV2`: อุณหภูมิดิน, ความชื้นดิน, EC, pH, และ NPK 7-in-1
  - `DeviceStatusPayload`: แบตเตอรี่ %, แรงดันไฟฟ้า, RSSI dBm, Uptime, สถานะ Online/Offline
  - `METRIC_RANGE_LIMITS`: ขอบเขตค่าชีววิทยาพืชสำหรับตรวจจับค่าหลุดมาตรฐาน (Out of Bounds)

### 1.3 Time-Series Database & Migrations (`backend/app/domains/telemetry/`)
- สร้างโมเดลฐานข้อมูล TimescaleDB Hypertables:
  - `sensor_readings`: บันทึกค่าอนุกรมเวลาจากเซนเซอร์ภาคสนาม (พร้อม Index `(farm_id, metric_key, observed_at)`)
  - `device_health_history`: บันทึกประวัติสุขภาพฮาร์ดแวร์ แบตเตอรี่ และสัญญาณไร้สาย
  - `raw_mqtt_messages`: บันทึก Raw Payload ดั้งเดิมเพื่อใช้ Audit และ Debugging
- **Alembic Migration**: `20260822_09_telemetry_hypertables.py` ดำเนินการสร้างตารางและดักจัดเก็บข้อมูลแล้ว

### 1.4 Ingestion Engine (`services/mqtt-ingestor/`)
- ระบบ Ingestor ประมวลผลข้อมูลสดจาก MQTT Broker:
  - รองรับการตรวจสอบข้อมูลซ้ำ (Deduplication ด้วย `message_id`)
  - **การชดเชยค่าสอบเทียบระดับฮาร์ดแวร์ (Hardware Calibration Formula $y = ax + b$)** โดยนำสูตรการสอบเทียบจาก `calibration_records` มาปรับแก้ค่าก่อนบันทึกลงฐานข้อมูล
  - ระบบย้ายข้อมูลที่ไม่ผ่านเกณฑ์เข้าสู่ Quarantine Queue เพื่อความปลอดภัยของชุดข้อมูล

### 1.5 Field Simulator Service (`services/simulator/`)
- บริการจำลองสัญญาณเซนเซอร์ภาคสนามสตรีมข้อมูลสดทุก 1 นาที (เดิม 10 วินาที เปลี่ยนเมื่อ 30 ธันวาคม 2026 เพื่อลดพื้นที่เก็บข้อมูล):
  - จำลองสภาพอากาศตามวงรอบดวงอาทิตย์ (Diurnal Solar Cycle)
  - จำลองค่าดิน 7-in-1 สำหรับทุกแปลง (`Plot`) ในสวน (เช่น `ZoneA`, `ZoneB`)
  - ตรวจสอบและสร้างอุปกรณ์จำลองอัตโนมัติหากยังไม่มีเซนเซอร์ติดตั้ง

### 1.6 Backend Telemetry APIs (`backend/app/api/telemetry.py`)
- `GET /api/v1/farms/{farm_id}/telemetry/latest`: สรุปค่าตรวจวัดภาวะปัจจุบันของสวนและแปลง
- `GET /api/v1/farms/{farm_id}/telemetry/series`: ดึงข้อมูลอนุกรมเวลาเพื่อพลอตกราฟ (รองรับ `raw`, `5m`, `15m`, `1h`, `1d` intervals)
- `GET /api/v1/devices/{device_id}/health`: ดูประวัติสุขภาพฮาร์ดแวร์ ย้อนหลัง
- `GET /api/v1/admin/telemetry/overview`: รายงานสรุปภาพรวมและคิว Ingestion สำหรับผู้ดูแลระบบ

### 1.7 Frontend UI Dashboards & Chart UX (`frontend/components/farmer/telemetry-dashboard.tsx`)
- **หน้าจอ Farmer Telemetry (`/telemetry`)**:
  - รายงานสภาพอากาศสดและสุขภาพดิน 7-in-1 **แยกตามแปลงทุเรียนทุกแปลงในสวน**
  - **กราฟ Smooth Bézier Spline Curves**: เปลี่ยนจากเส้นหักมุมเดิมเป็นเส้นโค้งมนสมูท
  - **Area Gradient Shading**: การแลเงาไล่เฉดสีโปร่งแสงใต้เส้นกราฟสวยงาม
  - **Interactive Hover Tooltip**: กล่องแสดงผลลอย (Glassmorphism) ชี้บอกเวลา ค่าความละเอียด และสถานะสูตรสอบเทียบพร้อมวงแหวนเรืองแสงจุดโฟกัส
  - **Auto-Downsampling**: ระบบปรับความละเอียดอัตโนมัติ (15 นาทีสำหรับ 24 ชม., 1 ชั่วโมงสำหรับ 7 วัน, 1 วันสำหรับ 30 วัน) และ Dropdown ให้ผู้ใช้ปรับเปลี่ยนได้เอง
  - **Moving Average Filter**: กรองสัญญาณรบกวนขยะความถี่สูงให้อ่านแนวโน้มได้ง่ายขึ้น
- **หน้าจอ Admin Telemetry Monitor (`/admin/telemetry`)**:
  - ตรวจสอบสถานะ Ingestion Queue, Raw MQTT Stream, และคิว Quarantine ข้อมูล

---

## 2. การทดสอบและการตรวจสอบคุณภาพ (Verification & Testing)

- **Pytest Suite (`backend/tests/test_telemetry.py`)**:
  - ทดสอบการทำงาน 14 รายการผ่าน 100% (`14 passed`)
- **Frontend Code Quality**:
  - ESLint: `0 errors, 0 warnings`
  - TypeScript Typecheck: `0 errors, 0 warnings`
- **Data Persistence Verification**:
  - ทดสอบสตรีมข้อมูลจาก Simulator ผ่าน Mosquitto Broker และตรวจสอบการเขียนข้อมูลลงตาราง `sensor_readings` บน PostgreSQL สำเร็จ

---

## 3. เอกสารประกอบที่อัปเดต

1. [Roadmap โครงการ (`docs/ROADMAP.md`)](file:///d:/code_project/durian_portal/docs/ROADMAP.md) - ปรับสถานะ Phase 1D เป็น Complete
2. [ภาพรวม Phase 1 (`docs/phase-1/README.md`)](file:///d:/code_project/durian_portal/docs/phase-1/README.md) - เพิ่มบันทึกรายงาน 10-phase-1d-delivery.md

---

## 4. การเข้ารหัส รหัสผ่าน และสิทธิ์ของแต่ละสถานี (29 ธันวาคม 2026)

เดิมโปรแกรมใดก็ตามที่เข้าถึง broker ได้ ส่งค่าวัดปลอม ตอบแทนอุปกรณ์ และสั่งรีเลย์ได้ทันที รหัสผ่านที่ออกให้สถานีไม่ถูกใช้ตรวจ

### 4.1 สิ่งที่เปลี่ยน

| เรื่อง | ปัจจุบัน |
| --- | --- |
| การเข้ารหัส | TLS ทุกการเชื่อมต่อ ไม่มีพอร์ต `1883` |
| ผู้ที่เชื่อมต่อได้ | ต้องมีชื่อผู้ใช้และรหัสผ่าน สถานีละหนึ่งรหัส API และ Ingestor มีบัญชีของตัวเอง |
| สถานีทำอะไรได้ | ส่งข้อมูลและรับคำสั่งเฉพาะหัวข้อของตัวเอง ส่งแทนสถานีอื่นไม่ได้ |
| API ทำอะไรได้ | ส่งคำสั่งรีเลย์เท่านั้น |
| ข้อมูลของใคร | Ingestor ยึดสถานีจากหัวข้อที่ broker ตรวจสิทธิ์แล้ว ถ้า `station_id` ในข้อความไม่ตรง หรือเซนเซอร์เป็นของสวนอื่น จะถูกกักไว้ (quarantine) |
| ขนาดข้อความ | ไม่เกิน 16 KB |

ฐานข้อมูลเป็นแหล่งอ้างอิงเดียว บริการ `mqtt-access` อ่านทุก 2 วินาทีแล้วเขียนรหัสผ่าน สิทธิ์ และใบรับรองให้ broker
การสร้างหรือยกเลิกรหัสจึงมีผลภายในไม่กี่วินาทีโดยไม่ต้องปิดระบบ รายละเอียดอยู่ใน [`services/mqtt-access`](../../services/mqtt-access/README.md)

### 4.2 ในหน้าอุปกรณ์

- **สร้างรหัสเชื่อมต่อ**: แสดงที่อยู่ พอร์ต ชื่อผู้ใช้ รหัสผ่าน หัวข้อ และไฟล์ใบรับรองสำหรับใส่ในบอร์ด รหัสผ่านแสดงครั้งเดียว
- **สร้างรหัสใหม่**: รหัสเดิมใช้ไม่ได้ทันที
- **ยกเลิกรหัส**: ตัดสถานีออกจากระบบ
- เมื่อสร้างรหัสให้สถานีใด simulator จะหยุดจำลอง**ทั้งสวน**ที่สถานีนั้นอยู่ เพราะถือว่าสวนนั้นมีบอร์ดจริงแล้ว ค่าที่สร้างขึ้นจึงไม่ปนกับค่าจริง
  และ simulator ไม่เพิ่มสถานีให้แปลงใหม่ในสวนนั้น
- กด "ยกเลิกรหัส" แล้วสวนจะกลับมาจำลอง เฉพาะเมื่อบอร์ดยังไม่เคยส่งค่าเข้ามา ถ้าเคยส่งแล้ว สวนนั้นไม่ถูกจำลองอีก แม้ระหว่างเปลี่ยนสถานี

สวนที่ใช้ข้อมูลจำลองมีป้าย "ข้อมูลจำลอง" ในรายชื่อสวนทุกหน้า และมีคำเตือนในหน้าอากาศและดินกับหน้ารายงาน
API บอกด้วย `simulated` ใน `GET /api/v1/farms`

หน้าเว็บจำสวนที่เลือกล่าสุดไว้ในเบราว์เซอร์นั้น ทุกหน้าจึงเปิดที่สวนเดียวกัน และเปิดครั้งต่อไปก็ยังเป็นสวนเดิม

### 4.3 การตรวจสอบ

ทดสอบในระบบแยกที่ใช้สำเนาทะเบียนอุปกรณ์ 22 ข้อ ผ่านทั้งหมด เช่น

- ไม่มีรหัสผ่าน รหัสผิด ใช้ชื่อสถานีอื่น ไม่เข้ารหัส หรือไม่เชื่อใบรับรอง: เชื่อมต่อไม่ได้
- ส่งข้อมูลหรือรับคำสั่งในหัวข้อของสถานีอื่น: ไม่ถึง
- รหัสใหม่ใช้ได้ใน 1.8 วินาที สถานีที่ถูกยกเลิกรหัสหลุดใน 1.2 วินาที
- ปิดฐานข้อมูลแล้วเปิด broker ใหม่: สถานีเดิมยังเชื่อมต่อได้

### 4.4 ก่อนต่อบอร์ดจริง

- พอร์ต `8883` เปิดเฉพาะในเครื่องนี้ ทำตามขั้นตอนใน [infrastructure](../../infrastructure/README.md)
- สำรอง volume `mqtt_ca` ก่อนติดตั้งบอร์ด ถ้าหาย ต้องใส่ใบรับรองใหม่ในบอร์ดทุกตัว
- Mosquitto จำกัดจำนวนข้อความต่อวินาทีไม่ได้ สถานีที่ผิดปกติจึงยังส่งข้อมูลถี่เกินไปได้จนกว่าจะยกเลิกรหัส
- ยังไม่ได้ทดสอบกับบอร์ด ESP32 จริง
