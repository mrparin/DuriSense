"use client";

import { AlertCircle, CheckCircle2, FlaskConical, LoaderCircle, ShieldCheck } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { formatDay, formatMoment } from "@/lib/thai-date";

type ResearchConsent = {
  can_manage: boolean;
  terms_version: string;
  earliest_date: string;
  consent: {
    granted_at: string;
    granted_by_name: string;
    data_from: string;
    include_province: boolean;
  } | null;
  needs_renewal: boolean;
  uses: { title: string; purpose: string; researcher_name: string; last_downloaded_at: string }[];
};

/** Change these terms together with TERMS_VERSION in the API, or old consent would cover the new text. */
const SHARED = [
  "ค่าเฉลี่ยของอากาศและดินที่เครื่องวัดได้ เช่น อุณหภูมิ ความชื้น และความเร็วลม",
  "พันธุ์ทุเรียน และขนาดแปลงแบบช่วง เช่น 5 ถึงน้อยกว่า 20 ไร่",
  "ความลึกที่ติดตั้งเซนเซอร์ การสอบเทียบ และรุ่นโปรแกรมของอุปกรณ์",
];
const NOT_SHARED = [
  "ชื่อ เบอร์โทร และอีเมลของคุณและสมาชิก",
  "ชื่อสวน ชื่อแปลง อำเภอ ตำบล และรหัสอุปกรณ์",
  "บันทึกกิจกรรม และการเปิดปิดปั๊มหรือวาล์ว",
];

