# เปิดปุ่ม "เข้าสู่ระบบด้วย LINE"

สำหรับผู้ดูแล server ทำครั้งเดียว หน้าจอของ LINE อาจเปลี่ยนไปจากคู่มือนี้ ซึ่งตรวจจากเอกสารของ LINE เมื่อ 2 มกราคม 2027

ตัวอย่างในคู่มือใช้เว็บ `https://www.farm.example.ac.th/durisense` ให้แทนด้วยที่อยู่จริงของเว็บ

## 1. ตัดสินใจก่อนลงทะเบียน

**เลือกบัญชีที่เป็นเจ้าของ Provider ให้ถูกตั้งแต่แรก** ย้าย channel ไป Provider อื่นภายหลังไม่ได้ และ LINE ให้รหัสของผู้ใช้คนเดียวกันต่างกันในแต่ละ Provider ถ้าต้องสร้างใหม่ สมาชิกทุกคนต้องผูก LINE ใหม่

- ใช้บัญชีของโครงการหรือหน่วยงาน ไม่ใช่บัญชีส่วนตัว และเพิ่มผู้ดูแล (Admin) คนที่สอง
- ถ้าอนาคตจะส่งการแจ้งเตือนเข้า LINE ให้สร้าง LINE Official Account ใน Provider เดียวกันนี้ ยังไม่ต้องทำตอนนี้

## 2. ลงทะเบียนกับ LINE

เปิด [LINE Developers Console](https://developers.line.biz/console/)

1. สร้าง **Provider** ชื่อเดียวกับที่อยากให้ผู้ใช้เห็น เช่น `DuriSense`
2. ใน Provider นั้น สร้าง channel ชนิด **LINE Login** แล้วกรอกตามตาราง

   | ช่อง | ค่า |
   | --- | --- |
   | Region to provide the service | Thailand |
   | Company or owner's country or region | Thailand |
   | Channel name | `DuriSense` (ห้ามมีคำว่า LINE) |
   | Channel description | ระบบดูแลสวนทุเรียน |
   | App types | **Web app** |
   | Email address | อีเมลของโครงการ |
   | Privacy policy URL | `https://www.farm.example.ac.th/durisense/privacy` |
   | Terms of use URL | `https://www.farm.example.ac.th/durisense/terms` |

3. ที่แท็บ **LINE Login** ใส่ที่อยู่นี้ใน **Callback URL** ให้ตรงทุกตัวอักษร

   ```text
   https://www.farm.example.ac.th/durisense/api/v1/auth/social/line/callback
   ```

4. ที่แท็บ **Basic settings** คัดลอก **Channel ID** และ **Channel secret**

**ไม่ต้องขอสิทธิ์อีเมล (Email address permission)** LINE ไม่ได้บอกว่าอีเมลนั้นยืนยันแล้วหรือไม่ ผู้สมัครจึงต้องกรอกและยืนยันอีเมลกับ DuriSense อยู่ดี

เครื่องทดสอบต้องใช้อีก channel แยกจาก server จริง

## 3. ใส่ค่าใน server

```bash
cd ~/durisense/infrastructure/server
./setup.sh line
docker compose up -d
```

คำสั่งแรกแสดง Callback URL ของเว็บนี้ให้เทียบกับที่ลงทะเบียนไว้ แล้วถาม Channel ID กับ Channel secret ตอนพิมพ์ secret จะไม่เห็นตัวอักษร
คำสั่งนี้ตรวจได้แค่รูปแบบ ถ้า secret ผิดจะรู้ตอนลองกดปุ่ม

**ห้ามส่ง Channel secret ทางแชตหรืออีเมล และห้ามใส่ใน repository** เสร็จแล้วให้ทำสำเนา `.env` ที่เก็บไว้นอก server ใหม่ด้วย

## 4. ทดสอบ แล้วเปิดให้ทุกคนใช้

Channel ใหม่มีสถานะ **Developing** ใช้ได้เฉพาะคนที่เป็น Admin หรือ Tester ของ channel คนอื่นเห็นปุ่มแต่ LINE จะไม่ให้เข้า จึงควรทดสอบให้เสร็จเร็ว

1. เปิดหน้าเข้าสู่ระบบในหน้าต่างส่วนตัว ต้องเห็นปุ่ม LINE สีเขียว
2. เข้าด้วยอีเมลและรหัสผ่านของบัญชีเดิม แล้วผูก LINE ที่หน้าโปรไฟล์ ออกจากระบบ แล้วเข้าอีกครั้งด้วยปุ่ม LINE
3. สมัครใหม่ด้วย LINE ที่ไม่เคยใช้กับ DuriSense: กรอกชื่อสวนและอีเมล กดลิงก์ยืนยันในอีเมล แล้วเข้าด้วยปุ่ม LINE
4. ลองบน iPhone และ Android ทั้งจาก Safari หรือ Chrome และจากลิงก์ในห้องแชต LINE
5. เมื่อผ่านแล้ว กด **Developing** ที่หัวของ channel เพื่อเปลี่ยนเป็น **Published** ให้ทุกคนใช้ได้ **เปลี่ยนแล้วย้อนกลับไม่ได้**

ผู้ดูแลระบบใช้ปุ่มนี้ไม่ได้ ต้องใช้รหัสผ่านกับรหัส 6 หลักเหมือนเดิม

## เมื่อใช้ไม่ได้

| อาการ | สาเหตุและวิธีแก้ |
| --- | --- |
| ไม่มีปุ่ม LINE | ใส่ค่าไม่ครบทั้งสองค่า หรือยังไม่ได้รัน `docker compose up -d` |
| LINE แจ้งเรื่อง `redirect_uri` | Callback URL ในข้อ 2.3 ไม่ตรง |
| ผู้ดูแลเข้าได้ แต่คนอื่นเข้าไม่ได้ | channel ยังเป็น Developing |
| กลับมาแล้วแจ้งว่าไม่สำเร็จ | ดูสาเหตุด้วย `docker compose logs api \| grep "Sign-in with line"` ถ้าเป็น `HTTPStatusError` หรือ `InvalidSignatureError` ให้ตรวจ Channel secret |
| บนมือถือ กลับมาแล้วแจ้งว่าไม่สำเร็จ และ log ไม่มีบรรทัดข้างต้น | แอป LINE อาจพากลับมาที่เบราว์เซอร์คนละตัวกับที่เริ่ม ให้กดปุ่ม LINE อีกครั้งในหน้าที่กลับมา |

ปิดปุ่มโดยลบค่าทั้งสองบรรทัด `DURISENSE_LINE_...` ใน `.env` แล้วรัน `docker compose up -d`
สมาชิกที่สมัครด้วย LINE ยังเข้าได้ โดยกด "ลืมรหัสผ่าน" เพื่อตั้งรหัสผ่าน

เอกสารของ LINE: [เริ่มใช้ LINE Login](https://developers.line.biz/en/docs/line-login/getting-started/),
[เชื่อมกับเว็บ](https://developers.line.biz/en/docs/line-login/integrate-line-login/),
[แบบของปุ่ม](https://developers.line.biz/en/docs/line-login/login-button/)
