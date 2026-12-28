# Phase 1E Delivery: Relay Control & Operational Activity Tracking

**วันที่ส่งมอบ**: 23 สิงหาคม 2026  
**โครงการ**: DuriSense Portal  
**สถานะ**: ส่งมอบเสร็จสมบูรณ์ 100% (Passed Alembic Migrations, Pytest & Frontend Lint/Typecheck 0 Errors)

---

## 1. ขอบเขตการส่งมอบ (Scope Delivered)

Phase 1E มุ่งเน้นการจัดทำระบบสั่งการอุปกรณ์แอคชูเอเตอร์เปิด-ปิดภาคสนาม (Relay Control System) ผ่านโปรโตคอล MQTT และระบบบันทึกประวัติการดูแลสวนทุเรียน (Farm Activity Logs)

### 1.1 Database & Domain Models (`backend/app/domains/operations/`)
- **Relay Models**:
  - `RelayChannel`: เก็บข้อมูลแชนเนลรีเลย์ 1-4 (ชื่อแสดงผล, GPIO pin, สถานะ desired/reported, ประวัติคำสั่งยืนยัน ACK)
  - `RelayCommand`: บันทึกคำสั่งเปิด/ปิด (target_state, pulse duration, state: `PENDING`/`ACKNOWLEDGED`/`FAILED`)
  - `RelayCommandEvent`: บันทึกประวัติ event trail การส่งคำสั่งและการยืนยัน ACK
- **Activity Log Models**:
  - `FarmActivity`: บันทึกประวัติการดูแลสวน (`IRRIGATION`, `FERTILIZATION`, `PESTICIDE`, `PRUNING`, `HARVEST`, `OTHER`)
- **Alembic Migration**: `20260823_10_operations_and_relays.py` สร้างตารางและสร้างประเภท ENUM บน PostgreSQL เรียบร้อยแล้ว

### 1.2 Backend API Routes (`backend/app/api/operations.py`)
- `GET /api/v1/farms/{farm_id}/relays`: รายงานแชนเนลรีเลย์และสถานะปัจจุบันของสวน
- `POST /api/v1/farms/{farm_id}/relays/{channel_id}/command`: ส่งคำสั่งสั่งเปิด-ปิดรีเลย์ พร้อมกำหนดเวลาปิดอัตโนมัติ (Pulse Timer 5m, 15m, 30m, 1h)
- `GET /api/v1/farms/{farm_id}/activities`: ดึงประวัติการดูแลสวน
- `POST /api/v1/farms/{farm_id}/activities`: เพิ่มบันทึกกิจกรรมใหม่
- `DELETE /api/v1/farms/{farm_id}/activities/{activity_id}`: ลบบันทึกกิจกรรม

### 1.3 Frontend UI Dashboards & Navigation
- **Relay Control Center (`/relays`)**:
  - หน้าจอศูนย์ควบคุมรีเลย์ปั๊มน้ำ วาล์วสปริงเกลอร์ และปั๊มปุ๋ย Real-Time
  - ปุ่มสวิตช์กำลังขนาดใหญ่ (Power Switch Button) พร้อมไฟ LED สัญลักษณ์สถานะ 🟢 ON / ⚪ OFF / 🟡 PENDING
  - แถบเลือกเวลา Pulse Timer 5 นาที, 15 นาที, 30 นาที, 1 ชั่วโมง หรือเปิดค้างไว้
  - **Floating Toast Notification System**: ปรับเปลี่ยนการแจ้งเตือนส่งคำสั่งรีเลย์เป็นกล่อง Toast ลอยมุมขวาล่าง พร้อมระบบซ่อนอัตโนมัติ 4 วินาที ไม่บดบังปุ่มควบคุม
  - **Auto Shut-Off Sync**: ระบบคำนวณและอัปเดตสถานะปิดอัตโนมัติเมื่อครบกำหนดเวลา Pulse Timer ทั้งฝั่ง Server และ Hardware
  - **Live Pulse Timer Countdown & Progress Bar (อัปเดต 5 ธันวาคม 2026)**:
    - เพิ่มฟิลด์ `active_duration_seconds`, `auto_off_at` และ `remaining_seconds` ใน `RelayChannelResponse` และ `RelayCommandResponse` เพื่อคงเวลาที่เหลืออย่างแม่นยำแม้รีเฟรชหน้าจอหรือเปิดจากอุปกรณ์อื่นโดยไม่เพี้ยนจาก Clock Skew
    - แสดงกล่องนับถอยหลังรายวินาที (`MM:SS` / `HH:MM:SS`), แถบ Progress Bar ลดระดับตามสัดส่วนเวลาที่เหลือ, เวลาปิดอัตโนมัติปลายทาง, สถานะเตือนล่วงหน้าเมื่อเหลือ $\le 60$ วินาที (`ใกล้ครบเวลาปิด:`), ป้ายกำกับกรณีเลือกโหมด `เปิดค้างไว้ต่อเนื่อง` และการซิงก์สลับสถานะเป็น `OFF` ทันทีเมื่อครบเวลา
    - จัดกลุ่มแชนเนลรีเลย์ 4 ช่องแยกตามแปลง (`Plot`) และสถานีตรวจอากาศอย่างชัดเจน
