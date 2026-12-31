import type { Metadata } from "next";
import { FarmView } from "@/components/admin/farm-view";

export const metadata: Metadata = { title: "ข้อมูลสวน" };

export default async function AdminFarmPage({ params }: { params: Promise<{ farmId: string }> }) {
  return <FarmView farmId={(await params).farmId} />;
}
