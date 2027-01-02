# ติดตั้ง DuriSense บน server

สำหรับ server ที่มีระบบอื่นทำงานอยู่แล้ว คำสั่งทั้งหมดรันในโฟลเดอร์ `infrastructure/server` นี้ ยกเว้นที่เขียนกำกับไว้

## อยู่ร่วมกับระบบเดิม

DuriSense มี container เครือข่าย ฐานข้อมูล และที่เก็บข้อมูลของตัวเองทั้งหมด ไม่ใช้ของระบบเดิมเลย

| เรื่อง | สิ่งที่ตั้งไว้ |
| --- | --- |
| Port | ใช้ `80` และ `443` สำหรับหน้าเว็บ กับ `8883` สำหรับสถานีวัดอากาศ เปลี่ยนได้ใน `.env` ถ้ามี Coolify ใช้ `80` และ `443` อยู่ จะอยู่หลัง Coolify แทน |
| หน่วยประมวลผล | เมื่อเครื่องไม่ว่าง ระบบเดิมได้ใช้ก่อน และแต่ละส่วนใช้ได้ไม่เกิน 1-2 หน่วย |
| หน่วยความจำ | ใช้จริงประมาณ 1 GB ทุกส่วนมีเพดาน รวมกันไม่เกิน 11 GB ถ้าเครื่องหน่วยความจำหมด DuriSense จะถูกปิดก่อนระบบเดิม |
| ที่เก็บ log | ไม่เกิน 50 MB ต่อ container |
| เครือข่าย | กำหนดช่วงที่อยู่ไว้ตายตัว เพื่อไม่ให้ไปทับช่วงของ VPN หรือเครือข่ายของหน่วยงาน |

สิ่งที่กระทบระบบเดิมได้ และ**ไม่ต้องทำ**ในการติดตั้งนี้:

- รัน `docker compose` (`pull`, `up`, `down`) ในโฟลเดอร์ของระบบเดิม
- รัน `docker system prune` หรือ `docker volume prune`
- เริ่ม Docker ใหม่หรืออัปเกรด Docker เพราะทุก container บนเครื่องจะหยุดชั่วคราว

## 1. ตรวจ server

ต้องมี Docker, Compose 2.20 ขึ้นไป หน่วยความจำว่าง 6 GB และดิสก์ว่าง 30 GB

```bash
git clone --branch 02_phase1 https://github.com/mrparin/DuriSense.git durisense
cd durisense/infrastructure/server
./setup.sh check
```

คำสั่งนี้อ่านอย่างเดียว บรรทัดที่ขึ้น `PROBLEM` ต้องแก้ก่อนไปต่อ ถ้า port `80` หรือ `443` มีระบบอื่นใช้อยู่
ให้เลือกแบบที่ตรงกันในข้อ 2 แล้วตรวจอีกครั้งหลังสร้าง `.env`

## 2. ตั้งค่า

```bash
./setup.sh new farm.example.ac.th
```

ใส่ชื่อเว็บจริงแทน `farm.example.ac.th` คำสั่งนี้สร้างไฟล์ `.env` พร้อมรหัสผ่านฐานข้อมูลและกุญแจลับชุดใหม่

