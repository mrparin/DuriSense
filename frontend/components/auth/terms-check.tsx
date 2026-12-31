import Link from "next/link";

/** Opens the texts in another tab, so that what was typed in the form is not lost. */
export function TermsCheck() {
  return (
    <label className="check-control check-control--terms">
      <input type="checkbox" name="accept_terms" required />
      <span>
        ฉันยอมรับ <Link href="/terms" target="_blank">เงื่อนไขการใช้งาน</Link> และได้อ่าน <Link href="/privacy" target="_blank">นโยบายความเป็นส่วนตัว</Link> แล้ว
      </span>
    </label>
  );
}
