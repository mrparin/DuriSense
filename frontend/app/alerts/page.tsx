import { Metadata } from "next";
import { AlertsManager } from "@/components/farmer/alerts-manager";
import { FarmerShell } from "@/components/farmer/farmer-shell";

export const metadata: Metadata = {
  title: "การแจ้งเตือน | DuriSense",
  description: "แจ้งให้ทราบเมื่ออากาศหรือดินในแปลงผิดปกติ หรือเมื่อสถานีขาดการติดต่อ",
};

export default function AlertsPage() {
  return (
    <FarmerShell>
      <AlertsManager />
    </FarmerShell>
  );
}
