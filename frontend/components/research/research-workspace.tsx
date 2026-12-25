"use client";

import { AlertCircle, CheckCircle2, Download, FlaskConical, LoaderCircle, Plus, RefreshCw, Send } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, apiDownload, apiFetch } from "@/lib/api";
import { formatDay, formatMoment } from "@/lib/thai-date";
import { DatasetFacts } from "./dataset-facts";
import { INTERVAL_LABELS, type ResearchDataset, STATUS_LABELS, statusClass } from "./research-labels";

type Options = {
  terms_version: string;
  earliest_date: string;
  metrics: { key: string; label: string; unit: string }[];
  intervals: string[];
};
type ViewState = "loading" | "ready" | "unauthorized" | "error";

const load = () => Promise.all([apiFetch<Options>("/research/options"), apiFetch<ResearchDataset[]>("/research/datasets")]);
const failure = (reason: unknown): ViewState =>
  reason instanceof ApiError && (reason.status === 401 || reason.status === 403) ? "unauthorized" : "error";

/** Today in Thailand, in the form a date input needs. */
const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Bangkok" });

function RequestForm({ options, onDone, onCancel }: { options: Options; onDone: (item: ResearchDataset) => void; onCancel: () => void }) {
  const [metrics, setMetrics] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const [start, end] = [String(form.get("start_date")), String(form.get("end_date"))];
    const days = (Date.parse(end) - Date.parse(start)) / 86_400_000 + 1;
    if (metrics.length === 0) return setError("กรุณาเลือกข้อมูลที่ต้องการอย่างน้อยหนึ่งอย่าง");
    if (days < 1) return setError("วันสุดท้ายต้องไม่มาก่อนวันแรก");
    if (days > 366) return setError("ขอข้อมูลได้ไม่เกิน 366 วันต่อหนึ่งคำขอ");
    setBusy(true);
    setError("");
    try {
      onDone(await apiFetch<ResearchDataset>("/research/datasets", {
        method: "POST",
        body: JSON.stringify({
          title: form.get("title"),
          purpose: form.get("purpose"),
          metric_keys: metrics,
          interval_bucket: form.get("interval_bucket"),
          start_date: start,
          end_date: end,
          terms_version: options.terms_version,
          accept_terms: form.get("accept_terms") === "on",
        }),
      }));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "ส่งคำขอไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
      setBusy(false);
    }
  }

  return (
    <form className="registry-form" onSubmit={submit}>
      <div className="registry-form__heading"><h2>ขอใช้ข้อมูล</h2></div>
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}
      <div className="research-form">
        <div className="form-field">
          <label htmlFor="research-title">ชื่องานวิจัย</label>
          <input id="research-title" name="title" required minLength={3} maxLength={200} />
        </div>
        <div className="form-field">
          <label htmlFor="research-purpose">จะนำข้อมูลไปใช้ทำอะไร</label>
          <textarea id="research-purpose" name="purpose" required minLength={20} maxLength={2000} rows={4} />
          <span className="form-field__hint">เจ้าของสวนที่ให้ข้อมูลจะเห็นชื่อของคุณ ชื่องานวิจัย และข้อความนี้</span>
        </div>
        <fieldset className="research-metrics">
          <legend>ข้อมูลที่ต้องการ (เลือกเท่าที่จำเป็น)</legend>
          {options.metrics.map((metric) => (
            <label className="research-check" key={metric.key}>
              <input
                type="checkbox"
                checked={metrics.includes(metric.key)}
                onChange={(event) => setMetrics((current) => event.target.checked ? [...current, metric.key] : current.filter((key) => key !== metric.key))}
              />
              <span>{metric.label}</span>
            </label>
          ))}
        </fieldset>
        <div className="registry-form__grid">
          <div className="form-field">
            <label htmlFor="research-start">ตั้งแต่วันที่</label>
            <input id="research-start" name="start_date" type="date" required min={options.earliest_date} defaultValue={options.earliest_date} />
            <span className="form-field__hint">ข้อมูลก่อน {formatDay(options.earliest_date)} ใช้ในงานวิจัยไม่ได้</span>
          </div>
          <div className="form-field">
            <label htmlFor="research-end">ถึงวันที่</label>
            <input id="research-end" name="end_date" type="date" required min={options.earliest_date} defaultValue={today() > options.earliest_date ? today() : options.earliest_date} />
            <span className="form-field__hint">เลือกวันในอนาคตได้ หากต้องการเก็บข้อมูลต่อ</span>
          </div>
          <div className="form-field">
            <label htmlFor="research-interval">ความละเอียด</label>
            <select id="research-interval" name="interval_bucket" defaultValue="1h">
              {options.intervals.map((interval) => <option key={interval} value={interval}>{INTERVAL_LABELS[interval] ?? interval}</option>)}
            </select>
          </div>
        </div>
        <label className="research-check research-check--terms">
          <input name="accept_terms" type="checkbox" required />
          <span>ฉันจะใช้ข้อมูลเฉพาะเรื่องที่ขอไว้ ไม่พยายามสืบว่าเป็นสวนของใคร ไม่ส่งไฟล์ต่อให้ผู้อื่น และลบไฟล์เมื่อหมดสิทธิ์ใช้</span>
        </label>
      </div>
      <div className="registry-form__actions">
        <button className="button button--primary" type="submit" disabled={busy}>
          {busy ? <LoaderCircle className="is-spinning" aria-hidden="true" /> : <Send aria-hidden="true" />}ส่งคำขอ
        </button>
        <button className="button button--secondary" type="button" onClick={onCancel} disabled={busy}>ยกเลิก</button>
      </div>
    </form>
  );
}