| ถ้า port `80` และ `443` | ใช้คำสั่ง |
| --- | --- |
| ว่าง | `./setup.sh new farm.example.ac.th` |
| เป็นของ [Coolify](https://coolify.io) | `./setup.sh new farm.example.ac.th coolify` |
| เป็นของระบบอื่น | `HTTP_PORT=8080 HTTPS_PORT=8443 ./setup.sh new farm.example.ac.th` |

ถ้าจะให้ DuriSense อยู่ใต้ชื่อที่ใช้ร่วมกับเว็บอื่น ให้ใส่ทางเข้าต่อท้ายชื่อ เช่น `./setup.sh new www.example.ac.th/durisense`
เว็บจะเปิดที่ `https://www.example.ac.th/durisense` เปลี่ยนภายหลังได้ที่ `DURISENSE_BASE_PATH` แล้วรัน `docker compose up -d --build`

ถ้า server มีอีกชื่อที่ใช้คู่กัน เช่น แบบมีและไม่มี `www` ให้ใส่ชื่อที่สองใน `DURISENSE_OTHER_NAMES`

จากนั้นเปิด `.env` แล้วกรอกบัญชีอีเมลที่ใช้ส่งการแจ้งเตือน (`DURISENSE_SMTP_...`)
ช่อง `DURISENSE_SMTP_HOST` ต้องเป็นชื่อที่ตรงกับใบรับรองของ server อีเมล เช่น `smtp.example.ac.th` ไม่ใช่หมายเลข IP มิฉะนั้นระบบจะไม่ส่งอีเมล
ใส่อีเมลสำหรับติดต่อเรื่องข้อมูลส่วนตัวใน `DURISENSE_CONTACT_EMAIL` ด้วย ทุกคนที่เปิดหน้านโยบายจะเห็นอีเมลนี้
ถ้าจะให้สมาชิกเข้าสู่ระบบด้วย Google หรือ LINE ได้ ทำตาม[คู่มือนี้](../../docs/operations/social-sign-in.md)หลังติดตั้งเสร็จ
ถ้ามี token ของกรมอุตุนิยมวิทยา ใส่ได้ตาม[คู่มือพยากรณ์อากาศ](../../docs/operations/weather-forecast.md) ถ้าไม่มี การ์ดพยากรณ์จะใช้ Open-Meteo
เก็บสำเนา `.env` ไว้ที่ปลอดภัยนอก server เพราะไฟล์นี้ไม่อยู่ในข้อมูลสำรอง

### เมื่ออยู่หลัง Coolify

DuriSense ไม่แก้ค่าของ Coolify และไม่เปิด port `80` กับ `443` เอง Proxy ของ Coolify อ่านป้ายกำกับ (labels)
ของ container แล้วส่งเฉพาะคนที่เปิดชื่อและทางเข้าของเว็บนี้มาให้ พร้อมขอใบรับรอง HTTPS ให้เอง เว็บอื่นใน Coolify ใช้งานได้เหมือนเดิม

ถ้า firewall ไม่เปิด port `8883` สถานีส่งข้อมูลผ่าน port `443` ได้:

1. เพิ่ม DNS ชื่อ `mqtt.farm.example.ac.th` ให้ชี้มาที่ server
2. ใน `.env` ตั้ง `DURISENSE_MQTT_PUBLIC_HOST=mqtt.farm.example.ac.th` และ `DURISENSE_MQTT_PUBLIC_PORT=443`
3. รัน `docker compose up -d` แล้วใช้ชื่อและ port นี้ในสถานีหรือ Node-RED ที่ช่อง Server Name (SNI) ให้ใส่ชื่อเดียวกัน

### ใบรับรอง HTTPS

ข้ามส่วนนี้ถ้าอยู่หลัง Coolify

ระบบเลือกแบบแรกที่ทำได้ตามลำดับนี้:

1. **Let's Encrypt** ขอและต่ออายุให้เอง ใส่อีเมลใน `DURISENSE_ACME_EMAIL` ใช้ได้เมื่ออินเทอร์เน็ตเข้าถึง port `80` ของ server ได้
2. **ใบรับรองของหน่วยงาน** วาง `fullchain.pem` และ `privkey.pem` ไว้ในโฟลเดอร์ `certificates`
3. **ใบรับรองที่สร้างเอง** ใช้ทดลองได้ทันที แต่ browser จะขึ้นคำเตือน

หลังเปลี่ยนแบบหรือเปลี่ยนไฟล์ ให้รัน `docker compose up -d --force-recreate nginx`

## 3. ทดลองด้วยฐานข้อมูลเปล่า

```bash
docker compose up -d --build
docker compose ps
```

รอประมาณ 2 นาที ทุกบรรทัดต้องขึ้น `Up` และส่วนที่มีการตรวจต้องขึ้น `(healthy)` ส่วน `migrate` ทำงานจบแล้วหยุดเอง จึงไม่อยู่ในรายการ `db-backup` ใช้เวลานานกว่าส่วนอื่น

สร้างบัญชีผู้ดูแลระบบ แล้วเก็บรหัสที่แสดงไว้ เพราะแสดงครั้งเดียว:

```bash
docker compose exec api python -m app.cli create-admin --email admin@example.com
```

ใช้อีเมลที่รับเมลได้จริง ไม่เช่นนั้นจะตั้งรหัสผ่านใหม่เองไม่ได้และไม่ได้รับเมลแจ้งเหตุ ถ้าจะเปลี่ยนภายหลัง:

```bash
docker compose exec api python -m app.cli change-admin-email --from admin@example.com --to admin@example.ac.th
```

รหัสผ่านและรหัส 6 หลักยังเป็นของเดิม แต่ต้องเข้าสู่ระบบใหม่ ระบบจะส่งเมลไปที่อยู่ใหม่หนึ่งฉบับ ให้ดูว่าได้รับ

เปิดหน้าเว็บ เข้าสู่ระบบด้วยบัญชีนี้ แล้วตรวจว่าระบบเดิมยังทำงานครบ:

```bash
docker ps --format 'table {{.Names}}\t{{.Status}}'
```

เวลาในช่อง `Status` ของระบบเดิมต้องเดินต่อเนื่อง ไม่เริ่มนับใหม่

## 4. ย้ายข้อมูลจากเครื่องเดิม

ข้ามข้อนี้ถ้าเริ่มใช้งานใหม่ ค่าจากสถานีที่ส่งผ่าน Node-RED จะรออยู่ใน Node-RED ระหว่างย้าย
แต่จะหายถ้าเริ่ม Node-RED ใหม่ก่อนย้ายเสร็จ

1. **บนเครื่องเดิม** ปิดการรับค่า สำรองข้อมูลชุดสุดท้าย แล้วปิดทั้งระบบ รันในโฟลเดอร์หลักของ repository

   ```bash
   docker compose stop mosquitto simulator
   docker compose exec db-backup bash /backup.sh now
   docker compose stop
   ```

   ต้องปิดระบบเดิมก่อนเปิดระบบใหม่ ไม่เช่นนั้นทั้งสองระบบจะส่งอีเมลแจ้งเตือนซ้ำกัน

2. คัดลอกโฟลเดอร์ข้อมูลสำรองชุดล่าสุด (ชื่อเป็นวันเวลา) ไปไว้ใน `backups` ของโฟลเดอร์นี้บน server

3. **บน server** ล้างข้อมูลที่ทดลองในข้อ 3 คำสั่งนี้ลบฐานข้อมูลของ DuriSense บน server **ใช้เฉพาะก่อนมีข้อมูลจริง**

   ```bash
   docker compose down
   docker volume rm durisense_durisense_db durisense_mqtt_ca durisense_mqtt_broker durisense_mqtt_services durisense_mosquitto_data
   ```

4. กู้คืนข้อมูลลงฐานข้อมูลเปล่า

   ```bash
   docker compose up -d db
   docker compose run --rm db-restore list
   docker compose run --rm db-restore restore 2026-12-29_231309
   docker compose up -d
   ```

5. เปลี่ยนไปใช้กุญแจลับของ server คำสั่งจะถามค่า `DURISENSE_SECRET_KEY` ใน `.env` ของเครื่องเดิม

   ```bash
   docker compose exec api python -m app.cli change-secret-key
   ```

   รหัสผ่านและรหัส 6 หลักของทุกคนใช้ต่อได้ แต่ทุกคนต้องเข้าสู่ระบบใหม่
   และรหัสสำรองชุดเดิมใช้ไม่ได้แล้ว ให้สร้างใหม่ในหน้าความปลอดภัย

6. ใน Node-RED แก้ broker "DuriSense" ให้ชี้ไปที่ชื่อและ port ของ server ชื่อผู้ใช้ รหัสผ่าน และไฟล์ CA ใช้ของเดิม
   แล้วกดลูกศรข้างปุ่ม Deploy เลือก **Modified Nodes** ค่าที่รออยู่จะเข้าระบบใหม่เอง
   **Deploy แบบอื่นจะล้างค่าที่รออยู่ทั้งหมด** รวมถึงแบบ Full ซึ่งเป็นค่าเริ่มต้น

7. เปิดหน้าอากาศและดิน ตรวจว่าค่าล่าสุดเข้ามา แล้วเก็บเครื่องเดิมไว้โดยไม่เปิดระบบอย่างน้อย 1 สัปดาห์

ค่าของสวนที่ใช้ข้อมูลจำลองจะหยุดเดิน ถ้าต้องการให้เดินต่อ ให้ตั้ง `COMPOSE_PROFILES=simulator` ใน `.env`
แล้วรัน `docker compose up -d`

## 5. รับค่าจาก broker ของระบบเดิม

ใช้เมื่อเซนเซอร์ส่งค่าเข้า MQTT broker ของระบบเดิมอยู่แล้ว ตัวแปลงจะอ่านจาก broker นั้นแล้วส่งเข้า DuriSense ให้
โดยไม่ต้องแก้ระบบเดิมหรือเซนเซอร์ วิธีตั้งค่าอยู่ใน [orchard-bridge](../../services/orchard-bridge/README.md#ติดตั้งบน-server)

## 6. ดูแลระบบ

**ปรับเป็นรุ่นใหม่** สำรองข้อมูลก่อนทุกครั้ง:

```bash
docker compose exec db-backup bash /backup.sh now
git pull
docker compose up -d --build
docker compose restart mosquitto
```

คำสั่งสุดท้ายให้ Mosquitto อ่านไฟล์ตั้งค่ารุ่นใหม่ สถานีจะต่อกลับมาเอง
ค่าที่สถานีส่งมาระหว่างเปลี่ยนรุ่นไม่หาย Mosquitto เก็บไว้ให้จนกว่าจะบันทึกลงฐานข้อมูลได้

ถ้าติดตั้งก่อน 31 ธันวาคม 2026 `.env` จะยังไม่มีบัญชีฐานข้อมูลแยกตามบริการ ให้รันสองคำสั่งนี้หนึ่งครั้งหลังปรับรุ่น
แล้วเก็บสำเนา `.env` ใหม่ ([บัญชีฐานข้อมูล](../README.md#บัญชีฐานข้อมูลของแต่ละบริการ)):

```bash
./setup.sh accounts
docker compose up -d
```

**ข้อมูลสำรอง** สร้างทุกวันเวลา 02:00 ในโฟลเดอร์ `backups` ซึ่งอยู่บนดิสก์เดียวกับฐานข้อมูล ถ้าดิสก์เสียจะหายทั้งคู่
ให้คัดลอกออกจาก server เป็นประจำ หรือตั้ง `DURISENSE_BACKUP_DIR` ไปที่ดิสก์อื่น ข้อมูลในนั้นมีข้อมูลส่วนบุคคล
วิธีทำงาน การทดลองกู้คืน และการแจ้งเตือนเมื่อสำรองไม่สำเร็จอยู่ใน [infrastructure](../README.md#สำรองและกู้คืนข้อมูล)

**เมื่อมีปัญหา** ทำตาม[คู่มือรับมือเหตุขัดข้อง](../../docs/operations/incident-runbook.md) เริ่มจากดูว่าส่วนใดผิดปกติ แล้วอ่าน log ของส่วนนั้น:

```bash
docker compose ps
docker compose logs --tail 50 api
```

| อาการ | สาเหตุที่พบบ่อย |
| --- | --- |
| หน้าเว็บขึ้น `502` | `api` หรือ `web` ยังเปิดไม่เสร็จ รอ 1-2 นาที |
| เปิดด้วยหมายเลข IP แล้วถูกพาไปที่ชื่อเว็บ | ตั้งใจไว้ เข้าสู่ระบบได้เฉพาะผ่านชื่อเว็บใน `.env` |
| สถานีต่อไม่ได้ และ Node-RED ขึ้นว่าชื่อไม่ตรงกับใบรับรอง | ชื่อที่สถานีใช้ต้องตรงกับ `DURISENSE_DOMAIN` หรือ `DURISENSE_MQTT_PUBLIC_HOST` |
| browser เตือนเรื่องใบรับรอง | ยังใช้ใบรับรองที่สร้างเอง หรือขอจาก Let's Encrypt ไม่สำเร็จ ดู `docker compose logs nginx` |

**ปิดชั่วคราว** ใช้ `docker compose stop` และเปิดด้วย `docker compose up -d`

**ถอนออกทั้งหมด** คำสั่งนี้ลบฐานข้อมูลของ DuriSense ถาวร เหลือเฉพาะโฟลเดอร์ `backups` ระบบเดิมไม่เปลี่ยน:

```bash
docker compose --profile simulator --profile bridge --profile restore down --volumes
docker image rm durisense-nginx durisense-web durisense-api durisense-mqtt-access durisense-mqtt-ingestor durisense-orchard-bridge
```