export function ResearchConsentPanel({ farmId, farmName }: { farmId: string; farmName: string }) {
  const [data, setData] = useState<ResearchConsent | null>(null);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const url = `/farms/${farmId}/research-consent`;

  useEffect(() => {
    let cancelled = false;
    apiFetch<ResearchConsent>(url)
      .then((value) => { if (!cancelled) setData(value); })
      .catch((reason) => { if (!cancelled) setError(reason instanceof ApiError ? reason.message : "โหลดข้อมูลไม่สำเร็จ"); });
    return () => { cancelled = true; };
  }, [url]);

  async function send(init: RequestInit, message: string) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      setData(await apiFetch<ResearchConsent>(url, init));
      setEditing(false);
      setNotice(message);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "บันทึกไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void send({
      method: "POST",
      body: JSON.stringify({
        terms_version: data?.terms_version,
        data_from: form.get("data_from"),
        include_province: form.get("include_province") === "on",
      }),
    }, "บันทึกแล้ว ผู้วิจัยที่ได้รับอนุมัติจะใช้ข้อมูลของสวนนี้ได้");
  }

  function withdraw() {
    if (!window.confirm(`หยุดให้ใช้ข้อมูลของ “${farmName}” เพื่องานวิจัยใช่ไหม\n\nมีผลทันที แต่เรียกคืนไฟล์ที่ผู้วิจัยดาวน์โหลดไปแล้วไม่ได้`)) return;
    void send({ method: "DELETE" }, "หยุดให้ใช้ข้อมูลแล้ว ไฟล์ที่ดาวน์โหลดหลังจากนี้จะไม่มีข้อมูลของสวนนี้");
  }

  const consent = data?.consent ?? null;
  const sharing = consent !== null && !data?.needs_renewal;

  return (
    <section className="membership-panel research-consent" aria-labelledby="research-consent-title">
      <div className="membership-panel__heading">
        <div>
          <p className="registry-kicker"><FlaskConical aria-hidden="true" />เจ้าของสวนเป็นผู้ตัดสินใจ</p>
          <h3 id="research-consent-title">ให้ใช้ข้อมูลเพื่องานวิจัย</h3>
          <p>ช่วยงานวิจัยด้านการปลูกทุเรียนด้วยข้อมูลจากสวนนี้ โดยใช้รหัสแทนชื่อสวนและเจ้าของ จะไม่ให้ก็ได้ และไม่มีผลต่อการใช้งานระบบ</p>
        </div>
        {data && (
          <span className={`registry-status${sharing ? " registry-status--active" : ""}`}>{sharing ? "ให้ใช้อยู่" : "ไม่ได้ให้ใช้"}</span>
        )}
      </div>

      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><strong>{notice}</strong></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}
      {!data && !error && <div className="membership-state"><LoaderCircle className="is-spinning" aria-hidden="true" />กำลังโหลด</div>}

      {data?.needs_renewal && (
        <div className="form-status form-status--warning"><AlertCircle aria-hidden="true" /><strong>เงื่อนไขเปลี่ยนไปจากที่เคยอนุญาตไว้ ตอนนี้จึงยังไม่มีการใช้ข้อมูลของสวนนี้ กรุณาอ่านและอนุญาตใหม่หากยังต้องการให้ใช้</strong></div>
      )}

      {consent && !editing && (
        <p className="research-consent__summary">
          {consent.granted_by_name} อนุญาตเมื่อ {formatMoment(consent.granted_at)} ใช้ข้อมูลได้ตั้งแต่ {formatDay(consent.data_from)}{" "}
          {consent.include_province ? "และบอกจังหวัดได้เมื่อมีอย่างน้อย 3 สวนในจังหวัดเดียวกัน" : "โดยไม่บอกจังหวัด"}
        </p>
      )}

      {data && !data.can_manage && !consent && <p className="research-consent__summary">เจ้าของสวนยังไม่ได้อนุญาตให้ใช้ข้อมูลของสวนนี้</p>}

      {data?.can_manage && !editing && (
        <div className="registry-form__actions">
          <button className="button button--secondary" type="button" onClick={() => { setNotice(""); setEditing(true); }} disabled={busy}>
            {consent ? "แก้ไข" : "อ่านเงื่อนไขและตัดสินใจ"}
          </button>
          {consent && <button className="button button--danger" type="button" onClick={withdraw} disabled={busy}>หยุดให้ใช้ข้อมูล</button>}
        </div>
      )}

      {data?.can_manage && editing && (
        <form className="research-consent__form" onSubmit={save}>
          <div className="research-consent__terms">
            <div>
              <h4>ผู้วิจัยจะได้</h4>
              <ul>{SHARED.map((item) => <li key={item}>{item}</li>)}</ul>
            </div>
            <div>
              <h4>ผู้วิจัยจะไม่ได้</h4>
              <ul>{NOT_SHARED.map((item) => <li key={item}>{item}</li>)}</ul>
            </div>
          </div>
          <ul className="research-consent__rules">
            <li>ผู้ดูแลระบบต้องอนุมัติงานวิจัยแต่ละเรื่องก่อน และผู้วิจัยใช้ได้เฉพาะเรื่องที่ขอไว้</li>
            <li>ในไฟล์ใช้รหัสแทนชื่อสวน แต่คนที่รู้จักสวนดีอาจยังเดาได้จากรูปแบบของข้อมูล</li>
            <li>หยุดให้ใช้เมื่อไรก็ได้และมีผลทันที แต่เรียกคืนไฟล์ที่ดาวน์โหลดไปแล้วไม่ได้</li>
            <li>คุณดูได้ที่หน้านี้ว่าใครใช้ข้อมูลของสวนไปทำเรื่องอะไร</li>
          </ul>
          <div className="form-field">
            <label htmlFor={`research-from-${farmId}`}>ให้ใช้ข้อมูลตั้งแต่วันที่</label>
            <input
              id={`research-from-${farmId}`}
              name="data_from"
              type="date"
              required
              min={data.earliest_date}
              defaultValue={consent?.data_from ?? data.earliest_date}
            />
            <span className="form-field__hint">ข้อมูลก่อนวันที่นี้จะไม่ถูกนำไปใช้</span>
          </div>
          <label className="research-check">
            <input name="include_province" type="checkbox" defaultChecked={consent?.include_province ?? false} />
            <span>บอกจังหวัดของสวนได้ เมื่อมีอย่างน้อย 3 สวนในจังหวัดเดียวกัน (ไม่เลือกก็ได้)</span>
          </label>
          <div className="registry-form__actions">
            <button className="button button--primary" type="submit" disabled={busy}>
              {busy ? <LoaderCircle className="is-spinning" aria-hidden="true" /> : <ShieldCheck aria-hidden="true" />}
              อนุญาตตามเงื่อนไขนี้
            </button>
            <button className="button button--secondary" type="button" onClick={() => setEditing(false)} disabled={busy}>ยกเลิก</button>
          </div>
        </form>
      )}

      {data && data.uses.length > 0 && (
        <div className="research-consent__uses">
          <h4>งานวิจัยที่ใช้ข้อมูลของสวนนี้ไปแล้ว</h4>
          <ul>
            {data.uses.map((use) => (
              <li key={`${use.title}-${use.last_downloaded_at}`}>
                <strong>{use.title}</strong>
                <span>{use.purpose}</span>
                <span>โดย {use.researcher_name} ดาวน์โหลดล่าสุด {formatMoment(use.last_downloaded_at)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
