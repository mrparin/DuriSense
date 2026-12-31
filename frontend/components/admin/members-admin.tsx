"use client";

import { AlertCircle, CheckCircle2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { Provider } from "@/lib/sign-in-options";
import { formatMoment } from "@/lib/thai-date";
import { AdminSearch, askReason, errorOf } from "./admin-list";
import { ACCOUNT_ROLES } from "./audit-labels";
import { PendingUsers } from "./pending-users";

type Status = "ACTIVE" | "PENDING_VERIFICATION" | "REJECTED" | "SUSPENDED" | "DELETED";
type Member = { id: string; email: string; full_name: string; phone: string | null; status: Status; roles: string[]; created_at: string; last_login_at: string | null; has_password: boolean; linked: Provider[] };
type DeletionRequest = { id: string; user_id: string; full_name: string; email: string; reason: string | null; requested_at: string; closing_farms: string[]; shared_farms: string[] };

const STATUSES: Record<Status, string> = {
  ACTIVE: "ใช้งานอยู่", PENDING_VERIFICATION: "รออนุมัติ", SUSPENDED: "ถูกระงับ", REJECTED: "ไม่อนุมัติ", DELETED: "ลบบัญชีแล้ว",
};
const PAGE_SIZE = 50;

export function MembersAdmin() {
  // Rises after every change, so the lists of this page do not contradict each other.
  const [round, setRound] = useState(0);
  const changed = useCallback(() => setRound((value) => value + 1), []);
  return (
    <>
      <PendingUsers onChanged={changed} />
      <DeletionRequests round={round} onChanged={changed} />
      <MemberList round={round} onChanged={changed} />
    </>
  );
}

function DeletionRequests({ round, onChanged }: { round: number; onChanged: () => void }) {
  const [requests, setRequests] = useState<DeletionRequest[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    apiFetch<DeletionRequest[]>("/admin/account-deletions")
      .then((items) => { if (!cancelled) setRequests(items); })
      .catch(() => undefined); // the list below tells about a lost connection or a missing right
    return () => { cancelled = true; };
  }, [round]);

  async function complete(item: DeletionRequest) {
    const farms = item.closing_farms.length ? ` และปิด${item.closing_farms.map((name) => ` “${name}”`).join("")}` : "";
    if (window.prompt(`การลบเรียกคืนไม่ได้ จะลบบัญชีของ ${item.full_name}${farms} ค่าที่เซนเซอร์วัดได้จะยังอยู่แบบไม่มีชื่อเจ้าของ\nพิมพ์อีเมล ${item.email} เพื่อยืนยัน`)?.trim().toLowerCase() !== item.email.toLowerCase()) return;
    setBusy(true); setNotice(""); setError("");
    try {
      await apiFetch(`/admin/account-deletions/${item.id}/complete`, { method: "POST" });
      setNotice(`ลบบัญชีของ ${item.full_name} แล้ว`);
    } catch (reason) { setError(errorOf(reason)); }
    finally { setBusy(false); onChanged(); }
  }

  if (!requests.length && !notice && !error) return null;
  return (
    <section className="admin-section" aria-labelledby="deletions-title">
      <h2 id="deletions-title">คำขอลบบัญชี</h2>
      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><strong>{notice}</strong></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}
      <div role="list" className="admin-list">
        {requests.map((item) => (
          <article className="admin-item-row" role="listitem" key={item.id}>
            <div><strong>{item.full_name}</strong><span>{item.email}</span></div>
            <div><span>ขอเมื่อ {formatMoment(item.requested_at)}</span>{item.reason && <span>เหตุผล: {item.reason}</span>}</div>
            <div>
              <span>{item.closing_farms.length ? `สวนที่จะปิดไปด้วย: ${item.closing_farms.join(", ")}` : "ไม่มีสวนที่ต้องปิด"}</span>
              {item.shared_farms.length > 0 && <span className="admin-warning">{item.shared_farms.join(", ")} ยังมีสมาชิกคนอื่นใช้อยู่ ต้องให้เจ้าของนำสมาชิกออกก่อน</span>}
            </div>
            <div className="admin-item-row__end"><button className="button button--danger" type="button" disabled={busy || item.shared_farms.length > 0} onClick={() => complete(item)}>ลบบัญชี</button></div>
          </article>
        ))}
      </div>
    </section>
  );
}

