"use client";

import { useSignInOptions } from "@/lib/sign-in-options";

/** The address belongs to the installation, not to the source code, so it comes from the API. */
export function ContactAddress() {
  const email = useSignInOptions()?.contact_email;
  return (
    <p>
      ผู้รับผิดชอบระบบคือผู้พัฒนาโครงการ DuriSense มหาวิทยาลัยเทคโนโลยีราชมงคลธัญบุรี{" "}
      {email ? <>อีเมล <a href={`mailto:${email}`}>{email}</a></> : "ติดต่อได้ผ่านช่องทางของมหาวิทยาลัยที่ท้ายหน้านี้"}
    </p>
  );
}
