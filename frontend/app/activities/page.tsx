import { Metadata } from "next";
import { ActivityTracker } from "@/components/farmer/activity-tracker";
import { FarmerShell } from "@/components/farmer/farmer-shell";

export const metadata: Metadata = {
  title: "บันทึกกิจกรรมในสวน | DuriSense",
  description: "จดและดูย้อนหลังการให้น้ำ ใส่ปุ๋ย ฉีดพ่น ตัดแต่ง และเก็บเกี่ยว",
};

export default function ActivitiesPage() {
  return (
    <FarmerShell>
      <ActivityTracker />
    </FarmerShell>
  );
}
