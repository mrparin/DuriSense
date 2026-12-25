import {
  Activity,
  ArrowRight,
  BellRing,
  BookOpenCheck,
  Cable,
  ChartNoAxesCombined,
  CheckCircle2,
  Cpu,
  Database,
  ExternalLink,
  LogIn,
  LockKeyhole,
  MapPinned,
  RadioTower,
  Settings2,
  ShieldCheck,
  Smartphone,
  Sprout,
  ThermometerSun,
  ToggleLeft,
  UserPlus,
  Wifi,
} from "lucide-react";
import Link from "next/link";
import { HeroMedia } from "@/components/landing/hero-media";
import { PublicShell } from "@/components/public-shell";

const capabilities = [
  {
    number: "01",
    title: "เห็นสภาพแปลงจากข้อมูลล่าสุด",
    description:
      "ดูอุณหภูมิ ความชื้นอากาศ ความชื้นดิน ลม แสง และธาตุอาหารในดิน พร้อมเวลาที่วัด",
    icon: ChartNoAxesCombined,
  },
  {
    number: "02",
    title: "รู้เมื่อข้อมูลหรืออุปกรณ์ผิดปกติ",
    description:
      "บอกให้รู้ว่าอุปกรณ์ไหนขาดการติดต่อ แบตเตอรี่ต่ำ หรือค่าไหนผิดปกติ จะได้แก้จุดสำคัญก่อน",
    icon: BellRing,
  },
  {
    number: "03",
    title: "ดูแลได้หลายสวน หลายแปลง",
    description:
      "แยกสถานีตรวจอากาศและเซนเซอร์วัดดินตามแปลงที่ติดตั้งจริง ย้ายอุปกรณ์ได้โดยประวัติไม่หาย",
    icon: RadioTower,
  },
  {
    number: "04",
    title: "สั่งปั๊มน้ำและวาล์วจากหน้าจอ",
    description:
      "สถานะเปลี่ยนเมื่ออุปกรณ์ยืนยันกลับมาแล้วเท่านั้น และเก็บประวัติการสั่งงานทุกครั้ง",
    icon: ShieldCheck,
  },
];

const flow = [
  {
    step: "รับข้อมูล",
    detail: "สถานีตรวจอากาศและเซนเซอร์วัดดินส่งข้อมูลเข้าระบบแบบเข้ารหัส",
    icon: Wifi,
  },
  {
    step: "ตรวจและจัดเก็บ",
    detail: "ระบบตรวจว่าข้อมูลมาจากอุปกรณ์ที่ลงทะเบียนไว้ ไม่ซ้ำ และอยู่ในช่วงที่วัดได้จริง",
    icon: Database,
  },
  {
    step: "แสดงผลให้ใช้งาน",
    detail: "ดูสถานะ กราฟ และการแจ้งเตือนได้เฉพาะสวนที่คุณเป็นสมาชิก",
    icon: Smartphone,
  },
];

const supportedDevices = [
  {
    number: "01",
    category: "สถานีหลัก",
    title: "สถานีตรวจอากาศ",
    description:
      "วัดสภาพอากาศในแปลง และส่งข้อมูลของเซนเซอร์ที่ต่ออยู่เข้าระบบ",
    readings: ["อุณหภูมิอากาศ", "ความชื้นอากาศ", "ลม", "แสง"],
    icon: RadioTower,
  },
  {
    number: "02",
    category: "เซนเซอร์วัดดิน",
    title: "เซนเซอร์วัดดินแบบ 2 ค่า",
    description:
      "วัดอุณหภูมิและความชื้นดิน เหมาะกับการวางหลายจุดในแปลงเพื่อดูว่าตรงไหนแห้งหรือแฉะ",
    readings: ["อุณหภูมิดิน", "ความชื้นดิน"],
    icon: ThermometerSun,
  },
  {
    number: "03",
    category: "เซนเซอร์วัดดิน",
    title: "เซนเซอร์วัดดินแบบ 7 ค่า",
    description:
      "วัดความชื้น ความเป็นกรด-ด่าง ความเค็ม และธาตุอาหารหลักได้ในตัวเดียว",
    readings: ["อุณหภูมิ", "ความชื้น", "EC", "pH", "N", "P", "K"],
    icon: Sprout,
  },
  {
    number: "04",
    category: "อุปกรณ์ควบคุม",
    title: "กล่องควบคุม 4 ช่อง",
    description:
      "เปิดหรือปิดปั๊มน้ำและวาล์ว ตั้งให้ปิดเองตามเวลาได้ และดูได้ว่าอุปกรณ์ทำตามคำสั่งแล้วหรือยัง",
    readings: ["เปิด / ปิด", "ตั้งเวลาปิด", "สถานะล่าสุด"],
    icon: ToggleLeft,
  },
];

