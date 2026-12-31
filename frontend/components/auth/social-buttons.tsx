"use client";

import Image from "next/image";
import { BASE_PATH } from "@/lib/base-path";
import { refusedHere } from "@/lib/in-app-browser";
import { startUrl, useSignInOptions } from "@/lib/sign-in-options";
import { OrdinaryBrowserHint } from "./ordinary-browser-hint";

/** One button for every provider that this installation has switched on. */
export function SocialButtons({ verb }: { verb: "เข้าสู่ระบบ" | "สมัคร" }) {
  const providers = useSignInOptions()?.providers ?? [];
  if (providers.length === 0) return null;
  return (
    <div className="social-buttons">
      {providers.map(({ code, name }) => refusedHere(code) ? <OrdinaryBrowserHint name={name} key={code} /> : (
        <a className={`button button--full button--large ${code === "google" ? "button--google" : "button--secondary"}`} href={startUrl(code)} key={code}>
          {code === "google" && <Image src={`${BASE_PATH}/brand/google-g.png`} alt="" width={20} height={20} unoptimized />}
          {verb}ด้วย {name}
        </a>
      ))}
      <p className="social-buttons__or"><span>หรือใช้อีเมล</span></p>
    </div>
  );
}
