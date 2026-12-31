import { FileClock } from "lucide-react";
import Link from "next/link";
import { PublicShell } from "@/components/public-shell";
import { TERMS_DATE } from "@/lib/terms";
import { formatDay } from "@/lib/thai-date";
import { ContactAddress } from "./contact-address";

type LegalPageProps = { title: string; summary: string; other: { href: string; label: string }; children: React.ReactNode };

export function LegalPage({ title, summary, other, children }: LegalPageProps) {
  return (
    <PublicShell>
      <section className="page-hero page-hero--green">
        <div className="container page-hero__grid">
          <div>
            <p className="eyebrow eyebrow--light">ฉบับวันที่ {formatDay(TERMS_DATE)}</p>
            <h1>{title}</h1>
          </div>
          <p>{summary}</p>
        </div>
      </section>
      <section className="legal-text">
        <div className="container">
          <div className="form-status form-status--warning" role="note">
            <FileClock aria-hidden="true" />
            <div><strong>ฉบับร่าง</strong><span>ข้อความนี้ใช้ในช่วงทดลอง และยังรอผู้รับผิดชอบด้านข้อมูลส่วนบุคคลตรวจ</span></div>
          </div>
          {children}
          <section>
            <h2>ติดต่อเรา</h2>
            <ContactAddress />
          </section>
          <p>อ่านต่อ: <Link href={other.href}>{other.label}</Link></p>
        </div>
      </section>
    </PublicShell>
  );
}
