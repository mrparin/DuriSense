# DuriSense

ระบบบริการจัดการแปลงทุเรียนอัจฉริยะ ออกแบบโดย Parinya Jansengrat
มหาวิทยาลัยเทคโนโลยีราชมงคลธัญบุรี

## Current Status

Phase 1 ถึง 3A ใช้งานได้บนเครื่องทดสอบ บางข้อกำหนดยังไม่ครบ ส่วน Phase 3B (วิเคราะห์และแนะนำการให้น้ำ) กำลังทำ
ยังไม่เคยติดตั้งบน server จริง และยังไม่เคยสั่งรีเลย์จริง

- สมาชิกและสิทธิ์: สมัคร อนุมัติ เข้าสู่ระบบสองขั้นตอนสำหรับผู้ดูแล และแยกข้อมูลแต่ละสวน
- สวนและอุปกรณ์: สวน แปลง สถานี เซนเซอร์ดิน การสอบเทียบ และรหัสเชื่อมต่อรายสถานี
- ข้อมูลตรวจวัดผ่าน MQTT/TLS: ค่าปัจจุบัน กราฟ ปริมาณน้ำฝน VPD และรายงาน CSV/XLSX
- ควบคุมปั๊มและวาล์ว 4 ช่อง: สั่งเอง ตั้งเวลา และแจ้งเตือนเมื่อเปิดหรือปิดไม่สำเร็จ
- พยากรณ์ความชื้นดินล่วงหน้า 24 ชั่วโมงพร้อมคำแนะนำการให้น้ำ
- ข้อมูลเพื่องานวิจัยตามความยินยอมของเจ้าของสวน

ดูสิ่งที่ยังขาดและลำดับงานที่ [Canonical Roadmap](./docs/ROADMAP.md)

## Requirements

- Node.js 20.9 ขึ้นไป
- npm 10 ขึ้นไป
- Docker Desktop พร้อม Docker Compose

## Run

```powershell
npm.cmd install
npm.cmd run dev
```

เปิด `http://127.0.0.1:4173`

เริ่ม PostgreSQL และ FastAPI:

```powershell
Copy-Item .env.example .env
npm.cmd run backend:up
```

API อยู่ที่ `http://127.0.0.1:8000` และ OpenAPI อยู่ที่ `http://127.0.0.1:8000/docs`
กล่องอีเมลทดสอบอยู่ที่ `http://127.0.0.1:8025`

ฐานข้อมูลสำรองเองทุกวันลงโฟลเดอร์ใน `DURISENSE_BACKUP_DIR` วิธีตรวจและกู้คืนอยู่ที่ [infrastructure](./infrastructure/README.md#สำรองและกู้คืนข้อมูล)

## Check

```powershell
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npm.cmd run test:backend
```

## Repository Direction

```text
frontend/                  Next.js App Router + connected identity UI
backend/                   FastAPI identity/session/RBAC/tenant API
services/mqtt-ingestor/    MQTT ingestion (Phase 1D)
services/simulator/        Sensor and relay simulator (Phase 1D/1E)
services/mqtt-access/      Broker accounts, permissions and certificates
services/node-red/         Flows that forward existing sensors during testing
services/orchard-bridge/   Fetches values from the broker of another system on the same server
packages/contracts/        Shared JSON/OpenAPI contracts
infrastructure/            Mosquitto configuration, backup and restore, installation on a server
docs/                      Architecture and delivery notes
tests/                     Cross-service integration and E2E tests
```

รายละเอียดสถาปัตยกรรมอยู่ใน [เอกสารออกแบบ](./docs/phase-1/README.md)
