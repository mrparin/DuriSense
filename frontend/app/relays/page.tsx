import { Metadata } from "next";
import { FarmerShell } from "@/components/farmer/farmer-shell";
import { RelayControlCenter } from "@/components/farmer/relay-control-center";

export const metadata: Metadata = {
  title: "ควบคุมปั๊มน้ำและวาล์ว | DuriSense",
  description: "เปิดหรือปิดปั๊มน้ำ วาล์วรดน้ำ และปั๊มปุ๋ยของแต่ละแปลง",
};

export default function RelaysPage() {
  return (
    <FarmerShell>
      <RelayControlCenter />
    </FarmerShell>
  );
}
