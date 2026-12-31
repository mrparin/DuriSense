"use client";

import { AlertCircle, CheckCircle2, Link2, Mail, Unlink } from "lucide-react";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { refusedHere } from "@/lib/in-app-browser";
import type { Provider } from "@/lib/sign-in-options";
import { formatMoment } from "@/lib/thai-date";
import { OrdinaryBrowserHint } from "./ordinary-browser-hint";

type Methods = { has_password: boolean; linked: (Provider & { last_used_at: string })[]; available: Provider[] };
type Message = { ok: boolean; text: string };

/** What happened at the provider, from the address it was sent back to. */
const OUTCOMES: Record<string, Message> = {
  linked: { ok: true, text: "ผูกบัญชีแล้ว ครั้งต่อไปใช้บัญชีนั้นเข้าสู่ระบบได้เลย" },
  taken: { ok: false, text: "ผูกไม่ได้ บัญชีนั้นใช้กับสมาชิกคนอื่นอยู่ หรือคุณผูกบัญชีของผู้ให้บริการรายนี้ไว้แล้ว" },
  cancelled: { ok: false, text: "ยังไม่ได้ผูกบัญชี เพราะคุณกดยกเลิก" },
  failed: { ok: false, text: "ผูกบัญชีไม่สำเร็จ กรุณาลองใหม่อีกครั้ง" },
};

export function SignInMethods({ email, outcome }: { email: string; outcome?: string }) {
  const [methods, setMethods] = useState<Methods | null>(null);
  const [asking, setAsking] = useState<{ provider: Provider; action: "link" | "unlink" } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(outcome ? OUTCOMES[outcome] ?? null : null);

  const load = useCallback(() => apiFetch<Methods>("/auth/sign-in-methods").then(setMethods), []);
  useEffect(() => { load().catch(() => undefined); }, [load]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setMessage(null);
    try { await action(); }
    catch (reason) { setMessage({ ok: false, text: reason instanceof ApiError ? reason.message : "ทำรายการไม่สำเร็จ กรุณาลองใหม่อีกครั้ง" }); }
    finally { setBusy(false); }
  }

  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!asking) return;
    const { provider, action } = asking;
    const body = JSON.stringify({ password: new FormData(event.currentTarget).get("password") });
    void run(async () => {
      const result = await apiFetch<{ url?: string }>(`/auth/social/${provider.code}/${action}`, { method: "POST", body });
      if (result.url) { window.location.assign(result.url); return; }
      setAsking(null);
      setMessage({ ok: true, text: `ยกเลิกการผูก ${provider.name} แล้ว และออกจากระบบในเครื่องอื่นให้แล้ว` });
      await load();
    });
  }

  const sendPasswordLink = () => run(async () => {
    await apiFetch("/auth/password/forgot", { method: "POST", body: JSON.stringify({ email }) });
    setMessage({ ok: true, text: `ส่งลิงก์ตั้งรหัสผ่านไปที่ ${email} แล้ว ถ้าไม่พบ ให้ดูในโฟลเดอร์เมลขยะ` });
  });

  // Nothing to choose from in an installation without providers.
  if (!methods || (methods.has_password && methods.linked.length === 0 && methods.available.length === 0 && !message)) return null;
  return (
    <section className="my-data" id="sign-in-methods" aria-labelledby="methods-title">
      <h2 id="methods-title">วิธีเข้าสู่ระบบ</h2>
      {message && (
        <div className={`form-status form-status--${message.ok ? "success" : "danger"}`} role={message.ok ? "status" : "alert"}>
          {message.ok ? <CheckCircle2 aria-hidden="true" /> : <AlertCircle aria-hidden="true" />}<strong>{message.text}</strong>
        </div>
      )}
      <ul className="sign-in-methods">
        <li>
          <div><strong>อีเมลและรหัสผ่าน</strong><span>{methods.has_password ? "ใช้ได้" : "ยังไม่ได้ตั้งรหัสผ่าน ต้องตั้งก่อนจึงจะผูกหรือยกเลิกบัญชีอื่น ขอสำเนาข้อมูล หรือลบบัญชีได้"}</span></div>
          {!methods.has_password && <button className="button button--secondary" type="button" disabled={busy} onClick={sendPasswordLink}><Mail aria-hidden="true" />ส่งลิงก์ตั้งรหัสผ่าน</button>}
        </li>
        {methods.linked.map((provider) => (
          <li key={provider.code}>
            <div><strong>{provider.name}</strong><span>ใช้ล่าสุด {formatMoment(provider.last_used_at)}</span></div>
            {methods.has_password && <button className="button button--secondary" type="button" disabled={busy} onClick={() => { setMessage(null); setAsking({ provider, action: "unlink" }); }}><Unlink aria-hidden="true" />ยกเลิกการผูก</button>}
          </li>
        ))}
        {methods.available.map((provider) => (
          <li key={provider.code}>
            <div><strong>{provider.name}</strong><span>ยังไม่ได้ผูก</span></div>
            {methods.has_password && (refusedHere(provider.code) ? <OrdinaryBrowserHint name={provider.name} /> : (
              <button className="button button--secondary" type="button" disabled={busy} onClick={() => { setMessage(null); setAsking({ provider, action: "link" }); }}><Link2 aria-hidden="true" />ผูกบัญชี</button>
            ))}
          </li>
        ))}
      </ul>
      {asking && (
        <form className="auth-form" onSubmit={confirm} key={`${asking.provider.code}-${asking.action}`}>
          <div className="form-field">
            <label htmlFor="methods-password">ใส่รหัสผ่านของ DuriSense เพื่อ{asking.action === "link" ? "ผูก" : "ยกเลิกการผูก"} {asking.provider.name}</label>
            <input id="methods-password" name="password" type="password" autoComplete="current-password" autoFocus required />
          </div>
          <div className="my-data__actions">
            <button className="button button--primary" type="submit" disabled={busy}>{asking.action === "link" ? `ไปที่ ${asking.provider.name}` : "ยืนยันยกเลิกการผูก"}</button>
            <button className="button button--secondary" type="button" disabled={busy} onClick={() => setAsking(null)}>ไม่ทำแล้ว</button>
          </div>
        </form>
      )}
    </section>
  );
}