export function ResearchWorkspace() {
  const [options, setOptions] = useState<Options | null>(null);
  const [datasets, setDatasets] = useState<ResearchDataset[]>([]);
  const [state, setState] = useState<ViewState>("loading");
  const [asking, setAsking] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const show = useCallback(([loadedOptions, items]: [Options, ResearchDataset[]]) => {
    setOptions(loadedOptions);
    setDatasets(items);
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

  async function run(dataset: ResearchDataset, action: () => Promise<string>) {
    setBusyId(dataset.id);
    setNotice("");
    setError("");
    try {
      setNotice(await action());
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "ทำรายการไม่สำเร็จ กรุณาลองใหม่อีกครั้ง");
    } finally {
      setBusyId("");
      void reload();
    }
  }

  const download = (dataset: ResearchDataset, format: "XLSX" | "CSV") => run(dataset, async () => {
    const name = await apiDownload(`/research/datasets/${dataset.id}/download?file_format=${format}`, `durisense-research.${format === "XLSX" ? "xlsx" : "zip"}`);
    return `ดาวน์โหลดแล้ว: ${name}`;
  });

  const cancel = (dataset: ResearchDataset) => {
    if (!window.confirm(`ยกเลิกคำขอ “${dataset.title}” ใช่ไหม`)) return;
    void run(dataset, async () => {
      await apiFetch(`/research/datasets/${dataset.id}`, { method: "DELETE" });
      return `ยกเลิกคำขอ “${dataset.title}” แล้ว`;
    });
  };

  if (state === "loading") return <div className="admin-state" role="status"><LoaderCircle className="is-spinning" /><h2>กำลังโหลดข้อมูล</h2></div>;
  if (state === "unauthorized") return <div className="admin-state admin-state--danger"><AlertCircle /><h2>หน้านี้ใช้ได้เฉพาะผู้วิจัย</h2><p>หากต้องการใช้ข้อมูลเพื่องานวิจัย กรุณาติดต่อผู้ดูแลระบบให้เพิ่มสิทธิ์ผู้วิจัย</p></div>;
  if (state === "error" || !options) return <div className="admin-state admin-state--danger"><AlertCircle /><h2>โหลดข้อมูลไม่สำเร็จ</h2><button className="button button--secondary" type="button" onClick={reload}><RefreshCw />ลองอีกครั้ง</button></div>;

  return (
    <>
      <div className="admin-title-row">
        <div>
          <p className="eyebrow">งานวิจัย</p>
          <h1>ข้อมูลเพื่องานวิจัย</h1>
          <p>ขอใช้ข้อมูลจากสวนที่เจ้าของอนุญาต เมื่อผู้ดูแลระบบอนุมัติแล้วจึงดาวน์โหลดได้ ในไฟล์ใช้รหัสแทนชื่อสวนและอุปกรณ์</p>
        </div>
        {!asking && <button className="button button--primary" type="button" onClick={() => { setNotice(""); setError(""); setAsking(true); }}><Plus aria-hidden="true" />ขอใช้ข้อมูล</button>}
      </div>
      {notice && <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><strong>{notice}</strong></div>}
      {error && <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><strong>{error}</strong></div>}

      {asking && (
        <RequestForm
          options={options}
          onCancel={() => setAsking(false)}
          onDone={(item) => {
            setDatasets((current) => [item, ...current]);
            setAsking(false);
            setNotice("ส่งคำขอแล้ว รอผู้ดูแลระบบอนุมัติ");
          }}
        />
      )}

      {datasets.length === 0 && !asking && (
        <div className="admin-state"><FlaskConical /><h2>ยังไม่มีคำขอ</h2><p>กด “ขอใช้ข้อมูล” เพื่อบอกว่าต้องการข้อมูลอะไรและจะใช้ทำอะไร</p></div>
      )}
      <div className="research-list">
        {datasets.map((dataset) => (
          <article className="research-card" key={dataset.id}>
            <header>
              <h2>{dataset.title}</h2>
              <span className={statusClass(dataset.status)}>{STATUS_LABELS[dataset.status]}</span>
            </header>
            <p>{dataset.purpose}</p>
            <DatasetFacts dataset={dataset} />
            {dataset.decision_note && <p className="research-card__note"><strong>ข้อความจากผู้ดูแลระบบ:</strong> {dataset.decision_note}</p>}
            {dataset.status === "APPROVED" && dataset.access_until && <p>ดาวน์โหลดได้ถึง {formatMoment(dataset.access_until)}</p>}
            {dataset.last_downloaded_at && <p>ดาวน์โหลดแล้ว {dataset.download_count} ครั้ง ล่าสุด {formatMoment(dataset.last_downloaded_at)}</p>}
            <div className="registry-form__actions">
              {dataset.status === "APPROVED" && (["XLSX", "CSV"] as const).map((format) => (
                <button key={format} className="button button--secondary" type="button" disabled={busyId === dataset.id} onClick={() => void download(dataset, format)}>
                  {busyId === dataset.id ? <LoaderCircle className="is-spinning" aria-hidden="true" /> : <Download aria-hidden="true" />}
                  {format === "XLSX" ? "ไฟล์ Excel" : "ไฟล์ CSV (ZIP)"}
                </button>
              ))}
              {dataset.status === "PENDING" && <button className="button button--danger" type="button" disabled={busyId === dataset.id} onClick={() => cancel(dataset)}>ยกเลิกคำขอ</button>}
            </div>
          </article>
        ))}
      </div>
    </>
  );
}
