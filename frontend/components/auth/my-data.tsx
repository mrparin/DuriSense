"use client";

import { AlertCircle, CheckCircle2, Download, Trash2 } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { formatMoment } from "@/lib/thai-date";

type Deletion = { request_id: string | null; requested_at: string | null; closing_farms: string[]; shared_farms: string[] };
type Message = { ok: boolean; text: string };

const messageOf = (reason: unknown): Message => ({ ok: false, text: reason instanceof ApiError ? reason.message : "ทำรายการไม่สำเร็จ กรุณาลองใหม่อีกครั้ง" });

function Result({ message }: { message: Message | null }) {
  if (!message) return null;
  return (
    <div className={`form-status form-status--${message.ok ? "success" : "danger"}`} role={message.ok ? "status" : "alert"}>
      {message.ok ? <CheckCircle2 aria-hidden="true" /> : <AlertCircle aria-hidden="true" />}<strong>{message.text}</strong>
    </div>
  );
}

/** A copy of one's own data, and the deletion of the account. Both ask for the password again. */
export function MyData() {
  const [deletion, setDeletion] = useState<Deletion | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [copyMessage, setCopyMessage] = useState<Message | null>(null);
  const [deletionMessage, setDeletionMessage] = useState<Message | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiFetch<Deletion>("/users/me/deletion-request")
      .then((item) => { if (!cancelled) setDeletion(item); })
      .catch((reason) => { if (!cancelled) setDeletionMessage(messageOf(reason)); });
    return () => { cancelled = true; };
  }, []);

  async function downloadCopy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true); setCopyMessage(null);
    try {
      const copy = await apiFetch<object>("/users/me/data-export", { method: "POST", body: JSON.stringify({ password: new FormData(form).get("password") }) });
      const url = URL.createObjectURL(new Blob([JSON.stringify(copy, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "durisense-my-data.json";
      link.click();
      URL.revokeObjectURL(url);
      form.reset();
      setCopyMessage({ ok: true, text: "ดาวน์โหลดแล้ว ไฟล์นี้มีข้อมูลส่วนตัว กรุณาเก็บให้ดี" });
    } catch (reason) { setCopyMessage(messageOf(reason)); }
    finally { setBusy(false); }
  }

  async function requestDeletion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setDeletionMessage(null);
    try {
      setDeletion(await apiFetch<Deletion>("/users/me/deletion-request", { method: "POST", body: JSON.stringify({ password: form.get("password"), reason: form.get("reason") || null }) }));
      setAsking(false);
      setDeletionMessage({ ok: true, text: "ส่งคำขอแล้ว เราส่งอีเมลยืนยันให้คุณด้วย" });
    } catch (reason) { setDeletionMessage(messageOf(reason)); }
    finally { setBusy(false); }
  }

  async function cancelDeletion() {
    setBusy(true); setDeletionMessage(null);
    try {
      setDeletion(await apiFetch<Deletion>("/users/me/deletion-request", { method: "DELETE" }));
      setDeletionMessage({ ok: true, text: "ยกเลิกคำขอลบบัญชีแล้ว ใช้งานต่อได้ตามเดิม" });
    } catch (reason) { setDeletionMessage(messageOf(reason)); }
    finally { setBusy(false); }
  }

  return (
    <>
      <section className="my-data" aria-labelledby="copy-title">
        <h2 id="copy-title">ขอสำเนาข้อมูลของฉัน</h2>
        <p>ได้ไฟล์ที่มีข้อมูลบัญชี สวนและอุปกรณ์ของคุณ บันทึกกิจกรรม และประวัติการใช้งาน ส่วนค่าที่เซนเซอร์วัดได้ ให้ดาวน์โหลดจากหน้ารายงาน</p>
        <Result message={copyMessage} />
        <form className="auth-form" onSubmit={downloadCopy}>
          <div className="form-field">
            <label htmlFor="copy-password">รหัสผ่านของคุณ</label>
            <input id="copy-password" name="password" type="password" autoComplete="current-password" required />
          </div>
          <button className="button button--secondary" type="submit" disabled={busy}><Download aria-hidden="true" />ดาวน์โหลดข้อมูล</button>
        </form>
      </section>

      <section className="my-data" aria-labelledby="deletion-title">
        <h2 id="deletion-title">ลบบัญชี</h2>
        <Result message={deletionMessage} />
        {deletion?.request_id && deletion.requested_at ? (
          <>
            <p>คุณขอลบบัญชีเมื่อ {formatMoment(deletion.requested_at)} ผู้ดูแลระบบจะตรวจแล้วลบให้ ระหว่างนี้ยังใช้งานได้ตามปกติ</p>
            <SharedFarms names={deletion.shared_farms} />
            <button className="button button--secondary" type="button" onClick={cancelDeletion} disabled={busy}>ยกเลิกคำขอ</button>
          </>
        ) : deletion && (
          <>
            <p>ชื่อ อีเมล เบอร์โทร และบันทึกที่คุณเขียนไว้ในสวนของคุณจะถูกลบ เรียกคืนไม่ได้ ค่าที่เซนเซอร์วัดได้จะยังอยู่ในระบบ แต่ไม่บอกว่าเป็นของใคร และจะไม่ถูกนำไปใช้ในงานวิจัยครั้งใหม่</p>
            {deletion.closing_farms.length > 0 && <p><strong>สวนที่จะปิดไปด้วย:</strong> {deletion.closing_farms.join(", ")} อุปกรณ์ของสวนจะส่งข้อมูลเข้าระบบไม่ได้อีก</p>}
            <SharedFarms names={deletion.shared_farms} />
            {!asking ? (
              <button className="button button--danger" type="button" onClick={() => setAsking(true)}><Trash2 aria-hidden="true" />ขอลบบัญชี</button>
            ) : (
              <form className="auth-form" onSubmit={requestDeletion}>
                <div className="form-field">
                  <label htmlFor="deletion-reason">เหตุผล <span>(ไม่บังคับ)</span></label>
                  <input id="deletion-reason" name="reason" maxLength={500} autoComplete="off" />
                </div>
                <div className="form-field">
                  <label htmlFor="deletion-password">รหัสผ่านของคุณ</label>
                  <input id="deletion-password" name="password" type="password" autoComplete="current-password" required />
                </div>
                <div className="my-data__actions">
                  <button className="button button--danger" type="submit" disabled={busy}>ส่งคำขอลบบัญชี</button>
                  <button className="button button--secondary" type="button" onClick={() => setAsking(false)} disabled={busy}>ไม่ลบแล้ว</button>
                </div>
              </form>
            )}
          </>
        )}
      </section>
    </>
  );
}

function SharedFarms({ names }: { names: string[] }) {
  if (names.length === 0) return null;
  return <p className="admin-warning">{names.join(", ")} ยังมีสมาชิกคนอื่นใช้อยู่ กรุณานำสมาชิกออกจากสวนก่อน ผู้ดูแลระบบจึงจะลบบัญชีได้</p>;
}
