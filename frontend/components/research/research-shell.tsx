"use client";

import { FlaskConical, LandPlot, LogOut, UserRound } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { SessionUser } from "@/lib/session";

export function ResearchShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [hasFarms, setHasFarms] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiFetch<SessionUser>("/auth/session")
      .then((user) => { if (!cancelled) setHasFarms(user.roles.includes("FARMER")); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  async function logout() {
    await apiFetch("/auth/logout", { method: "POST" });
    router.replace("/login");
    router.refresh();
  }

  return (
    <div className="admin-layout">
      <header className="admin-header">
        <Link href="/research" className="admin-brand" aria-label="DuriSense งานวิจัย">
          <Image src="/brand/logo.png" width={178} height={54} alt="DuriSense" priority />
          <span>งานวิจัย</span>
        </Link>
        <button className="admin-icon-button" type="button" onClick={logout} title="ออกจากระบบ" aria-label="ออกจากระบบ"><LogOut aria-hidden="true" /></button>
      </header>
      <div className="admin-frame">
        <nav className="admin-nav" aria-label="เมนูงานวิจัย">
          <Link href="/research" aria-current="page"><FlaskConical aria-hidden="true" />ข้อมูลเพื่องานวิจัย</Link>
          {hasFarms && <Link href="/farms"><LandPlot aria-hidden="true" />สวนของฉัน</Link>}
          <Link href="/profile"><UserRound aria-hidden="true" />โปรไฟล์</Link>
        </nav>
        <main className="admin-main">{children}</main>
      </div>
    </div>
  );
}
