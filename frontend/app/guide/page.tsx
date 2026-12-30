import type { Metadata } from "next";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Cable,
  CheckCircle2,
  CircleHelp,
  Database,
  Gauge,
  LockKeyhole,
  RadioTower,
  ShieldCheck,
  Sliders,
  Sprout,
  ToggleLeft,
  UserRoundCheck,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { PublicShell } from "@/components/public-shell";

export const metadata: Metadata = {
  title: "คู่มือการใช้งาน",
  description: "คู่มือเริ่มต้นใช้งาน DuriSense ตั้งแต่บัญชีผู้ใช้ การตั้งค่าสวน การสอบเทียบเซนเซอร์ ไปจนถึงการติดตั้งอุปกรณ์และสั่งปั๊มน้ำ",
};

const guideNavigation = [
  { href: "#before-start", label: "ก่อนเริ่มใช้งาน" },
  { href: "#account", label: "บัญชีและการเข้าสู่ระบบ" },
  { href: "#farm", label: "เพิ่มสวนและแปลง" },
  { href: "#devices", label: "เพิ่มอุปกรณ์" },
  { href: "#calibration", label: "สอบเทียบเซนเซอร์" },
  { href: "#connection", label: "ข้อมูลจำลองและอุปกรณ์จริง" },
  { href: "#monitoring", label: "ดูข้อมูลและสถานะ" },
  { href: "#relay", label: "ควบคุมปั๊มน้ำและวาล์ว" },
  { href: "#troubleshooting", label: "แก้ปัญหาเบื้องต้น" },
];

const relayStates = [
  ["รออุปกรณ์ยืนยัน", "ส่งคำสั่งแล้ว กำลังรออุปกรณ์ตอบกลับ"],
  ["เปิดอยู่ / ปิดอยู่", "สถานะที่อุปกรณ์ยืนยันกลับมาแล้ว"],
  ["คำสั่งล่าสุดไม่สำเร็จ", "อุปกรณ์ไม่ทำตามคำสั่ง หรือแจ้งสถานะกลับมาไม่ตรงกับที่สั่ง ให้ไปดูที่หน้าสวน"],
  ["ยังไม่เคยแจ้งสถานะ", "กล่องควบคุมยังไม่เคยส่งสถานะมา ระบบจึงไม่รู้ว่าเปิดหรือปิดอยู่ และยังสั่งเปิดไม่ได้"],
  ["ไม่ทราบสถานะ", "อุปกรณ์ไม่ตอบกลับในเวลาที่กำหนด อย่าเพิ่งสรุปว่าเปิดหรือปิดแล้ว ให้ไปดูที่หน้าสวน"],
];

