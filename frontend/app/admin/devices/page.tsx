import type { Metadata } from "next";
import { DevicesAdmin } from "@/components/admin/devices-admin";

export const metadata: Metadata = { title: "อุปกรณ์ทั้งหมด" };

export default async function AdminDevicesPage({ searchParams }: { searchParams: Promise<{ farm?: string | string[] }> }) {
  const { farm } = await searchParams;
  return <DevicesAdmin farmId={typeof farm === "string" ? farm : ""} />;
}
