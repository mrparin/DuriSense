"use client";

import { LoaderCircle, LogOut } from "lucide-react";
import { useState } from "react";
import { leaveTo, signOut } from "@/lib/session";

export function SignOutButton({ className }: { className: string }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function handleClick() {
    setBusy(true);
    setFailed(false);
    try {
      await signOut();
      leaveTo("/login");
    } catch {
      setFailed(true);
      setBusy(false);
    }
  }

  return (
    <div className="sign-out">
      {failed && <span className="site-session-error" role="alert">ออกจากระบบไม่สำเร็จ กรุณาลองอีกครั้ง</span>}
      <button className={className} type="button" onClick={handleClick} disabled={busy} title="ออกจากระบบ" aria-label="ออกจากระบบ">
        {busy ? <LoaderCircle className="is-spinning" aria-hidden="true" /> : <LogOut aria-hidden="true" />}
      </button>
    </div>
  );
}
