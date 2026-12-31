import type { Metadata } from "next";
import { AuthShell } from "@/components/auth/auth-shell";
import { SocialSignUp } from "@/components/auth/social-sign-up";

export const metadata: Metadata = { title: "เริ่มใช้งาน" };

export default function CompleteRegistrationPage() {
  return (
    <AuthShell eyebrow="อีกขั้นเดียว" title="เริ่มใช้ DuriSense" description="ใช้เวลาไม่ถึงหนึ่งนาที">
      <SocialSignUp />
    </AuthShell>
  );
}
