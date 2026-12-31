# Phase 1B Delivery: Identity and Isolation

ตรวจสถานะล่าสุด: 16 สิงหาคม 2026

## Implemented

- FastAPI `/api/v1` พร้อม OpenAPI, error envelope, request ID และ security headers
- PostgreSQL runtime และ Alembic migrations `20260816_01` ถึง `20260816_05`
- Account states `PENDING_VERIFICATION`, `ACTIVE`, `REJECTED`, `SUSPENDED`
- Activation ผ่าน email token หรือ Admin approval พร้อม provenance fields และ status history
- Argon2id password, opaque server-side session, CSRF/Origin protection และ session rotation/revocation
- Login throttling, account lockout, login history, one-time hashed token และ generic recovery response
- Admin provisioning CLI, TOTP enrollment/rotation และ recovery code แบบใช้ครั้งเดียว โดยเก็บ secret แบบเข้ารหัสและ code เป็น hash
- Role + permission RBAC, role change audit และ session revocation หลัง privilege change
- Tenant/Membership scope ที่หา tenant จาก authenticated user และคืน 404 สำหรับ cross-tenant access
- Encrypted transactional email outbox, SMTP worker, exponential retry, delivery status และ Mailpit สำหรับ local delivery evidence
- Next.js Authentication/Profile และ Admin workspace เชื่อม API ผ่าน same-origin rewrite

## Verification

- Backend pytest: 6 tests ผ่าน ครอบคลุม activation, token reuse, CSRF, reset revocation,
  Admin MFA rotation/recovery/approval, encrypted outbox delivery, lockout และ cross-tenant IDOR
- PostgreSQL migration ทำงานจริง และ container `db`/`api` ผ่าน health check
- Frontend lint, TypeScript และ production build ผ่าน 14 routes รวม `/admin/users` และ `/admin/security`
- Browser flow ผ่าน: register -> verify email -> login -> load/update profile
- Responsive inspection ที่ 1715px และ 390px ไม่พบ horizontal overflow

## Completion

Phase 1B ปิดเป็นเสร็จแล้ว งานถัดไปคือ Phase 1C เพื่อสร้าง Farm/Plot/Station/Sensor registry และเพิ่ม farm-level isolation test ส่วน TLS, secure cookie, production SMTP credential, secret injection และ restore drill ต้องยืนยันอีกครั้งใน University Production Readiness Gate ก่อนเปิดระบบจริง

## เพิ่มเติม 31 ธันวาคม 2026

### ประวัติการใช้งานและสมาชิก

| หน้า | ทำอะไรได้ |
| --- | --- |
| `/admin/audit-logs` | ค้นว่าใครทำอะไร เมื่อไร แยกตามกลุ่มและช่วงวัน และดูการเข้าสู่ระบบ ทั้งที่สำเร็จและไม่สำเร็จ |
| `/admin/users` | สมาชิกทั้งหมด บัญชีที่รออนุมัติ และคำขอลบบัญชี |

- บัญชีฐานข้อมูลของ API อ่านและเพิ่มประวัติได้ แต่แก้หรือลบไม่ได้
- ถ้าผู้ดูแลสองคนเปลี่ยนสถานะของบัญชีเดียวกันพร้อมกัน คนที่สองได้ `409 ACCOUNT_STATUS_CHANGED` (เดิมเป็นข้อผิดพลาด 500)

### ขอสำเนาหรือลบข้อมูลส่วนตัว

สมาชิกทำเองที่ `/profile` และต้องใส่รหัสผ่านอีกครั้งทั้งสองอย่าง ผิดได้ 5 ครั้งต่อชั่วโมง

- **ขอสำเนา** ได้ไฟล์ JSON ของข้อมูลที่ผูกกับบัญชี (`POST /users/me/data-export`)
- **ขอลบบัญชี** สร้างคำขอ แล้วผู้ดูแลระบบเป็นผู้ยืนยันการลบ ยกเลิกคำขอได้จนกว่าจะลบ มีอีเมลแจ้งทุกขั้น

เมื่อลบแล้ว:

| ข้อมูล | ผล |
| --- | --- |
| ชื่อ อีเมล รหัสผ่าน และการเข้าสู่ระบบทุกเครื่อง | ลบหรือแทนด้วยค่าที่บอกตัวตนไม่ได้ |
| สวนที่เป็นเจ้าของคนเดียว | ปิดสวน ลบชื่อสวน ชื่อแปลง บันทึก และการแจ้งเตือน ยกเลิกอุปกรณ์ และยกเลิกความยินยอมให้ใช้ข้อมูลวิจัย |
| ค่าที่เซนเซอร์วัดได้ | เก็บไว้ โดยไม่มีสิ่งที่บอกว่าเป็นสวนของใคร |
| ประวัติการใช้งาน | เก็บไว้ แต่ไม่แสดงชื่อเดิม |
| ข้อมูลสำรอง | ยังมีข้อมูลเดิมจนกว่าชุดนั้นจะหมดอายุ ไม่เกินราว 5 สัปดาห์ |

ระบบยังไม่ยอมลบในกรณีต่อไปนี้: บัญชีผู้ดูแลระบบ สวนที่มีสมาชิกคนอื่นใช้อยู่ และสวนที่มีปั๊มกำลังทำงาน

ผู้รับผิดชอบด้าน PDPA ยังไม่ได้ตรวจเงื่อนไขเหล่านี้ โดยเฉพาะการเก็บค่าจากเซนเซอร์ไว้หลังลบบัญชี

โค้ดอยู่ที่ `backend/app/domains/{administration,privacy}` และ migration `20261231_32`

## Architecture Note

Active sessions ระยะแรกเก็บใน PostgreSQL เพื่อให้ migration, revoke และ security history
ทำงานเป็น transaction เดียวกัน Redis จะเพิ่มเมื่อมีหลักฐานด้าน latency/scale โดยไม่เปลี่ยน
opaque cookie contract
