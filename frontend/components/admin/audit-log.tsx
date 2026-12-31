"use client";

import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { formatMoment } from "@/lib/thai-date";
import { AdminListFrame, AdminSearch, useAdminList } from "./admin-list";
import { actionLabel, auditDetails, type AuditEntry, AUDIT_GROUPS, LOGIN_REASONS, type Person } from "./audit-labels";

type LoginEntry = { id: string; attempted_at: string; success: boolean; reason: string; person: Person | null };
type View = "actions" | "logins";

function Name({ person, fallback }: { person: Person | null; fallback: string }) {
  if (!person) return <span>{fallback}</span>;
  return <><strong>{person.full_name}</strong><span>{person.email}</span></>;
}

export function AuditLog() {
  const [view, setView] = useState<View>("actions");
  const [group, setGroup] = useState("");
  const [failedOnly, setFailedOnly] = useState("");
  const [search, setSearch] = useState("");
  const [days, setDays] = useState({ start_date: "", end_date: "" });

  return (
    <>
      <div className="admin-title-row">
        <div>
          <p className="eyebrow">ผู้ดูแลระบบ</p>
          <h1>ประวัติการใช้งาน</h1>
          <p>ดูย้อนหลังว่าใครทำอะไรในระบบ แก้ไขหรือลบจากหน้านี้ไม่ได้</p>
        </div>
      </div>

      <div className="admin-tabs" role="group" aria-label="เลือกประวัติ">
        <button type="button" aria-pressed={view === "actions"} onClick={() => setView("actions")}>สิ่งที่ทำในระบบ</button>
        <button type="button" aria-pressed={view === "logins"} onClick={() => setView("logins")}>การเข้าสู่ระบบ</button>
      </div>

      <div className="admin-filters">
        {view === "actions" ? (
          <label>เรื่อง
            <select value={group} onChange={(event) => setGroup(event.target.value)}>
              {AUDIT_GROUPS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        ) : (
          <label>ผล
            <select value={failedOnly} onChange={(event) => setFailedOnly(event.target.value)}>
              <option value="">ทั้งหมด</option>
              <option value="true">เข้าไม่ได้</option>
            </select>
          </label>
        )}
        <label>ตั้งแต่วันที่
          <input type="date" value={days.start_date} max={days.end_date || undefined} onChange={(event) => setDays({ ...days, start_date: event.target.value })} />
        </label>
        <label>ถึงวันที่
          <input type="date" value={days.end_date} min={days.start_date || undefined} onChange={(event) => setDays({ ...days, end_date: event.target.value })} />
        </label>
        <AdminSearch label="ค้นหาจากชื่อหรืออีเมล" placeholder="ชื่อหรืออีเมล" onSearch={setSearch} />
      </div>

      {view === "actions"
        ? <Actions filters={{ group, search, ...days }} />
        : <Logins filters={{ failed_only: failedOnly, search, ...days }} />}
    </>
  );
}

function Actions({ filters }: { filters: Record<string, string> }) {
  const list = useAdminList<AuditEntry>("/admin/audit-logs", filters);
  return (
    <>
      <ListNote reload={list.reload}>ไม่รวมการต่ออายุการเข้าสู่ระบบ ซึ่งระบบทำเองเป็นระยะ ชื่อที่เห็นเป็นชื่อปัจจุบัน</ListNote>
      <AdminListFrame list={list} empty="ไม่พบประวัติตามที่เลือก">
        {list.items.map((entry) => (
          <article className="admin-log-row" role="listitem" key={entry.id}>
            <time dateTime={entry.created_at}>{formatMoment(entry.created_at)}</time>
            <div>
              <strong>{actionLabel(entry.action)}{entry.resource_name && ` “${entry.resource_name}”`}</strong>
              {entry.farm_name && entry.resource_type !== "farm" && <span>สวน: {entry.farm_name}</span>}
              {entry.person && entry.person.id !== entry.actor?.id && <span>สมาชิก: {entry.person.full_name} ({entry.person.email})</span>}
              {auditDetails(entry).map((line) => <span key={line}>{line}</span>)}
            </div>
            <div><Name person={entry.actor} fallback="ไม่ได้เข้าสู่ระบบ หรือระบบทำเอง" /></div>
          </article>
        ))}
      </AdminListFrame>
    </>
  );
}

function Logins({ filters }: { filters: Record<string, string> }) {
  const list = useAdminList<LoginEntry>("/admin/login-history", filters);
  return (
    <>
      <ListNote reload={list.reload}>ถ้ามีคนเข้าไม่ได้ติดกันหลายครั้ง อาจมีคนลองเดารหัสผ่าน</ListNote>
      <AdminListFrame list={list} empty="ไม่พบการเข้าสู่ระบบตามที่เลือก">
        {list.items.map((entry) => (
          <article className="admin-log-row" role="listitem" key={entry.id}>
            <time dateTime={entry.attempted_at}>{formatMoment(entry.attempted_at)}</time>
            <div>
              <span className={`registry-status ${entry.success ? "registry-status--active" : "registry-status--off"}`}>{entry.success ? "เข้าได้" : "เข้าไม่ได้"}</span>
              {!entry.success && <span>{LOGIN_REASONS[entry.reason] ?? entry.reason}</span>}
            </div>
            <div><Name person={entry.person} fallback="ไม่มีบัญชีที่ใช้อีเมลนี้ในตอนนี้" /></div>
          </article>
        ))}
      </AdminListFrame>
    </>
  );
}

function ListNote({ children, reload }: { children: React.ReactNode; reload: () => void }) {
  return (
    <div className="admin-list-note">
      <p>{children}</p>
      <button className="admin-icon-button admin-icon-button--light" type="button" onClick={reload} title="โหลดข้อมูลใหม่" aria-label="โหลดข้อมูลใหม่"><RefreshCw aria-hidden="true" /></button>
    </div>
  );
}
