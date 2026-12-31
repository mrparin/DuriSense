import { ExternalLink } from "lucide-react";
import { ordinaryBrowserUrl } from "@/lib/in-app-browser";

/** Instead of a button that the provider would refuse, in a browser inside a chat app. Never rendered on the server. */
export function OrdinaryBrowserHint({ name }: { name: string }) {
  const url = ordinaryBrowserUrl();
  return (
    <div className="ordinary-browser">
      <p>ถ้าจะใช้บัญชี {name} ให้เปิดหน้านี้ใน Chrome หรือ Safari เพราะ {name} ไม่ให้เข้าสู่ระบบจากหน้าเว็บที่เปิดอยู่ในแอป เช่น LINE หรือ Facebook</p>
      {url && <a className="button button--secondary" href={url}><ExternalLink aria-hidden="true" />เปิดในเบราว์เซอร์ของเครื่อง</a>}
    </div>
  );
}