function MemberList({ round, onChanged }: { round: number; onChanged: () => void }) {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [members, setMembers] = useState<Member[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    const query = new URLSearchParams({ limit: "100", ...(status && { status }), ...(search && { search }) });
    // The server gives a hundred at most, and this page holds what it was asked for so far.
    Promise.all(Array.from({ length: Math.ceil(limit / 100) }, (_, page) => apiFetch<Member[]>(`/admin/users?${query}&offset=${page * 100}`)))
      .then((pages) => { if (!cancelled) setMembers(pages.flat()); })
      .catch((reason) => { if (!cancelled) setError(errorOf(reason)); });
    return () => { cancelled = true; };
  }, [round, status, search, limit]);

  async function change(member: Member, action: "suspend" | "approve") {
    const reason = askReason(action === "suspend" ? `เหตุผลที่ระงับบัญชีของ ${member.full_name} สมาชิกจะออกจากระบบทันทีและเข้าใช้ไม่ได้` : `เหตุผลที่เปิดบัญชีของ ${member.full_name}`);
    if (!reason) return;
    setBusy(true); setNotice(""); setError("");
    try {
      await apiFetch(`/admin/users/${member.id}/${action}`, { method: "POST", body: JSON.stringify({ reason }) });
      setNotice(action === "suspend" ? `ระงับบัญชีของ ${member.full_name} แล้ว` : `เปิดบัญชีของ ${member.full_name} แล้ว`);
    } catch (reasonValue) { setError(errorOf(reasonValue)); }
    finally { setBusy(false); onChanged(); }
  }

  async function removeProvider(member: Member, provider: Provider) {
    const reason = askReason(`เหตุผลที่ยกเลิกการเข้าสู่ระบบด้วย ${provider.name} ของ ${member.full_name} สมาชิกจะออกจากระบบทันที`);
    if (!reason) return;
    setBusy(true); setNotice(""); setError("");
    try {
      await apiFetch(`/admin/users/${member.id}/sign-in-methods/${provider.code}/remove`, { method: "POST", body: JSON.stringify({ reason }) });
      setNotice(`${member.full_name} เข้าสู่ระบบด้วย ${provider.name} ไม่ได้แล้ว`);
    } catch (reasonValue) { setError(errorOf(reasonValue)); }
    finally { setBusy(false); onChanged(); }
  }

  const shown = members?.slice(0, limit) ?? [];
  return (
    <section className="admin-section" aria-labelledby="members-title">
      <h2 id="members-title">สมาชิกทั้งหมด</h2>
      <div className="admin-filters">
        <label>สถานะ
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">ทั้งหมด</option>
            {Object.entries(STATUSES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <AdminSearch label="ค้นหาสมาชิก" placeholder="ชื่อหรืออีเมล" onSearch={setSearch} />
      </div>
      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><strong>{notice}</strong></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}
      {members === null ? !error && <p role="status">กำลังโหลดรายชื่อสมาชิก</p> : shown.length === 0 ? <p>ไม่พบสมาชิกตามที่เลือก</p> : (
        <div className="admin-list">
          <div role="list">
            {shown.map((member) => (
              <article className="admin-item-row" role="listitem" key={member.id}>
                <div><strong>{member.full_name}</strong>{member.status !== "DELETED" && <><span>{member.email}</span><span>{member.phone || "ไม่ระบุเบอร์โทร"}</span></>}</div>
                <div><span>{member.roles.map((role) => ACCOUNT_ROLES[role] ?? role).join(", ") || "ไม่มีสิทธิ์"}</span>
                  {member.linked.length > 0 && <span>เข้าด้วย {[...(member.has_password ? ["รหัสผ่าน"] : []), ...member.linked.map((provider) => provider.name)].join(", ")}</span>}
                  {member.linked.map((provider) => <button className="text-action" type="button" key={provider.code} disabled={busy} onClick={() => removeProvider(member, provider)}>ยกเลิกการผูก {provider.name}</button>)}
                </div>
                <div><span>สมัครเมื่อ {formatMoment(member.created_at)}</span><span>{member.last_login_at ? `เข้าใช้ล่าสุด ${formatMoment(member.last_login_at)}` : "ไม่มีประวัติเข้าใช้"}</span></div>
                <div className="admin-item-row__end">
                  <span className={`registry-status ${member.status === "ACTIVE" ? "registry-status--active" : member.status === "PENDING_VERIFICATION" ? "" : "registry-status--off"}`}>{STATUSES[member.status]}</span>
                  {member.status === "ACTIVE" && !member.roles.includes("ADMIN") && <button className="button button--danger" type="button" disabled={busy} onClick={() => change(member, "suspend")}>ระงับบัญชี</button>}
                  {(member.status === "SUSPENDED" || member.status === "REJECTED") && <button className="button button--secondary" type="button" disabled={busy} onClick={() => change(member, "approve")}>เปิดใช้งาน</button>}
                </div>
              </article>
            ))}
          </div>
          {(members.length > limit || members.length === Math.ceil(limit / 100) * 100) && <button className="button button--secondary admin-list__more" type="button" onClick={() => setLimit((value) => value + PAGE_SIZE)}>ดูเพิ่ม</button>}
        </div>
      )}
    </section>
  );
}
