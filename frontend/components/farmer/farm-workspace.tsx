"use client";

import {
  AlertCircle,
  Archive,
  CheckCircle2,
  ChevronRight,
  LandPlot,
  LoaderCircle,
  MapPinned,
  Pencil,
  Plus,
  RefreshCw,
  Sprout,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { farmToOpen, rememberFarm } from "@/lib/farms";
import { GROWTH_STAGES, type GrowthStage } from "@/lib/growth-stages";
import { everyText } from "@/lib/watering";
import { FarmMembershipPanel } from "@/components/farmer/farm-membership-panel";
import { emittersText, plotDetails, PlotFields, type Plot } from "@/components/farmer/plot-fields";
import { ResearchConsentPanel } from "@/components/farmer/research-consent-panel";
import { ThaiAddressFields } from "@/components/common/thai-address-fields";

type Farm = {
  id: string;
  tenant_id: string;
  name: string;
  simulated: boolean;
  timezone: string;
  province?: string | null;
  district?: string | null;
  subdistrict?: string | null;
  status: "ACTIVE" | "ARCHIVED";
  membership_role: "OWNER" | "MANAGER" | "MEMBER" | "TECHNICIAN";
};

type ViewState = "loading" | "ready" | "unauthorized" | "error";
// Where it is shown: above the page, above the farm, or at the plot it is about, which may be far below.
type Message = { at: "page" | "farm" | "new-plot" | (string & {}); text: string; failed?: boolean };
type SessionContext = { id: string; tenants: Array<{ id: string; name: string }> };

export function FarmWorkspace() {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [tenantId, setTenantId] = useState("");
  const [currentUserId, setCurrentUserId] = useState("");
  const [selectedFarmId, setSelectedFarmId] = useState("");
  // With the farm they belong to: the plots of another farm must never stand under this one's name.
  const [loadedPlots, setLoadedPlots] = useState<{ farmId: string; items: Plot[] } | null>(null);
  const [plotsFailedFor, setPlotsFailedFor] = useState("");
  const [plotsTry, setPlotsTry] = useState(0);
  const [state, setState] = useState<ViewState>("loading");
  const [showFarmForm, setShowFarmForm] = useState(false);
  const [showEditFarm, setShowEditFarm] = useState(false);
  const [showPlotForm, setShowPlotForm] = useState(false);
  const [editingPlot, setEditingPlot] = useState<Plot | null>(null);
  const [message, setMessage] = useState<Message | null>(null);

  const plots = loadedPlots?.farmId === selectedFarmId ? loadedPlots.items : null;
  // Only of the farm that was open when the request began.
  const changePlots = (farmId: string, change: (items: Plot[]) => Plot[]) =>
    setLoadedPlots((current) => current?.farmId === farmId ? { farmId, items: change(current.items) } : current);
  const failed = (at: Message["at"], reason: unknown, otherwise: string) =>
    setMessage({ at, text: reason instanceof ApiError ? reason.body.message : otherwise, failed: true });

  const loadFarms = useCallback(async () => {
    setState("loading");
    try {
      const [items, session] = await Promise.all([apiFetch<Farm[]>("/farms"), apiFetch<SessionContext>("/auth/session")]);
      setFarms(items);
      setTenantId(session.tenants[0]?.id ?? "");
      setCurrentUserId(session.id);
      setSelectedFarmId((current) => current && items.some((farm) => farm.id === current) ? current : farmToOpen(items));
      setState("ready");
    } catch (reason) {
      setState(reason instanceof ApiError && reason.status === 401 ? "unauthorized" : "error");
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([apiFetch<Farm[]>("/farms"), apiFetch<SessionContext>("/auth/session")])
      .then(([items, session]) => {
        if (cancelled) return;
        setFarms(items);
        setTenantId(session.tenants[0]?.id ?? "");
        setCurrentUserId(session.id);
        setSelectedFarmId(farmToOpen(items));
        setState("ready");
      })
      .catch((reason) => {
        if (!cancelled) setState(reason instanceof ApiError && reason.status === 401 ? "unauthorized" : "error");
      });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!selectedFarmId) return;
    let cancelled = false;
    apiFetch<Plot[]>(`/farms/${selectedFarmId}/plots`)
      .then((items) => {
        if (cancelled) return;
        setLoadedPlots({ farmId: selectedFarmId, items });
        setPlotsFailedFor("");
      })
      .catch(() => { if (!cancelled) setPlotsFailedFor(selectedFarmId); });
    return () => { cancelled = true; };
  }, [selectedFarmId, plotsTry]);

  async function createFarm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const firstTenant = tenantId || farms[0]?.tenant_id;
    if (!firstTenant) { setMessage({ at: "page", text: "บัญชีนี้ยังไม่ได้อยู่ในองค์กรใด จึงเพิ่มสวนไม่ได้", failed: true }); return; }
    setMessage(null);
    try {
      const farm = await apiFetch<Farm>("/farms", { method: "POST", body: JSON.stringify({
        tenant_id: firstTenant,
        name: form.get("name"),
        province: form.get("province") || null,
        district: form.get("district") || null,
        subdistrict: form.get("subdistrict") || null,
        timezone: "Asia/Bangkok",
      }) });
      setFarms((current) => [...current, farm]);
      setSelectedFarmId(farm.id);
      rememberFarm(farm.id);
      setShowFarmForm(false);
      setMessage({ at: "page", text: `เพิ่มสวน “${farm.name}” แล้ว` });
      formElement.reset();
    } catch (reason) { failed("page", reason, "เพิ่มสวนไม่สำเร็จ"); }
  }

  async function updateFarm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFarmId) return;
    const form = new FormData(event.currentTarget);
    setMessage(null);
    try {
      const updated = await apiFetch<Farm>(`/farms/${selectedFarmId}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: form.get("name"),
          province: form.get("province") || null,
          district: form.get("district") || null,
          subdistrict: form.get("subdistrict") || null,
        }),
      });
      setFarms((current) => current.map((f) => f.id === updated.id ? updated : f));
      setShowEditFarm(false);
      setMessage({ at: "farm", text: `บันทึกการแก้ไขสวน “${updated.name}” แล้ว` });
    } catch (reason) {
      failed("farm", reason, "แก้ไขข้อมูลสวนไม่สำเร็จ");
    }
  }

  async function archiveFarm(farm: Farm) {
    if (!window.confirm(`เลิกใช้สวน “${farm.name}” หรือไม่?\n\nสวนนี้จะหายไปจากทุกหน้าและหยุดแจ้งเตือน ข้อมูลเดิมยังเก็บไว้ ถ้าต้องการใช้อีก ให้แจ้งผู้ดูแลระบบเปิดให้`)) return;
    setMessage(null);
    try {
      await apiFetch(`/farms/${farm.id}`, { method: "DELETE" });
      setFarms((current) => current.filter((f) => f.id !== farm.id));
      const remaining = farms.filter((f) => f.id !== farm.id);
      setSelectedFarmId(remaining[0]?.id ?? "");
      setMessage({ at: "page", text: `เลิกใช้สวน “${farm.name}” แล้ว` });
    } catch (reason) {
      failed("farm", reason, "เลิกใช้สวนไม่สำเร็จ");
    }
  }

  async function createPlot(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const farmId = selectedFarmId;
    setMessage(null);
    try {
      const plot = await apiFetch<Plot>(`/farms/${farmId}/plots`, { method: "POST", body: JSON.stringify(plotDetails(form)) });
      changePlots(farmId, (current) => [...current, plot]);
      setShowPlotForm(false);
      setMessage({ at: plot.id, text: `เพิ่มแปลง “${plot.name}” แล้ว` });
      formElement.reset();
    } catch (reason) { failed("new-plot", reason, "เพิ่มแปลงไม่สำเร็จ"); }
  }

  async function updatePlot(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingPlot) return;
    const form = new FormData(event.currentTarget);
    const farmId = selectedFarmId;
    setMessage(null);
    try {
      const updated = await apiFetch<Plot>(`/plots/${editingPlot.id}`, {
        method: "PATCH",
        body: JSON.stringify(plotDetails(form)),
      });
      changePlots(farmId, (current) => current.map((p) => p.id === updated.id ? updated : p));
      // Another one may be open by now.
      setEditingPlot((open) => open?.id === updated.id ? null : open);
      setMessage({ at: updated.id, text: `บันทึกแปลง “${updated.name}” แล้ว` });
    } catch (reason) {
      failed(editingPlot.id, reason, "แก้ไขแปลงไม่สำเร็จ");
    }
  }

  async function archivePlot(plot: Plot) {
    if (!window.confirm(`เลิกใช้แปลง “${plot.name}” หรือไม่? ข้อมูลเดิมยังเก็บไว้`)) return;
    const farmId = selectedFarmId;
    // The plot is gone from the list afterwards, so its neighbour tells it: the top of the farm may be far above.
    const place = plots?.indexOf(plot) ?? -1;
    const neighbour = plots?.[place - 1] ?? plots?.[place + 1];
    setMessage(null);
    try {
      await apiFetch(`/plots/${plot.id}`, { method: "DELETE" });
      changePlots(farmId, (current) => current.filter((p) => p.id !== plot.id));
      setMessage({ at: neighbour?.id ?? "farm", text: `เลิกใช้แปลง “${plot.name}” แล้ว` });
    } catch (reason) {
      failed(plot.id, reason, "เลิกใช้แปลงไม่สำเร็จ");
    }
  }

  if (state === "loading") return <WorkspaceState icon={LoaderCircle} title="กำลังโหลดข้อมูลสวน" spinning />;
  if (state === "unauthorized") return <WorkspaceState icon={AlertCircle} title="กรุณาเข้าสู่ระบบ" detail="หน้านี้แสดงเฉพาะสวนที่บัญชีของคุณมีสิทธิ์ดู" action={<Link className="button button--primary" href="/login">เข้าสู่ระบบ</Link>} danger />;
  if (state === "error") return <WorkspaceState icon={AlertCircle} title="โหลดข้อมูลสวนไม่สำเร็จ" action={<button className="button button--secondary" onClick={loadFarms}><RefreshCw />ลองอีกครั้ง</button>} danger />;

  const selectedFarm = farms.find((farm) => farm.id === selectedFarmId);
  const canManageFarm = selectedFarm?.membership_role === "OWNER" || selectedFarm?.membership_role === "MANAGER";

  return (
    <>
      <div className="workspace-heading">
        <div>
          <p className="eyebrow">สวนของคุณ</p>
          <h1>สวนและแปลง</h1>
          <p>เพิ่มสวนและแบ่งแปลงให้ตรงกับพื้นที่จริงก่อนติดตั้งอุปกรณ์ เฉพาะสมาชิกของสวนเท่านั้นที่เห็นข้อมูล</p>
        </div>
        <div className="workspace-heading__actions">
          <button className="button button--primary" type="button" onClick={() => setShowFarmForm((value) => !value)}>
            <Plus />เพิ่มสวน
          </button>
        </div>
      </div>

      <Told message={message} at="page" />

      {showFarmForm && (
        <form className="registry-form" onSubmit={createFarm}>
          <div className="registry-form__heading">
            <div>
              <p className="eyebrow">สวนใหม่</p>
              <h2>เพิ่มสวน</h2>
            </div>
            <button className="text-action" type="button" onClick={() => setShowFarmForm(false)}>ยกเลิก</button>
          </div>
          <div className="registry-form__grid">
            <div className="form-field registry-form__wide"><label htmlFor="farm-name">ชื่อสวน</label><input id="farm-name" name="name" required minLength={2} /></div>
            <ThaiAddressFields idPrefix="new-farm" />
          </div>
          <button className="button button--primary" type="submit">บันทึกสวน</button>
        </form>
      )}

      {farms.length === 0 ? (
        <WorkspaceState icon={LandPlot} title="ยังไม่มีสวนในบัญชีนี้" detail="เพิ่มสวนแรก แล้วจึงแบ่งแปลงและเพิ่มอุปกรณ์" />
      ) : (
        <div className="registry-layout">
          <aside className="farm-selector" aria-label="เลือกสวน">
            <p className="registry-label">สวนทั้งหมด</p>
            {farms.map((farm) => (
              <button
                key={farm.id}
                type="button"
                className="farm-selector__item"
                aria-pressed={farm.id === selectedFarmId}
                onClick={() => {
                  setShowEditFarm(false);
                  setShowPlotForm(false);
                  setEditingPlot(null);
                  setMessage(null);
                  setSelectedFarmId(farm.id);
                  rememberFarm(farm.id);
                }}
              >
                <span>
                  <strong>{farm.name}</strong>
                  {farm.simulated && <em>ข้อมูลจำลอง</em>}
                  <small>{[farm.subdistrict, farm.district, farm.province].filter(Boolean).join(" · ") || "ยังไม่ระบุที่ตั้ง"}</small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </aside>

          <section className="registry-surface" aria-labelledby="selected-farm-title">
            <div className="registry-surface__header">
              <div>
                <p className="registry-kicker"><MapPinned />{selectedFarm?.membership_role === "OWNER" ? "เจ้าของสวน" : "สมาชิกสวน"}</p>
                <h2 id="selected-farm-title">{selectedFarm?.name}</h2>
                <p>{[selectedFarm?.subdistrict, selectedFarm?.district, selectedFarm?.province].filter(Boolean).join(", ") || "ยังไม่ระบุที่ตั้ง"} · {selectedFarm?.timezone} · {selectedFarm?.status === "ACTIVE" ? "ใช้งานอยู่" : "เลิกใช้แล้ว"}</p>
              </div>
              <div style={{ display: "flex", gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
                {canManageFarm && (
                  <>
                    <button
                      className="button button--secondary"
                      type="button"
                      onClick={() => setShowEditFarm((v) => !v)}
                      title="แก้ไขข้อมูลสวน"
                    >
                      <Pencil style={{ width: 16 }} />แก้ไขสวน
                    </button>
                    {selectedFarm?.membership_role === "OWNER" && (
                      <button
                        className="button button--danger"
                        type="button"
                        onClick={() => selectedFarm && archiveFarm(selectedFarm)}
                        title="เลิกใช้สวนนี้"
                      >
                        <Archive style={{ width: 16 }} />เลิกใช้สวน
                      </button>
                    )}
                    <button className="button button--primary" type="button" onClick={() => { setShowPlotForm((value) => !value); setEditingPlot(null); }}>
                      <Plus style={{ width: 16 }} />เพิ่มแปลง
                    </button>
                  </>
                )}
              </div>
            </div>

            <Told message={message} at="farm" />

            {showEditFarm && selectedFarm && canManageFarm && (
              <form className="registry-form registry-form--nested" onSubmit={updateFarm}>
                <div className="registry-form__heading">
                  <div>
                    <p className="eyebrow">{selectedFarm?.name}</p>
                    <h3>แก้ไขข้อมูลสวน</h3>
                  </div>
                  <button className="text-action" type="button" onClick={() => setShowEditFarm(false)}>ปิด</button>
                </div>
                <div className="registry-form__grid">
                  <div className="form-field registry-form__wide">
                    <label htmlFor="edit-farm-name">ชื่อสวน</label>
                    <input id="edit-farm-name" name="name" defaultValue={selectedFarm.name} required minLength={2} />
                  </div>
                  <ThaiAddressFields
                    key={`edit-${selectedFarm.id}-${selectedFarm.province}-${selectedFarm.district}`}
                    idPrefix="edit-farm"
                    defaultProvince={selectedFarm.province}
                    defaultDistrict={selectedFarm.district}
                    defaultSubdistrict={selectedFarm.subdistrict}
                  />
                </div>
                <div className="registry-form__actions">
                  <button className="button button--primary" type="submit">บันทึกการแก้ไข</button>
                  <button className="button button--secondary" type="button" onClick={() => setShowEditFarm(false)}>ยกเลิก</button>
                </div>
              </form>
            )}

            {showPlotForm && canManageFarm && (
              <form className="registry-form registry-form--nested" onSubmit={createPlot}>
                <div className="registry-form__heading">
                  <div>
                    <p className="eyebrow">แปลงใหม่</p>
                    <h3>เพิ่มแปลง</h3>
                  </div>
                  <button className="text-action" type="button" onClick={() => setShowPlotForm(false)}>ปิด</button>
                </div>
                <PlotFields id="plot" farmId={selectedFarmId} />
                <Told message={message} at="new-plot" />
                <div className="registry-form__actions">
                  <button className="button button--primary" type="submit">บันทึกแปลง</button>
                  <button className="button button--secondary" type="button" onClick={() => setShowPlotForm(false)}>ยกเลิก</button>
                </div>
              </form>
            )}

            {plots === null && plotsFailedFor === selectedFarmId ? (
              <div className="registry-empty" role="alert">
                <AlertCircle aria-hidden="true" /><h3>โหลดแปลงของสวนนี้ไม่สำเร็จ</h3><p>ตรวจสัญญาณอินเทอร์เน็ต แล้วลองอีกครั้ง</p>
                <button className="button button--secondary" type="button" onClick={() => { setPlotsFailedFor(""); setPlotsTry((count) => count + 1); }}><RefreshCw />ลองอีกครั้ง</button>
              </div>
            ) : plots === null ? (
              <div className="registry-empty"><LoaderCircle className="is-spinning" /><p>กำลังโหลดแปลง...</p></div>
            ) : plots.length === 0 ? (
              <div className="registry-empty"><Sprout /><h3>สวนนี้ยังไม่มีแปลง</h3><p>เพิ่มแปลงเพื่อระบุว่าอุปกรณ์แต่ละตัวติดตั้งอยู่ที่ไหน</p></div>
            ) : (
              <div className="plot-list" role="list">
                {plots.map((plot, index) => editingPlot?.id === plot.id && canManageFarm ? (
                  <article className="plot-row plot-row--open" key={plot.id} role="listitem">
                    <div className="plot-row__form">
                      <InView>
                        <form className="registry-form registry-form--nested" aria-label={`แก้ไขแปลง ${plot.name}`} onSubmit={updatePlot}>
                          <div className="registry-form__heading">
                            <div>
                              <p className="eyebrow">{selectedFarm?.name}</p>
                              <h3>แก้ไขแปลง “{plot.name}”</h3>
                            </div>
                            <button className="text-action" type="button" onClick={() => setEditingPlot(null)}>ปิด</button>
                          </div>
                          <PlotFields id="edit-plot" farmId={selectedFarmId} plot={plot} />
                          <Told message={message} at={plot.id} />
                          <div className="registry-form__actions">
                            <button className="button button--primary" type="submit">บันทึกการแก้ไข</button>
                            <button className="button button--secondary" type="button" onClick={() => setEditingPlot(null)}>ยกเลิก</button>
                          </div>
                        </form>
                      </InView>
                    </div>
                  </article>
                ) : (
                  <article className="plot-row" key={plot.id} role="listitem">
                    <span className="plot-row__index">{String(index + 1).padStart(2, "0")}</span>
                    <div>
                      <h3>{plot.name}</h3>
                      <p>{plot.crop_variety || "ยังไม่ระบุพันธุ์"}{plot.area_rai != null ? ` · ${plot.area_rai} ไร่` : ""}{plot.water_below_pct != null ? ` · ให้น้ำเมื่อความชื้นดินต่ำกว่า ${plot.water_below_pct}%` : ""}</p>
                      {plot.growth_stage && <p>{stageText(plot.growth_stage, plot.growth_stage_since)}</p>}
                      {wateringText(plot) && <p>{wateringText(plot)}</p>}
                      {plot.notes && <small>{plot.notes}</small>}
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                      <span className="registry-status registry-status--active">ใช้งานอยู่</span>
                      {canManageFarm && (
                        <>
                          <button
                            type="button"
                            className="button button--secondary"
                            style={{ minHeight: 38, padding: "4px 10px" }}
                            onClick={() => { setEditingPlot(plot); setShowPlotForm(false); setMessage(null); }}
                            title="แก้ไขแปลง"
                            aria-label={`แก้ไขแปลง ${plot.name}`}
                          >
                            <Pencil style={{ width: 14 }} />
                          </button>
                          <button
                            type="button"
                            className="button button--danger"
                            style={{ minHeight: 38, padding: "4px 10px" }}
                            onClick={() => archivePlot(plot)}
                            title="เลิกใช้แปลงนี้"
                            aria-label={`เลิกใช้แปลง ${plot.name}`}
                          >
                            <Trash2 style={{ width: 14 }} />
                          </button>
                        </>
                      )}
                    </div>
                    {message?.at === plot.id && (
                      <div className="plot-row__message"><InView key={message.text}><Told message={message} at={plot.id} /></InView></div>
                    )}
                  </article>
                ))}
              </div>
            )}
            {selectedFarm && currentUserId && (
              <FarmMembershipPanel key={selectedFarm.id} farmId={selectedFarm.id} actorRole={selectedFarm.membership_role} currentUserId={currentUserId} />
            )}
            {selectedFarm && <ResearchConsentPanel key={`research-${selectedFarm.id}`} farmId={selectedFarm.id} farmName={selectedFarm.name} />}
          </section>
        </div>
      )}
    </>
  );
}

function Told({ message, at }: { message: Message | null; at: Message["at"] }) {
  if (message?.at !== at) return null;
  return message.failed
    ? <div className="form-status form-status--danger" role="alert"><AlertCircle aria-hidden="true" /><div><strong>{message.text}</strong></div></div>
    : <div className="form-status form-status--success" role="status"><CheckCircle2 aria-hidden="true" /><div><strong>{message.text}</strong></div></div>;
}

/** Brings the plot with what has just opened onto the screen, and the keyboard with it. */
function InView({ children }: { children: React.ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Not smooth: the browser drops a smooth scroll when the page changes partway through it.
    const plot = box.current?.closest(".plot-row");
    if (!plot) return;
    const { top, bottom } = plot.getBoundingClientRect();
    if (top < 0 || bottom > window.innerHeight) plot.scrollIntoView({ block: bottom - top > window.innerHeight ? "start" : "nearest", behavior: "instant" });
    box.current?.focus({ preventScroll: true });
  }, []);
  return <div ref={box} tabIndex={-1} className="in-view">{children}</div>;
}

function stageText(stage: GrowthStage, since?: string | null): string {
  const day = since && new Date(since).toLocaleDateString("th-TH", { day: "numeric", month: "short", year: "2-digit" });
  return `ระยะของต้น: ${GROWTH_STAGES[stage]}${day ? ` (ตั้งไว้เมื่อ ${day})` : ""}`;
}

function wateringText(plot: Plot): string {
  return [
    plot.watering_minutes != null && `เปิดน้ำครั้งละ ${plot.watering_minutes} นาที`,
    plot.watering_every_days != null && `ให้น้ำ${everyText(plot.watering_every_days)}`,
    emittersText(plot),
  ].filter(Boolean).join(" · ");
}

function WorkspaceState({ icon: Icon, title, detail, action, danger = false, spinning = false }: { icon: typeof LandPlot; title: string; detail?: string; action?: React.ReactNode; danger?: boolean; spinning?: boolean }) {
  return <div className={`workspace-state${danger ? " workspace-state--danger" : ""}`}><Icon className={spinning ? "is-spinning" : undefined} aria-hidden="true" /><h2>{title}</h2>{detail && <p>{detail}</p>}{action}</div>;
}
