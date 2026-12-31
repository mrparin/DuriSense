"use client";

import { Activity, Cpu, FlaskConical, History, LandPlot, ShieldCheck, UserCheck } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { SignOutButton } from "@/components/sign-out-button";
import { checkSession, useSignedInOnly } from "@/lib/use-signed-in-only";
import { BASE_PATH } from "@/lib/base-path";

export function AdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  useSignedInOnly();
  // Not every page of this area asks the server for something when it opens.
  useEffect(() => { checkSession(); }, [pathname]);

  return (
    <div className="admin-layout">
      <header className="admin-header">
        <Link href="/admin/users" className="admin-brand" aria-label="DuriSense ผู้ดูแลระบบ">
          <Image src={`${BASE_PATH}/brand/logo.png`} width={178} height={54} alt="DuriSense" priority />
          <span>ผู้ดูแลระบบ</span>
        </Link>
        <SignOutButton className="admin-icon-button" />
      </header>
      <div className="admin-frame">
        <nav className="admin-nav" aria-label="เมนูผู้ดูแลระบบ">
          <Link href="/admin/telemetry" aria-current={pathname === "/admin/telemetry" ? "page" : undefined}><Activity aria-hidden="true" />สถานะการรับข้อมูล</Link>
          <Link href="/admin/users" aria-current={pathname === "/admin/users" ? "page" : undefined}><UserCheck aria-hidden="true" />สมาชิก</Link>
          <Link href="/admin/farms" aria-current={pathname.startsWith("/admin/farms") ? "page" : undefined}><LandPlot aria-hidden="true" />สวนทั้งหมด</Link>
          <Link href="/admin/devices" aria-current={pathname === "/admin/devices" ? "page" : undefined}><Cpu aria-hidden="true" />อุปกรณ์ทั้งหมด</Link>
          <Link href="/admin/research" aria-current={pathname === "/admin/research" ? "page" : undefined}><FlaskConical aria-hidden="true" />ข้อมูลเพื่องานวิจัย</Link>
          <Link href="/admin/audit-logs" aria-current={pathname === "/admin/audit-logs" ? "page" : undefined}><History aria-hidden="true" />ประวัติการใช้งาน</Link>
          <Link href="/admin/security" aria-current={pathname === "/admin/security" ? "page" : undefined}><ShieldCheck aria-hidden="true" />ความปลอดภัย</Link>
        </nav>
        <main className="admin-main">{children}</main>
      </div>
    </div>
  );
}
