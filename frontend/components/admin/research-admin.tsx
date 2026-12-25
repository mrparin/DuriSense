"use client";

import { AlertCircle, AlertTriangle, Check, CheckCircle2, Inbox, LoaderCircle, RefreshCw, UserPlus, X } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { formatMoment } from "@/lib/thai-date";
import { DatasetFacts } from "@/components/research/dataset-facts";
import { type ResearchDataset, STATUS_LABELS, statusClass } from "@/components/research/research-labels";

type AdminDataset = ResearchDataset & { requested_by_name: string; requested_by_email: string };
type Overview = { consenting_farms: number; datasets: AdminDataset[] };
type Researcher = { id: string; email: string; full_name: string };
type ViewState = "loading" | "ready" | "unauthorized" | "error";

const load = () => Promise.all([apiFetch<Overview>("/admin/research"), apiFetch<Researcher[]>("/admin/research/researchers")]);
const failure = (reason: unknown): ViewState =>
  reason instanceof ApiError && (reason.status === 401 || reason.status === 403) ? "unauthorized" : "error";

export function ResearchAdmin() {
  const [overview, setOverview] = useState<Overview>({ consenting_farms: 0, datasets: [] });
  const [researchers, setResearchers] = useState<Researcher[]>([]);
  const [state, setState] = useState<ViewState>("loading");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const show = useCallback(([data, people]: [Overview, Researcher[]]) => {
    setOverview(data);
    setResearchers(people);
    setState("ready");
  }, []);

  useEffect(() => {
    let cancelled = false;
    load()
      .then((loaded) => { if (!cancelled) show(loaded); })
      .catch((reason) => { if (!cancelled) setState(failure(reason)); });
    return () => { cancelled = true; };
  }, [show]);

  const reload = () => load().then(show).catch((reason) => setState(failure(reason)));

  async function send(path: string, init: RequestInit, message: string): Promise<boolean> {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await apiFetch(path, init);
      setNotice(message);
      return true;
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "ทำรายการไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
      return false;
    } finally {
      setBusy(false);
      void reload();
    }
  }

  function approve(event: FormEvent<HTMLFormElement>, dataset: AdminDataset) {
    event.preventDefault();
    const days = Number(new FormData(event.currentTarget).get("access_days"));
    void send(
      `/admin/research/datasets/${dataset.id}/approve`,
      { method: "POST", body: JSON.stringify({ access_days: days }) },
      `อนุมัติ “${dataset.title}” แล้ว ดาวน์โหลดได้ ${days} วัน`,
    );
  }

  function close(dataset: AdminDataset, action: "reject" | "revoke") {
    const question = action === "reject" ? `เหตุผลที่ไม่อนุมัติ “${dataset.title}” (ผู้วิจัยจะเห็นข้อความนี้)` : `เหตุผลที่ยกเลิกสิทธิ์ “${dataset.title}” (ผู้วิจัยจะเห็นข้อความนี้)`;
    const reason = window.prompt(question)?.trim();
    if (reason === undefined) return;
    if (reason.length < 3) { setError("กรุณาบอกเหตุผลด้วย"); return; }
    void send(
      `/admin/research/datasets/${dataset.id}/${action}`,
      { method: "POST", body: JSON.stringify({ reason }) },
      action === "reject" ? `ไม่อนุมัติ “${dataset.title}” แล้ว` : `ยกเลิกสิทธิ์ “${dataset.title}” แล้ว`,
    );
  }

  async function addResearcher(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const email = new FormData(form).get("email");
    if (await send("/admin/research/researchers", { method: "POST", body: JSON.stringify({ email }) }, `เพิ่ม ${email} เป็นผู้วิจัยแล้ว`)) form.reset();
  }

  function removeResearcher(person: Researcher) {
    if (!window.confirm(`นำสิทธิ์ผู้วิจัยของ ${person.full_name} ออกใช่ไหม จะดาวน์โหลดข้อมูลไม่ได้ทันที`)) return;
    void send(`/admin/research/researchers/${person.id}`, { method: "DELETE" }, `นำสิทธิ์ผู้วิจัยของ ${person.full_name} ออกแล้ว`);
  }

  if (state === "loading") return <div className="admin-state" role="status"><LoaderCircle className="is-spinning" /><h2>กำลังโหลดข้อมูล</h2></div>;
  if (state === "unauthorized") return <div className="admin-state admin-state--danger"><AlertCircle /><h2>หน้านี้ดูได้เฉพาะผู้ดูแลระบบ</h2><p>กรุณาเข้าสู่ระบบด้วยบัญชีผู้ดูแลระบบ</p></div>;
  if (state === "error") return <div className="admin-state admin-state--danger"><AlertCircle /><h2>โหลดข้อมูลไม่สำเร็จ</h2><button className="button button--secondary" type="button" onClick={reload}><RefreshCw />ลองอีกครั้ง</button></div>;

  return (
    <>
      <div className="admin-title-row">
        <div>
          <p className="eyebrow">ผู้ดูแลระบบ</p>
          <h1>ข้อมูลเพื่องานวิจัย</h1>
          <p>ตรวจคำขอใช้ข้อมูล และกำหนดว่าใครเป็นผู้วิจัย ตอนนี้มี {overview.consenting_farms} สวนที่เจ้าของอนุญาตให้ใช้ข้อมูล</p>
        </div>
        <button className="admin-icon-button admin-icon-button--light" type="button" onClick={reload} title="โหลดข้อมูลใหม่" aria-label="โหลดข้อมูลใหม่"><RefreshCw /></button>
      </div>
      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><strong>{notice}</strong></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}

      {overview.datasets.length === 0 ? (
        <div className="admin-state"><Inbox /><h2>ยังไม่มีคำขอใช้ข้อมูล</h2><p>เพิ่มผู้วิจัยด้านล่างก่อน แล้วผู้วิจัยจึงส่งคำขอได้</p></div>
      ) : (
        <div className="research-list">
          {overview.datasets.map((dataset) => (
            <article className="research-card" key={dataset.id}>
              <header>
                <h2>{dataset.title}</h2>
                <span className={statusClass(dataset.status)}>{STATUS_LABELS[dataset.status]}</span>
              </header>
              <p>{dataset.requested_by_name} ({dataset.requested_by_email}) ขอเมื่อ {formatMoment(dataset.created_at)}</p>
              <p>{dataset.purpose}</p>
              <DatasetFacts dataset={dataset} />
              {dataset.small_group && (dataset.status === "PENDING" || dataset.status === "APPROVED") && (
                <p className="research-card__warning">
                  <AlertTriangle aria-hidden="true" />
                  <span>{dataset.farm_count === 0 ? "ยังไม่มีสวนที่อนุญาตในช่วงเวลานี้ จึงยังไม่มีข้อมูลให้ดาวน์โหลด" : `มีเพียง ${dataset.farm_count} สวน คนที่รู้จักสวนเหล่านี้อาจเดาได้ว่าเป็นข้อมูลของใคร`}</span>
                </p>
              )}
              {dataset.decision_note && <p className="research-card__note"><strong>เหตุผล:</strong> {dataset.decision_note}</p>}
              {dataset.status === "APPROVED" && dataset.access_until && <p>ดาวน์โหลดได้ถึง {formatMoment(dataset.access_until)}</p>}
              {dataset.last_downloaded_at && <p>ดาวน์โหลดแล้ว {dataset.download_count} ครั้ง ล่าสุด {formatMoment(dataset.last_downloaded_at)}</p>}
              {dataset.status === "PENDING" && (
                <form className="research-decision" onSubmit={(event) => approve(event, dataset)}>
                  <label>
                    ให้ดาวน์โหลดได้
                    <select name="access_days" defaultValue="90">
                      <option value="30">30 วัน</option>
                      <option value="90">90 วัน</option>
                      <option value="180">180 วัน</option>
                      <option value="365">1 ปี</option>
                    </select>
                  </label>
                  <button className="button button--primary" type="submit" disabled={busy}><Check aria-hidden="true" />อนุมัติ</button>
                  <button className="button button--danger" type="button" disabled={busy} onClick={() => close(dataset, "reject")}><X aria-hidden="true" />ไม่อนุมัติ</button>
                </form>
              )}
              {dataset.status === "APPROVED" && (
                <div className="registry-form__actions"><button className="button button--danger" type="button" disabled={busy} onClick={() => close(dataset, "revoke")}>ยกเลิกสิทธิ์</button></div>
              )}
            </article>
          ))}
        </div>
      )}

      <section className="research-people" aria-labelledby="research-people-title">
        <h2 id="research-people-title">ผู้วิจัย</h2>
        <p>ผู้วิจัยขอใช้ข้อมูลได้ แต่ไม่เห็นชื่อสวนหรือข้อมูลของสมาชิก บัญชีต้องสมัครและเปิดใช้งานแล้ว</p>
        <form className="membership-invite" onSubmit={addResearcher}>
          <div className="form-field">
            <label htmlFor="researcher-email">อีเมลของผู้วิจัย</label>
            <input id="researcher-email" name="email" type="email" required placeholder="name@example.com" />
          </div>
          <button className="button button--primary" type="submit" disabled={busy}><UserPlus aria-hidden="true" />เพิ่มผู้วิจัย</button>
        </form>
        {researchers.length === 0 ? <p>ยังไม่มีผู้วิจัย</p> : (
          <ul className="research-people__list">
            {researchers.map((person) => (
              <li key={person.id}>
                <div><strong>{person.full_name}</strong><span>{person.email}</span></div>
                <button className="button button--danger" type="button" disabled={busy} onClick={() => removeResearcher(person)}>นำสิทธิ์ออก</button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
