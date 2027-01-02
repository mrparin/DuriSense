# DuriSense Canonical Roadmap

เอกสารนี้เป็นแผนดำเนินการและสถานะจริงของโครงการ โดยใช้หลักอ้างอิงดังนี้:

1. `prompt.md` เป็นข้อกำหนดผลิตภัณฑ์ ความปลอดภัย โครงสร้างข้อมูล และ acceptance criteria
2. `structure.md` เป็นสถาปัตยกรรมและชื่อ Phase หลักของโครงการ
3. `docs/phase-*` เป็นบันทึกงานที่ส่งมอบ ไม่ใช้กำหนดเลข Phase ใหม่

## สถานะปัจจุบัน

วันที่ตรวจสถานะ: 2 มกราคม 2027 งานทั้งหมดอยู่ใน branch `02_phase1`

รายงานงานรอบล่าสุดและรายการที่รอตัดสินใจ: [2 มกราคม 2027](./reports/2027-01-02.md) ก่อนหน้านี้: [1 มกราคม 2027](./reports/2027-01-01.md), [31 ธันวาคม 2026](./reports/2026-12-31.md), [29 ธันวาคม 2026](./reports/2026-12-29.md) และ [รอบที่ 2](./reports/2026-12-29-2.md)

งานล่าสุด:

