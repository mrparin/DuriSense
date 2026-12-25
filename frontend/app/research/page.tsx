import type { Metadata } from "next";
import { ResearchShell } from "@/components/research/research-shell";
import { ResearchWorkspace } from "@/components/research/research-workspace";

export const metadata: Metadata = { title: "ข้อมูลเพื่องานวิจัย" };

export default function ResearchPage() {
  return (
    <ResearchShell>
      <ResearchWorkspace />
    </ResearchShell>
  );
}
