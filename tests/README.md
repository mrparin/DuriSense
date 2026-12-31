# Cross-service Tests

พื้นที่สำหรับ integration, authorization, MQTT, load และ end-to-end tests

| ไฟล์ | ตรวจอะไร |
| --- | --- |
| `server-accounts.sh` | ติดตั้งระบบใหม่จาก `infrastructure/server` ด้วยข้อมูลจำลอง แล้วตรวจว่าค่าจากสถานีเข้าถึงฐานข้อมูล สำรองและทดลองกู้คืนได้ และแต่ละบริการทำได้เท่าที่บัญชีของมันอนุญาต เสร็จแล้วลบทุกอย่างที่สร้าง |

[GitHub Actions](../.github/workflows/checks.yml) รันไฟล์นี้พร้อมชุดทดสอบของ backend, frontend และตัวแปลงทุกครั้งที่ push

