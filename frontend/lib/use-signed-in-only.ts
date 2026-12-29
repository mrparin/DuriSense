import { useEffect } from "react";
import { SIGNED_OUT_EVENT, apiFetch } from "./api";
import { leaveTo } from "./session";

/** A request that is refused raises SIGNED_OUT_EVENT; other failures say nothing about the session. */
export function checkSession(): void {
  apiFetch("/auth/session").catch(() => {});
}

/** For pages that need an account: opens the sign-in page as soon as nobody is signed in any more. */
export function useSignedInOnly(): void {
  useEffect(() => {
    const leave = () => leaveTo("/login?state=expired");
    // Somebody may have signed out in another tab, or come back to a page the browser had kept.
    const seenAgain = () => { if (document.visibilityState === "visible") checkSession(); };
    const restored = (event: PageTransitionEvent) => { if (event.persisted) checkSession(); };
    window.addEventListener(SIGNED_OUT_EVENT, leave);
    document.addEventListener("visibilitychange", seenAgain);
    window.addEventListener("pageshow", restored);
    return () => {
      window.removeEventListener(SIGNED_OUT_EVENT, leave);
      document.removeEventListener("visibilitychange", seenAgain);
      window.removeEventListener("pageshow", restored);
    };
  }, []);
}
