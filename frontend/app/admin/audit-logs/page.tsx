import type { Metadata } from "next";
import { AuditLog } from "@/components/admin/audit-log";

export const metadata: Metadata = { title: "ประวัติการใช้งาน" };
export default function AdminAuditLogsPage() { return <AuditLog />; }
