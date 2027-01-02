import { Metadata } from "next";
import { AlertsManager } from "@/components/farmer/alerts-manager";
import { FarmerShell } from "@/components/farmer/farmer-shell";

export const metadata: Metadata = {
  title: "การแจ้งเตือน | DuriSense",
  description: "แจ้งให้ทราบเมื่ออากาศหรือดินในแปลงผิดปกติ สถานีขาดการติดต่อ หรือปั๊มและวาล์วไม่เปิดตามเวลาที่ตั้งไว้",
};

export default async function AlertsPage({ searchParams }: { searchParams: Promise<{ tab?: string | string[] }> }) {
  // The link at the end of every alert e-mail.
  const { tab } = await searchParams;
  return (
    <FarmerShell>
      <AlertsManager firstTab={tab === "settings" ? "settings" : "events"} />
    </FarmerShell>
  );
}