const quickStart = [
  {
    step: "สมัครสมาชิก",
    detail: "กรอกชื่อ อีเมล และรหัสผ่าน",
    icon: UserPlus,
  },
  {
    step: "ยืนยันบัญชีและเข้าสู่ระบบ",
    detail: "กดลิงก์ยืนยันในอีเมล หรือรอผู้ดูแลระบบอนุมัติ แล้วเข้าสู่ระบบ",
    icon: LogIn,
  },
  {
    step: "เพิ่มสวนและแปลง",
    detail: "แบ่งแปลงให้ตรงกับพื้นที่จริง และเพิ่มคนที่ช่วยดูแลสวน",
    icon: MapPinned,
  },
  {
    step: "เพิ่มอุปกรณ์",
    detail: "เพิ่มสถานีตรวจอากาศและเซนเซอร์วัดดิน แล้วบันทึกว่าติดตั้งไว้ที่ไหน",
    icon: Settings2,
  },
  {
    step: "ติดตามและดูแลสวน",
    detail: "ดูค่าล่าสุด กราฟ และการแจ้งเตือน แล้วสั่งปั๊มน้ำหรือวาล์วได้จากหน้าจอ",
    icon: Activity,
  },
];

export default function HomePage() {
  return (
    <PublicShell>
      <section className="hero" aria-labelledby="hero-title">
        <HeroMedia />
        <div className="hero__overlay" aria-hidden="true" />
        <div className="container hero__content">
          <div className="hero__copy">
            <p className="eyebrow eyebrow--light">ระบบดูแลแปลงทุเรียนอัจฉริยะ</p>
            <h1 id="hero-title">DuriSense</h1>
            <p className="hero__lead">
              รู้สภาพอากาศ ความชื้นดิน และธาตุอาหารของแต่ละแปลงจากมือถือ
              จะได้วางแผนให้น้ำและดูแลสวนได้ถูกจังหวะ
            </p>
            <div className="hero__actions">
              <Link className="button button--accent button--large" href="/register">
                เริ่มต้นใช้งาน
                <ArrowRight aria-hidden="true" />
              </Link>
              <Link className="button button--ghost-light button--large" href="/login">
                เข้าสู่ระบบ
              </Link>
            </div>
          </div>
        </div>
        <div className="hero__facts" aria-label="ข้อมูลสำคัญของระบบ">
          <div className="container hero__facts-inner">
            <span><CheckCircle2 aria-hidden="true" />ภาษาไทย ใช้บนมือถือได้</span>
            <span><Cpu aria-hidden="true" />ลองใช้กับข้อมูลจำลองก่อนได้</span>
            <span><Wifi aria-hidden="true" />รองรับอุปกรณ์จริง</span>
          </div>
        </div>
      </section>

      <section className="intro-band" aria-labelledby="intro-title">
        <div className="container intro-band__grid">
          <div>
            <p className="eyebrow">ดูแลสวนจากสิ่งที่กำลังเกิดขึ้นจริง</p>
            <h2 id="intro-title">ข้อมูลที่อ่านง่าย<br />และนำไปใช้ได้ทันที</h2>
          </div>
          <div className="intro-band__copy">
            <p>
              DuriSense รวมข้อมูลจากสถานีตรวจอากาศและเซนเซอร์วัดดินของทุกแปลงไว้ที่เดียว
              ผู้ดูแลสวนจึงเห็นค่าล่าสุด ประวัติย้อนหลัง และสถานะอุปกรณ์พร้อมกัน
            </p>
            <Link className="text-link" href="/about">
              รู้จักโครงการ DuriSense
              <ArrowRight aria-hidden="true" />
            </Link>
          </div>
        </div>
      </section>

      <section className="capabilities-section" id="capabilities" aria-labelledby="capabilities-title">
        <div className="container">
          <header className="section-heading section-heading--split">
            <div>
              <p className="eyebrow">ความสามารถหลัก</p>
              <h2 id="capabilities-title">ออกแบบตามงานของคนดูแลแปลง</h2>
            </div>
            <p>ดูข้อมูลสวน รับการแจ้งเตือน และสั่งอุปกรณ์ได้จากที่เดียว</p>
          </header>

          <div className="capability-list">
            {capabilities.map((item) => {
              const Icon = item.icon;
              return (
                <article className="capability-row" key={item.number}>
                  <span className="capability-row__number">{item.number}</span>
                  <Icon className="capability-row__icon" aria-hidden="true" />
                  <h3>{item.title}</h3>
                  <p>{item.description}</p>
                  <ArrowRight className="capability-row__arrow" aria-hidden="true" />
                </article>
              );
            })}
          </div>
        </div>
      </section>

      <section className="devices-section" id="devices" aria-labelledby="devices-title">
        <div className="container devices-section__layout">
          <header className="devices-section__heading">
            <p className="eyebrow">อุปกรณ์ที่รองรับ</p>
            <h2 id="devices-title">เลือกอุปกรณ์ให้เหมาะกับแต่ละแปลง</h2>
            <p>
              ลองใช้กับข้อมูลจำลองก่อนได้ เมื่อติดตั้งอุปกรณ์จริงแล้ว
              ก็ใช้หน้าจอเดิมได้เลย
            </p>
          </header>

          <div className="device-list">
            {supportedDevices.map((device) => {
              const Icon = device.icon;
              return (
                <article className="device-item" key={device.number}>
                  <span className="device-item__number">{device.number}</span>
                  <Icon className="device-item__icon" aria-hidden="true" />
                  <div className="device-item__content">
                    <p className="device-item__category">{device.category}</p>
                    <h3>{device.title}</h3>
                    <p>{device.description}</p>
                    <div className="device-item__readings" aria-label={`ข้อมูลที่รองรับโดย ${device.title}`}>
                      {device.readings.map((reading) => <span key={reading}>{reading}</span>)}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </div>

        <div className="container device-connection">
          <div className="device-connection__title">
            <Cable aria-hidden="true" />
            <div>
              <span>การเชื่อมต่อของอุปกรณ์</span>
              <strong>เข้ารหัสด้วย MQTT/TLS</strong>
            </div>
          </div>
          <p>แต่ละสถานีมีรหัสเชื่อมต่อของตัวเอง</p>
          <p><ShieldCheck aria-hidden="true" />ข้อมูลจำลองและอุปกรณ์จริงใช้รูปแบบเดียวกัน</p>
        </div>
      </section>

      <section className="flow-section" aria-labelledby="flow-title">
        <div className="container">
          <header className="section-heading section-heading--centered">
            <p className="eyebrow">จากเซนเซอร์ถึงหน้าจอ</p>
            <h2 id="flow-title">ตรวจข้อมูลก่อนแสดงผลทุกครั้ง</h2>
          </header>
          <ol className="flow-list">
            {flow.map((item, index) => {
              const Icon = item.icon;
              return (
                <li key={item.step}>
                  <div className="flow-list__index">{String(index + 1).padStart(2, "0")}</div>
                  <Icon aria-hidden="true" />
                  <h3>{item.step}</h3>
                  <p>{item.detail}</p>
                </li>
              );
            })}
          </ol>
        </div>
      </section>

      <section className="guide-section" id="guide" aria-labelledby="guide-title">
        <div className="container guide-section__layout">
          <header className="guide-section__heading">
            <BookOpenCheck aria-hidden="true" />
            <p className="eyebrow">คู่มือเริ่มต้นใช้งาน</p>
            <h2 id="guide-title">เริ่มใช้งานได้ใน 5 ขั้นตอน</h2>
            <p>
              ทำตามลำดับนี้เพื่อเริ่มใช้งาน DuriSense
              หากต้องการรายละเอียดเพิ่มเติม ดูได้ในคู่มือ
            </p>
            <Link className="text-link" href="/guide">
              อ่านคู่มือฉบับเต็ม
              <ArrowRight aria-hidden="true" />
            </Link>
          </header>

          <ol className="quick-start-list">
            {quickStart.map((item, index) => {
              const Icon = item.icon;
              return (
                <li key={item.step}>
                  <span className="quick-start-list__number">{String(index + 1).padStart(2, "0")}</span>
                  <Icon aria-hidden="true" />
                  <div>
                    <h3>{item.step}</h3>
                    <p>{item.detail}</p>
                  </div>
                </li>
              );
            })}
          </ol>
        </div>

        <div className="container public-data-note">
          <LockKeyhole aria-hidden="true" />
          <div>
            <strong>ข้อมูลสวนของคุณเป็นส่วนตัว</strong>
            <span>ต้องเข้าสู่ระบบจึงจะเห็นชื่อสวน ค่าที่วัดได้ สถานะอุปกรณ์ และประวัติการสั่งงาน</span>
          </div>
          <Link className="text-link" href="/login">
            เข้าสู่ระบบ
            <ArrowRight aria-hidden="true" />
          </Link>
        </div>
      </section>

      <section className="project-section" aria-labelledby="project-title">
        <div className="container project-section__grid">
          <div className="project-section__mark" aria-hidden="true">DS</div>
          <div>
            <p className="eyebrow">โครงการเพื่อการจัดการสวนและงานบริการวิชาการ</p>
            <h2 id="project-title">DuriSense ช่วยให้ตัดสินใจดูแลสวนจากข้อมูลจริง</h2>
          </div>
          <div className="project-section__meta">
            <p><span>ออกแบบระบบโดย</span><strong>Parinya Jansengrat</strong></p>
            <p><span>หน่วยงาน</span><strong>มหาวิทยาลัยเทคโนโลยีราชมงคลธัญบุรี</strong></p>
          </div>
        </div>
      </section>

      <section className="contact-section" id="contact" aria-labelledby="contact-title">
        <div className="container contact-section__grid">
          <div>
            <p className="eyebrow">ติดต่อและหน่วยงาน</p>
            <h2 id="contact-title">ติดต่อเรา</h2>
            <p>
              DuriSense ยังไม่มีช่องทางติดต่อของโครงการโดยตรง
              ระหว่างนี้ติดต่อผ่านช่องทางของมหาวิทยาลัยได้
            </p>
          </div>
          <div className="contact-links">
            <a href="https://www.rmutt.ac.th/contact/" target="_blank" rel="noreferrer">
              <span>มหาวิทยาลัยเทคโนโลยีราชมงคลธัญบุรี</span>
              <strong>ช่องทางติดต่อมหาวิทยาลัย</strong>
              <ExternalLink aria-hidden="true" />
            </a>
            <Link href="/about">
              <span>ผู้พัฒนาและที่มาของโครงการ</span>
              <strong>เกี่ยวกับ DuriSense</strong>
              <ArrowRight aria-hidden="true" />
            </Link>
          </div>
        </div>
      </section>

      <section className="cta-section" aria-labelledby="cta-title">
        <div className="container cta-section__inner">
          <div>
            <p className="eyebrow eyebrow--light">เริ่มต้นกับ DuriSense</p>
            <h2 id="cta-title">เริ่มดูแลแปลงของคุณ</h2>
          </div>
          <div className="cta-section__actions">
            <Link className="button button--accent button--large" href="/register">
              สมัครสมาชิก
              <ArrowRight aria-hidden="true" />
            </Link>
            <Link className="button button--ghost-light button--large" href="/login">
              เข้าสู่ระบบ
            </Link>
          </div>
        </div>
      </section>
    </PublicShell>
  );
}
