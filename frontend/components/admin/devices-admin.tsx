"use client";

import { AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatMoment } from "@/lib/thai-date";
import { AdminListFrame, AdminSearch, askReason, errorOf, useAdminList } from "./admin-list";

type AdminDevice = {
  id: string; device_code: string; display_name: string; kind: "WEATHER_STATION" | "SOIL_SENSOR"; status: "ACTIVE" | "DECOMMISSIONED";
  farm_name: string; farm_status: "ACTIVE" | "ARCHIVED"; plot_name: string | null; simulated: boolean;
  credential_created_at: string | null; firmware_version: string | null; last_seen_at: string | null;
};

const KINDS = { WEATHER_STATION: "สถานีตรวจอากาศ", SOIL_SENSOR: "เซนเซอร์วัดดิน" };

export function DevicesAdmin({ farmId }: { farmId: string }) {
  const [status, setStatus] = useState("ACTIVE");
  const [kind, setKind] = useState("");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const list = useAdminList<AdminDevice>("/admin/devices", { status, kind, search, farm_id: farmId });

  async function decommission(device: AdminDevice) {
    const reason = askReason(`เหตุผลที่เลิกใช้ “${device.display_name}” ของ ${device.farm_name} อุปกรณ์จะเชื่อมต่อไม่ได้อีก และเปลี่ยนกลับไม่ได้`);
    if (!reason) return;
    setBusy(true); setNotice(""); setError("");
    try {
      await apiFetch(`/admin/devices/${device.id}/decommission`, { method: "POST", body: JSON.stringify({ reason }) });
      setNotice(`เลิกใช้ “${device.display_name}” แล้ว ค่าที่เคยวัดได้ยังอยู่`);
    } catch (reasonValue) { setError(errorOf(reasonValue)); }
    finally { setBusy(false); list.reload(); }
  }

  return (
    <>
      <div className="admin-title-row">
        <div><p className="eyebrow">ผู้ดูแลระบบ</p><h1>อุปกรณ์ทั้งหมด</h1><p>ดูสถานีและเซนเซอร์ของทุกสวน เลิกใช้เครื่องที่หายหรือไม่มีคนดูแลได้จากที่นี่</p></div>
        <button className="admin-icon-button admin-icon-button--light" type="button" onClick={list.reload} title="โหลดข้อมูลใหม่" aria-label="โหลดข้อมูลใหม่"><RefreshCw aria-hidden="true" /></button>
      </div>
      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><strong>{notice}</strong></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}
      <div className="admin-filters">
        <label>สถานะ
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="ACTIVE">ใช้งานอยู่</option>
            <option value="DECOMMISSIONED">เลิกใช้แล้ว</option>
            <option value="">ทั้งหมด</option>
          </select>
        </label>
        <label>ชนิด
          <select value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="">ทุกชนิด</option>
            {Object.entries(KINDS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <AdminSearch label="ค้นหาอุปกรณ์" placeholder="รหัส ชื่ออุปกรณ์ หรือชื่อสวน" onSearch={setSearch} />
        {farmId && <Link href="/admin/devices">ดูอุปกรณ์ของทุกสวน</Link>}
      </div>
      <AdminListFrame list={list} empty="ไม่พบอุปกรณ์ตามที่เลือก">
        {list.items.map((device) => (
          <article className="admin-item-row" role="listitem" key={device.id}>
            <div><strong>{device.display_name}</strong><code>{device.device_code}</code><span>{KINDS[device.kind]}</span></div>
            <div><span>สวน: {device.farm_name}{device.farm_status === "ARCHIVED" && " (ปิดแล้ว)"}</span><span>แปลง: {device.plot_name ?? "ยังไม่กำหนด"}</span></div>
            <div>
              <span>{device.last_seen_at ? `ได้รับข้อมูลล่าสุด ${formatMoment(device.last_seen_at)}` : "ยังไม่เคยได้รับข้อมูล"}</span>
              {device.kind === "WEATHER_STATION" && device.status === "ACTIVE" && <span>{device.simulated ? "ข้อมูลจำลอง" : device.credential_created_at ? `สร้างรหัสเชื่อมต่อเมื่อ ${formatMoment(device.credential_created_at)}` : "ยังไม่มีรหัสเชื่อมต่อ"}</span>}
              {device.firmware_version && <span>เฟิร์มแวร์ {device.firmware_version}</span>}
            </div>
            <div className="admin-item-row__end">
              <span className={`registry-status ${device.status === "ACTIVE" ? "registry-status--active" : "registry-status--off"}`}>{device.status === "ACTIVE" ? "ใช้งานอยู่" : "เลิกใช้แล้ว"}</span>
              {device.status === "ACTIVE" && <button className="button button--danger" type="button" disabled={busy} onClick={() => decommission(device)}>เลิกใช้</button>}
            </div>
          </article>
        ))}
      </AdminListFrame>
    </>
  );
}
