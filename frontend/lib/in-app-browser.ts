/**
 * Browsers inside chat apps. Google refuses to sign people in there ("disallowed_useragent"), so they need the page in
 * their ordinary browser. Only names that are sure: a wrong guess would take the button away where it works.
 */
const LINE = /\bLine\//;
const OTHERS = /\bFBA[NV]\b|\bInstagram\b|; wv\)/;

/** Can this provider be used in the browser that shows the page? Only call it in the browser. */
export function refusedHere(provider: string): boolean {
  return provider === "google" && (LINE.test(navigator.userAgent) || OTHERS.test(navigator.userAgent));
}

/** LINE opens an address with this mark in the ordinary browser. The other apps have nothing like it. */
export function ordinaryBrowserUrl(): string | null {
  if (!LINE.test(navigator.userAgent)) return null;
  const url = new URL(window.location.href);
  url.searchParams.set("openExternalBrowser", "1");
  return url.href;
}
