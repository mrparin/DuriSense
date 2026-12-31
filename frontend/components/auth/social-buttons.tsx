"use client";

import { startUrl, useSignInOptions } from "@/lib/sign-in-options";

/** One button for every provider that this installation has switched on. */
export function SocialButtons({ verb }: { verb: "เข้าสู่ระบบ" | "สมัคร" }) {
  const providers = useSignInOptions()?.providers ?? [];
  if (providers.length === 0) return null;
  return (
    <div className="social-buttons">
      {providers.map((provider) => (
        <a className="button button--secondary button--full button--large" href={startUrl(provider.code)} key={provider.code}>
          {verb}ด้วย {provider.name}
        </a>
      ))}
      <p className="social-buttons__or"><span>หรือใช้อีเมล</span></p>
    </div>
  );
}