| วันที่ | งาน | รายละเอียด |
| --- | --- | --- |
| 2 ม.ค. 2027 | เลิกใช้เกณฑ์ให้น้ำเริ่มต้น 45% และเลิกให้ VPD เลื่อนเกณฑ์ ระบบแนะนำตัวเลขจากเซนเซอร์ของแต่ละแปลงแทน | [Phase 3B](./phase-3/03-phase-3b-soil-moisture-forecast.md#11-เกณฑ์ให้น้ำของแต่ละแปลง) |
| 2 ม.ค. 2027 | หน้าอากาศและดินขึ้นคำแนะนำให้น้ำของแต่ละแปลงก่อน เมนูบนมือถือมีชื่อ และกราฟย้อนหลังเป็นเส้นต่อเนื่อง | [รายงาน](./reports/2027-01-02.md#13-คำแนะนำให้น้ำอยู่บนสุด-และเมนูบนมือถือ) |
| 2 ม.ค. 2027 | หน้าสวนและหน้าอากาศบอกตรงตามจริงเมื่อโหลดไม่สำเร็จ ไม่แสดงข้อมูลของสวนอื่นตอนสลับสวน และแก้แปลงได้ตรงแถวของแปลง | [รายงาน](./reports/2027-01-02.md#12-ตรวจการใช้งานสองหน้าและแก้รอบแรก) |
| 2 ม.ค. 2027 | เปลี่ยนระยะของต้นและใช้เวลาให้น้ำที่แนะนำได้จากหน้าอากาศและดิน และจัดฟอร์มแปลงให้สั้นลง | [Phase 3B](./phase-3/03-phase-3b-soil-moisture-forecast.md#1-ใช้งานอย่างไร) |
| 2 ม.ค. 2027 | จำกัดความถี่ของอีเมลแจ้งเตือนเพื่อไม่ให้ดูเหมือนสแปม | [Phase 2A](./phase-2/01-phase-2a-alerts-delivery.md#42-ส่งเมื่อไร) |
| 2 ม.ค. 2027 | เตือนเมื่อคาดว่าแทบไม่มีฝน 7 วัน | [Phase 3B พยากรณ์อากาศ](./phase-3/05-phase-3b-weather-forecast.md#42-ไม่มีฝนหลายวัน) |
| 2 ม.ค. 2027 | ส่งอีเมลบอกผู้ดูแลระบบเมื่อ token ของกรมอุตุนิยมวิทยาใกล้หมดอายุหรือใช้ไม่ได้ | [คู่มือ](./operations/weather-forecast.md#3-เมื่อระบบส่งอีเมลเรื่อง-token) |
| 2 ม.ค. 2027 | ตรวจใบรับรองของ server อีเมลก่อนส่งรหัสผ่านและอีเมล | [Phase 2A](./phase-2/01-phase-2a-alerts-delivery.md#44-ข้อควรรู้) |
| 2 ม.ค. 2027 | ปิดงานพัฒนา Phase 4A ไว้ที่ Google และ LINE ไม่ทำ Facebook และพักการแจ้งเตือนทาง SMS | [Phase 4A](./phase-4/01-phase-4a-social-sign-in.md) |
| 2 ม.ค. 2027 | คู่มือเปิดบริการเข้าสู่ระบบด้วย Google และ LINE สำหรับผู้รับช่วงงาน | [คู่มือ](./operations/social-sign-in.md) |
| 2 ม.ค. 2027 | สมัครและเข้าสู่ระบบด้วย LINE ผูกบัญชีและเข้าสู่ระบบกับ LINE จริงได้แล้ว รอทดสอบการสมัครใหม่และมือถือ | [Phase 4A](./phase-4/01-phase-4a-social-sign-in.md#13-ผลของขั้นที่-4-line) |
| 2 ม.ค. 2027 | คำแนะนำและการแจ้งเตือนให้น้ำบอกด้วยว่ารอฝนได้ไหม | [Phase 3B ความชื้นดิน](./phase-3/03-phase-3b-soil-moisture-forecast.md#71-รอฝนได้ไหม) |
| 2 ม.ค. 2027 | แถบเตือนฝนหนักและลมแรงในหน้าอากาศและดิน | [Phase 3B พยากรณ์อากาศ](./phase-3/05-phase-3b-weather-forecast.md#4-เตือนล่วงหน้าเรื่องฝนหนักและลมแรง) |
| 2 ม.ค. 2027 | สวนใหม่ทุกสวนได้รับแจ้งเมื่อสถานีขาดการติดต่อเกิน 30 นาที โดยไม่ต้องตั้งเอง | [รายงาน](./reports/2027-01-02.md) |
| 2 ม.ค. 2027 | เตือนล่วงหน้าเรื่องฝนหนักและลมแรงจากพยากรณ์ ปิดเปิดได้แยกสวน | [Phase 3B พยากรณ์อากาศ](./phase-3/05-phase-3b-weather-forecast.md#4-เตือนล่วงหน้าเรื่องฝนหนักและลมแรง) |
| 1 ม.ค. 2027 | พยากรณ์อากาศ 7 วันของตำบลที่สวนตั้งอยู่ จากกรมอุตุนิยมวิทยาและ Open-Meteo และเก็บไว้เทียบกับสถานี | [Phase 3B พยากรณ์อากาศ](./phase-3/05-phase-3b-weather-forecast.md) |
| 31 ธ.ค. 2026 | แต่ละบริการบน server มีบัญชีฐานข้อมูลของตัวเองที่ทำได้เท่าที่จำเป็น และชุดทดสอบใช้สิทธิ์เดียวกันนี้ | [บัญชีฐานข้อมูล](../infrastructure/README.md#บัญชีฐานข้อมูลของแต่ละบริการ) |
| 31 ธ.ค. 2026 | GitHub Actions ตรวจโค้ด ชุดทดสอบ migration ไลบรารี และการติดตั้งบน server เริ่มทำงานเมื่อ push ครั้งแรก | `.github/workflows/checks.yml` |
| 31 ธ.ค. 2026 | คู่มือรับมือเหตุขัดข้อง | [คู่มือ](./operations/incident-runbook.md) |
| 31 ธ.ค. 2026 | ปรับรุ่น Next.js, FastAPI และ cryptography เพื่อปิดช่องโหว่ที่ประกาศแล้ว | [รายงาน](./reports/2026-12-31.md) |
| 31 ธ.ค. 2026 | สมาชิกขอสำเนาหรือขอลบข้อมูลของตัวเองได้ และผู้ดูแลระบบดำเนินการลบให้ | [Phase 1B](./phase-1/08-phase-1b-delivery.md#เพิ่มเติม-31-ธันวาคม-2026) |
| 31 ธ.ค. 2026 | หน้าผู้ดูแลระบบสำหรับสมาชิก สวน อุปกรณ์ และประวัติการใช้งาน | [Phase 1B](./phase-1/08-phase-1b-delivery.md#เพิ่มเติม-31-ธันวาคม-2026), [Phase 1C](./phase-1/09-phase-1c-progress.md#เพิ่มเติม-31-ธันวาคม-2026) |
| 31 ธ.ค. 2026 | วันครบกำหนดสอบเทียบครั้งถัดไป และจำนวนเซนเซอร์ดินสูงสุดต่อสถานี | [Phase 1C](./phase-1/09-phase-1c-progress.md#เพิ่มเติม-31-ธันวาคม-2026) |
| 31 ธ.ค. 2026 | บันทึกชนิดหน้าสัมผัส `NO`/`NC` และสถานะหลังไฟดับของแต่ละช่องปั๊ม | [Phase 1E ข้อ 2.8](./phase-1/11-phase-1e-delivery.md#28-เพิ่มเติม-31-ธันวาคม-2026-ชนิดหน้าสัมผัสและสถานะหลังไฟดับ) |
| 31 ธ.ค. 2026 | แสดงพลังงานแสงอาทิตย์เป็น W/m² ที่ประมาณจากความเข้มแสง ทั้งค่าปัจจุบัน กราฟย้อนหลัง และรายงาน | [Phase 3B ค่าที่คำนวณจากข้อมูลวัด](./phase-3/02-phase-3b-derived-metrics.md) |
| 30 ธ.ค. 2026 | ตัวแปลงที่ดึงค่าจาก broker ของระบบเดิมบน server โดยไม่ต้องเปิด Raspberry Pi ไว้ เปิดใช้บน server แล้ว 31 ธันวาคม 2026 | [Orchard Bridge](../services/orchard-bridge/README.md) |
| 30 ธ.ค. 2026 | ค่าจากสถานีไม่หายเมื่อฐานข้อมูล ตัวรับข้อมูล หรือ Mosquitto หยุดทำงานชั่วคราว ทดสอบกรณีไฟดับทั้งระบบแล้ว | [MQTT Ingestor](../services/mqtt-ingestor/README.md) |
| 30 ธ.ค. 2026 | ย้ายระบบและข้อมูลทั้งหมดขึ้น server จริง | [ติดตั้งบน server](../infrastructure/server/README.md) |
| 30 ธ.ค. 2026 | ชุดติดตั้งบน server ที่มีระบบอื่นอยู่แล้ว: หน้าเว็บผ่าน Nginx และ HTTPS, อยู่หลัง Coolify ได้, เพดานทรัพยากรของทุกส่วน, ตัวตรวจ server ก่อนติดตั้ง และวิธีย้ายข้อมูลพร้อมเปลี่ยนกุญแจลับ ทดสอบทั้งชุดบนเครื่องทดสอบแล้ว | [ติดตั้งบน server](../infrastructure/server/README.md) |
| 30 ธ.ค. 2026 | แจ้งที่กระดิ่งและอีเมลเมื่อแบตเตอรี่ของสถานีอ่อน รับทั้งแบบเปอร์เซ็นต์และแบบที่บอกได้แค่ปกติหรืออ่อน | [Phase 2A ข้อ 5](./phase-2/01-phase-2a-alerts-delivery.md) |
| 30 ธ.ค. 2026 | ส่งอีเมลถึงผู้ดูแลเมื่อสำรองข้อมูลไม่สำเร็จ และแสดงผลการสำรองในหน้าสถานะการรับข้อมูล | [ตรวจและสั่งเอง](../infrastructure/README.md#ตรวจและสั่งเอง) |
| 30 ธ.ค. 2026 | ทุกบริการเปิดเองเมื่อ Docker เริ่มทำงาน เช่น หลังไฟดับ และ simulator ส่งทุก 1 นาที (เดิม 10 วินาที) เพื่อลดพื้นที่เก็บข้อมูล | [หลังไฟดับหรือเปิดเครื่องใหม่](../infrastructure/README.md#หลังไฟดับหรือเปิดเครื่องใหม่) |
| 30 ธ.ค. 2026 | เปลี่ยนฐานข้อมูลเป็น TimescaleDB ตามแบบสถาปัตยกรรม ข้อมูลเซนเซอร์ที่เก่ากว่าราว 6 สัปดาห์ถูกบีบอัดเหลือราว 1 ใน 10 | [TimescaleDB](./phase-1/12-timescaledb-trial.md) |
| 30 ธ.ค. 2026 | หน้าปั๊มน้ำบอกเวลาให้น้ำที่คำนวณตามระยะของต้น และขึ้นว่า "ยังไม่เคยแจ้งสถานะ" พร้อมล็อกการสั่งเปิด จนกว่ากล่องควบคุมจะแจ้งสถานะครั้งแรก | [Phase 3B ขั้นที่ 2 ข้อ 8](./phase-3/03-phase-3b-soil-moisture-forecast.md), [Phase 1E ข้อ 2.7](./phase-1/11-phase-1e-delivery.md) |
| 30 ธ.ค. 2026 | เลือกได้แยกแต่ละแปลงว่าคนสั่งให้น้ำเองหรือให้ระบบสั่งปั๊ม แบบระบบสั่งใช้ได้เฉพาะสวนข้อมูลจำลอง และกลับเป็นคนสั่งเองเมื่อปั๊มไม่ตอบหรือดินไม่เปียก | [Phase 3B ขั้นที่ 2 ข้อ 8](./phase-3/03-phase-3b-soil-moisture-forecast.md) |
| 30 ธ.ค. 2026 | แจ้งที่กระดิ่งและอีเมลเมื่อถึงเวลาให้น้ำ พร้อมจำนวนนาทีจากหัวจ่ายและระยะของต้น เพิ่มระยะกักโศกและชักนำตาดอก และหยุดแนะนำเมื่อค่าความชื้นดินผิดปกติ ระบบบอกคน ไม่สั่งปั๊มเอง | [Phase 3B ขั้นที่ 2 ข้อ 3.1, 4.1 และ 7](./phase-3/03-phase-3b-soil-moisture-forecast.md) |
| 29 ธ.ค. 2026 | สำรองฐานข้อมูลทุกวันไปยังดิสก์อีกลูก ทดลองกู้คืนเองทุกสัปดาห์ และซ้อมกู้คืนลงระบบเปล่าแล้ว | [สำรองและกู้คืนข้อมูล](../infrastructure/README.md#สำรองและกู้คืนข้อมูล) |
| 29 ธ.ค. 2026 | เตือนที่กระดิ่งและอีเมลเมื่อปั๊มควรปิดแล้ว แต่อุปกรณ์ยังไม่ยืนยันว่าปิด | [Phase 1E ข้อ 2.5](./phase-1/11-phase-1e-delivery.md#25-เพิ่มเติม-29-ธันวาคม-2026-เตือนเมื่อปั๊มไม่ยืนยันว่าปิดแล้ว) |
| 29 ธ.ค. 2026 | สวนที่ใช้ข้อมูลจำลองมีป้ายบอกทุกหน้า ข้อมูลจำลองไม่เข้าไปปนในสวนที่มีอุปกรณ์จริง และหน้าเว็บจำสวนที่เลือกล่าสุด | [Phase 1D ข้อ 4.2](./phase-1/10-phase-1d-delivery.md#42-ในหน้าอุปกรณ์) |
| 29 ธ.ค. 2026 | สอบเทียบเซนเซอร์ดินแยกตามค่าที่วัดได้ ผลจากน้ำยา pH จึงไม่ไปเปลี่ยนค่า EC และความชื้น | [Phase 1C](./phase-1/09-phase-1c-progress.md#เพิ่มเติม-29-ธันวาคม-2026-สอบเทียบแยกตามค่าที่วัด) |
| 29 ธ.ค. 2026 | สถานีที่เพิ่งเพิ่มขึ้นสถานะ "ยังไม่เคยส่งข้อมูล" แทน "ขาดการติดต่อ" และกราฟเริ่มที่อุณหภูมิอากาศเมื่อสวนไม่มีเซนเซอร์ดิน | [Phase 2B ข้อ 4](./phase-2/02-phase-2b-device-health-and-data-gap.md) |
| 29 ธ.ค. 2026 | รับข้อมูลสดจากเซนเซอร์จริงได้แล้วผ่าน Node-RED: ชุดเซนเซอร์อากาศและดินในสวน และสถานีตรวจอากาศตัวใหม่ที่ทดลองในบ้าน | [ส่งค่าจาก Node-RED](../services/node-red/README.md) |
| 29 ธ.ค. 2026 | รับยอดฝนสะสม ลมกระโชก และรังสียูวีจากสถานี แสดงฝนต่อชั่วโมงและต่อวันในหน้าอากาศและดิน รายงาน และไฟล์ส่งออก พร้อม flow สำหรับส่งค่าจาก Node-RED | [Phase 3B ปริมาณน้ำฝน](./phase-3/04-phase-3b-rainfall.md) |
| 29 ธ.ค. 2026 | ตั้งระยะของต้นแยกแต่ละแปลงได้ ปริมาณน้ำที่แนะนำเปลี่ยนตามระยะและเผื่อน้ำสูญเสีย 30% และระบบหยุดเตือนให้น้ำในระยะงดน้ำก่อนออกดอก | [Phase 3B ขั้นที่ 2 ข้อ 3](./phase-3/03-phase-3b-soil-moisture-forecast.md) |
| 29 ธ.ค. 2026 | กรอกสเปกหัวจ่ายน้ำ รอบให้น้ำ และความกว้างของพุ่มใบแยกแต่ละแปลงได้ แล้วระบบบอกว่าเปิดน้ำแต่ละครั้ง ต้นหนึ่งได้กี่ลิตร พอใช้กี่วัน และควรเปิดกี่นาที พร้อมการ์ดคำแนะนำจาก VPD และ pH ที่เปลี่ยนสีตามระดับ | [Phase 3B ขั้นที่ 2 ข้อ 3](./phase-3/03-phase-3b-soil-moisture-forecast.md) |
| 29 ธ.ค. 2026 | พยากรณ์ความชื้นดินล่วงหน้า 24 ชั่วโมง พร้อมคำแนะนำการให้น้ำที่ดูความชื้นดินคู่กับ VPD และตั้งเกณฑ์ให้น้ำแยกแต่ละแปลงได้ | [Phase 3B ขั้นที่ 2](./phase-3/03-phase-3b-soil-moisture-forecast.md) |
| 29 ธ.ค. 2026 | หน้าอากาศและดินแสดง VPD และจุดน้ำค้างพร้อมสูตร และแก้ VPD ต่อช่วงเวลาในไฟล์รายงานที่เคยต่ำกว่าจริง | [Phase 3B ขั้นที่ 1](./phase-3/02-phase-3b-derived-metrics.md) |
| 29 ธ.ค. 2026 | ไม่สั่งเปิดปั๊มเมื่อสถานีขาดการติดต่อ แต่ยังสั่งปิดได้ | [Phase 1E ข้อ 2.4](./phase-1/11-phase-1e-delivery.md) |
| 29 ธ.ค. 2026 | ส่งอีเมลแจ้งเตือน และใช้ระดับกับช่วงเวลาห้ามรบกวนที่ผู้ใช้ตั้งไว้จริง | [Phase 2A ข้อ 4](./phase-2/01-phase-2a-alerts-delivery.md) |
| 29 ธ.ค. 2026 | ติดตั้งระบบใหม่จากฐานข้อมูลเปล่าได้ | `backend/migrations/versions` |
| 29 ธ.ค. 2026 | การรับส่งข้อมูลของอุปกรณ์เข้ารหัสและใช้รหัสผ่านแยกรายสถานี แต่ละสถานีส่งและรับได้เฉพาะหัวข้อของตัวเอง | [Phase 1D ข้อ 4](./phase-1/10-phase-1d-delivery.md) |
| 28 ธ.ค. 2026 | ค่าเฉลี่ยรายวันในรายงาน ไฟล์ และกราฟ นับตั้งแต่เที่ยงคืนตามเวลาของสวน | [Phase 2C ข้อ 6](./phase-2/03-phase-2c-reports-and-export.md) |
| 28 ธ.ค. 2026 | กราฟในหน้าอากาศและดินวางจุดตามเวลาจริง และเว้นช่วงที่ไม่มีข้อมูล | [Phase 2C ข้อ 6](./phase-2/03-phase-2c-reports-and-export.md) |
| 28 ธ.ค. 2026 | หน้าการแจ้งเตือนพอดีกับจอมือถือ และแท็บที่เปิดอยู่มีเส้นใต้ | `frontend/components/farmer/alerts-manager.tsx` |
| 28 ธ.ค. 2026 | หน้าอุปกรณ์และการตรวจสถานีขาดการติดต่อเร็วเท่าเดิมแม้สถานีเงียบไปนาน | [Phase 2B ข้อ 3](./phase-2/02-phase-2b-device-health-and-data-gap.md) |
| 28 ธ.ค. 2026 | แท็บ "ตั้งค่าการแจ้งเตือน" เปิดและบันทึกได้ | [Phase 2A ข้อ 3](./phase-2/01-phase-2a-alerts-delivery.md) |
| 28 ธ.ค. 2026 | หน้าอากาศและดินบอกเวลาที่แต่ละสถานีวัดล่าสุด แยกจากเวลาที่โหลดข้อมูล | `frontend/components/farmer/telemetry-dashboard.tsx` |
| 28 ธ.ค. 2026 | สถานะ "ควรตรวจสอบ" ขึ้นเมื่อไม่ได้รับข้อมูลเกิน 25 นาที (เดิม 15) เพื่อรองรับอุปกรณ์ที่ส่งทุก 10 นาที | [Phase 2B](./phase-2/02-phase-2b-device-health-and-data-gap.md) |
| 28 ธ.ค. 2026 | หน้าอากาศและดิน กราฟ และรายงานโหลดเร็วขึ้น และทดสอบกับข้อมูล 11.1 ล้านค่า | [Phase 2C ข้อ 5](./phase-2/03-phase-2c-reports-and-export.md) |
| 26 ธ.ค. 2026 | กราฟในหน้ารายงานเว้นช่วงที่ไม่มีข้อมูล แทนการลากเส้นข้าม และหน้ารายงานพอดีกับจอมือถือ | [Phase 2C ข้อ 4](./phase-2/03-phase-2c-reports-and-export.md) |
| 26 ธ.ค. 2026 | รายงานนับค่าดินจากเซนเซอร์ที่สอบเทียบแล้ว | [Phase 2C ข้อ 4](./phase-2/03-phase-2c-reports-and-export.md) |
| 25 ธ.ค. 2026 | Phase 3A: ให้ใช้ข้อมูลเพื่องานวิจัย | [Phase 3A](./phase-3/01-phase-3a-research-data.md) |
| 25 ธ.ค. 2026 | ตั้งชื่อช่องปั๊ม ตั้งเวลาเปิดปิด และเตือนที่กระดิ่งเมื่อเปิดตามเวลาไม่สำเร็จ | [Phase 1E](./phase-1/11-phase-1e-delivery.md) |
| 25 ธ.ค. 2026 | ยืนยันสถานะรีเลย์จากอุปกรณ์ และความพร้อมก่อนต่อบอร์ดจริง | [Device Readiness](./phase-2/04-device-readiness-update.md) |

สถานะแต่ละ Phase เทียบกับข้อกำหนดใน `prompt.md` และ `structure.md` (ทบทวนกับโค้ด 31 ธันวาคม 2026):

- **เสร็จ** ทำครบตามข้อกำหนดของ Phase นั้น
- **ใช้งานได้ ยังไม่ครบ** ส่วนหลักทำงานและทดสอบแล้ว แต่ข้อกำหนดบางข้อยังไม่มี ดู [ข้อกำหนดที่ยังไม่มี](#ข้อกำหนดที่ยังไม่มี)
- **ร่างแผน** มีเอกสารแผนแล้ว ยังไม่ได้เริ่มทำ

| Phase / Milestone | สถานะ | ขอบเขต |
| --- | --- | --- |
| Preparation: Architecture | เสร็จ | Requirement, ADR, architecture, data model, MQTT/API/screen contract และ UI direction |
| Phase 1A: Frontend Foundation | เสร็จ | Scaffold, tokens, Landing/About/Guide, Authentication UI states, Reset Password และ Profile simulation |
| Phase 1B: Identity and Isolation | เสร็จ | Identity, Admin approval UI, SMTP outbox, MFA lifecycle, RBAC, tenant isolation, ประวัติการใช้งาน และการขอสำเนาหรือลบข้อมูลส่วนตัว; หน้านโยบายความเป็นส่วนตัวอยู่ใน Phase 4A |
| Phase 1C: Farm and Device Registry | เสร็จ | Registry, Farm membership, Calibration พร้อมวันครบกำหนด, Edit/Archive UI และหน้าผู้ดูแลระบบสำหรับสวนและอุปกรณ์ |
| Phase 1D: Telemetry Vertical Slice | ใช้งานได้ ยังไม่ครบ | Mosquitto, MQTT ingestion, validation, PostgreSQL กับตารางสรุปทุก 5 นาที, simulator, Farmer dashboard และ Admin monitor |
| Phase 1E: Relay Control and Activity Tracking | ใช้งานได้ ยังไม่ครบ | Relay command/ACK, pulse timers พร้อม live countdown, 4-channel control รายแปลง, audit trail และ farm activity logs |
| Phase 2A: Alert Rules & Notifications | ใช้งานได้ ยังไม่ครบ | กฎเตือนภัย, hysteresis/debounce, วงจรชีวิตเหตุการณ์ (Open/Ack/Resolve), In-app bell, quiet hours และ preferences |
| Phase 2B: Device Health & Data Gap | เสร็จ | ตรวจจับสถานีออฟไลน์, รายงานข้อมูลขาดช่วง (Data gap report), data quality, battery/RSSI health |
| Phase 2C: Export & Summary Reports | เสร็จ | ส่งออกข้อมูล CSV/XLSX แบบหลายชีต, รายงานสรุปภาพรวมรายวัน/สัปดาห์/เดือน, ค่า VPD และประวัติการส่งออก |
| Phase 3A: Research Data | ใช้งานได้ ยังไม่ครบ | ความยินยอมของเจ้าของสวน, คำขอและการอนุมัติ, รหัสแทนชื่อ และที่มาของข้อมูล; ข้อความขอความยินยอมยังเป็นฉบับร่าง |
| Phase 3B: Analytics, Recommendation and Automation | กำลังทำ | ค่าที่คำนวณจากข้อมูลวัด ปริมาณน้ำฝน และพยากรณ์ความชื้นดินพร้อมคำแนะนำและการแจ้งเตือนให้น้ำเสร็จแล้ว; ให้ระบบสั่งปั๊มได้เฉพาะสวนข้อมูลจำลอง; เกณฑ์ให้น้ำรอผู้เชี่ยวชาญยืนยัน และ automation กับบอร์ดจริงต้องผ่าน risk assessment |
| Phase 4A: Social Sign-in | พัฒนาเสร็จ เหลือทดสอบการสมัครใหม่และมือถือ | หน้านโยบาย การบันทึกการยอมรับเงื่อนไข และโครงเข้าสู่ระบบด้วยบัญชีอื่นใช้งานบน server แล้ว; ปุ่ม Google และ LINE ใช้งานบน server แล้ว; ไม่ทำ Facebook ([แผนและผล](./phase-4/01-phase-4a-social-sign-in.md)) |
| Production Readiness: ใช้งานบน server จริง | กำลังทำ | ติดตั้งและย้ายข้อมูลขึ้น server จริงแล้ว 30 ธันวาคม 2026; ที่เหลืออยู่ใน [ก่อนเปิดให้คนทั่วไปใช้](#ก่อนเปิดให้คนทั่วไปใช้) |

ทุก Phase ทดสอบกับ simulator และเซนเซอร์จริง 2 จุด ยังไม่เคยสั่งรีเลย์จริง

## Phase 1: Foundation and Vertical Slice

Phase 1 จะถือว่าเสร็จเมื่อ vertical slice ใน `prompt.md` และ `structure.md` ทำงานจริงครบตั้งแต่
สมัครสมาชิกจนถึงรับ telemetry, แสดง Dashboard, ส่งคำสั่งรีเลย์, รับ ACK/reported state
และแยกสิทธิ์ข้อมูลระหว่างสวนได้

### Phase 1A: Frontend Foundation — Complete

- Next.js App Router, TypeScript, design tokens และ responsive public UI
- Landing page ที่ไม่เปิดเผยข้อมูลสวน พร้อมข้อมูลแพลตฟอร์ม อุปกรณ์ คู่มือ และช่องทางติดต่อ
- Login, Register, Verify Email, Registration Status, Forgot/Reset Password และ Profile UI
- UI states ตาม screen contract: loading, success, invalid, pending, active, rejected, suspended และ rate-limited
- ณ วันที่ปิด Phase 1A ทุก flow เป็น simulation; Phase 1B ได้แทนที่ Authentication/Profile ด้วย API จริงแล้ว

### Phase 1B: Identity and Isolation — Complete

ส่งมอบแล้ว:

- FastAPI application, error envelope, request ID, health check และ OpenAPI contract
- PostgreSQL + Alembic migrations สำหรับ user, role, permission, session, token, account status, tenant, membership, audit และ email outbox
- Register, email verification, Admin approval/reject/suspend, login/logout, session rotation, reset password และ profile
- Opaque HttpOnly session cookie, CSRF + Origin check, Argon2id, encrypted Admin TOTP secret, rate limit, lockout และ login history
- Permission-backed RBAC, role reassignment พร้อม revoke session และ tenant isolation test ที่คืน 404 เมื่อข้าม tenant
- Frontend Authentication/Profile เชื่อม API จริงผ่าน same-origin rewrite และผ่าน browser flow บน desktop/mobile
- SMTP worker จาก encrypted transactional outbox พร้อม exponential retry, delivery status และ Mailpit สำหรับหลักฐานใน local environment
- Admin provisioning CLI, TOTP enrollment/rotation, one-time recovery code และ session revocation หลังหมุน MFA
- Admin workspace สำหรับดูคิวสมาชิก อนุมัติ ปฏิเสธ และจัดการความปลอดภัย บน desktop/mobile

งานที่ย้ายไป milestone ที่มี dependency ถูกต้อง:

- Farm-level isolation test อยู่ใน Definition of Done ของ Phase 1C หลังมี `farms`/`farm_memberships`
- Production ingress, secure cookie/TLS, secret injection และ database restore เป็น University Production Readiness Gate ก่อน deploy จริง

### Phase 1C: Farm and Device Registry — Complete

ส่งมอบแล้ว:

- Farm และ Plot create/read/update/archive พร้อม farm membership scope และ cross-tenant 404
- Weather Station/Soil Sensor create/read/update/list รองรับ `SOIL_TH`/`SOIL_7_IN_1`
- Sensor assignment/reassignment แบบปิดช่วงเดิมและรักษาประวัติการติดตั้ง
- Weather Station credential rotation ที่แสดง secret ครั้งเดียวและเก็บเฉพาะ hash
- Device decommission ที่ revoke credential, ปิด assignment และรักษา audit/decommission history
- Farmer workspace `/farms` และ `/devices` เชื่อม API จริง รองรับ loading, empty, error, success และ destructive confirmation
- Farm membership list/add-by-email/role/revoke พร้อม OWNER/MANAGER permission matrix และหน้าจอ responsive
- Calibration metadata & record workflow: ตาราง `calibration_records`, API `POST`/`GET` สำหรับสอบเทียบเซนเซอร์ดิน พร้อม UI บันทึกและดูประวัติ
- UI Edit & Archive ครบวงจรสำหรับ Farm, Plot, Device (display name, plot, firmware) และ Sensor assignment history view
- Alembic revision `20260822_08` สำหรับ `calibration_records` และ automated tests ครอบคลุมทั้งหมด 12 รายการ

### Phase 1D: Telemetry Data Processing — ใช้งานได้ ยังไม่ครบ

ส่งมอบแล้ว:

- Eclipse Mosquitto 2.0 MQTT/TLS Broker (`8883` สำหรับสถานี, `8884` ภายใน) พร้อมรหัสผ่านและสิทธิ์รายสถานี และ Docker Compose Integration
- Data Contracts สำหรับ WeatherPayloadV2, SoilPayloadV2 (7-in-1 NPK), DeviceStatusPayload และ Range Limits
- ตาราง `sensor_readings`, `device_health_history`, `raw_mqtt_messages` และ `reading_summaries` เป็น TimescaleDB hypertable ตั้งแต่ migration `20261230_30`
- ตาราง `reading_summaries` เก็บค่าสรุปทุก 5 นาที ใช้กับกราฟและรายงานแทน continuous aggregate
- MQTT Ingestor Engine พร้อม deduplication, validation, hardware calibration formula offset ($y = ax + b$), quarantine queue และ DB logging
- Field Simulator Service จำลองสภาพอากาศตามวงรอบดวงอาทิตย์ และโพรบวัดดิน 7-in-1 ครบทุกแปลงสตรีมข้อมูลสดทุก 1 นาที
- Backend Telemetry APIs (`/telemetry/latest`, `/telemetry/series` รองรับ `15m`/`1h`/`1d` intervals, `/devices/{id}/health`, `/admin/telemetry/overview`)
- Frontend Farmer Dashboard (`/telemetry`): สภาพอากาศสดและสุขภาพดิน 7-in-1 ครบทุกแปลงทุเรียนในสวน
- Interactive SVG Chart UX Upgrades: Smooth Bézier Spline Curves, Area Gradient Shading, Glassmorphism Hover Tooltip, Auto-Downsampling (15m/1h/1d), Moving Average Filter และ Plot-by-Plot complete rendering
- กราฟเลือกดูรายอุปกรณ์หรือรวมทั้งสวนได้ และปุ่ม "ดูกราฟ" พาไปที่กราฟของอุปกรณ์นั้น (ปรับปรุง 25 ธันวาคม 2026)
- Admin Telemetry Monitor (`/admin/telemetry`): Ingestion queue monitor, Raw MQTT stream inspection และ Quarantine audit
- Automated Tests (Pytest 14/14 passed) และ Frontend ESLint / TypeScript typecheck ผ่าน 0 errors

### Phase 1E: Operational Logs & Relay Control Center — ใช้งานได้ ยังไม่ครบ

ส่งมอบแล้ว:

- ตารางฐานข้อมูล `relay_channels`, `relay_commands`, `relay_command_events`, และ `farm_activities` พร้อม Alembic migration `20260823_10`
- REST APIs สำหรับ Relay Control (`/relays`, ตั้งชื่อช่องที่ `PATCH /relays/{id}`, `/relays/{id}/command`) และ Farm Activity Logs (`/activities`)
- MQTT Relay Command Dispatcher: ส่งสัญญาณคำสั่งเปิด/ปิดไปยัง MQTT Broker และรองรับ Pulse Duration Timers (5m, 15m, 30m, 1h หรือกำหนดเอง 1 นาทีถึง 24 ชั่วโมง)
- เปิดปิดตามเวลาในแต่ละวันของสัปดาห์ (`relay_schedules`, migration `20261225_14`) โดยตัวจับเวลาอยู่ใน `mqtt-ingestor` และแจ้งเตือนที่กระดิ่งเมื่อเปิดตามเวลาไม่สำเร็จ (migration `20261225_15`)
- ACK จากอุปกรณ์จริงบน `relay/command_ack` และ `relay/state` (ปรับปรุง 25 ธันวาคม 2026 แทน ACK ที่ backend สร้างเอง): API ตอบ `PENDING`, หมดเวลาเป็น `TIMEOUT` และหน้าจอแสดง "ไม่ทราบสถานะ"
- เตือนระดับเร่งด่วนเมื่อช่องควรปิดแล้วแต่อุปกรณ์ยังไม่ยืนยัน (migration `20261229_27`)
- สั่งรีเลย์ได้เฉพาะ OWNER/MANAGER ของสวน และทุก mutation ของ Phase 1E/2A/2B ตรวจ CSRF
- Relay Control Center UI (`/relays`): จัดกลุ่ม 4 ช่องแยกตามแปลง/สถานี, ปุ่มควบคุมสวิตช์กำลังขนาดใหญ่ (Power Switch) พร้อมไฟ LED สัญลักษณ์ Real-Time 🟢 ON / ⚪ OFF / 🟡 PENDING, ตัวนับถอยหลังเวลาปิดอัตโนมัติแบบเรียลไทม์รายวินาทีพร้อมแถบ Progress Bar, Floating Toast Notifications และประวัติสั่งการ
- Farm Activity Journal UI (`/activities`): บันทึกและติดตามประวัติการให้น้ำ ใส่ปุ๋ย ฉีดพ่นสารเคมี ตัดแต่งกิ่ง และผลผลิตเก็บเกี่ยวแบบ Timeline
- Pytest Unit Tests (`test_operations.py`) และ Frontend Lint/Typecheck ผ่าน 0 errors

## Phase 2: Field Operations

### Phase 2A: Alert Rules & Notification System — ใช้งานได้ ยังไม่ครบ

ส่งมอบแล้ว (10 ตุลาคม 2026):
- ตารางฐานข้อมูล `alert_rules`, `alert_events`, และ `notification_preferences` พร้อม Alembic migration `20260824_11`
- REST APIs สำหรับ Alert Rules CRUD, Event Lifecycle (`/alerts/events/{id}/acknowledge`, `/resolve`), Summary KPIs, และ User Notification Preferences
- Rule Evaluation Engine พร้อมเงื่อนไข `LESS_THAN`, `GREATER_THAN`, `OUT_OF_RANGE`, `OFFLINE_TIMEOUT` และกลไก Hysteresis / Deadband ป้องกันแจ้งเตือนซ้ำ
- Ingestor เรียก Rule Evaluation Engine ทุกข้อความ telemetry และตรวจสถานีออฟไลน์เองทุก 30 วินาที (ปรับปรุง 25 ธันวาคม 2026; ก่อนหน้านี้ engine ไม่ถูกเรียกใช้) รองรับหน่วงเวลา `duration_seconds` และแยกเหตุการณ์รายอุปกรณ์
- Frontend Alerts Operations Center (`/alerts`): สรุป KPI, ไทม์ไลน์เหตุการณ์, จัดการและสร้างกฎใหม่ด้วย Modal, และการตั้งค่าช่องทางแจ้งเตือน/ช่วงเวลาเงียบ (Quiet Hours)
- Header Notification Bell 🔔: แสดงตัวเลข Badge เหตุการณ์ Open และ Dropdown Drawer เปิดดูแจ้งเตือนด่วนได้จากทุกหน้า
- Automated Tests (`test_alerts.py`) และ Frontend Lint/Typecheck ผ่าน 0 errors

### Phase 2B: Device Health & Data Gap — Complete

ส่งมอบแล้ว (28 ตุลาคม 2026):
- Schema & Data Models สำหรับ Device Health Detail, Farm Health Summary, Data Gap Report, และ Offline Check Result
- Backend Service & REST APIs:
  - `GET /api/v1/farms/{id}/health/summary`: สรุปภาพรวมสถานะอุปกรณ์ทั้งสวน (Online, Degraded, Offline, Low Battery, Weak RSSI)
  - `GET /api/v1/devices/{id}/health/detail`: ข้อมูลสุขภาพอุปกรณ์เชิงลึก พร้อมประวัติแบตเตอรี่ & RSSI ย้อนหลัง 50 รายการ
  - `GET /api/v1/farms/{id}/health/data-gaps`: ตรวจจับและแจกแจง Data Gaps พร้อมคำนวณอัตราความสมบูรณ์ของข้อมูล (Completeness Rate %)
  - `POST /api/v1/farms/{id}/health/check-offline`: ตรวจจับอุปกรณ์ที่ออฟไลน์ พร้อม Trigger/Resolve `OFFLINE_TIMEOUT` alerts โดยอัตโนมัติ
- Frontend UI:
  - `DeviceHealthCenter`: แดชบอร์ดติดตามสุขภาพสถานีตรวจวัดและเซนเซอร์ดิน พร้อมเกจวัดแบตเตอรี่และคุณภาพสัญญาณ RSSI
  - Data Gap Analytics View: ตัวกรองช่วงเวลา (24 ชม., 7 วัน, 30 วัน), การคำนวณ Data Completeness %, แถบ Visual Gap Timeline, ตารางแจกแจง Gap พร้อมฟังก์ชันส่งออก CSV
  - Deep-Dive Modal: ดูประวัติสถานะและเส้นทางสุขภาพของอุปกรณ์ย้อนหลัง
  - เชื่อมโยงเข้ากับ `/devices` ผ่าน `DevicesWorkspace`
- Automated Tests (`test_telemetry.py`) ครอบคลุม 7 รายการ และ Frontend Lint/Typecheck ผ่าน 0 errors

### Phase 2C: Export & Summary Reports — Complete

ส่งมอบแล้ว (5 ธันวาคม 2026):
- ตารางฐานข้อมูล `export_jobs` พร้อม Alembic migration `20260825_12` เก็บประวัติและสถานะรายการส่งออก (`QUEUED`, `READY`, `FAILED`)
- เอนจินส่งออกไฟล์ **Excel (`.xlsx` OpenXML หลายชีต)** และ **CSV (`UTF-8 BOM`)** พร้อมระบบป้องกัน Formula Injection และการแนบข้อมูลอ้างอิงโซนเวลาสวน/UTC/หน่วยวัด
- ระบบคำนวณรายงานสรุปภาพรวมสวน (`daily`, `weekly`, `monthly`, `custom`): สรุป KPI คุณภาพและความสมบูรณ์ข้อมูล, ค่าต่ำสุด/เฉลี่ย/สูงสุด/ล่าสุดรายตัวแปร, ค่าคำนวณ **VPD (kPa)**, การเปรียบเทียบรายแปลง และสรุปกิจกรรมให้น้ำ/ใส่ปุ๋ย/เก็บเกี่ยว/การแจ้งเตือน
- REST APIs (`/farms/{id}/reports/summary`, `/farms/{id}/exports`, `/exports/{id}/download`, `/farms/{id}/telemetry/export`, `/telemetry/export`) พร้อมบังคับตรวจสิทธิ์รายสวนและบันทึก `AuditLog`
- หน้าจอ Frontend `/reports` (`ReportsCenter`) และเมนูนำทางใน `FarmerShell` รองรับทั้งการดูรายงานสรุปพร้อมกราฟแนวโน้มและการส่งออกชุดข้อมูลแบบกำหนดเงื่อนไขละเอียด
- Automated Tests (`test_reports.py` และ `test_operations.py`, รวมทั้งระบบ 26/26 passed, 0 warnings) และ Frontend Lint/Typecheck ผ่าน 0 errors

## ช่องว่างที่ยังเปิดอยู่

รายการที่รอตัดสินใจ: [Phase 3A ข้อ 6](./phase-3/01-phase-3a-research-data.md) และ [Device Readiness Update ข้อ 3](./phase-2/04-device-readiness-update.md)

### ข้อกำหนดที่ยังไม่มี

| Phase | ยังไม่มี |
| --- | --- |
| 1D | รับ Payload แบบ Legacy และ `2.0-batch` ที่ Ingestor (ตอนนี้แปลงใน Node-RED); SSE ([ADR-004](./phase-1/02-architecture-decisions.md) ให้ใช้การโหลดซ้ำแทนได้ หน้าเว็บโหลดใหม่ทุก 10 วินาที) |
| 1E | ทดสอบกับบอร์ดรีเลย์จริง รวมถึงดูว่าหลังไฟดับบอร์ดทำตามที่บันทึกไว้หรือไม่ |
| 2A | การแจ้งเตือนทาง LINE อยู่นอกขอบเขตรอบแรก ส่วน SMS พักไว้เพราะมีค่าใช้จ่าย |
| 3A | ข้อความขอความยินยอมที่ผ่านการตรวจด้าน PDPA และจริยธรรม |
| 3B | หักน้ำฝนจากคำแนะนำให้น้ำ, เกณฑ์ให้น้ำที่ระบบหาเอง, ET0 และให้ระบบสั่งปั๊มกับบอร์ดจริง ([เงื่อนไข](./phase-3/03-phase-3b-soil-moisture-forecast.md)) |

Continuous aggregate ใช้ตาราง `reading_summaries` แทน เพราะบันทึกพร้อมค่าดิบในขั้นเดียวกัน ([เหตุผล](./phase-1/12-timescaledb-trial.md))

### ก่อนเปิดให้คนทั่วไปใช้

- เก็บสำเนาข้อมูลสำรองแบบเข้ารหัสไว้นอกเครื่อง
- ระบบเฝ้าดู (monitoring) ที่แจ้งได้แม้ server ล่มทั้งเครื่อง
- กรอกรายชื่อคนที่ต้องแจ้งตาม[คู่มือรับมือเหตุขัดข้อง](./operations/incident-runbook.md#11-แจ้งใคร) และซ้อมใช้หนึ่งครั้ง
- ชุดทดสอบผ่านหน้าเว็บใน repository และการทดสอบโหลด
- มหาวิทยาลัยอนุมัติโดเมน พอร์ต `443`/`8883` และ reverse proxy
- ทดลองใช้ในสวน 3-5 แห่ง รวมทั้งกรณีขาดการเชื่อมต่อและไฟดับ

### ข้อจำกัดของข้อมูลและอุปกรณ์

ต้องปิดก่อนเชื่อมอุปกรณ์จริงหรือเริ่ม automation ใน Phase 3:

- พอร์ต `8883` ของ Mosquitto เปิดเฉพาะในเครื่องที่ติดตั้งจนกว่าจะตั้งค่าตาม [infrastructure](../infrastructure/README.md) และ Mosquitto ไม่มีตัวจำกัดจำนวนข้อความต่อวินาที
- ยังไม่ได้กำหนดอายุการเก็บค่าดิบ อุปกรณ์จริงส่งทุก 10 นาที ส่วน simulator ส่งทุก 1 นาที
- ข้อมูลก่อน 25 ธันวาคม 2026 ของอุปกรณ์ที่รหัสซ้ำกันต่าง tenant อาจปนกัน; ชุดข้อมูลวิจัยจึงตัดข้อมูลก่อน 26 ธันวาคม 2026 ออกทั้งหมด

## Phase 3: Research and Automation

### Phase 3A: Research Data — ใช้งานได้ ยังไม่ครบ

- เจ้าของสวนเท่านั้นที่อนุญาตให้ใช้ข้อมูล และหยุดได้ทันที
- ผู้วิจัย (`RESEARCHER`) ส่งคำขอเป็นรายเรื่อง ผู้ดูแลระบบอนุมัติแบบมีวันหมดอายุ
- ไฟล์ใช้รหัสแทนชื่อ พร้อมข้อมูลการติดตั้ง การสอบเทียบ รุ่นโปรแกรม และลายนิ้วมือ SHA-256
- บันทึกการดาวน์โหลดทุกครั้งว่ามีข้อมูลของสวนใดบ้าง

รายละเอียด: [Phase 3A ข้อมูลเพื่องานวิจัย](./phase-3/01-phase-3a-research-data.md)

### Phase 3B ขั้นที่ 1: Derived Metrics — Complete

- VPD และอุณหภูมิจุดน้ำค้าง คำนวณที่ backend พร้อมสูตร หน่วย และรุ่นของสูตร
- แสดงเป็นค่าปัจจุบัน กราฟย้อนหลัง รายงาน และไฟล์

รายละเอียด: [Phase 3B ค่าที่คำนวณจากข้อมูลวัด](./phase-3/02-phase-3b-derived-metrics.md)

### Phase 3B ขั้นที่ 2: Soil Moisture Forecast — Complete

- พยากรณ์ความชื้นดินล่วงหน้า 24 ชั่วโมง พร้อมช่วงที่เป็นไปได้ ความมั่นใจ และผลที่ผ่านมาของแต่ละเซนเซอร์
- คำแนะนำและการแจ้งเตือนให้น้ำตามเกณฑ์และระยะของต้นในแต่ละแปลง
- เลือกแยกแต่ละแปลงว่าคนสั่งให้น้ำเองหรือให้ระบบสั่ง แบบระบบสั่งยังใช้ได้เฉพาะสวนข้อมูลจำลอง
- ลำดับกักโศกและชักนำตาดอกตามคำแนะนำของกรมวิชาการเกษตร
- ไม่ใช้ค่าความชื้นดินที่เป็นไปไม่ได้หรือค้าง และแจ้งให้ตรวจหัววัด
- ปริมาณน้ำต่อต้นจากสเปกหัวจ่ายน้ำที่แต่ละแปลงกรอกเอง

รายละเอียด: [Phase 3B พยากรณ์ความชื้นดินและคำแนะนำการให้น้ำ](./phase-3/03-phase-3b-soil-moisture-forecast.md)

### Phase 3B: Rainfall — Complete

- รับยอดฝนสะสม ลมกระโชก และรังสียูวี แล้วคำนวณฝนต่อชั่วโมงและต่อวันจากยอดที่เพิ่มขึ้น
- แสดงในหน้าอากาศและดิน รายงาน และไฟล์ พร้อม flow สำหรับส่งค่าจาก Node-RED

รายละเอียด: [Phase 3B ปริมาณน้ำฝน](./phase-3/04-phase-3b-rainfall.md)

### Phase 3B: Weather Forecast — Complete

- การ์ดพยากรณ์ 24 ชั่วโมงและ 7 วันในหน้าอากาศและดิน ใช้กรมอุตุนิยมวิทยาเป็นหลักและ Open-Meteo เสริม
- เก็บพยากรณ์ทุกวันไว้เทียบกับค่าที่สถานีวัดได้
- เตือนล่วงหน้าเรื่องฝนหนัก ลมแรง และไม่มีฝนหลายวัน ที่กระดิ่ง อีเมล และแถบในหน้าอากาศและดิน

รายละเอียด: [Phase 3B พยากรณ์อากาศ](./phase-3/05-phase-3b-weather-forecast.md)

### ถัดไป

- ติดตั้งสถานีใหม่ในสวนเทียบกับตัวเดิม 1-2 สัปดาห์ แล้วจึงหักฝนออกจากปริมาณน้ำที่แนะนำให้รด
- ตรวจพยากรณ์กับเซนเซอร์จริงตัวอื่น และให้ผู้เชี่ยวชาญยืนยันเกณฑ์ให้น้ำของแต่ละแปลงกับเกณฑ์ VPD
- Safe automation กับบอร์ดจริงหลังผ่าน risk assessment, interlock, maximum runtime,
  manual override และ feedback sensor

## Phase 4: Onboarding and Access

### Phase 4A: Social Sign-in — พัฒนาเสร็จ เหลือทดสอบการสมัครใหม่และมือถือ

- สมัครและเข้าสู่ระบบด้วยบัญชี Google หรือ LINE โดยวิธีเดิมยังใช้ได้
- ผูกหรือยกเลิกการผูกกับบัญชีที่มีอยู่ ไม่รวมบัญชีให้เองจากอีเมลที่ตรงกัน
- ลำดับ: นโยบายและการยอมรับ (เสร็จแล้ว รอตรวจข้อความ) → โครงกลาง (เสร็จแล้ว) → Google (ใช้งานแล้ว รอทดสอบบนมือถือ) → LINE (ใช้งานแล้ว รอทดสอบบนมือถือ) ไม่ทำ Facebook

รายละเอียด: [Phase 4A สมัครและเข้าสู่ระบบด้วย Google และ LINE](./phase-4/01-phase-4a-social-sign-in.md)

## Definition of Done

แต่ละ milestone ต้องมี implementation, automated checks/tests ตามความเสี่ยงและขอบเขต, browser verification,
security checks ที่เกี่ยวข้อง และเอกสารสถานะที่ระบุสิ่งที่ยังไม่เชื่อมจริง ห้ามเลื่อนสถานะเป็นเสร็จ
จาก UI Simulation หรือ placeholder เพียงอย่างเดียว
