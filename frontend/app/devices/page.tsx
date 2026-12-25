import type { Metadata } from "next";
import { DevicesWorkspace } from "@/components/farmer/devices-workspace";

export const metadata: Metadata = {
  title: "อุปกรณ์ในสวน | DuriSense",
  description: "ดูสถานะการทำงาน แบตเตอรี่ ความแรงสัญญาณ และช่วงที่ข้อมูลขาดหาย พร้อมเพิ่มและแก้ไขอุปกรณ์ในสวน",
};

export default function DevicesPage() {
  return <DevicesWorkspace />;
}
