"use client";

import { AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatMoment } from "@/lib/thai-date";
import { AdminListFrame, AdminSearch, askReason, errorOf, useAdminList } from "./admin-list";
import type { Person } from "./audit-labels";

export type AdminFarm = {
  id: string; name: string; province: string | null; district: string | null; status: "ACTIVE" | "ARCHIVED"; simulated: boolean;
  owners: Person[]; member_count: number; plot_count: number; station_count: number; sensor_count: number; last_seen_at: string | null;
};

export function FarmsAdmin() {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const list = useAdminList<AdminFarm>("/admin/farms", { status, search });

  async function change(farm: AdminFarm, action: "archive" | "restore") {
    const reason = askReason(action === "archive"
      ? `เหตุผลที่ปิดสวน “${farm.name}” ข้อมูลเดิมยังอยู่ แต่สวนจะหายไปจากหน้าของสมาชิก หยุดแจ้งเตือน และหยุดเปิดปิดตามเวลา`
      : `เหตุผลที่เปิดสวน “${farm.name}” กลับมาใช้`);
    if (!reason) return;
    setBusy(true); setNotice(""); setError("");
    try {
      const done = await apiFetch<{ stopped_schedules?: number }>(`/admin/farms/${farm.id}/${action}`, { method: "POST", body: JSON.stringify({ reason }) });
      setNotice(action === "archive" ? `ปิดสวน “${farm.name}” แล้ว` : `เปิดสวน “${farm.name}” กลับมาใช้แล้ว${done.stopped_schedules ? ` เวลาเปิดปิดและการให้น้ำอัตโนมัติเดิม ${done.stopped_schedules} รายการยังพักไว้ ให้เจ้าของสวนตรวจแล้วเปิดเอง` : ""}`);
    } catch (reasonValue) { setError(errorOf(reasonValue)); }
    finally { setBusy(false); list.reload(); }
  }

  return (
    <>
      <div className="admin-title-row">
        <div><p className="eyebrow">ผู้ดูแลระบบ</p><h1>สวนทั้งหมด</h1><p>ดูข้อมูลของสวนทุกแห่ง และปิดสวนที่เลิกใช้แล้ว ส่วนการแก้ข้อมูลในสวนและการสั่งปั๊มเป็นหน้าที่ของเจ้าของสวน</p></div>
        <button className="admin-icon-button admin-icon-button--light" type="button" onClick={list.reload} title="โหลดข้อมูลใหม่" aria-label="โหลดข้อมูลใหม่"><RefreshCw aria-hidden="true" /></button>
      </div>
      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><strong>{notice}</strong></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}
      <div className="admin-filters">
        <label>สถานะ
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">ทั้งหมด</option>
            <option value="ACTIVE">ใช้งานอยู่</option>
            <option value="ARCHIVED">ปิดแล้ว</option>
          </select>
        </label>
        <AdminSearch label="ค้นหาสวน" placeholder="ชื่อสวน ชื่อหรืออีเมลเจ้าของ" onSearch={setSearch} />
      </div>
      <AdminListFrame list={list} empty="ไม่พบสวนตามที่เลือก">
        {list.items.map((farm) => (
          <article className="admin-item-row" role="listitem" key={farm.id}>
            <div>
              <strong>{farm.name}</strong>
              <span>{[farm.district, farm.province].filter(Boolean).join(" ") || "ไม่ได้ระบุที่ตั้ง"}</span>
              {farm.simulated && <span>ใช้ข้อมูลจำลอง</span>}
            </div>
            <div>
              {farm.owners.length === 0 ? <span>ไม่มีเจ้าของสวน</span> : farm.owners.map((owner) => <span key={owner.id}>เจ้าของ: {owner.full_name} ({owner.email})</span>)}
              <span>สมาชิกทั้งหมด {farm.member_count} คน</span>
            </div>
            <div>
              <span>{farm.plot_count} แปลง · {farm.station_count} สถานี · {farm.sensor_count} เซนเซอร์</span>
              <span>{farm.last_seen_at ? `ได้รับข้อมูลล่าสุด ${formatMoment(farm.last_seen_at)}` : "ยังไม่เคยได้รับข้อมูล"}</span>
              <span className="admin-item-row__links"><Link href={`/admin/farms/${farm.id}`}>ดูข้อมูลสวน</Link><Link href={`/admin/devices?farm=${farm.id}`}>ดูอุปกรณ์</Link></span>
            </div>
            <div className="admin-item-row__end">
              <span className={`registry-status ${farm.status === "ACTIVE" ? "registry-status--active" : "registry-status--off"}`}>{farm.status === "ACTIVE" ? "ใช้งานอยู่" : "ปิดแล้ว"}</span>
              {farm.status === "ACTIVE"
                ? <button className="button button--danger" type="button" disabled={busy} onClick={() => change(farm, "archive")}>ปิดสวน</button>
                : <button className="button button--secondary" type="button" disabled={busy} onClick={() => change(farm, "restore")}>เปิดกลับมาใช้</button>}
            </div>
          </article>
        ))}
      </AdminListFrame>
    </>
  );
}
