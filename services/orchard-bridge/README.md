# Orchard Bridge

ตัวแปลงที่ดึงค่าจาก MQTT broker ของระบบอื่น แล้วส่งเข้า DuriSense บน server เดียวกัน
ใช้กับชุดเซนเซอร์ที่ส่งเข้า DuriSense เองไม่ได้ จึงไม่ต้องเปิด Raspberry Pi ที่รัน Node-RED ไว้ตลอดเวลา

```text
เซนเซอร์ในสวน -> broker เดิม -> orchard-bridge -> Mosquitto ของ DuriSense
```

- รับข้อความรูปแบบเดียวกับ[ชุดเซนเซอร์อากาศและดิน](../node-red/README.md#ชุดเซนเซอร์อากาศและดิน) และใช้โค้ดชุดเดียวกับ flow ใน Node-RED
- อ่านจาก broker เดิมอย่างเดียว ไม่ส่งข้อความและไม่ทิ้งคิวไว้ที่นั่น
- ถ้าส่งเข้า DuriSense ไม่ได้ จะเก็บค่าไว้ในดิสก์ 7 วันแล้วส่งต่อเอง ค่าไม่หายเมื่อเริ่มใหม่หรือไฟดับ
- เปิดพร้อมกับ flow ใน Node-RED ได้ ค่าของรอบเดียวกันมีรหัสข้อความเดียวกัน DuriSense จึงเก็บครั้งเดียว
- บัญชี `durisense-bridge` เขียนได้เฉพาะค่าอากาศและดินของสถานีที่ตั้งไว้ อ่านอะไรไม่ได้

ค่าที่ broker เดิมส่งออกมาตอนที่ตัวแปลงหยุดทำงานจะหาย ยกเว้นข้อความล่าสุดที่ broker นั้นเก็บไว้ (retained)
ตัวแปลงหนึ่งตัวใช้ได้กับหนึ่งสถานี

## ติดตั้งบน server

ต้องเพิ่มสถานีและเซนเซอร์ดินในหน้า **อุปกรณ์** ไว้แล้ว จากนั้นทำในโฟลเดอร์ `infrastructure/server`

1. กรอกใน `.env`

   | ค่า | ใส่อะไร |
   | --- | --- |
   | `DURISENSE_BRIDGE_SOURCE` | ที่อยู่ของ broker เดิม ถ้าอยู่บน server เดียวกันใช้ `mqtt://host.docker.internal:1883` |
   | `DURISENSE_BRIDGE_SOURCE_TOPIC` | topic ที่เซนเซอร์ส่งเข้า broker เดิม |
   | `DURISENSE_BRIDGE_SOURCE_USERNAME`, `DURISENSE_BRIDGE_SOURCE_PASSWORD` | ชื่อผู้ใช้และรหัสผ่านของ broker เดิม เว้นว่างถ้าไม่มี |
   | `DURISENSE_BRIDGE_TOPIC` | หัวข้อขึ้นต้นของสถานี รูปแบบ `durian/.../.../.../รหัสสถานี` ค่าเดียวกับ `DURISENSE_TOPIC` ใน Node-RED |
   | `DURISENSE_BRIDGE_SOIL_SENSOR` | รหัสเซนเซอร์ดิน |
   | `COMPOSE_PROFILES` | เพิ่ม `bridge` ถ้ามีค่าอื่นอยู่ให้คั่นด้วยจุลภาค เช่น `simulator,bridge` |

2. เปิดตัวแปลง

   ```bash
   docker compose up -d --build
   docker compose logs orchard-bridge
   ```

   ต้องเห็น `DuriSense: connected` และ `sensors: connected`

3. รอเซนเซอร์ส่งรอบถัดไป แล้วตรวจค่าใหม่ในหน้า **อากาศและดิน**
4. ถ้าเคยส่งผ่าน Node-RED ให้ปิดแท็บของชุดเซนเซอร์นี้ใน Node-RED เมื่อเห็นว่าค่าเข้าครบทุกรอบแล้ว

| ใน log | ความหมาย |
| --- | --- |
| `sensors: cannot connect` | ต่อ broker เดิมไม่ได้ ตรวจที่อยู่ ชื่อผู้ใช้ รหัสผ่าน และ firewall ของ server |
| `sensors: may not read` | บัญชีของ broker เดิมไม่มีสิทธิ์อ่าน topic นี้ |
| ต่อได้ทั้งสองฝั่งแต่หน้าเว็บไม่มีค่าใหม่ | `DURISENSE_BRIDGE_TOPIC` ไม่ตรงกับสถานี ดู `docker compose logs mqtt-access` |

## แก้ไขและทดสอบ

การแปลงค่าอยู่ใน `node-sensor-bridge.js` และ `queue.js` ของ [services/node-red](../node-red/README.md#แก้ไข-flow)

```bash
cd services/orchard-bridge
npm ci
npm test
```