- **Farm Activity Journal (`/activities`)**:
  - ฟอร์มบันทึกกิจกรรมประจำวัน (การให้น้ำ, ใส่ปุ๋ย, ฉีดพ่นสารเคมี, ตัดแต่งกิ่ง, เก็บเกี่ยวผลผลิต)
  - Timeline Cards แสดงรายการย้อนหลังพร้อม Badge จำแนกประเภทกิจกรรม ปริมาณน้ำ น้ำหนักปุ๋ย และผลผลิตที่เก็บเกี่ยวได้
  - **Non-overlapping Modal Form**: แยกช่องเลือก **วันที่** (`date`) และ **เวลา** (`time`) ออกเป็น 2 ช่องคู่กัน พร้อมตั้งค่า `max-height: 90vh` และ `overflow-y: auto` ป้องกันการบดบังปุ่มกดบันทึก
- **HTTP 204 No Content Handling (`lib/api.ts`)**:
  - ปรับปรุงตัวจัดการ `apiFetch` ให้รองรับคำสั่ง DELETE / HTTP 204 No Content อย่างสมบูรณ์ ไม่หลุดขัดข้องจาก `response.json()`
- **Farmer Navigation Shell (`farmer-shell.tsx`)**:
  - เพิ่มเมนู `ควบคุมรีเลย์ (/relays)` และ `บันทึกกิจกรรม (/activities)` ในแถบเมนูหลัก

---

## 2. การทดสอบและการตรวจสอบคุณภาพ (Verification & Testing)

- **Alembic Migration**: `docker compose exec -T api alembic upgrade head` ผ่านสมบูรณ์ (20260823_10 applied)
- **Pytest Suite (`backend/tests/test_operations.py`)**: ผ่าน 100%
- **Frontend Code Quality**:
  - ESLint: `0 errors, 0 warnings`
  - TypeScript Typecheck: `0 errors, 0 warnings`

---

## 2.1 ปรับปรุง 25 ธันวาคม 2026: ACK จากอุปกรณ์และสิทธิ์ควบคุม

เดิม backend บันทึก `ACKNOWLEDGED` เองทันที แม้ส่ง MQTT ไม่สำเร็จ และปิดสถานะเองเมื่อครบเวลา ปัจจุบัน:

| เหตุการณ์ | ผลลัพธ์ |
| --- | --- |
| ส่งคำสั่งถึง broker | API ตอบ `202` + `PENDING`; ช่องเดิมสั่งซ้ำได้ `409 RELAY_COMMAND_PENDING` |
| อุปกรณ์ตอบรับและสถานะตรง | `ACKNOWLEDGED` และเริ่มนับถอยหลังจากเวลาที่ได้รับ ACK |
| อุปกรณ์ปฏิเสธ / คำสั่งหมดอายุ (15 วินาที) / สถานะไม่ตรง | `FAILED` / `EXPIRED` / `STATE_MISMATCH` พร้อมเหตุผล |
| ไม่มี ACK ใน 20 วินาที | `TIMEOUT`, `state_confirmed = false`, หน้าจอให้สั่งปิดได้อย่างเดียว และไม่ retry |
| ACK มาช้า | คำสั่งคงเป็น `TIMEOUT` แต่สถานะรีเลย์อัปเดตตามที่อุปกรณ์รายงาน |
| ครบเวลา Pulse | แสดง OFF เมื่ออุปกรณ์รายงานเท่านั้น; เกิน 20 วินาทีแสดงว่าไม่ทราบสถานะ |
| broker ใช้งานไม่ได้ | `503 RELAY_DISPATCH_FAILED` และคำสั่งเป็น `FAILED` |

- Payload คำสั่งเปลี่ยนให้ตรงกับ [MQTT Contract](./05-mqtt-and-simulator-contract.md) (`relay_channel`, `desired_state`, `expires_at`)
- เฉพาะ OWNER/MANAGER สั่งรีเลย์ได้; MEMBER/TECHNICIAN ดูสถานะได้ (กำหนดที่ `RELAY_CONTROL_ROLES` ใน `backend/app/domains/registry/access.py`)
- สมาชิกที่ถูกถอนสิทธิ์เข้าถึงรีเลย์ กิจกรรม แจ้งเตือน และ telemetry ไม่ได้อีก; เดิมยังเข้าถึงได้
- ทุกคำสั่งบันทึก `AuditLog` (`operations.relay_command_issued`)

