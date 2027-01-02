"use client";

import Image from "next/image";
import { BASE_PATH } from "@/lib/base-path";
import { refusedHere } from "@/lib/in-app-browser";
import { startUrl, useSignInOptions } from "@/lib/sign-in-options";
import { OrdinaryBrowserHint } from "./ordinary-browser-hint";

// The logos of the providers, which their rules want on the button.
const LOOKS: Record<string, { style: string; logo: string; size: number }> = {
  google: { style: "button--google", logo: "google-g.png", size: 20 },
  line: { style: "button--line", logo: "line.png", size: 44 },
};

/** One button for every provider that this installation has switched on. */
export function SocialButtons({ verb }: { verb: "เข้าสู่ระบบ" | "สมัคร" }) {
  const providers = useSignInOptions()?.providers ?? [];
  if (providers.length === 0) return null;
  return (
    <div className="social-buttons">
      {providers.map(({ code, name }) => {
        if (refusedHere(code)) return <OrdinaryBrowserHint name={name} key={code} />;
        const look = LOOKS[code];
        return (
          <a className={`button button--full button--large ${look?.style ?? "button--secondary"}`} href={startUrl(code)} key={code}>
            {look && <Image src={`${BASE_PATH}/brand/${look.logo}`} alt="" width={look.size} height={look.size} unoptimized />}
            <span>{verb}ด้วย {name}</span>
          </a>
        );
      })}
      <p className="social-buttons__or"><span>หรือใช้อีเมล</span></p>
    </div>
  );
}