export default function GuidePage() {
  return (
    <PublicShell>
      <section className="guide-hero" aria-labelledby="guide-page-title">
        <div className="container guide-hero__grid">
          <div>
            <p className="eyebrow eyebrow--light">คู่มือการใช้งานระบบ</p>
            <h1 id="guide-page-title">เริ่มใช้งาน DuriSense ทีละขั้นตอน</h1>
            <p className="guide-hero__lead">
              ตั้งแต่สมัครสมาชิก เพิ่มสวนและแปลง ติดตั้งสถานีและเซนเซอร์
              ไปจนถึงการดูข้อมูลและสั่งเปิดปิดปั๊มน้ำ
            </p>
            <div className="guide-hero__actions">
              <Link className="button button--accent button--large" href="/register">
                สมัครสมาชิก
                <ArrowRight aria-hidden="true" />
              </Link>
              <Link className="button button--ghost-light button--large" href="/login">
                เข้าสู่ระบบ
              </Link>
            </div>
          </div>

          <div className="guide-hero__summary" aria-label="ขอบเขตของคู่มือ">
            <p><span>เหมาะสำหรับ</span><strong>เกษตรกร ช่างเทคนิค และนักวิจัย</strong></p>
            <p><span>ข้อมูลที่ใช้ตอนนี้</span><strong>ข้อมูลจำลอง และรองรับอุปกรณ์จริง</strong></p>
            <p><span>ความเป็นส่วนตัว</span><strong>ต้องเข้าสู่ระบบจึงจะเห็นข้อมูลสวน</strong></p>
          </div>
        </div>
      </section>

      <section className="guide-docs" aria-label="เนื้อหาคู่มือ DuriSense">
        <div className="container guide-docs__layout">
          <aside className="guide-toc">
            <p className="guide-toc__title">สารบัญ</p>
            <nav aria-label="สารบัญคู่มือ">
              {guideNavigation.map((item, index) => (
                <a href={item.href} key={item.href}>
                  <span>{String(index + 1).padStart(2, "0")}</span>
                  {item.label}
                </a>
              ))}
            </nav>
          </aside>

          <article className="guide-content">
            <section className="guide-chapter guide-chapter--first" id="before-start">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">01</span>
                <div>
                  <p className="eyebrow">ก่อนเริ่มใช้งาน</p>
                  <h2>เตรียมบัญชี พื้นที่ และข้อมูลอุปกรณ์</h2>
                </div>
              </div>
              <p className="guide-chapter__lead">
                ตั้งชื่อสวน แปลง และอุปกรณ์ให้ตรงกับที่ใช้จริงในสวน
                จะช่วยให้หาสถานี ย้ายเซนเซอร์ และดูประวัติย้อนหลังได้ง่าย
              </p>
              <ul className="guide-checklist">
                <li><CheckCircle2 aria-hidden="true" /><span>อีเมลสำหรับรับลิงก์ยืนยันบัญชี</span></li>
                <li><CheckCircle2 aria-hidden="true" /><span>ชื่อสวนและชื่อแปลง</span></li>
                <li><CheckCircle2 aria-hidden="true" /><span>ชนิดของอุปกรณ์และจุดที่จะติดตั้ง</span></li>
                <li><CheckCircle2 aria-hidden="true" /><span>ผู้ที่จะติดตั้งและทดสอบระบบควบคุมปั๊มน้ำ</span></li>
              </ul>
              <div className="guide-callout">
                <LockKeyhole aria-hidden="true" />
                <p><strong>เก็บรหัสเชื่อมต่อเป็นความลับ</strong><span>อย่าส่งรหัสเชื่อมต่อของอุปกรณ์ทางแชต และอย่าใส่รหัสไว้ในชื่ออุปกรณ์</span></p>
              </div>
            </section>

            <section className="guide-chapter" id="account">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">02</span>
                <div>
                  <p className="eyebrow">บัญชีผู้ใช้</p>
                  <h2>สมัคร ยืนยันบัญชี และเข้าสู่ระบบ</h2>
                </div>
              </div>
              <ol className="guide-instructions">
                <li><strong>เปิดหน้าสมัครสมาชิก</strong><span>กรอกชื่อ อีเมล และรหัสผ่าน แล้วยอมรับเงื่อนไขการใช้งาน</span></li>
                <li><strong>ตรวจสถานะการสมัคร</strong><span>กดลิงก์ยืนยันในอีเมล หรือรอผู้ดูแลระบบอนุมัติ</span></li>
                <li><strong>เข้าสู่ระบบ</strong><span>เมื่อบัญชีพร้อมใช้งานแล้ว เข้าสู่ระบบเพื่อดูสวนของคุณ</span></li>
                <li><strong>หากจำรหัสผ่านไม่ได้</strong><span>กดลืมรหัสผ่าน แล้วทำตามลิงก์ที่ส่งไปทางอีเมล</span></li>
              </ol>
            </section>

            <section className="guide-chapter" id="farm">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">03</span>
                <div>
                  <p className="eyebrow">สวนและแปลง</p>
                  <h2>เพิ่มสวนและแปลงให้ตรงกับพื้นที่จริง</h2>
                </div>
              </div>
              <div className="guide-topology" aria-label="ลำดับจากสวนถึงเซนเซอร์">
                <span>สวน</span><ArrowRight aria-hidden="true" /><span>แปลง</span><ArrowRight aria-hidden="true" /><span>สถานีตรวจอากาศ</span><ArrowRight aria-hidden="true" /><span>เซนเซอร์วัดดิน</span>
              </div>
              <ol className="guide-instructions">
                <li><strong>เพิ่มสวน</strong><span>ตั้งชื่อที่ไม่ซ้ำกับสวนอื่น เพื่อไม่ให้สับสน</span></li>
                <li><strong>เพิ่มแปลง</strong><span>แบ่งตามพื้นที่ที่ดูแลหรือจุดที่ติดตั้งอุปกรณ์ และตั้งชื่อให้รู้ทันทีว่าอยู่ตรงไหน</span></li>
                <li><strong>เพิ่มสมาชิก</strong><span>เพิ่มเฉพาะคนที่ต้องดูแลสวนนั้น และเลือกหน้าที่ให้ถูกต้อง</span></li>
              </ol>
            </section>

            <section className="guide-chapter" id="devices">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">04</span>
                <div>
                  <p className="eyebrow">จัดการอุปกรณ์</p>
                  <h2>เพิ่มสถานี เซนเซอร์ และบันทึกจุดที่ติดตั้ง</h2>
                </div>
              </div>
              <div className="guide-device-list">
                <article><RadioTower aria-hidden="true" /><div><h3>สถานีตรวจอากาศ</h3><p>วัดสภาพอากาศและส่งข้อมูลของเซนเซอร์ในแปลงเข้าระบบ เพิ่มสถานีแล้วเลือกแปลงที่ติดตั้ง</p></div></article>
                <article><Sprout aria-hidden="true" /><div><h3>เซนเซอร์วัดดินแบบ 2 ค่า</h3><p>วัดอุณหภูมิและความชื้นดิน เพิ่มเซนเซอร์แล้วเลือกสถานีที่ต่อสายอยู่</p></div></article>
                <article><Gauge aria-hidden="true" /><div><h3>เซนเซอร์วัดดินแบบ 7 ค่า</h3><p>วัดอุณหภูมิ ความชื้น EC pH และธาตุอาหาร N P K เมื่อย้ายไปต่อกับสถานีอื่นให้ใช้รหัสเซนเซอร์เดิม</p></div></article>
                <article><ToggleLeft aria-hidden="true" /><div><h3>กล่องควบคุม 4 ช่อง</h3><p>ใช้เปิดหรือปิดปั๊มน้ำและวาล์ว ระบบเพิ่มช่องให้เองเมื่อเพิ่มสถานี</p></div></article>
              </div>
              <div className="guide-callout guide-callout--neutral">
                <Database aria-hidden="true" />
                <p><strong>ย้ายหรือเลิกใช้อุปกรณ์ได้โดยประวัติไม่หาย</strong><span>เมื่อย้ายเซนเซอร์ให้บันทึกการติดตั้งใหม่ เมื่อเลิกใช้ให้กดเลิกใช้อุปกรณ์ ไม่ต้องเพิ่มเซนเซอร์ซ้ำ</span></p>
              </div>
            </section>

            <section className="guide-chapter" id="calibration">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">05</span>
                <div>
                  <p className="eyebrow">การสอบเทียบ</p>
                  <h2>วิธีสอบเทียบเซนเซอร์วัดดิน</h2>
                </div>
              </div>
              <p className="guide-chapter__lead">
                เมื่อใช้ไปนาน ๆ เซนเซอร์อาจอ่านค่าเพี้ยน ให้ทดสอบกับน้ำยามาตรฐานแล้วกรอกผลในระบบ
                ระบบจะปรับค่าที่ได้รับหลังจากนั้นให้เอง ไม่ต้องแก้ไขที่ตัวเครื่อง
                ความชื้นดิน EC และ pH ต้องทดสอบและบันทึกแยกกัน เช่น ผลจากน้ำยา pH จะปรับเฉพาะค่า pH
              </p>

              <div className="connection-paths" style={{ marginBottom: "var(--space-6)" }}>
                <article>
                  <span style={{ color: "var(--brand-700)", fontWeight: 800 }}>วิธีที่ 1 ทำได้ง่าย</span>
                  <h3>ทดสอบกับน้ำยา 1 ค่า</h3>
                  <p>ใช้เมื่อเซนเซอร์อ่านเพี้ยนไปเท่า ๆ กันทุกค่า เช่น ทดสอบกับน้ำยา pH 7.00 หรือ EC 1413 µS/cm</p>
                  <ul style={{ paddingLeft: "var(--space-4)", margin: "var(--space-2) 0", fontSize: 14, color: "var(--ink-700)" }}>
                    <li><strong>สูตร:</strong> <code>y = x + b</code></li>
                    <li><strong>ค่าชดเชย (b):</strong> <code>ค่าน้ำยา - ค่าที่อ่านได้</code></li>
                    <li><strong>ตัวอย่าง:</strong> น้ำยา pH 7.00 แต่อ่านได้ 6.80 &rarr; ใส่ค่าชดเชย <code>0.20</code></li>
                  </ul>
                </article>

                <article>
                  <span style={{ color: "var(--brand-700)", fontWeight: 800 }}>วิธีที่ 2 แม่นยำกว่า</span>
                  <h3>ทดสอบกับน้ำยา 2 ค่า</h3>
                  <p>ช่วยให้ค่าถูกต้องตลอดช่วงการวัด เช่น ทดสอบกับน้ำยา pH 4.01 และ pH 7.00</p>
                  <ul style={{ paddingLeft: "var(--space-4)", margin: "var(--space-2) 0", fontSize: 14, color: "var(--ink-700)" }}>
                    <li><strong>สูตร:</strong> <code>y = ax + b</code></li>
                    <li><strong>ตัวคูณ (a):</strong> <code>(ค่าน้ำยา2 - ค่าน้ำยา1) / (ค่าอ่าน2 - ค่าอ่าน1)</code></li>
                    <li><strong>ค่าชดเชย (b):</strong> <code>ค่าน้ำยา1 - (a × ค่าอ่าน1)</code></li>
                  </ul>
                </article>
              </div>

              <div className="guide-callout">
                <Sliders aria-hidden="true" />
                <p><strong>บันทึกประวัติทุกครั้ง</strong><span>จดเลขล็อตหรือวันหมดอายุของน้ำยาไว้ในช่องหมายเหตุ เพื่อตรวจสอบย้อนหลังได้</span></p>
              </div>
            </section>

            <section className="guide-chapter" id="connection">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">06</span>
                <div>
                  <p className="eyebrow">ที่มาของข้อมูล</p>
                  <h2>ลองใช้ข้อมูลจำลองก่อนต่ออุปกรณ์จริง</h2>
                </div>
              </div>
              <div className="connection-paths">
                <article>
                  <span>ทดลองใช้</span>
                  <h3>ข้อมูลจำลอง</h3>
                  <p>ลองดูกราฟ การแจ้งเตือน และการสั่งปั๊มได้ครบ โดยไม่มีการเปิดปิดอุปกรณ์ไฟฟ้าจริง สวนที่ใช้ข้อมูลจำลองมีป้ายบอกไว้หลังชื่อสวน</p>
                </article>
                <article>
                  <span>ใช้งานจริงในสวน</span>
                  <h3>อุปกรณ์จริง</h3>
                  <p>แต่ละสถานีใช้รหัสเชื่อมต่อของตัวเอง เมื่อสร้างรหัสให้สถานีแรก ข้อมูลจำลองของทั้งสวนจะหยุด ควรทดสอบการส่งข้อมูล การต่ออินเทอร์เน็ตใหม่ และระบบไฟฟ้าให้ผ่านก่อนใช้งาน</p>
                </article>
              </div>
              <ul className="guide-checklist guide-checklist--compact">
                <li><ShieldCheck aria-hidden="true" /><span>สำหรับช่าง: ต่อผ่าน MQTT แบบเข้ารหัส (TLS) ที่พอร์ต 8883</span></li>
                <li><ShieldCheck aria-hidden="true" /><span>รหัสสถานีที่ตั้งในเครื่องต้องตรงกับที่เพิ่มไว้ในระบบ</span></li>
                <li><ShieldCheck aria-hidden="true" /><span>ตรวจเวลาในเครื่อง หน่วยวัด และการติดตั้งเซนเซอร์ให้ถูกต้องก่อนเริ่มส่งข้อมูล</span></li>
              </ul>
            </section>

            <section className="guide-chapter" id="monitoring">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">07</span>
                <div>
                  <p className="eyebrow">ดูข้อมูลและสถานะ</p>
                  <h2>ดูค่าที่วัดได้พร้อมเวลาและสถานะอุปกรณ์</h2>
                </div>
              </div>
              <p className="guide-chapter__lead">
                เลือกสวนและแปลงก่อน แล้วดูว่าค่านั้นวัดเมื่อไร และอุปกรณ์ยังทำงานปกติหรือไม่
                ก่อนนำไปใช้ตัดสินใจ
              </p>
              <dl className="guide-status-list">
                <div><dt>กำลังโหลด</dt><dd>ระบบกำลังดึงข้อมูล รอสักครู่</dd></div>
                <div><dt>ไม่มีข้อมูล</dt><dd>ยังไม่เคยได้รับค่าจากอุปกรณ์นี้ หรือไม่มีค่าในช่วงเวลาที่เลือก</dd></div>
                <div><dt>ควรตรวจสอบ</dt><dd>สถานีส่งข้อมูลช้ากว่าปกติ แบตเตอรี่ต่ำ หรือสัญญาณอ่อน</dd></div>
                <div><dt>ขาดการติดต่อ</dt><dd>สถานีไม่ได้ส่งข้อมูลมานานเกินกำหนด ให้ตรวจไฟเลี้ยงและอินเทอร์เน็ตที่สวน</dd></div>
                <div><dt>โหลดไม่สำเร็จ</dt><dd>ลองใหม่อีกครั้ง หากยังไม่ได้ให้แจ้งผู้ดูแลระบบ</dd></div>
              </dl>
            </section>

            <section className="guide-chapter" id="relay">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">08</span>
                <div>
                  <p className="eyebrow">ควบคุมปั๊มน้ำและวาล์ว</p>
                  <h2>สั่งเปิดปิด แล้วรออุปกรณ์ยืนยัน</h2>
                </div>
              </div>
              <div className="guide-callout guide-callout--warning">
                <AlertTriangle aria-hidden="true" />
                <p><strong>ลองกับข้อมูลจำลองก่อน</strong><span>อย่าต่อปั๊มหรืออุปกรณ์ไฟฟ้ากำลังสูง จนกว่าช่างไฟฟ้าจะตรวจแมกเนติก ระบบตัดไฟ และสวิตช์ควบคุมด้วยมือที่หน้าสวนแล้ว</span></p>
              </div>
              <ol className="guide-instructions">
                <li><strong>ตรวจชื่อช่องและสถานะล่าสุด</strong><span>ดูให้แน่ใจว่าเป็นสวน แปลง และช่องที่ต้องการ</span></li>
                <li><strong>ตั้งเวลาแล้วกดเปิด</strong><span>เลือกว่าจะให้ปิดเองเมื่อครบกี่นาที และดูให้แน่ใจว่าไม่มีใครทำงานใกล้ปั๊มหรือวาล์ว</span></li>
                <li><strong>รออุปกรณ์ยืนยัน</strong><span>อย่ากดซ้ำระหว่างรอ และอย่าถือว่าสำเร็จจนกว่าสถานะบนหน้าจอจะเปลี่ยน</span></li>
                <li><strong>เลือกว่าใครสั่งให้น้ำแต่ละแปลง</strong><span>ปกติเป็น “คนสั่งเอง” คือระบบแจ้งว่าควรให้น้ำเมื่อไรและนานเท่าไร แต่ไม่เปิดปั๊ม ส่วน “ระบบสั่งให้” ตอนนี้ลองได้เฉพาะสวนที่ใช้ข้อมูลจำลอง</span></li>
              </ol>
              <dl className="relay-state-list">
                {relayStates.map(([state, meaning]) => <div key={state}><dt>{state}</dt><dd>{meaning}</dd></div>)}
              </dl>
            </section>

            <section className="guide-chapter" id="troubleshooting">
              <div className="guide-chapter__heading">
                <span className="guide-chapter__index">09</span>
                <div>
                  <p className="eyebrow">แก้ปัญหาเบื้องต้น</p>
                  <h2>เมื่อพบปัญหา ให้ลองตรวจตามนี้</h2>
                </div>
              </div>
              <div className="troubleshooting-list">
                <details>
                  <summary><UserRoundCheck aria-hidden="true" />เข้าสู่ระบบได้ แต่ไม่เห็นสวน</summary>
                  <p>ให้เจ้าของสวนตรวจว่าเพิ่มคุณเป็นสมาชิกของสวนนั้นแล้ว หากเพิ่งเพิ่ม ให้ออกจากระบบแล้วเข้าใหม่</p>
                </details>
                <details>
                  <summary><WifiOff aria-hidden="true" />สถานีขาดการติดต่อ หรือข้อมูลไม่อัปเดต</summary>
                  <p>ตรวจไฟเลี้ยงและอินเทอร์เน็ตที่สถานีก่อน หากปกติดี ให้ช่างตรวจเวลาในเครื่อง รหัสสถานี และรหัสเชื่อมต่อ</p>
                </details>
                <details>
                  <summary><Cable aria-hidden="true" />เซนเซอร์วัดดินไม่มีข้อมูล</summary>
                  <p>ตรวจว่าบันทึกการติดตั้งเซนเซอร์กับสถานีไว้แล้ว จากนั้นตรวจสาย รหัสเซนเซอร์ ชนิดเซนเซอร์ และหมายเลข Modbus</p>
                </details>
                <details>
                  <summary><CircleHelp aria-hidden="true" />สั่งปั๊มแล้วขึ้นว่าไม่สำเร็จ หรือไม่ทราบสถานะ</summary>
                  <p>อย่าสั่งซ้ำ ให้ไปดูที่หน้าสวนว่าปั๊มหรือวาล์วเปิดหรือปิดอยู่จริง แล้วจึงสั่งใหม่</p>
                </details>
              </div>
            </section>

            <div className="guide-end">
              <Activity aria-hidden="true" />
              <div><strong>พร้อมเริ่มต้นใช้งาน</strong><span>สมัครสมาชิก แล้วเริ่มเพิ่มสวนและอุปกรณ์ของคุณ</span></div>
              <Link className="button button--primary" href="/register">สมัครสมาชิก<ArrowRight aria-hidden="true" /></Link>
            </div>
          </article>
        </div>
      </section>
    </PublicShell>
  );
}
