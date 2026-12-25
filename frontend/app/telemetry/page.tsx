import type { Metadata } from "next";
import { TelemetryDashboard } from "@/components/farmer/telemetry-dashboard";

export const metadata: Metadata = {
  title: "สภาพอากาศและดินในสวน | DuriSense",
  description: "ดูอากาศ ความชื้นดิน และธาตุอาหารในดินของแต่ละแปลง พร้อมกราฟย้อนหลัง",
};

export default function TelemetryPage() {
  return <TelemetryDashboard />;
}
