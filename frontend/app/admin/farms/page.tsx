import type { Metadata } from "next";
import { FarmsAdmin } from "@/components/admin/farms-admin";

export const metadata: Metadata = { title: "สวนทั้งหมด" };
export default function AdminFarmsPage() { return <FarmsAdmin />; }
