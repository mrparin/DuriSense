import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "DuriSense | ระบบจัดการแปลงทุเรียนอัจฉริยะ",
    template: "%s | DuriSense",
  },
  description:
    "ดูสภาพอากาศและดินในแปลงทุเรียน รับการแจ้งเตือน และสั่งปั๊มน้ำได้จากมือถือ",
  applicationName: "DuriSense",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#083d2a",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="th" data-scroll-behavior="smooth">
      <body>{children}</body>
    </html>
  );
}
