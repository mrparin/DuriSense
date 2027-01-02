# ขอเปิดใช้บริการเข้าสู่ระบบด้วย Google และ LINE ทีละขั้น

คู่มือนี้เริ่มตั้งแต่ยังไม่มีบัญชีอะไรเลย จนได้รหัสไปใส่ใน server ทำทีละขั้นตามลำดับ
ทุกขั้นบอกว่าต้อง**ทำ**อะไร และต้อง**เห็น**อะไร ถ้ายังไม่เห็นตามที่บอก อย่าเพิ่งไปขั้นต่อไป

- [ส่วนที่ 1: Google](#ส่วนที่-1-google) 12 ขั้น
- [ส่วนที่ 2: LINE](#ส่วนที่-2-line) 9 ขั้น
- [ส่วนที่ 3: นำรหัสไปใช้](#ส่วนที่-3-นำรหัสไปใช้)

สองส่วนแรกแยกจากกัน ทำเพียงส่วนเดียวก็ได้ บริการทั้งสองไม่ต้องรอเจ้าหน้าที่อนุมัติก่อนจึงจะทดสอบได้

> **ถ้าเว็บนี้มีปุ่ม Google และ LINE อยู่แล้ว ไม่ต้องทำซ้ำ** ให้ขอสิทธิ์เข้าของเดิมจากผู้ดูแลคนก่อน ตาม[การรับช่วงงาน](./social-sign-in.md#9-ดูแลต่อเนื่องและรับช่วงงาน)
> การสร้าง Provider ของ LINE ใหม่จะทำให้สมาชิกทุกคนต้องผูก LINE ใหม่
> คู่มือนี้ใช้เมื่อเปิดเว็บใหม่ หรือเตรียมชุดแยกสำหรับเครื่องทดสอบ

ตรวจกับเอกสารของ Google และ LINE เมื่อ 2 มกราคม 2027 ปุ่มบางปุ่มอาจย้ายที่หรือเปลี่ยนชื่อเล็กน้อย
บางหน้าแสดงเป็นภาษาไทยตามภาษาของบัญชี เปลี่ยนเป็นภาษาอังกฤษจะเทียบกับคู่มือได้ง่ายกว่า

## เตรียมก่อนเริ่ม

1. ใช้คอมพิวเตอร์ เปิด Chrome หรือ Edge และมีมือถืออยู่ใกล้ตัว
2. คัดลอก 5 บรรทัดนี้ลงในไฟล์ข้อความของตัวเอง แล้วแทน `https://www.farm.example.ac.th/durisense` ด้วยที่อยู่จริงของเว็บ จะใช้คัดลอกไปวางตลอดคู่มือ

   ```text
   หน้าแรก:            https://www.farm.example.ac.th/durisense
   นโยบาย:             https://www.farm.example.ac.th/durisense/privacy
   เงื่อนไข:             https://www.farm.example.ac.th/durisense/terms
   ที่อยู่กลับ Google:     https://www.farm.example.ac.th/durisense/api/v1/auth/social/google/callback
   ที่อยู่กลับ LINE:       https://www.farm.example.ac.th/durisense/api/v1/auth/social/line/callback
   ```

3. เปิดสามที่อยู่แรกในเบราว์เซอร์ ต้องเห็นหน้าเว็บทั้งสามหน้าโดยไม่ต้องเข้าสู่ระบบ
4. เตรียมที่เก็บรหัสลับ เช่น โปรแกรมจัดการรหัสผ่าน

**รหัสที่เรียกว่า secret เป็นความลับ** ห้ามส่งทางแชตหรืออีเมล ห้ามใส่ใน repository และปิดไว้ก่อนถ่ายภาพหน้าจอ

---

## ส่วนที่ 1: Google

เมื่อจบส่วนนี้ จะได้ **Client ID** และ **Client secret**

### ขั้นที่ 1: สร้างบัญชี Google ของโครงการ

ข้ามได้ถ้ามีอยู่แล้ว ไม่ควรใช้บัญชีส่วนตัว เพราะวันหนึ่งต้องส่งต่อให้คนอื่น

**ทำ**

1. เปิดหน้าต่างส่วนตัวของเบราว์เซอร์ ไปที่ [accounts.google.com](https://accounts.google.com)
2. กด **Create account** แล้วเลือก **For my personal use** หรือ **Personal use**
3. กรอกชื่อและข้อมูลตามที่ถาม
4. ตั้งที่อยู่ Gmail ใหม่ หรือกด **Use your existing email** ถ้าจะใช้อีเมลของหน่วยงานที่มีอยู่ แล้วใส่รหัสที่ส่งไปทางอีเมลนั้น
5. ตั้งรหัสผ่าน แล้วทำตามหน้าจอจนจบ

**เห็น** หน้าบัญชี Google ที่แสดงชื่อของโครงการ

### ขั้นที่ 2: เปิดการยืนยันสองขั้น

Google ให้บัญชีที่ใช้ Google Cloud เปิดการยืนยันสองขั้นก่อน จึงจะเข้าหน้าตั้งค่าได้

**ทำ**

1. เปิด [myaccount.google.com](https://myaccount.google.com) แล้วเลือก **Security & sign-in** หรือ **Security**
2. ที่หัวข้อ **How you sign in to Google** เลือก **2-Step Verification** แล้วเปิดใช้ตามหน้าจอ
3. สร้าง **Backup codes** แล้วเก็บไว้กับรหัสลับอื่น เผื่อมือถือหาย

**เห็น** 2-Step Verification ขึ้นว่าเปิดอยู่

### ขั้นที่ 3: เข้า Google Cloud

**ทำ**

1. เปิด [console.cloud.google.com](https://console.cloud.google.com) ด้วยบัญชีของโครงการ
2. ถ้ามีหน้าต่างให้เลือกประเทศและยอมรับเงื่อนไข ให้เลือก Thailand อ่านเงื่อนไข แล้วกดยอมรับ
3. ถ้ามีข้อความชวนทดลองใช้ฟรีหรือใส่บัตรเครดิต ไม่ต้องกด ขั้นตอนในคู่มือนี้ไม่มีขั้นใดให้ใส่บัตร

**เห็น** หน้าหลักของ Google Cloud และรูปบัญชีที่มุมขวาบนเป็นบัญชีของโครงการ

### ขั้นที่ 4: สร้าง project

Project คือกล่องที่เก็บการตั้งค่าทั้งหมดของเว็บนี้

**ทำ**

1. เปิด [หน้าสร้าง project](https://console.cloud.google.com/projectcreate)
2. ช่อง **Project name** ใส่ `durisense` ถ้าเป็นชุดสำหรับเครื่องทดสอบ ใช้ `durisense-test`
3. ช่อง **Location** ถ้าเลือกได้ ให้ใช้ **No organization** หรือค่าที่หน้าจอใส่มาให้
4. กด **Create** แล้วรอสักครู่
5. กดชื่อ project ที่แถบบนของหน้า เลือก project ที่เพิ่งสร้าง

**เห็น** แถบบนแสดงชื่อ `durisense` ให้ดูชื่อนี้ทุกครั้งก่อนทำขั้นต่อไป เพราะการตั้งค่าแยกกันในแต่ละ project

### ขั้นที่ 5: เริ่มตั้งค่าหน้าเข้าสู่ระบบ

**ทำ**

1. เปิด [Google Auth Platform](https://console.cloud.google.com/auth/overview)
2. กด **Get started**
3. กรอกตามนี้

   | ส่วน | ช่อง | ใส่ | แล้วกด |
   | --- | --- | --- | --- |
   | App Information | App name | `DuriSense` | |
   | | User support email | เลือกอีเมลของโครงการ | **Next** |
   | Audience | | **External** | **Next** |
   | Contact Information | Email addresses | อีเมลของโครงการ | **Next** |
   | Finish | ช่องยอมรับ Google API Services: User Data Policy | อ่าน แล้วติ๊ก | **Continue** |

4. กด **Create**

อย่าเลือก Personal ในส่วน Audience เพราะใช้ได้คนเดียวและเปลี่ยนภายหลังไม่ได้

**เห็น** เมนูซ้ายมี Overview, Branding, Audience, Clients และ Data Access

### ขั้นที่ 6: กรอกข้อมูลเว็บ

**ทำ**

1. เลือก **Branding** ที่เมนูซ้าย
2. ที่ **Authorized domains** เพิ่มโดเมนหลักก่อน เช่น `example.ac.th` **ไม่มี** `https://` ไม่มี `www` และไม่มี `/`
3. ที่ **App domain** ใส่สามที่อยู่จากไฟล์ข้อความ

   | ช่อง | ใส่ |
   | --- | --- |
   | Application home page | หน้าแรก |
   | Application privacy policy link | นโยบาย |
   | Application terms of service link | เงื่อนไข |

4. ตรวจว่า **Developer contact information** เป็นอีเมลของโครงการ
5. เว้น **App logo** ไว้ เพราะถ้าใส่ต้องผ่านการตรวจของ Google ก่อน
6. กด **Save**

**เห็น** ข้อความว่าบันทึกแล้ว และไม่มีช่องใดขึ้นสีแดง

### ขั้นที่ 7: ดูสิทธิ์ที่ขอ

**ทำ** เลือก **Data Access** ที่เมนูซ้าย แล้ว**ไม่ต้องเพิ่มอะไร** DuriSense ขอเพียงชื่อและอีเมล ซึ่งใช้ได้เลย

**เห็น** รายการสิทธิ์พิเศษ (sensitive และ restricted) ว่างอยู่

### ขั้นที่ 8: สร้าง client

**ทำ**

1. เลือก **Clients** ที่เมนูซ้าย แล้วกด **Create client**
2. ที่ **Application type** เลือก **Web application**
3. ช่อง **Name** ใส่ `DuriSense server` ชื่อนี้เห็นเฉพาะในหน้าตั้งค่า
4. เว้น **Authorized JavaScript origins** ไว้
5. ที่ **Authorized redirect URIs** กด **Add URI** แล้ววาง "ที่อยู่กลับ Google" จากไฟล์ข้อความ
6. ถ้ามีช่อง **Use this client for an AI-powered agent** ไม่ต้องติ๊ก

**เห็น** ที่อยู่ขึ้นต้นด้วย `https://` ลงท้ายด้วย `/google/callback` ไม่มีช่องว่างและไม่มี `/` ต่อท้าย **อ่านทวนอีกครั้งก่อนกดขั้นต่อไป** จุดนี้ผิดบ่อยที่สุด

### ขั้นที่ 9: เก็บ Client ID และ Client secret

**เตรียมที่เก็บรหัสลับให้เปิดอยู่ก่อน** Google แสดง secret เต็มเพียงครั้งเดียว

**ทำ**

1. กด **Create**
2. คัดลอก **Client ID** ไปเก็บ
3. คัดลอก **Client secret** ไปเก็บ **ก่อน**ปิดหน้าต่าง
4. ถ้าดาวน์โหลดเป็นไฟล์ ให้ย้ายไฟล์เข้าที่เก็บรหัสลับ แล้วลบออกจากโฟลเดอร์ Downloads

**เห็น** Client ID ลงท้ายด้วย `.apps.googleusercontent.com` และมี client ชื่อ `DuriSense server` ในรายการ

ถ้าปิดไปก่อนได้เก็บ secret ไม่ต้องสร้าง client ใหม่ เปิด client นั้นแล้วกด **Add secret** จะได้ค่าใหม่ จากนั้นปิดใช้ (**Disable**) และลบค่าเก่า

### ขั้นที่ 10: เพิ่มเจ้าของคนที่สอง

**ทำ**

1. เปิดหน้า [IAM](https://console.cloud.google.com/iam-admin/iam) ตรวจชื่อ project ที่แถบบน
2. กด **Grant access** ใส่บัญชี Google ของคนที่สองใน **New principals**
3. ที่ **Select a role** เลือก **Owner** แล้วกด **Save**
4. ให้คนที่สองเข้า [หน้า Clients](https://console.cloud.google.com/auth/clients) ด้วยบัญชีของตัวเอง ถ้าได้รับอีเมลเชิญ ให้กดยอมรับก่อน

**เห็น** คนที่สองเปิดหน้า Clients ของ project นี้ได้ด้วยตัวเอง

### ขั้นที่ 11: ใส่ค่าใน server และทดสอบ

ทำตาม[ส่วนที่ 3](#ส่วนที่-3-นำรหัสไปใช้) แล้วกลับมาขั้นที่ 12 เมื่อทดสอบผ่าน

ระหว่างนี้สถานะเป็น **Testing** ซึ่งใช้ทดสอบได้ เพราะขอเพียงชื่อและอีเมล จึงไม่ต้องเพิ่มใครในรายชื่อ Test users

### ขั้นที่ 12: เปิดให้ทุกคนใช้

ทำเมื่อหน้านโยบายและเงื่อนไขผ่านการตรวจแล้ว

**ทำ**

1. เลือก **Audience** ที่เมนูซ้าย
2. กด **Publish app** แล้วยืนยัน

**เห็น** สถานะเป็น **In production**

หน้าของ Google จะแสดงเพียงชื่อโดเมน ถ้าต้องการให้แสดงชื่อ DuriSense ให้กด **Verify branding** ที่หน้า Branding
ก่อนกด ต้องยืนยันว่าเป็นเจ้าของโดเมนใน [Google Search Console](https://search.google.com/search-console) ซึ่งถ้าเป็นโดเมนของหน่วยงาน ต้องขอให้ผู้ดูแลโดเมนช่วย ทำภายหลังได้ ปุ่มใช้งานได้ตามปกติ

---

## ส่วนที่ 2: LINE

เมื่อจบส่วนนี้ จะได้ **Channel ID** และ **Channel secret**

### ขั้นที่ 1: เลือกบัญชีที่เป็นเจ้าของ

**คิดให้ดีก่อน เพราะย้ายภายหลังไม่ได้** ถ้าต้องสร้างใหม่ สมาชิกทุกคนต้องผูก LINE ใหม่

**ทำ** ตกลงกันในทีมว่าใช้บัญชี LINE ใด ควรเป็นบัญชีของโครงการหรือของอาจารย์ผู้รับผิดชอบ ไม่ใช่ของนักศึกษาที่จะจบไป และเลือก Admin คนที่สองไว้เลย

**เห็น** ชื่อเจ้าของและ Admin คนที่สองอยู่ในใบจดค่าของโครงการ

### ขั้นที่ 2: เตรียมบัญชี LINE บนมือถือ

**ทำ**

1. เปิดแอป LINE บนมือถือที่ใช้บัญชีนั้น ไปที่หน้าหลัก แล้วกดรูปเฟือง **การตั้งค่า** → **บัญชี**
2. ถ้ายังไม่มีอีเมล ให้เพิ่มอีเมลและใส่รหัสยืนยัน
3. ถ้ายังไม่มีรหัสผ่าน ให้ตั้งรหัสผ่าน

**เห็น** หน้าบัญชีมีทั้งอีเมลและรหัสผ่านแล้ว

### ขั้นที่ 3: เข้า LINE Developers Console

**ทำ**

1. บนคอมพิวเตอร์ เปิด [LINE Developers Console](https://developers.line.biz/console/) ถ้ายังไม่ได้เข้าสู่ระบบ กด **Log in to Console**
2. เลือก **LINE account** เข้าด้วยอีเมลกับรหัสผ่านของ LINE หรือสแกน QR code ด้วยแอป LINE
3. ถ้าหน้าจอแสดงรหัส ให้ใส่รหัสนั้นในแอป LINE บนมือถือ หรือทำตามที่หน้าจอบอก
4. ถ้าเข้าครั้งแรก กรอก **Developer name** และ **Your email** ติ๊กยอมรับข้อตกลง แล้วกด **Create my account**

เลือก LINE account ไม่ใช่ Business account เพราะช่วงทดสอบต้องใช้บัญชี LINE ที่เชื่อมกับบัญชีผู้พัฒนา

**เห็น** หน้าหลักของ console ที่มีรายการ **Providers**

### ขั้นที่ 4: สร้าง Provider

Provider คือชื่อเจ้าของบริการ ผู้ใช้เห็นชื่อนี้ตอนกดอนุญาต

**ทำ**

1. ที่หน้า Providers กด **Create**
2. ช่อง **Provider name** ใส่ `DuriSense` หรือชื่อหน่วยงาน
3. กด **Create**

ถ้าบัญชีนี้มี Provider อื่นอยู่แล้ว อย่านำมาใช้ร่วม เว้นแต่เป็นของโครงการนี้

**เห็น** หน้าของ Provider ใหม่ มีแท็บ **Channels**, **Roles** และ **Settings**

### ขั้นที่ 5: สร้าง channel

**ทำ**

1. ที่แท็บ **Channels** เลือก **LINE Login**
2. กรอกตามตาราง

   | ช่อง | ใส่ | จำเป็น |
   | --- | --- | --- |
   | Channel type | LINE Login | ใช่ |
   | Provider | `DuriSense` | ใช่ |
   | Region to provide the service | **Thailand** (แก้ภายหลังไม่ได้) | ใช่ |
   | Company or owner's country or region | **Thailand** | ใช่ |
   | Channel icon | เว้นได้ | |
   | Channel name | `DuriSense` ห้ามมีคำว่า LINE | ใช่ |
   | Channel description | `ระบบดูแลสวนทุเรียน` | ใช่ |
   | App types | ติ๊ก **Web app** อย่างเดียว | ใช่ |
   | Email address | อีเมลของโครงการ | ใช่ |
   | Privacy policy URL | นโยบาย จากไฟล์ข้อความ | ควรใส่ |
   | Terms of use URL | เงื่อนไข จากไฟล์ข้อความ | ควรใส่ |

3. อ่านแล้วติ๊กยอมรับ **LINE Developers Agreement** และนโยบายของ LY Corporation ที่ขึ้นมาเมื่อเลือก Thailand
4. กด **Create** ถ้ามีหน้าต่างถามยืนยัน ให้อ่านแล้วกดยอมรับ

**เห็น** หน้าของ channel ชื่อ `DuriSense` มีแท็บ **Basic settings**, **LINE Login** และ **Roles** และมีคำว่า **Developing** ด้านบน

### ขั้นที่ 6: ใส่ที่อยู่กลับ

**ทำ**

1. เปิดแท็บ **LINE Login**
2. ตรวจว่า **Use LINE Login in your web app** เปิดอยู่ ส่วน **Use LINE Login in your mobile app** ปิดไว้
3. ที่ **Callback URL** กดแก้ไข วาง "ที่อยู่กลับ LINE" จากไฟล์ข้อความ แล้วบันทึก
4. ตัวเลือกอื่นในแท็บนี้ไม่ต้องเปลี่ยน

**เห็น** ที่อยู่ที่บันทึกแล้วขึ้นต้นด้วย `https://` ลงท้ายด้วย `/line/callback` ไม่มี `/` ต่อท้าย

### ขั้นที่ 7: เก็บ Channel ID และ Channel secret

**ทำ**

1. เปิดแท็บ **Basic settings**
2. คัดลอก **Channel ID** ไปเก็บ
3. เลื่อนลงไปที่ **Channel secret** แล้วคัดลอกไปเก็บในที่เก็บรหัสลับ

**เห็น** Channel ID เป็นตัวเลข 10 หลัก และ Channel secret ยาว 32 ตัว มีเฉพาะตัวเลขกับ a ถึง f

สองอย่างที่**ไม่ต้องกด**ในหน้านี้:

- **Issue** ข้าง Channel secret เพราะจะได้ secret ใหม่แทนค่าเดิม
- **Apply** ที่ Email address permission เพราะ DuriSense ให้ผู้สมัครกรอกและยืนยันอีเมลเอง

### ขั้นที่ 8: เพิ่ม Admin คนที่สอง ใส่ค่าใน server และทดสอบ

**ทำ**

1. เพิ่ม Admin คนที่สองทั้งใน Provider และใน channel ตาม[วิธีเพิ่มผู้ดูแล](./social-sign-in.md#เพิ่มผู้ดูแลคนที่สอง)
2. ใส่ค่าใน server และทดสอบตาม[ส่วนที่ 3](#ส่วนที่-3-นำรหัสไปใช้)

ตอนนี้เข้าได้เฉพาะ LINE ของ Admin และ Tester คนอื่นกดปุ่มแล้ว LINE จะไม่ให้เข้า เป็นเรื่องปกติของสถานะ Developing

**เห็น** ใช้ปุ่ม LINE เข้าสู่ระบบได้ด้วยบัญชีของ Admin ทั้งสองคน

### ขั้นที่ 9: เปิดให้ทุกคนใช้

**เปลี่ยนแล้วย้อนกลับไม่ได้** ทำเมื่อทดสอบครบ และหน้านโยบายกับเงื่อนไขผ่านการตรวจแล้ว

**ทำ** กดคำว่า **Developing** ที่ด้านบนของ channel แล้วยืนยันเปลี่ยนเป็น **Published**

**เห็น** ด้านบนขึ้นว่า **Published** และคนที่ไม่ได้เป็น Admin หรือ Tester เข้าได้

---

## ส่วนที่ 3: นำรหัสไปใช้

ต้องเข้า server ของ DuriSense ได้ด้วย SSH ทำครั้งละหนึ่งบริการ

1. ใส่ค่าตาม[คู่มือหลัก ข้อ 5](./social-sign-in.md#5-ใส่ค่าใน-server) คำสั่งหลักคือ

   ```bash
   cd ~/durisense/infrastructure/server
   ./setup.sh google      # หรือ ./setup.sh line
   docker compose up -d
   ```

2. เปิดหน้าเข้าสู่ระบบในหน้าต่างส่วนตัว ต้องเห็นปุ่มใหม่
3. ทดสอบตาม[ตารางในข้อ 6](./social-sign-in.md#6-ทดสอบ)
4. ถ้าใช้ไม่ได้ ดู[ตารางแก้ปัญหาในข้อ 8](./social-sign-in.md#8-เมื่อใช้ไม่ได้)

## ตรวจครั้งสุดท้าย

| รายการ | Google | LINE |
| --- | --- | --- |
| เจ้าของเป็นบัญชีของโครงการ และมีผู้ดูแลอย่างน้อย 2 คน | ☐ | ☐ |
| ที่อยู่กลับตรงกับที่ `./setup.sh` แสดงทุกตัวอักษร | ☐ | ☐ |
| secret อยู่ในที่เก็บรหัสลับ และไม่มีค้างใน Downloads แชต หรือภาพหน้าจอ | ☐ | ☐ |
| ทดสอบครบตามตาราง รวมถึงมือถือ | ☐ | ☐ |
| สำเนา `.env` ชุดใหม่เก็บไว้นอก server แล้ว | ☐ | ☐ |
| เปิดให้ทุกคนใช้แล้ว (In production หรือ Published) | ☐ | ☐ |

## เอกสารต้นทาง

- Google: [สร้างบัญชี](https://support.google.com/accounts/answer/27441), [ยืนยันสองขั้น](https://support.google.com/accounts/answer/185839), [ข้อกำหนดของ Google Cloud](https://docs.cloud.google.com/docs/authentication/mfa-requirement), [สร้าง project](https://developers.google.com/workspace/guides/create-project), [ตั้งค่าหน้าเข้าสู่ระบบ](https://developers.google.com/workspace/guides/configure-oauth-consent), [Branding](https://support.google.com/cloud/answer/15549049), [client และ secret](https://support.google.com/cloud/answer/15549257), [Audience](https://support.google.com/cloud/answer/15549945)
- LINE: [เพิ่มอีเมลและรหัสผ่านในแอป](https://help.line.me/line/smartphone?contentId=20000060&lang=en), [เข้า console](https://developers.line.biz/en/docs/line-developers-console/login-account/), [Provider และ channel](https://developers.line.biz/en/docs/line-developers-console/overview/), [เริ่มใช้ LINE Login](https://developers.line.biz/en/docs/line-login/getting-started/), [Callback URL](https://developers.line.biz/en/docs/line-login/integrate-line-login/)
