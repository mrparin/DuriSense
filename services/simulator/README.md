# Sensor and Relay Simulator

จำลองทุก Weather Station ที่ active ในฐานข้อมูล ทั้งค่าเซนเซอร์และบอร์ดรีเลย์ 4 ช่อง ด้วย MQTT contract เดียวกับ hardware จริง
จึงต้องปิดบริการนี้เมื่อเชื่อมบอร์ดจริง ไม่เช่นนั้น simulator จะตอบ ACK แทนบอร์ด

แปลงที่ยังไม่มีอุปกรณ์จะถูกสร้างให้อัตโนมัติ โดยใช้รหัสว่างถัดไปใน tenant: `WS-001`, `SOIL-001`, ...

`DURISENSE_SIMULATOR_RELAY_SCENARIO`: `ack` (ค่าเริ่มต้น), `reject`, `no_ack`, `mismatch`
