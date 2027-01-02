"use client";

import { CloudRainWind, type LucideIcon, Wind } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

type Kind = "heavy_rain" | "strong_wind";

type Warnings = Record<Kind, boolean> & {
  status: "OFF" | "NO_ADDRESS" | "READY";
  can_change: boolean;
};

const KINDS: { kind: Kind; icon: LucideIcon; name: string; when: string }[] = [
  { kind: "heavy_rain", icon: CloudRainWind, name: "ฝนหนัก", when: "เมื่อคาดว่าฝนจะตกเกิน 35 มม. ในหนึ่งวัน" },
  { kind: "strong_wind", icon: Wind, name: "ลมกระโชกแรง", when: "เมื่อคาดว่าลมจะกระโชกตั้งแต่ 50 กม./ชม. ซึ่งแรงพอให้ต้นไม้ไหวทั้งต้น" },
];

/** Which warnings of the weather forecast the people of a farm get. Nothing where the system has no forecast. */
export function WeatherWarnings({ farmId }: { farmId: string }) {
  // With the farm it belongs to: another farm must not show it for a moment.
  const [loaded, setLoaded] = useState<{ farmId: string; warnings: Warnings | null } | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ failed: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    apiFetch<Warnings>(`/farms/${farmId}/weather-warnings`)
      .then((warnings) => { if (active) setLoaded({ farmId, warnings }); })
      .catch(() => { if (active) setLoaded({ farmId, warnings: null }); });
    return () => { active = false; setMessage(null); };
  }, [farmId]);

  const warnings = loaded?.farmId === farmId ? loaded.warnings : undefined;
  if (warnings === undefined || warnings?.status === "OFF") return null;

  const change = async (kind: Kind, on: boolean) => {
    if (!warnings) return;
    setSaving(true);
    setMessage(null);
    try {
      const saved = await apiFetch<Warnings>(`/farms/${farmId}/weather-warnings`, {
        method: "PUT",
        body: JSON.stringify({ heavy_rain: warnings.heavy_rain, strong_wind: warnings.strong_wind, [kind]: on }),
      });
      setLoaded((now) => (now?.farmId === farmId ? { farmId, warnings: saved } : now));
      const name = KINDS.find((item) => item.kind === kind)?.name;
      setMessage({ failed: false, text: on ? `เปิดเตือน${name}แล้ว` : `ปิดเตือน${name}แล้ว` });
    } catch {
      setMessage({ failed: true, text: "บันทึกไม่สำเร็จ กรุณาลองใหม่อีกครั้ง" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="registry-surface weather-warnings" aria-labelledby="weather-warnings-title">
      <h2 id="weather-warnings-title">เตือนล่วงหน้าจากพยากรณ์อากาศ</h2>
      <p>ดูพยากรณ์ของวันนี้และอีก 2 วันข้างหน้า แล้วแจ้งที่กระดิ่งและอีเมลของทุกคนในสวน ระบบไม่สั่งปั๊มหรือวาล์วจากพยากรณ์</p>
      {warnings === null && <p role="alert">โหลดการตั้งค่าไม่สำเร็จ กรุณาเปิดหน้านี้ใหม่</p>}
      {warnings?.status === "NO_ADDRESS" && (
        <p className="weather-warnings__address">
          ยังเตือนไม่ได้ เพราะไม่รู้ว่าสวนอยู่อำเภอไหน{" "}
          {warnings.can_change ? <Link href="/farms">เลือกที่ตั้งของสวน</Link> : "เจ้าของสวนเลือกที่ตั้งได้ในหน้าสวนของฉัน"}
        </p>
      )}
      {warnings && (
        <ul>
          {KINDS.map(({ kind, icon: Icon, name, when }) => (
            <li key={kind}>
              <label>
                <input
                  type="checkbox"
                  checked={warnings[kind]}
                  disabled={saving || !warnings.can_change}
                  onChange={(event) => change(kind, event.target.checked)}
                />
                <Icon aria-hidden="true" />
                <span><strong>{name}</strong> {when}</span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {warnings && !warnings.can_change && <p>เปิดหรือปิดได้เฉพาะเจ้าของสวนและผู้จัดการสวน</p>}
      <p role="status" className={message?.failed ? "weather-warnings__failed" : "weather-warnings__saved"}>{message?.text}</p>
    </section>
  );
}
