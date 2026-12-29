import { Info } from "lucide-react";

export function SimulatedNotice({ farms, farmId }: { farms: Array<{ id: string; simulated?: boolean }>; farmId: string }) {
  if (!farms.find((farm) => farm.id === farmId)?.simulated) return null;
  return (
    <div className="form-status form-status--warning" role="note">
      <Info aria-hidden="true" />
      <div>
        <strong>สวนนี้ใช้ข้อมูลจำลอง</strong>
        <span>ตัวเลขทั้งหมดระบบสร้างขึ้นเพื่อให้ลองใช้งาน ไม่ได้มาจากเซนเซอร์จริง อย่าใช้ตัดสินใจกับสวน</span>
      </div>
    </div>
  );
}
