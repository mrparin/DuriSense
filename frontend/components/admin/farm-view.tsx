"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { TelemetryDashboard } from "@/components/farmer/telemetry-dashboard";
import { AdminListFrame, useAdminList } from "./admin-list";
import type { AdminFarm } from "./farms-admin";

/** The air and soil of any farm, for an administrator who helps to find a problem. */
export function FarmView({ farmId }: { farmId: string }) {
  const list = useAdminList<AdminFarm>("/admin/farms", { farm_id: farmId });
  const farm = list.items[0];
  const owners = farm?.owners.map((owner) => owner.full_name).join(", ");
  return (
    <>
      <p className="admin-back"><Link href="/admin/farms"><ArrowLeft aria-hidden="true" />สวนทั้งหมด</Link></p>
      {farm
        ? <TelemetryDashboard key={farm.id} viewed={farm} about={`${owners ? `เจ้าของ: ${owners}` : "ไม่มีเจ้าของสวน"}${farm.status === "ARCHIVED" ? " · สวนนี้ปิดแล้ว" : ""}`} />
        : <AdminListFrame list={list} empty="ไม่พบสวนนี้">{null}</AdminListFrame>}
    </>
  );
}
