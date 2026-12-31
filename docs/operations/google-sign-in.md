# เปิดปุ่ม "เข้าสู่ระบบด้วย Google"

สำหรับผู้ดูแล server ทำครั้งเดียว หน้าจอของ Google อาจเปลี่ยนไปจากคู่มือนี้ ซึ่งตรวจจากเอกสารของ Google เมื่อ 31 ธันวาคม 2026

ตัวอย่างในคู่มือใช้เว็บ `https://www.farm.example.ac.th/durisense` ให้แทนด้วยที่อยู่จริงของเว็บ

## 1. ลงทะเบียนกับ Google

เปิด [Google Auth Platform](https://console.cloud.google.com/auth/overview) ด้วยบัญชี Google ของโครงการ ไม่ใช่บัญชีส่วนตัว

1. สร้าง project ใหม่สำหรับ server จริงโดยเฉพาะ เครื่องทดสอบต้องใช้อีก project แยกกัน
2. กรอกข้อมูลเริ่มต้น: ชื่อแอป `DuriSense`, อีเมลติดต่อ และเลือกผู้ใช้เป็น **External**
3. ที่ **Branding** กรอกตามตาราง

   | ช่อง | ค่า |
   | --- | --- |
   | Application home page | `https://www.farm.example.ac.th/durisense` |
   | Privacy policy link | `https://www.farm.example.ac.th/durisense/privacy` |
   | Terms of service link | `https://www.farm.example.ac.th/durisense/terms` |
   | Authorized domains | ชื่อโดเมนหลัก เช่น `example.ac.th` |

   **ยังไม่ต้องใส่โลโก้** เพราะต้องผ่านการตรวจของ Google ก่อน
4. ที่ **Data Access** ใช้เพียง `openid`, `email` และ `profile` ไม่ต้องเพิ่มสิทธิ์อื่น
5. ที่ **Clients** สร้าง client ชนิด **Web application** แล้วใส่ที่อยู่นี้ใน **Authorized redirect URIs** ให้ตรงทุกตัวอักษร

   ```text
   https://www.farm.example.ac.th/durisense/api/v1/auth/social/google/callback
   ```

6. คัดลอก **Client ID** และ **Client secret** เก็บไว้ Google แสดง secret ให้เห็นครั้งเดียว ถ้าหายให้สร้างใหม่

## 2. ใส่ค่าใน server

```bash
cd ~/durisense/infrastructure/server
./setup.sh google
docker compose up -d
```

คำสั่งแรกแสดง redirect URI ของเว็บนี้ให้เทียบกับที่ลงทะเบียนไว้ แล้วถาม Client ID กับ Client secret ตอนพิมพ์ secret จะไม่เห็นตัวอักษร
จากนั้นถาม Google ว่ารู้จัก client นี้หรือไม่ ถ้าไม่รู้จัก จะไม่เปลี่ยนอะไรใน `.env`

**ห้ามส่ง Client secret ทางแชตหรืออีเมล และห้ามใส่ใน repository** เสร็จแล้วให้ทำสำเนา `.env` ที่เก็บไว้นอก server ใหม่ด้วย

## 3. ทดสอบ

1. เปิดหน้าเข้าสู่ระบบในหน้าต่างส่วนตัว ต้องเห็นปุ่ม Google
2. สมัครด้วยบัญชี Google ที่ไม่เคยใช้กับ DuriSense จนเข้าหน้าสวนได้
3. ออกจากระบบ แล้วเข้าอีกครั้งด้วยปุ่มเดิม
4. เข้าด้วยอีเมลและรหัสผ่านของบัญชีเดิม แล้วผูก Google ที่หน้าโปรไฟล์
5. ลองบน iPhone และ Android และลองเปิดลิงก์จากห้องแชต LINE ซึ่งต้องเห็นปุ่ม "เปิดในเบราว์เซอร์ของเครื่อง" แทนปุ่ม Google

ผู้ดูแลระบบใช้ปุ่มนี้ไม่ได้ ต้องใช้รหัสผ่านกับรหัส 6 หลักเหมือนเดิม

## เมื่อใช้ไม่ได้

| อาการ | สาเหตุและวิธีแก้ |
| --- | --- |
| ไม่มีปุ่ม Google | ใส่ค่าไม่ครบทั้งสองค่า หรือยังไม่ได้รัน `docker compose up -d` |
| Google แจ้ง `redirect_uri_mismatch` | ที่อยู่ในข้อ 1.5 ไม่ตรง หรือเพิ่งแก้ Google อาจใช้เวลา 5 นาทีถึงหลายชั่วโมง |
| Google แจ้ง `invalid_client` | Client ID ผิด หรือ client ถูกลบ |
| Google แจ้ง `disallowed_useragent` | เปิดเว็บอยู่ในแอปอื่น ให้เปิดใน Chrome หรือ Safari |
| กลับมาแล้วแจ้งว่าไม่สำเร็จ | ดูสาเหตุด้วย `docker compose logs api \| grep "Sign-in with google"` ถ้าเป็น `HTTPStatusError` ให้ตรวจ Client secret |

ปิดปุ่มโดยลบค่าทั้งสองบรรทัด `DURISENSE_GOOGLE_...` ใน `.env` แล้วรัน `docker compose up -d`
สมาชิกที่สมัครด้วย Google ยังเข้าได้ โดยกด "ลืมรหัสผ่าน" เพื่อตั้งรหัสผ่าน

## ก่อนเปิดให้คนทั่วไปใช้

- **สถานะ Testing** ใช้ทดสอบได้ ถ้าขอเพียงสามสิทธิ์ข้างต้น ผู้ใช้ไม่ต้องอยู่ในรายชื่อทดสอบและไม่เห็นคำเตือน เปลี่ยนเป็น In production ที่ **Audience** ก่อนประกาศใช้จริง
- **ชื่อและโลโก้** หน้าของ Google จะแสดงเพียงชื่อโดเมน จนกว่าจะยืนยันโดเมนใน Google Search Console และผ่าน [การตรวจแบรนด์](https://developers.google.com/identity/verification/authentication-verification)
- **ผู้ดูแลอย่างน้อย 2 คน** เพิ่มคนที่สองใน project เพื่อไม่ให้ระบบผูกกับคนเดียว
- Google ลบ client ที่ไม่มีใครใช้ 6 เดือน

เอกสารของ Google: [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect),
[จัดการ client](https://support.google.com/cloud/answer/15549257),
[สถานะการใช้งาน](https://support.google.com/cloud/answer/15549945)