## 2.2 เพิ่มเติม 25 ธันวาคม 2026: ตั้งชื่อช่องและกำหนดเวลาปิดเอง

- `PATCH /api/v1/farms/{farm_id}/relays/{channel_id}` รับ `display_name` (2-100 ตัวอักษร) และ `description` (ไม่เกิน 255 ตัวอักษร เว้นว่างได้)
  - ใช้สิทธิ์เดียวกับการสั่งรีเลย์ (`RELAY_CONTROL_ROLES` และผู้ดูแลระบบ); ไม่มีสิทธิ์ตอบ `403 FARM_MANAGER_REQUIRED`
  - บันทึก `AuditLog` (`operations.relay_channel_renamed`) พร้อมชื่อเดิมและชื่อใหม่
  - ชื่อใช้แสดงผลเท่านั้น คำสั่ง MQTT ยังอ้างถึงช่องด้วย `relay_channel` จึงไม่กระทบอุปกรณ์
- หน้า `/relays` มีปุ่มดินสอสำหรับตั้งชื่อในการ์ดของแต่ละช่อง
- ตัวเลือก "กำหนดเอง" ใส่ชั่วโมงและนาทีได้ ตั้งแต่ 1 นาทีถึง 24 ชั่วโมง (เพดานเดียวกับ API) หากค่าที่ใส่ใช้ไม่ได้ หน้าจอจะปิดปุ่มเปิดไว้ เพราะคำสั่งที่ไม่มี `duration_seconds` หมายถึงเปิดค้าง

## 2.3 เพิ่มเติม 25 ธันวาคม 2026: เปิดปิดตามเวลา

แต่ละช่องตั้งเวลาเปิดและเวลาปิดได้หลายช่วง เลือกวันในสัปดาห์ได้ และหยุดใช้ชั่วคราวได้โดยไม่ต้องลบ เวลาอ้างอิงตามเขตเวลาของสวน (`farms.timezone`)

| ส่วน | ที่อยู่ |
| --- | --- |
| ตาราง `relay_schedules` และคอลัมน์ `relay_commands.schedule_id` | migration `20261225_14` |
| คำนวณเวลาและเริ่มรอบที่ถึงกำหนด | `backend/app/domains/operations/relay_schedules.py` |
| สร้างและส่งคำสั่ง (ใช้ร่วมกันระหว่าง API กับตัวจับเวลา) | `backend/app/domains/operations/relay_dispatch.py` |
| ตัวจับเวลา ตรวจทุก 10 วินาที | `run_schedules` ใน `services/mqtt-ingestor/main.py` |
| หน้าจอ | `frontend/components/farmer/relay-schedules.tsx` |

API (ใช้สิทธิ์เดียวกับการสั่งรีเลย์ ตรวจ CSRF และบันทึก `AuditLog`):

- `POST /api/v1/farms/{farm_id}/relays/{channel_id}/schedules`
- `PUT` และ `DELETE /api/v1/farms/{farm_id}/relays/{channel_id}/schedules/{schedule_id}`
- `GET /api/v1/farms/{farm_id}/relays` ส่ง `schedules` ของแต่ละช่องมาด้วย พร้อมเวลาครั้งต่อไปและผลครั้งล่าสุด

กติกาการทำงาน:

- เมื่อถึงเวลา ระบบส่งคำสั่ง ON พร้อม `duration_seconds` เท่ากับเวลาที่เหลือจนถึงเวลาปิด อุปกรณ์จึงปิดเองได้แม้ขาดการเชื่อมต่อ
- หนึ่งรอบส่งคำสั่งครั้งเดียวและไม่ retry หากมีคนกดปิดเองระหว่างรอบ ระบบจะไม่เปิดซ้ำ
- หากระบบล่มแล้วกลับมาภายใน 5 นาทีหลังเวลาเปิด จะเปิดเท่าที่เหลือ เกินกว่านั้นถือว่าพลาดรอบ และแสดง "ระบบไม่พร้อมทำงานในเวลาที่ตั้งไว้"
- เวลาปิดที่มาก่อนเวลาเปิดหมายถึงวันถัดไป เช่น 22:00-02:00
- ช่วงเวลาที่เปิดใช้อยู่ของช่องเดียวกันซ้อนกันไม่ได้ (`409 RELAY_SCHEDULE_OVERLAP`)
- การบันทึกหลังเวลาเปิดของวันนั้นมีผลตั้งแต่รอบถัดไป
- หากช่องเปิดอยู่ก่อนแล้ว คำสั่งตามเวลาจะแทนที่ตัวนับเดิม และปิดตามเวลาที่ตั้งไว้
- สถานีที่เลิกใช้หรือสวนที่เลิกใช้จะไม่ถูกสั่งเปิด

