"use client";

import { CloudRainWind, Sun, Wind } from "lucide-react";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { OwnerLink } from "./owner-link";

const ICONS = { HEAVY_RAIN: CloudRainWind, STRONG_WIND: Wind, DRY_SPELL: Sun };

type Warning = {
  id: string;
  kind: keyof typeof ICONS;
  severity: "INFO" | "WARNING" | "CRITICAL";
  state: "OPEN" | "ACKNOWLEDGED";
  title: string;
  message: string;
};

const RELOAD_MS = 5 * 60_000;

/** Heavy rain, strong wind and a week without rain, above everything else on the page. Nothing while none is expected. */
export function WeatherBanner({ farmId, reloads }: { farmId: string; reloads: number }) {
  // With the farm it belongs to: another farm must not show it for a moment.
  const [loaded, setLoaded] = useState<{ farmId: string; ahead: Warning[] } | null>(null);

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    // What was known stays when a request fails: the bell and the mail have told it as well.
    const load = () => apiFetch<{ ahead: Warning[] }>(`/farms/${farmId}/weather-warnings`)
      .then(({ ahead }) => { if (active) setLoaded({ farmId, ahead }); })
      .catch(() => {});
    load();
    const timer = setInterval(load, RELOAD_MS);
    return () => { active = false; clearInterval(timer); };
  }, [farmId, reloads]);

  const ahead = loaded?.farmId === farmId ? loaded.ahead : [];
  if (ahead.length === 0) return null;
  const worst = (["CRITICAL", "WARNING"] as const).find((level) => ahead.some((item) => item.severity === level)) ?? "INFO";

  return (
    <section className={`weather-banner weather-banner--${worst.toLowerCase()}`} aria-labelledby="weather-banner-title">
      <h2 id="weather-banner-title">เตือนจากพยากรณ์อากาศ</h2>
      <ul>
        {ahead.map((item) => {
          const Icon = ICONS[item.kind];
          return (
            <li key={item.id}>
              <details open={ahead.length === 1}>
                <summary>
                  <Icon aria-hidden="true" />
                  <span>{item.title}{item.state === "ACKNOWLEDGED" && <small> รับทราบแล้ว</small>}</span>
                </summary>
                <p>{item.message}</p>
              </details>
            </li>
          );
        })}
      </ul>
      <OwnerLink href="/alerts">ไปที่หน้าการแจ้งเตือน</OwnerLink>
    </section>
  );
}
