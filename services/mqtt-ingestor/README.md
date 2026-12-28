# MQTT Ingestor

รับทุกข้อความใต้ `durian/#` แล้ว:

- ตรวจและบันทึก weather, soil และ status ลงฐานข้อมูล; ข้อความที่ไม่ผ่านเข้า quarantine
- ระบุสถานีจาก topic เท่านั้น เพราะ broker ตรวจสิทธิ์ที่ topic; `station_id` ใน payload ที่ไม่ตรงกับ topic เข้า quarantine
- ประเมินกฎแจ้งเตือนหลังบันทึกค่าเซนเซอร์
- อัปเดตสถานะรีเลย์จาก `relay/command_ack` และ `relay/state`
- ทุก 30 วินาที: ปิดคำสั่งรีเลย์ที่ไม่มี ACK เป็น `TIMEOUT` และตรวจสถานีออฟไลน์

ให้รันเพียง instance เดียว เพราะลำดับข้อความรีเลย์และการกันแจ้งเตือนซ้ำใช้ lock ภายใน process