ข้อจำกัด: ตารางเวลาอยู่ที่เซิร์ฟเวอร์ อุปกรณ์จึงต้องออนไลน์ตอนเริ่มเปิด

### แจ้งเตือนเมื่อเปิดตามเวลาไม่สำเร็จ

ทุกรอบที่อุปกรณ์ไม่ยืนยันว่าเปิดแล้ว จะสร้างการแจ้งเตือนระดับ "เร่งด่วน" หนึ่งรายการ แสดงที่กระดิ่ง หน้า `/alerts` และรายงาน พร้อมชื่อช่อง สถานี เวลาที่ตั้งไว้ และสาเหตุ

| สาเหตุ | แจ้งเมื่อ |
| --- | --- |
| ระบบไม่พร้อมทำงานในเวลาที่ตั้งไว้ | ตัวจับเวลากลับมาทำงานหลังพ้น 5 นาที |
| ส่งคำสั่งไปไม่ถึงอุปกรณ์ | ทันที |
| อุปกรณ์ไม่ทำตามคำสั่ง หรือแจ้งว่ายังปิดอยู่ | ภายใน 10 วินาทีหลังอุปกรณ์ตอบ |
| อุปกรณ์ไม่ตอบกลับ | ไม่เกินประมาณ 1 นาทีหลังเวลาเปิด |

- หากอุปกรณ์ยืนยันมาช้า การแจ้งเตือนของรอบนั้นจะเปลี่ยนเป็น "แก้ไขแล้ว" เอง
- รอบถัดไปที่เปิดได้จะปิดเฉพาะรายการที่มีคนกดรับทราบแล้ว รายการที่ยังไม่มีใครเห็นจะค้างไว้ เพราะต้นไม้ไม่ได้น้ำในรอบนั้น
- การแจ้งเตือนไม่ทำให้ระบบสั่งเปิดซ้ำ
- โค้ดอยู่ที่ `report_last_runs` ใน `relay_schedules.py` และ migration `20261225_15` (`alert_events.rule_id` เป็นค่าว่างได้, เพิ่ม `alert_events.relay_schedule_id` และ `relay_schedules.last_run_reported_at`)

ยังไม่ครอบคลุม:

- ส่งอีเมลด้วยตั้งแต่ 29 ธันวาคม 2026 ([Phase 2A ข้อ 4](../phase-2/01-phase-2a-alerts-delivery.md)) แต่ยังไม่มี LINE และ SMS
- ขณะที่ `mqtt-ingestor` หรือเซิร์ฟเวอร์ล่ม จะยังไม่มีการแจ้งเตือนจนกว่าจะกลับมาทำงาน และจะแจ้งเฉพาะรอบล่าสุดที่พลาด
- ปั๊มที่ไม่ยืนยันว่าปิดเมื่อครบเวลา แสดงเป็น "ไม่ทราบสถานะ" ที่หน้า `/relays` แต่ยังไม่ขึ้นที่กระดิ่ง

## 2.4 เพิ่มเติม 29 ธันวาคม 2026: ไม่สั่งเปิดเมื่อสถานีขาดการติดต่อ

เดิมสั่งเปิดปั๊มของสถานีที่เงียบไปแล้วได้ คำสั่งจะจบที่ "อุปกรณ์ไม่ตอบ" หลัง 20 วินาที

- ถ้าไม่ได้รับอะไรจากสถานีเกิน 60 นาที (เกณฑ์เดียวกับ "ขาดการติดต่อ" ในหน้าอุปกรณ์) หรือไม่เคยได้รับเลย การสั่ง **เปิด** จะถูกปฏิเสธด้วย `409 STATION_OFFLINE`
- การสั่ง **ปิด** ทำได้เสมอ เพราะสถานีอาจยังรับคำสั่งได้ และการลองปิดไม่มีผลเสีย
- นับทั้งค่าที่วัด รายงานแบตเตอรี่ และรายงานสถานะรีเลย์
- หน้า `/relays` บอกว่าสถานีขาดการติดต่อตั้งแต่เมื่อไร และปุ่มเปิดกดไม่ได้
- การเปิดตามเวลายังส่งคำสั่งตามเดิม ถ้าอุปกรณ์ไม่ตอบจะแจ้งที่กระดิ่งและอีเมล

---

## 3. เอกสารประกอบที่อัปเดต

1. [Roadmap โครงการ (`docs/ROADMAP.md`)](file:///d:/code_project/durian_portal/docs/ROADMAP.md) - ปรับสถานะ Phase 1E เป็น Complete
2. [ภาพรวม Phase 1 (`docs/phase-1/README.md`)](file:///d:/code_project/durian_portal/docs/phase-1/README.md) - เพิ่มบันทึกรายงาน 11-phase-1e-delivery.md
