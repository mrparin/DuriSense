"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { BASE_PATH } from "./base-path";

export type Provider = { code: string; name: string };
type Options = { providers: Provider[]; contact_email: string | null };

/** Which other accounts people can sign in with here. Null until the answer is there; a failure hides the buttons. */
export function useSignInOptions(): Options | null {
  const [options, setOptions] = useState<Options | null>(null);
  useEffect(() => {
    let cancelled = false;
    apiFetch<Options>("/auth/options")
      .then((value) => { if (!cancelled) setOptions(value); })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, []);
  return options;
}

/** A page of the API that sends the browser on to the provider, so it needs a real page load. */
export function startUrl(provider: string): string {
  return `${BASE_PATH}/api/v1/auth/social/${provider}/start`;
}
