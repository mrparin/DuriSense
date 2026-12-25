import type { Metadata } from "next";
import { ResearchAdmin } from "@/components/admin/research-admin";

export const metadata: Metadata = { title: "ข้อมูลเพื่องานวิจัย" };
export default function AdminResearchPage() { return <ResearchAdmin />; }
