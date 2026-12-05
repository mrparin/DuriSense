import { Metadata } from "next";
import { FarmerShell } from "@/components/farmer/farmer-shell";
import { ReportsCenter } from "@/components/farmer/reports-center";

export const metadata: Metadata = {
  title: "รายงานสรุปและส่งออกข้อมูล (CSV / XLSX) | DuriSense",
  description: "รายงานสรุปภาพรวมสวนรายวัน รายสัปดาห์ รายเดือน และส่งออกข้อมูลเซนเซอร์ กิจกรรมสวน และการแจ้งเตือนเป็นไฟล์ CSV หรือ Excel (.xlsx)",
};

export default function ReportsPage() {
  return (
    <FarmerShell>
      <ReportsCenter />
    </FarmerShell>
  );
}
