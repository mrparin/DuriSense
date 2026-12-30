"use client";

import { FlaskConical, LandPlot, UserRound } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import { SignOutButton } from "@/components/sign-out-button";
import { apiFetch } from "@/lib/api";
import type { SessionUser } from "@/lib/session";
import { useSignedInOnly } from "@/lib/use-signed-in-only";
import { BASE_PATH } from "@/lib/base-path";

export function ResearchShell({ children }: { children: React.ReactNode }) {
  const [hasFarms, setHasFarms] = useState(false);
  useSignedInOnly();

  useEffect(() => {
    let cancelled = false;
    apiFetch<SessionUser>("/auth/session")
      .then((user) => { if (!cancelled) setHasFarms(user.roles.includes("FARMER")); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  return (
    <div className="admin-layout">
      <header className="admin-header">
        <Link href="/research" className="admin-brand" aria-label="DuriSense งานวิจัย">
          <Image src={`${BASE_PATH}/brand/logo.png`} width={178} height={54} alt="DuriSense" priority />
          <span>งานวิจัย</span>
        </Link>
        <SignOutButton className="admin-icon-button" />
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
