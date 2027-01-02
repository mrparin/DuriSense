# คู่มือเปิดบริการเข้าสู่ระบบด้วย Google และ LINE

คู่มือนี้สำหรับนักศึกษาหรือผู้ที่มารับช่วงดูแล DuriSense ต่อ ทำตามได้โดยไม่ต้องเขียนโปรแกรม เพียงใช้คำสั่งพื้นฐานบน server ได้
Google และ LINE แยกจากกัน จะเปิดเพียงอย่างเดียวหรือทำอย่างไหนก่อนก็ได้

ตรวจขั้นตอนกับเอกสารของ Google และ LINE เมื่อ 2 มกราคม 2027 ถ้าหน้าจอเปลี่ยนไป ให้ยึดชื่อช่องและค่าที่ต้องใส่เป็นหลัก

| ต้องการ | ไปที่ |
| --- | --- |
| เปิดบริการครั้งแรก | ทำข้อ 1 ถึง 7 ตามลำดับ |
| แก้ปัญหา เข้าไม่ได้ ไม่มีปุ่ม | [ข้อ 8](#8-เมื่อใช้ไม่ได้) |
| รับช่วงต่อ เปลี่ยน secret เปลี่ยนที่อยู่เว็บ หรือปิดปุ่ม | [ข้อ 9](#9-ดูแลต่อเนื่องและรับช่วงงาน) |
| ลองในเครื่องตัวเอง หรือแก้โค้ด | [ข้อ 10](#10-สำหรับผู้พัฒนา) |

## 1. ทำความเข้าใจก่อนเริ่ม

เมื่อทำเสร็จ หน้าเข้าสู่ระบบและหน้าสมัครจะมีปุ่มเพิ่มขึ้นมา วิธีเดิมที่ใช้อีเมลกับรหัสผ่านยังใช้ได้

![ปุ่มเข้าสู่ระบบด้วย LINE และ Google](./images/sign-in-buttons.png)

ปุ่มมีอยู่ในโปรแกรมแล้ว งานของเราคือลงทะเบียนเว็บกับ Google และ LINE แล้วนำรหัสที่ได้มาใส่ใน server

```mermaid
sequenceDiagram
    actor U as ผู้ใช้
    participant D as DuriSense
    participant P as Google หรือ LINE
    U->>D: กดปุ่มเข้าสู่ระบบ
    D->>P: พาไปหน้าของผู้ให้บริการ พร้อม Client ID
    U->>P: เข้าสู่ระบบและกดอนุญาต
    P->>D: พากลับมาที่ callback URL พร้อมรหัสใช้ครั้งเดียว
    D->>P: แลกรหัสเป็นข้อมูลผู้ใช้ โดยยืนยันด้วย Client secret
    D->>U: เข้าหน้าสวนได้
```

DuriSense ไม่เห็นรหัสผ่าน Google หรือ LINE ของผู้ใช้เลย

### คำที่จะพบ

| คำ | ความหมาย |
| --- | --- |
| Client ID (Google) หรือ Channel ID (LINE) | หมายเลขประจำเว็บของเรา ไม่เป็นความลับ |
| Client secret หรือ Channel secret | รหัสผ่านของเว็บเรา **เป็นความลับ** |
| Redirect URI (Google) หรือ Callback URL (LINE) | ที่อยู่ที่ผู้ให้บริการส่งผู้ใช้กลับมา ต้องตรงกับที่ลงทะเบียนไว้ทุกตัวอักษร |
| Provider (ของ LINE) | ชื่อเจ้าของบริการใน LINE ข้างในมีได้หลาย channel |
| Channel (ของ LINE) | การลงทะเบียนหนึ่งบริการ ในที่นี้คือชนิด LINE Login |
| `.env` | ไฟล์ตั้งค่าบน server ที่เก็บรหัสลับทั้งหมด ไม่อยู่ใน repository |

### ต่างกันอย่างไรในสายตาผู้ใช้

| เรื่อง | Google | LINE |
| --- | --- | --- |
| สมัครใหม่ | ใช้อีเมลจาก Google ได้เลย ถ้า Google ยืนยันอีเมลนั้นแล้ว | กรอกอีเมลเอง แล้วกดลิงก์ยืนยันในอีเมลก่อนจึงเข้าได้ |
| เปิดเว็บจากห้องแชต LINE | ต้องเปิดในเบราว์เซอร์ของเครื่อง หน้าเว็บมีปุ่มให้ | ใช้ได้เลย |
| ก่อนเปิดให้ทุกคน | คนทั่วไปเข้าได้ตั้งแต่ตอนทดสอบ | เข้าได้เฉพาะคนที่เราเพิ่มชื่อ |

**ผู้ดูแลระบบของ DuriSense ใช้ปุ่มเหล่านี้ไม่ได้** ต้องใช้รหัสผ่านกับรหัส 6 หลักเสมอ จึงต้องมีบัญชีสมาชิกธรรมดาไว้ทดสอบ

## 2. เตรียมให้พร้อม

ตรวจให้ครบก่อนเริ่ม

- [ ] DuriSense เปิดได้ที่ที่อยู่จริงแบบ `https://` ถ้ายัง ให้ทำตาม[คู่มือติดตั้ง](../../infrastructure/server/README.md)ก่อน
- [ ] เข้า server ได้ด้วย SSH และรัน `docker compose ps` ในโฟลเดอร์ `infrastructure/server` ของ DuriSense ได้ ถ้าต้องใช้ VPN ให้ต่อก่อน
- [ ] ระบบส่งอีเมลได้ ลองจากปุ่ม "ลืมรหัสผ่าน" เพราะผู้ที่สมัครด้วย LINE ต้องได้รับอีเมลยืนยัน
- [ ] หน้า `/privacy` และ `/terms` ของเว็บเปิดได้โดยไม่ต้องเข้าสู่ระบบ
- [ ] บัญชี Google ของโครงการ ไม่ใช่บัญชีส่วนตัว
- [ ] ตกลงกันแล้วว่าบัญชีใดเป็นเจ้าของ Provider ของ LINE ([อ่านเหตุผล](#41-ตัดสินใจก่อนว่าใครเป็นเจ้าของ))
- [ ] บัญชีสมาชิกธรรมดาของ DuriSense 1 บัญชี
- [ ] ที่เก็บรหัสลับ เช่น โปรแกรมจัดการรหัสผ่าน

### ใบจดค่า

คัดลอกตารางนี้ไปกรอก **เก็บไว้นอก repository** เพราะ repository นี้เปิดเป็นสาธารณะ และไม่ต้องจด secret ลงในใบนี้

| รายการ | ตัวอย่าง | ค่าจริง |
| --- | --- | --- |
| ที่อยู่เว็บ | `https://www.farm.example.ac.th/durisense` | |
| โดเมนหลัก | `example.ac.th` | |
| หน้านโยบายความเป็นส่วนตัว | ที่อยู่เว็บ + `/privacy` | |
| หน้าเงื่อนไขการใช้งาน | ที่อยู่เว็บ + `/terms` | |
| Redirect URI ของ Google | ที่อยู่เว็บ + `/api/v1/auth/social/google/callback` | |
| Callback URL ของ LINE | ที่อยู่เว็บ + `/api/v1/auth/social/line/callback` | |
| อีเมลของโครงการ | `durisense@example.ac.th` | |
| บัญชีที่เป็นเจ้าของ project ของ Google และคนที่สอง | | |
| บัญชีที่เป็นเจ้าของ Provider ของ LINE และคนที่สอง | | |
| ชื่อ project, Client ID, Channel ID | | |
| ที่เก็บ secret และสำเนา `.env` | | |

ตัวอย่างทั้งคู่มือใช้เว็บ `https://www.farm.example.ac.th/durisense` **ให้แทนด้วยที่อยู่จริงทุกครั้ง**

### กฎเรื่อง secret

- ห้ามส่งทางแชตหรืออีเมล ห้ามใส่ใน repository และห้ามพิมพ์ต่อท้ายคำสั่งบน server
- ก่อนถ่ายภาพหน้าจอขอความช่วยเหลือ ให้ปิดช่อง secret ก่อน
- ถ้าหลุดไปแล้ว ให้[เปลี่ยน secret ใหม่](#เปลี่ยน-secret)
- เครื่องทดสอบต้องใช้ client และ channel คนละชุดกับ server จริง

## 3. ลงทะเบียนกับ Google

### 3.1 สร้าง project

1. เปิด [Google Auth Platform](https://console.cloud.google.com/auth/overview) ด้วยบัญชี Google ของโครงการ ดูรูปบัญชีที่มุมขวาบนว่าใช่บัญชีที่ต้องการ
2. กดชื่อ project ที่แถบบน แล้วสร้าง project ใหม่ เช่น `durisense`
3. ตรวจว่าแถบบนแสดงชื่อ project ที่เพิ่งสร้าง

### 3.2 กรอกข้อมูลเริ่มต้น

กด **Get started** แล้วกรอกตามลำดับ

| ส่วน | ค่า |
| --- | --- |
| App Information → App name | `DuriSense` |
| App Information → User support email | อีเมลของโครงการ |
| Audience | **External** |
| Contact Information | อีเมลของโครงการ |

อย่าเลือก Personal เพราะใช้ได้เฉพาะเจ้าของบัญชี และเปลี่ยนเป็น External ภายหลังไม่ได้

### 3.3 Branding

เลือก **Branding** ที่เมนูซ้าย กรอกแล้วบันทึก

| ช่อง | ค่า |
| --- | --- |
| Application home page | `https://www.farm.example.ac.th/durisense` |
| Application privacy policy link | `https://www.farm.example.ac.th/durisense/privacy` |
| Application terms of service link | `https://www.farm.example.ac.th/durisense/terms` |
| Authorized domains | โดเมนหลักเท่านั้น เช่น `example.ac.th` |
| Developer contact information | อีเมลของโครงการ |

ยังไม่ต้องใส่โลโก้ เพราะต้องผ่านการตรวจของ Google ก่อน

### 3.4 Data Access

ไม่ต้องเพิ่มอะไร DuriSense ขอเพียง `openid`, `email` และ `profile`
ถ้าเพิ่มสิทธิ์อื่น ผู้ใช้อาจเห็นคำเตือน และ Google อาจต้องตรวจแอปก่อน

### 3.5 สร้าง client

1. เลือก **Clients** ที่เมนูซ้าย แล้วกด **Create client**
2. เลือกชนิด **Web application** และตั้งชื่อ เช่น `DuriSense server`
3. เว้น **Authorized JavaScript origins** ไว้
4. ที่ **Authorized redirect URIs** เพิ่มที่อยู่นี้ให้ตรงทุกตัวอักษร ไม่มี `/` ต่อท้าย

   ```text
   https://www.farm.example.ac.th/durisense/api/v1/auth/social/google/callback
   ```

5. กด **Create**
6. คัดลอก **Client ID** และ **Client secret** เก็บในที่เก็บรหัสลับทันที **Google แสดง secret ครั้งเดียว** ถ้าหายต้องสร้างใหม่

ไปใส่ค่าใน server ที่[ข้อ 5](#5-ใส่ค่าใน-server) หรือทำ LINE ต่อก่อนก็ได้

## 4. ลงทะเบียนกับ LINE

### 4.1 ตัดสินใจก่อนว่าใครเป็นเจ้าของ

LINE ให้รหัสของผู้ใช้คนเดียวกันต่างกันในแต่ละ Provider และ**ย้าย channel ไป Provider อื่นไม่ได้**
ถ้าวันหน้าต้องสร้าง Provider ใหม่ สมาชิกทุกคนต้องผูก LINE ใหม่ จึงควรเลือกให้ถูกตั้งแต่แรก

- สร้างด้วยบัญชีของโครงการหรือหน่วยงาน
- เพิ่ม Admin อย่างน้อย 2 คน ทั้งใน Provider และใน channel ถ้า Admin คนเดียวหายไป จะไม่มีใครแก้การตั้งค่าได้
- ถ้าอนาคตจะส่งการแจ้งเตือนเข้า LINE ให้สร้าง LINE Official Account ใน Provider เดียวกัน ตอนนี้ยังไม่ต้องทำ

### 4.2 เข้า console และสร้าง Provider

1. เปิด [LINE Developers Console](https://developers.line.biz/console/) แล้วเข้าด้วย LINE account หรือ Business account
2. ถ้าเข้าครั้งแรก กรอกชื่อผู้พัฒนาและอีเมล แล้วกด **Create my account**
3. ที่หน้า Providers กด **Create** ใส่ชื่อที่อยากให้ผู้ใช้เห็น เช่น `DuriSense` แล้วกด **Create**

ผู้ที่เข้า console ด้วย Business account ต้องเชื่อมบัญชีนั้นกับ LINE ของตัวเองก่อน จึงจะทดสอบปุ่มในช่วง Developing ได้

### 4.3 สร้าง channel

ใน Provider นั้น เปิดแท็บ **Channels** เลือก **LINE Login** กรอกตามตาราง ยอมรับเงื่อนไข แล้วกด **Create**

| ช่อง | ค่า |
| --- | --- |
| Region to provide the service | Thailand |
| Company or owner's country or region | Thailand |
| Channel icon | เว้นได้ |
| Channel name | `DuriSense` (ห้ามมีคำว่า LINE) |
| Channel description | ระบบดูแลสวนทุเรียน |
| App types | **Web app** |
| Email address | อีเมลของโครงการ |
| Privacy policy URL | `https://www.farm.example.ac.th/durisense/privacy` |
| Terms of use URL | `https://www.farm.example.ac.th/durisense/terms` |

### 4.4 ใส่ Callback URL

1. เปิดแท็บ **LINE Login** ใน channel
2. ตรวจว่า **Use LINE Login in your web app** เปิดอยู่ ส่วน **mobile app** ปิดไว้
3. ใส่ที่อยู่นี้ใน **Callback URL** ให้ตรงทุกตัวอักษร แล้วบันทึก

   ```text
   https://www.farm.example.ac.th/durisense/api/v1/auth/social/line/callback
   ```

ตัวเลือกอื่นในแท็บนี้ไม่ต้องเปลี่ยน

### 4.5 คัดลอกรหัส

ที่แท็บ **Basic settings** คัดลอก **Channel ID** (ตัวเลข 10 หลัก) และ **Channel secret** (32 ตัว) เก็บในที่เก็บรหัสลับ

**Email address permission** ปล่อยเป็น Unapplied LINE ไม่ได้บอกว่าอีเมลยืนยันแล้วหรือไม่ DuriSense จึงให้ผู้สมัครยืนยันอีเมลเอง

## 5. ใส่ค่าใน server

1. เข้า server ด้วย SSH แล้วไปที่โฟลเดอร์ติดตั้ง ถ้าติดตั้งไว้ที่อื่นให้เปลี่ยนตามจริง

   ```bash
   cd ~/durisense/infrastructure/server
   ```

2. ทำสำเนา `.env` ไว้ก่อน เผื่อต้องย้อนกลับ เก็บนอกโฟลเดอร์ของโครงการ เพื่อไม่ให้หลุดเข้า repository

   ```bash
   cp -p .env ~/durisense-env.before-sign-in
   ```

   ถ้าต้องย้อนกลับ ให้รัน `cp -p ~/durisense-env.before-sign-in .env` แล้ว `docker compose up -d`

3. รันคำสั่งของผู้ให้บริการที่จะเปิด

   ```bash
   ./setup.sh google
   ./setup.sh line
   ```

   คำสั่งแสดงที่อยู่ callback ของเว็บนี้ก่อน **ให้เทียบกับที่ลงทะเบียนไว้** แล้ววาง ID และ secret ทีละค่า
   ตอนวาง secret จะไม่เห็นตัวอักษรเลย เป็นเรื่องปกติ วางครั้งเดียวแล้วกด Enter

   | ข้อความที่ได้ | ความหมาย |
   | --- | --- |
   | `Google knows this client.` | ID และ secret ของ Google ถูกต้อง |
   | `... but not the redirect URI above` | ที่อยู่ใน Google ไม่ตรง หรือเพิ่งแก้และยังไม่มีผล |
   | `Nothing was changed: ...` | ค่าผิด ยังไม่ได้บันทึก อ่านเหตุผลต่อท้ายแล้วรันใหม่ |
   | `Saved in .env. ...` | บันทึกแล้ว |

   **LINE ไม่มีวิธีถามว่า secret ถูกหรือไม่** คำสั่งจึงตรวจได้แค่รูปแบบ ถ้าผิดจะรู้ตอนกดปุ่มจริง

4. เปิดใช้ค่าใหม่ เว็บอาจใช้ไม่ได้ช่วงสั้น ๆ ขณะ `api` เริ่มใหม่

   ```bash
   docker compose up -d
   docker compose ps
   ```

   รอจน `api` ขึ้น `(healthy)`

5. ตรวจว่าระบบเห็นผู้ให้บริการแล้ว

   ```bash
   curl -s https://www.farm.example.ac.th/durisense/api/v1/auth/options
   ```

   คำตอบต้องมี `"code":"google"` หรือ `"code":"line"` ตามที่เปิดไว้

6. เมื่อทดสอบในข้อ 6 ผ่านแล้ว ทำสำเนา `.env` ชุดใหม่ไว้นอก server ในที่ปลอดภัย แล้วลบสำเนาในขั้นที่ 2

   ```bash
   rm ~/durisense-env.before-sign-in
   ```

`.env` ไม่อยู่ในข้อมูลสำรองประจำวัน ถ้า server เสียและไม่มีสำเนา ต้องขอ secret ใหม่ทั้งหมด

## 6. ทดสอบ

ใช้หน้าต่างส่วนตัวของเบราว์เซอร์ และจดผลทุกข้อ

ตอนนี้ channel ของ LINE ยังเป็น **Developing** จึงเข้าได้เฉพาะ LINE ที่เป็น Admin หรือ Tester ของ channel
เพิ่มคนทดสอบที่แท็บ **Roles** ของ channel → **Invite by email** → เลือก **Tester** → **Send invitation**
ผู้รับต้องเข้า console ด้วยบัญชีของตัวเอง แล้วกด **Accept the invitation** ในอีเมล

### ผูกกับบัญชีเดิม

![ส่วนวิธีเข้าสู่ระบบในหน้าโปรไฟล์](./images/link-account.png)

| ขั้น | ทำ | ผลที่ต้องได้ | Google | LINE |
| --- | --- | --- | --- | --- |
| 1 | เปิดหน้าเข้าสู่ระบบ | เห็นปุ่ม | ☐ | ☐ |
| 2 | เข้าด้วยอีเมลและรหัสผ่านของสมาชิกธรรมดา เปิดหน้าโปรไฟล์ ไปที่ "วิธีเข้าสู่ระบบ" แล้วกด "ผูกบัญชี" ใส่รหัสผ่านของ DuriSense | ไปหน้าของผู้ให้บริการ แล้วกลับมาพร้อมข้อความ "ผูกบัญชีแล้ว" และได้รับอีเมลแจ้ง | ☐ | ☐ |
| 3 | ออกจากระบบ แล้วกดปุ่มเข้าสู่ระบบ | เข้าบัญชีเดิมได้ | ☐ | ☐ |
| 4 | กดปุ่ม แล้วกดยกเลิกที่หน้าของผู้ให้บริการ ถ้ามีให้กด | กลับมาพร้อมข้อความ "ยังไม่ได้เข้าสู่ระบบ" | ☐ | ☐ |

### สมัครใหม่

ใช้บัญชีที่ไม่เคยใช้กับ DuriSense และตั้งชื่อสวนให้รู้ว่าเป็นการทดสอบ

| ขั้น | ทำ | ผลที่ต้องได้ | Google | LINE |
| --- | --- | --- | --- | --- |
| 5 | ที่หน้าสมัคร กดปุ่ม แล้วกรอกชื่อ ชื่อสวน และอีเมลถ้าเป็น LINE | Google เข้าหน้าสวนได้ทันที ส่วน LINE ขึ้น "เหลือยืนยันอีเมล" | ☐ | ☐ |
| 6 | สำหรับ LINE กดลิงก์ในอีเมล แล้วกดปุ่ม LINE อีกครั้ง | เข้าหน้าสวนได้ | – | ☐ |
| 7 | ออกจากระบบ แล้วเข้าอีกครั้ง | เข้าบัญชีเดิม ไม่ถูกถามให้สมัครซ้ำ | ☐ | ☐ |

หน้ากรอกข้อมูลหลังกลับจากผู้ให้บริการมีเวลา 30 นาที ถ้าเกินต้องเริ่มใหม่

### มือถือ

| ขั้น | ทำ | ผลที่ต้องได้ | Google | LINE |
| --- | --- | --- | --- | --- |
| 8 | iPhone ใน Safari | เข้าได้ | ☐ | ☐ |
| 9 | Android ใน Chrome | เข้าได้ | ☐ | ☐ |
| 10 | เปิดลิงก์เว็บจากห้องแชต LINE | LINE เข้าได้ ส่วน Google เห็นปุ่ม "เปิดในเบราว์เซอร์ของเครื่อง" | ☐ | ☐ |

## 7. เปิดให้ทุกคนใช้

ให้ผู้รับผิดชอบด้านข้อมูลส่วนบุคคล (PDPA) ตรวจข้อความในหน้า `/privacy` และ `/terms` ก่อน

### Google

1. เพิ่มเจ้าของ project คนที่สอง ([วิธีทำ](#เพิ่มผู้ดูแลคนที่สอง))
2. เลือก **Audience** ที่เมนูซ้าย กด **Publish app** สถานะต้องเปลี่ยนเป็น **In production**
3. ถ้าต้องการให้หน้าของ Google แสดงชื่อ DuriSense และโลโก้ ต้องผ่าน[การตรวจแบรนด์](https://developers.google.com/identity/verification/authentication-verification)
   ซึ่งต้องยืนยันความเป็นเจ้าของโดเมนใน [Google Search Console](https://search.google.com/search-console) ถ้าใช้โดเมนของหน่วยงาน ให้ขอความช่วยเหลือจากผู้ดูแลโดเมน
   ระหว่างนี้ปุ่มใช้งานได้ แต่ Google จะแสดงเพียงชื่อโดเมน

### LINE

**เปลี่ยนแล้วย้อนกลับไม่ได้** ทำเมื่อครบทุกข้อนี้

- [ ] การทดสอบของ LINE ในข้อ 6 ผ่านทุกขั้น
- [ ] มี Admin อย่างน้อย 2 คน ทั้งใน Provider และใน channel
- [ ] ชื่อ channel, หน้านโยบาย และหน้าเงื่อนไขถูกต้อง

จากนั้นกดคำว่า **Developing** ที่ด้านบนของ channel แล้วยืนยันเปลี่ยนเป็น **Published**
ให้คนที่ไม่ได้เป็น Admin หรือ Tester ลองเข้าหนึ่งคน

## 8. เมื่อใช้ไม่ได้

เริ่มจากดู log หลังลองกดปุ่มซ้ำหนึ่งครั้ง รันในโฟลเดอร์ `infrastructure/server`

```bash
docker compose logs --since 15m api | grep "Sign-in with"
```

และดูว่าใส่ค่าครบหรือไม่ โดยไม่แสดงค่าจริง

```bash
grep -E '^DURISENSE_(GOOGLE|LINE)_' .env | sed -E 's/=.+/=filled in/'
```

ต้องได้สองบรรทัดต่อหนึ่งผู้ให้บริการ และทุกบรรทัดลงท้ายด้วย `filled in`

### ทั้งสองราย

| อาการ | สาเหตุและวิธีแก้ |
| --- | --- |
| ไม่มีปุ่ม | ใส่ค่าไม่ครบทั้งสองค่า หรือยังไม่ได้รัน `docker compose up -d` |
| กลับมาแล้วขึ้น "เข้าสู่ระบบด้วยบัญชีนั้นไม่สำเร็จ" และ log มี `HTTPStatusError` | secret มักผิด รัน `./setup.sh` ของรายนั้นใหม่ แล้ว `docker compose up -d` |
| log มี `ConnectError` หรือ `ConnectTimeout` | server ออกอินเทอร์เน็ตไปหาผู้ให้บริการไม่ได้ ตรวจเครือข่ายและ firewall |
| ไม่สำเร็จ แต่ log ไม่มีบรรทัด `Sign-in with` | ใช้เวลาที่หน้าของผู้ให้บริการเกิน 10 นาที เบราว์เซอร์ไม่เก็บคุกกี้ หรือกลับมาคนละเบราว์เซอร์กับที่เริ่ม ให้เริ่มใหม่ |
| ขึ้น "ผู้ดูแลระบบใช้วิธีนี้ไม่ได้" | บัญชีนั้นเป็นผู้ดูแล ให้ใช้รหัสผ่านกับรหัส 6 หลัก |
| ขึ้น "บัญชียังไม่พร้อมใช้งาน" | ยังไม่ได้กดลิงก์ยืนยันในอีเมล |
| ผูกไม่ได้ เพราะใช้กับสมาชิกคนอื่นอยู่ | บัญชี Google หรือ LINE หนึ่งบัญชีผูกกับสมาชิกได้คนเดียว ให้ยกเลิกการผูกที่บัญชีเดิมก่อน |
| ไม่มีปุ่ม "ผูกบัญชี" ในหน้าโปรไฟล์ | สมาชิกยังไม่ได้ตั้งรหัสผ่าน ให้กด "ส่งลิงก์ตั้งรหัสผ่าน" ก่อน หรือเป็นผู้ดูแลระบบ |
| ไม่ได้รับอีเมลยืนยัน | ดูในเมลขยะ แล้วตรวจการส่งอีเมลของ server ตาม[คู่มือรับมือเหตุขัดข้อง](./incident-runbook.md) |

### Google

| ข้อความ | สาเหตุและวิธีแก้ |
| --- | --- |
| `redirect_uri_mismatch` | Redirect URI ไม่ตรง ดู `http` กับ `https`, `www`, ตัวพิมพ์ และ `/` ท้ายสุด ถ้าเพิ่งแก้ อาจต้องรอ 5 นาทีถึงหลายชั่วโมง |
| `invalid_client` | Client ID ผิด |
| `deleted_client` | client ถูกลบ กู้คืนได้ภายใน 30 วันที่ [Deleted credentials](https://console.cloud.google.com/apis/credentials/deleted) |
| `disallowed_useragent` | เปิดเว็บอยู่ในแอปอื่น ให้เปิดใน Chrome หรือ Safari |

### LINE

| อาการ | สาเหตุและวิธีแก้ |
| --- | --- |
| หน้าของ LINE แจ้งเรื่อง `redirect_uri` | Callback URL ในข้อ 4.4 ไม่ตรง |
| ผู้ดูแลเข้าได้ แต่คนอื่นเข้าไม่ได้ | channel ยังเป็น Developing |
| log มี `InvalidSignatureError` | Channel secret ผิด |
| บนมือถือ กดแล้วกลับมาที่เบราว์เซอร์คนละตัว และไม่สำเร็จ | แอป LINE เปิดเบราว์เซอร์หลักของเครื่อง ให้กดปุ่ม LINE อีกครั้งในหน้าที่กลับมา |

ถ้ายังแก้ไม่ได้และต้องการย้อนกลับ ให้[ปิดปุ่ม](#ปิดปุ่มชั่วคราว)ก่อน สมาชิกยังเข้าด้วยอีเมลและรหัสผ่านได้

## 9. ดูแลต่อเนื่องและรับช่วงงาน

### รายการรับมอบงาน

ผู้รับช่วงควรได้ครบก่อนผู้ดูแลเดิมออกไป

- [ ] ใบจดค่าในข้อ 2 และสำเนา `.env` ล่าสุด รับทางช่องทางที่ปลอดภัย
- [ ] เข้า server ได้ด้วยบัญชีของตัวเอง
- [ ] เป็น Owner ใน project ของ Google
- [ ] เป็น Admin ทั้งใน Provider และใน channel ของ LINE
- [ ] เข้าอีเมลของโครงการได้ เพราะ Google และ LINE แจ้งเรื่องสำคัญไปที่นั่น
- [ ] มีบัญชีผู้ดูแลระบบของ DuriSense เป็นของตัวเอง
- [ ] ลองทำข้อ 6 ขั้นที่ 1-3 สำเร็จด้วยตัวเอง

ตรวจว่าผู้รับช่วงเข้าได้จริงทุกที่ก่อน จึงค่อยถอนสิทธิ์ผู้ดูแลเดิม แล้ว[เปลี่ยน secret](#เปลี่ยน-secret)

### เพิ่มผู้ดูแลคนที่สอง

**Google**: เปิดหน้า [IAM](https://console.cloud.google.com/iam-admin/iam) ของ project กด **Grant access** ใส่บัญชี Google ของคนนั้นใน **New principals** เลือก role **Owner** แล้วกด **Save**
ถ้า Google ส่งคำเชิญทางอีเมล คนนั้นต้องกดยอมรับก่อน ให้ลองเปิดหน้า Clients ของ project เพื่อยืนยัน

**LINE**: สิทธิ์ของ Provider และของ channel แยกกัน ต้องเพิ่มทั้งสองที่

1. ใน Provider เปิดแท็บ **Roles** → **Invite by email** → เลือก **Admin** → **Send invitation**
2. ให้คนนั้นเข้า console ด้วยบัญชีของตัวเอง แล้วกด **Accept the invitation** ในอีเมล สิทธิ์จะไปอยู่กับบัญชีที่เข้า console อยู่ในตอนนั้น
3. ใน channel เปิดแท็บ **Roles** แล้วใช้ **Import from provider** เพิ่มคนเดียวกันเป็น **Admin**

### เปลี่ยน secret

ทำเมื่อ secret หลุด หรือเมื่อผู้ที่รู้ secret ออกจากโครงการ สมาชิกไม่ต้องผูกบัญชีใหม่ และคนที่เข้าระบบอยู่ไม่หลุด

**Google** มี secret พร้อมกันได้สองค่า จึงเปลี่ยนได้โดยปุ่มไม่หยุดทำงาน

1. ที่ **Clients** เปิด client แล้วกด **Add secret** คัดลอกค่าใหม่ทันที
2. บน server รัน `./setup.sh google` ใส่ Client ID เดิมกับ secret ใหม่ แล้วรัน `docker compose up -d`
3. ลองเข้าด้วยปุ่ม Google
4. กลับไปกด **Disable** ที่ secret เก่า ลองเข้าอีกครั้ง แล้วจึงลบ

**LINE** ทำในเวลาที่มีคนใช้น้อย เอกสารของ LINE ไม่ได้บอกว่า secret เก่าใช้ต่อได้นานเท่าใด ให้ถือว่าใช้ไม่ได้ทันที

1. ต่อ SSH เข้า server ให้พร้อม แล้วรัน `./setup.sh line` ค้างไว้ที่คำถาม Channel ID
2. ที่แท็บ **Basic settings** กด **Issue** ข้าง Channel secret แล้วคัดลอกค่าใหม่
3. ใส่ Channel ID เดิมกับ secret ใหม่ รัน `docker compose up -d` แล้วลองเข้าด้วยปุ่ม LINE

ทั้งสองราย ให้ทำสำเนา `.env` ไว้นอก server ใหม่ทุกครั้ง

### เปลี่ยนที่อยู่เว็บ

1. เพิ่ม Redirect URI และ Callback URL ใหม่ใน Google และ LINE **ก่อน**เปลี่ยน โดยยังไม่ลบของเดิม
2. ใน Google เพิ่มโดเมนใหม่ที่ Branding แก้ที่อยู่หน้าแรก นโยบาย และเงื่อนไขในทั้งสองที่
3. เปลี่ยนที่อยู่บน server แล้วทำข้อ 6 ใหม่
4. ลบที่อยู่เดิมเมื่อทุกอย่างใช้ได้

สมาชิกไม่ต้องผูกใหม่ ตราบใดที่ LINE ยังอยู่ใน Provider เดิม

### ปิดปุ่มชั่วคราว

1. เปิด `.env` แล้วลบค่าหลังเครื่องหมาย `=` ของสองบรรทัด `DURISENSE_GOOGLE_...` หรือ `DURISENSE_LINE_...`
2. รัน `docker compose up -d`

การผูกของสมาชิกไม่หาย เมื่อใส่ค่าเดิมกลับจะใช้ได้ต่อ ระหว่างปิด คนที่ไม่มีรหัสผ่านให้กด "ลืมรหัสผ่าน" เพื่อตั้งรหัสผ่านทางอีเมล

### สิ่งที่ห้ามทำ

- **ลบหรือสร้าง Provider ของ LINE ใหม่** สมาชิกทุกคนต้องผูกใหม่
- **ลบ project หรือ client ของ Google** ปุ่มจะหยุดทันที client กู้คืนได้ภายใน 30 วันเท่านั้น
- **ใช้ client หรือ channel ของ server จริงในเครื่องทดสอบ**

### ตรวจเป็นระยะ

| เมื่อใด | สิ่งที่ตรวจ |
| --- | --- |
| หลังปรับรุ่นทุกครั้ง | กดเข้าด้วยปุ่มทั้งสอง |
| ทุกเดือน | มีผู้ดูแลอย่างน้อย 2 คนที่ยังเข้าได้ และสำเนา `.env` เป็นชุดล่าสุด |
| เมื่อได้รับอีเมลจาก Google หรือ LINE | อ่านและทำตามกำหนด Google ลบ client ที่ไม่มีใครใช้ 6 เดือน โดยเตือนก่อน 30 วัน |

## 10. สำหรับผู้พัฒนา

### ลองโดยไม่ต้องมีบัญชี Google หรือ LINE

ระบบมีผู้ให้บริการจำลองให้ใช้ในเครื่องพัฒนา ใครเปิดก็เป็นใครก็ได้ จึงเปิดไม่ได้เมื่อ `DURISENSE_ENVIRONMENT=production`

1. เตรียมเครื่องตาม [README](../../README.md#run)
2. ใน `.env` ที่โฟลเดอร์หลักของ repository ตั้ง `DURISENSE_SOCIAL_SIMULATED=true`
3. รันสองคำสั่งนี้ในคนละหน้าต่าง

   ```powershell
   npm.cmd run backend:up
   npm.cmd run dev
   ```

4. เปิด `http://127.0.0.1:4173/login` **ต้องใช้ที่อยู่นี้** ให้ตรงกับ `DURISENSE_PUBLIC_APP_URL` ถ้าใช้ `localhost` คุกกี้จะไม่ตรงกันและเข้าไม่สำเร็จ
5. กด "เข้าสู่ระบบด้วย บัญชีจำลอง" อีเมลที่ระบบส่งดูได้ที่ `http://127.0.0.1:8025`

ถ้าต้องลองกับ Google จริง ให้สร้าง project และ client แยก ใช้ redirect URI `http://127.0.0.1:4173/api/v1/auth/social/google/callback` แล้วใส่ค่าใน `.env` เอง
Google ยอมให้ใช้ `http` เฉพาะที่อยู่ในเครื่อง ส่วน LINE ไม่ได้ระบุเรื่องนี้ในหน้าที่ตรวจ จึงต้องลองเอง

### โค้ดอยู่ที่ใด

| ไฟล์ | หน้าที่ |
| --- | --- |
| [backend/app/domains/identity/social.py](../../backend/app/domains/identity/social.py) | รายชื่อผู้ให้บริการ ที่อยู่ สิทธิ์ที่ขอ และการตรวจ token |
| [backend/app/api/social.py](../../backend/app/api/social.py) | ขั้นตอนไปและกลับ สมัคร ผูก และยกเลิกการผูก |
| [backend/app/domains/identity/social_accounts.py](../../backend/app/domains/identity/social_accounts.py) | บันทึกการผูก และอายุของแต่ละขั้นตอน |
| [backend/app/domains/identity/simulated_provider.py](../../backend/app/domains/identity/simulated_provider.py) | ผู้ให้บริการจำลอง |
| [frontend/components/auth/social-buttons.tsx](../../frontend/components/auth/social-buttons.tsx) | ปุ่มในหน้าเข้าสู่ระบบและหน้าสมัคร |
| [frontend/components/auth/social-sign-up.tsx](../../frontend/components/auth/social-sign-up.tsx) | หน้ากรอกข้อมูลให้ครบ |
| [frontend/components/auth/sign-in-methods.tsx](../../frontend/components/auth/sign-in-methods.tsx) | ผูกและยกเลิกการผูกในหน้าโปรไฟล์ |
| [frontend/lib/in-app-browser.ts](../../frontend/lib/in-app-browser.ts) | รู้ว่าเปิดเว็บอยู่ในแอป LINE หรือ Facebook |
| [infrastructure/server/setup.sh](../../infrastructure/server/setup.sh) | คำสั่งใส่ค่าใน `.env` |
| [backend/tests/test_social.py](../../backend/tests/test_social.py) | ชุดทดสอบ ไม่ติดต่อ Google หรือ LINE จริง |

รันเฉพาะชุดทดสอบนี้:

```bash
docker compose --profile test run --rm --build api-test pytest -q tests/test_social.py
```

เหตุผลของการออกแบบอยู่ใน [Phase 4A](../phase-4/01-phase-4a-social-sign-in.md)

### เพิ่มผู้ให้บริการรายใหม่

ใช้โครงนี้ได้ทันทีถ้าผู้ให้บริการรองรับ OpenID Connect แบบ authorization code และส่ง `id_token`

1. เพิ่มค่า ID และ secret ใน `backend/app/core/config.py`, `docker-compose.yml`, `infrastructure/server/compose.yml`, `.env.example` และ `infrastructure/server/env.example`
2. เพิ่มชื่อใน `NAMES` และรายละเอียดใน `active_providers` ของ `social.py` ระบุวิธีลงลายเซ็น token ตามเอกสารของรายนั้นเท่านั้น
3. เพิ่มโลโก้ใน `frontend/public/brand` และหน้าตาปุ่มใน `LOOKS` ของ `social-buttons.tsx` ตามกฎของเจ้าของแบรนด์
4. เพิ่มคำสั่งใน `setup.sh`
5. เพิ่มการทดสอบใน `test_social.py` ให้ครบทั้ง token ผิดลายเซ็น หมดอายุ และเป็นของแอปอื่น
6. เพิ่มชื่อผู้ให้บริการและข้อมูลที่ได้รับในหน้านโยบาย แล้วเพิ่มขั้นตอนในคู่มือนี้

## เอกสารต้นทาง

- Google: [เริ่มต้น](https://support.google.com/cloud/answer/15544987), [Branding](https://support.google.com/cloud/answer/15549049), [Audience และสถานะ](https://support.google.com/cloud/answer/15549945), [จัดการ client และ secret](https://support.google.com/cloud/answer/15549257), [กฎของ redirect URI](https://developers.google.com/identity/protocols/oauth2/web-server), [ให้สิทธิ์ใน project](https://docs.cloud.google.com/iam/docs/grant-role-console)
- LINE: [เริ่มใช้ LINE Login](https://developers.line.biz/en/docs/line-login/getting-started/), [เชื่อมกับเว็บ](https://developers.line.biz/en/docs/line-login/integrate-line-login/), [เข้า console](https://developers.line.biz/en/docs/line-developers-console/login-account/), [สิทธิ์ของผู้ดูแล](https://developers.line.biz/en/docs/line-developers-console/managing-roles/), [คำแนะนำเรื่อง Provider และ channel](https://developers.line.biz/en/docs/line-developers-console/best-practices-for-provider-and-channel-management/)
