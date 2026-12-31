import type { Metadata } from "next";
import { MembersAdmin } from "@/components/admin/members-admin";

export const metadata: Metadata = { title: "สมาชิก" };
export default function AdminUsersPage() { return <MembersAdmin />; }
