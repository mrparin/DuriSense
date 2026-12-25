import type { Metadata } from "next";
import { ArrowRight, Database, RadioTower, ShieldCheck, Sprout } from "lucide-react";
import Link from "next/link";
import { PublicShell } from "@/components/public-shell";

export const metadata: Metadata = {
  title: "เกี่ยวกับระบบ",
  description: "ที่มา แนวคิด และสิ่งที่ DuriSense ทำได้",
};

export default function AboutPage() {
  return (
    <PublicShell>
      <section className="page-hero page-hero--green">
        <div className="container page-hero__grid">
          <div>
            <p className="eyebrow eyebrow--light">เกี่ยวกับระบบ</p>
            <h1>DuriSense รวมข้อมูลแปลงและอุปกรณ์ไว้ที่เดียว</h1>
          </div>
          <p>
            เกษตรกรดูข้อมูลสวนที่เชื่อถือได้ รับการแจ้งเตือนเมื่อมีสิ่งผิดปกติ
            จดบันทึกงานในสวน และสั่งปั๊มน้ำหรือวาล์วได้จากหน้าจอ
          </p>
        </div>
      </section>

      <section className="about-content">
        <div className="container about-content__grid">
          <aside>
            <p className="eyebrow">หลักคิด</p>
            <h2>ทุกค่าต้องบอกได้ว่ามาจากไหน และวัดเมื่อไร</h2>
          </aside>
          <div className="prose">
            <p>
              DuriSense เก็บข้อมูลแยกตามสวน แปลง สถานีตรวจอากาศ และเซนเซอร์วัดดิน
              ทุกค่าจึงย้อนดูได้ว่ามาจากอุปกรณ์ตัวไหน ติดตั้งอยู่ที่ไหน และวัดเมื่อไร
            </p>
            <p>
              ตอนนี้ระบบใช้ข้อมูลจำลองเพื่อทดสอบการทำงานให้ครบก่อน ข้อมูลจำลองมีรูปแบบเดียวกับ
              ที่อุปกรณ์จริงส่งมา เมื่อติดตั้งในสวนจึงใช้งานต่อได้โดยไม่ต้องเปลี่ยนระบบ
            </p>
          </div>
        </div>
      </section>

      <section className="principles-section" aria-labelledby="principles-title">
        <div className="container">
          <header className="section-heading">
            <p className="eyebrow">หลักการของระบบ</p>
            <h2 id="principles-title">ใช้งานง่าย และข้อมูลตรวจสอบได้</h2>
          </header>
          <div className="principle-grid">
            <article><Sprout aria-hidden="true" /><h3>ตรงกับสวนจริง</h3><p>ใช้ได้กับหลายสวน หลายแปลง หลายสถานี และดูประวัติการย้ายเซนเซอร์ได้</p></article>
            <article><Database aria-hidden="true" /><h3>รู้ที่มาของข้อมูล</h3><p>เก็บทั้งค่าที่เซนเซอร์อ่านได้ ค่าที่ปรับตามผลสอบเทียบ และเวลาที่วัด</p></article>
            <article><ShieldCheck aria-hidden="true" /><h3>ข้อมูลเป็นส่วนตัว</h3><p>แต่ละคนเห็นเฉพาะสวนที่ตัวเองเป็นสมาชิก ระบบตรวจสิทธิ์ทุกครั้งที่เรียกดู</p></article>
            <article><RadioTower aria-hidden="true" /><h3>รองรับอุปกรณ์จริง</h3><p>เชื่อมต่อแบบเข้ารหัส แต่ละสถานีมีรหัสของตัวเอง และการสั่งปั๊มต้องรออุปกรณ์ยืนยัน</p></article>
          </div>
        </div>
      </section>

      <section className="about-owner">
        <div className="container about-owner__grid">
          <div>
            <p className="eyebrow">ผู้พัฒนาระบบ</p>
            <h2>Parinya Jansengrat</h2>
            <p>มหาวิทยาลัยเทคโนโลยีราชมงคลธัญบุรี</p>
          </div>
          <Link className="button button--primary button--large" href="/register">
            สมัครใช้งาน DuriSense
            <ArrowRight aria-hidden="true" />
          </Link>
        </div>
      </section>
    </PublicShell>
  );
}
