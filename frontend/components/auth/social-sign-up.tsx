"use client";

import { AlertCircle, ArrowRight, CheckCircle2, Clock3, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { SessionUser, leaveTo, workspacePath } from "@/lib/session";
import type { Provider } from "@/lib/sign-in-options";
import { TERMS_VERSION } from "@/lib/terms";
import { PasswordField } from "./password-field";
import { TermsCheck } from "./terms-check";

type Pending = { provider: Provider; full_name: string; email: string | null; email_verified: boolean; account_exists: boolean };

/** After the provider has said who somebody is that has no account here: make one, or link the one they have. */
export function SocialSignUp() {
  const [pending, setPending] = useState<Pending | null>(null);
  const [expired, setExpired] = useState(false);
  const [hasAccount, setHasAccount] = useState(false);
  const [sent, setSent] = useState<{ token: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    apiFetch<Pending>("/auth/social/pending")
      .then((value) => { if (!cancelled) { setPending(value); setHasAccount(value.account_exists); } })
      .catch(() => { if (!cancelled) setExpired(true); });
    return () => { cancelled = true; };
  }, []);

  function failed(reason: unknown) {
    setBusy(false);
    if (reason instanceof ApiError && reason.body.code === "SOCIAL_EXPIRED") setExpired(true);
    else setError(reason instanceof ApiError ? reason.message : "ทำรายการไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
  }

  async function signUp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const result = await apiFetch<{ status: string; verification_token?: string | null }>("/auth/social/complete", {
        method: "POST",
        body: JSON.stringify({
          full_name: form.get("full_name"), phone: form.get("phone") || null, farm_name: form.get("farm_name"), email: form.get("email"),
          accept_terms: form.get("accept_terms") === "on", terms_version: TERMS_VERSION,
        }),
      });
      if (result.status === "ACTIVE") leaveTo("/farms");
      else setSent({ token: result.verification_token ?? null });
    } catch (reason) { failed(reason); }
  }

  async function linkExisting(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const result = await apiFetch<{ user: SessionUser }>("/auth/social/link-existing", {
        method: "POST", body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      });
      leaveTo(workspacePath(result.user));
    } catch (reason) { failed(reason); }
  }

  if (expired) {
    return (
      <div className="auth-success auth-success--warning" role="alert">
        <Clock3 aria-hidden="true" />
        <h2>หมดเวลาแล้ว</h2>
        <p>กรุณาเริ่มใหม่อีกครั้ง ยังไม่มีการสร้างบัญชี</p>
        <Link className="button button--primary button--full" href="/register">กลับไปหน้าสมัคร<ArrowRight aria-hidden="true" /></Link>
      </div>
    );
  }
  if (sent) {
    return (
      <div className="auth-success" role="status">
        <CheckCircle2 aria-hidden="true" />
        <h2>เหลือยืนยันอีเมล</h2>
        <p>กดลิงก์ที่เราส่งไปทางอีเมล แล้วกลับมาเข้าสู่ระบบด้วย {pending?.provider.name} ได้เลย</p>
        <p>ถ้าไม่พบอีเมลจาก DuriSense ให้ดูในโฟลเดอร์เมลขยะ (Junk หรือ Spam)</p>
        {sent.token && <Link className="button button--secondary button--full" href={`/verify-email?token=${encodeURIComponent(sent.token)}`}>เปิดลิงก์ยืนยันสำหรับการทดสอบ</Link>}
        <Link className="button button--primary button--full" href="/registration-status">ไม่ได้รับอีเมล ขอส่งใหม่<ArrowRight aria-hidden="true" /></Link>
      </div>
    );
  }
  if (!pending) return <div className="auth-success auth-success--info" role="status"><LoaderCircle className="is-spinning" aria-hidden="true" /><h2>กำลังโหลด</h2></div>;

  const { provider } = pending;
  const errorBox = error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>;

  if (hasAccount) {
    return (
      <>
        <div className="form-status form-status--info" role="status">
          <AlertCircle aria-hidden="true" />
          <div>
            <strong>{pending.account_exists ? "อีเมลนี้มีบัญชี DuriSense อยู่แล้ว" : "ใช้บัญชี DuriSense ที่มีอยู่"}</strong>
            <span>ใส่รหัสผ่านของ DuriSense เพื่อยืนยัน ครั้งต่อไปจะเข้าด้วย {provider.name} ได้เลย</span>
          </div>
        </div>
        {errorBox}
        <form className="auth-form" onSubmit={linkExisting}>
          <div className="form-field">
            <label htmlFor="existing-email">อีเมลของบัญชี DuriSense</label>
            <input id="existing-email" name="email" type="email" autoComplete="email" defaultValue={pending.email ?? ""} required />
          </div>
          <PasswordField id="existing-password" name="password" label="รหัสผ่านของ DuriSense" autoComplete="current-password" />
          <button className="button button--primary button--full button--large" type="submit" disabled={busy}>
            {busy && <LoaderCircle className="is-spinning" aria-hidden="true" />}ผูกบัญชีและเข้าสู่ระบบ
          </button>
        </form>
        <p className="auth-alternate"><Link href="/forgot-password">จำรหัสผ่านไม่ได้ หรือยังไม่เคยตั้ง</Link></p>
        {!pending.account_exists && <p className="auth-alternate"><button className="text-action" type="button" onClick={() => { setError(""); setHasAccount(false); }}>ยังไม่มีบัญชี สมัครใหม่</button></p>}
      </>
    );
  }

  return (
    <>
      {errorBox}
      <form className="auth-form" onSubmit={signUp}>
        <div className="form-row">
          <div className="form-field">
            <label htmlFor="full-name">ชื่อ-นามสกุล</label>
            <input id="full-name" name="full_name" type="text" autoComplete="name" defaultValue={pending.full_name} minLength={2} maxLength={200} required />
          </div>
          <div className="form-field">
            <label htmlFor="phone">เบอร์โทรศัพท์ <span>(ไม่บังคับ)</span></label>
            <input id="phone" name="phone" type="tel" autoComplete="tel" inputMode="tel" maxLength={32} />
          </div>
        </div>
        <div className="form-field">
          <label htmlFor="email">อีเมล</label>
          <input
            id="email" name="email" type="email" autoComplete="email" placeholder="name@example.com" defaultValue={pending.email ?? ""}
            readOnly={pending.email_verified} aria-describedby="email-hint" required
          />
          <span className="form-field__hint" id="email-hint">
            {pending.email_verified ? `${provider.name} ยืนยันอีเมลนี้แล้ว ใช้รับการแจ้งเตือนและกู้คืนบัญชี` : "ใช้รับการแจ้งเตือนและกู้คืนบัญชี เราจะส่งลิงก์ยืนยันไปที่อีเมลนี้"}
          </span>
        </div>
        <div className="form-field">
          <label htmlFor="farm-name">ชื่อสวน</label>
          <input id="farm-name" name="farm_name" type="text" autoComplete="organization" minLength={2} maxLength={200} required />
        </div>
        <TermsCheck />
        <button className="button button--primary button--full button--large" type="submit" disabled={busy}>
          {busy ? <><LoaderCircle className="is-spinning" aria-hidden="true" />กำลังสมัคร</> : <>สมัครสมาชิก<ArrowRight aria-hidden="true" /></>}
        </button>
      </form>
      <p className="auth-alternate"><button className="text-action" type="button" onClick={() => { setError(""); setHasAccount(true); }}>มีบัญชี DuriSense อยู่แล้ว</button></p>
    </>
  );
}
