"use client";

import { AlertCircle, Inbox, LoaderCircle, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";

const PAGE_SIZE = 50;

type Filters = Record<string, string>;
type Page<T> = { items: T[]; has_more: boolean };
type Loaded<T> = { asked: string; items: T[]; hasMore: boolean; problem: "" | "unauthorized" | "error" };

export function isRefused(reason: unknown): boolean {
  return reason instanceof ApiError && (reason.status === 401 || reason.status === 403);
}

export function errorOf(reason: unknown): string {
  return reason instanceof ApiError ? reason.message : "ทำรายการไม่สำเร็จ กรุณาลองใหม่อีกครั้ง";
}

/** A list of the administrator, read in parts. Empty filters are left out of the request. */
export function useAdminList<T extends { id: string }>(path: string, filters: Filters) {
  const [round, setRound] = useState(0);
  const [loaded, setLoaded] = useState<Loaded<T>>({ asked: "", items: [], hasMore: false, problem: "" });
  const [loadingMore, setLoadingMore] = useState(false);
  const query = new URLSearchParams({ ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value)), limit: String(PAGE_SIZE) }).toString();
  const asked = `${path}?${query}`;
  const key = `${asked}#${round}`;

  useEffect(() => {
    let cancelled = false;
    apiFetch<Page<T>>(asked)
      .then((page) => { if (!cancelled) setLoaded({ asked: key, items: page.items, hasMore: page.has_more, problem: "" }); })
      .catch((reason) => { if (!cancelled) setLoaded({ asked: key, items: [], hasMore: false, problem: isRefused(reason) ? "unauthorized" : "error" }); });
    return () => { cancelled = true; };
  }, [asked, key]);

  async function loadMore() {
    setLoadingMore(true);
    try {
      const page = await apiFetch<Page<T>>(`${asked}&offset=${loaded.items.length}`);
      setLoaded((current) => {
        if (current.asked !== key) return current; // the filters changed in the meantime
        const known = new Set(current.items.map((item) => item.id));
        return { ...current, items: [...current.items, ...page.items.filter((item) => !known.has(item.id))], hasMore: page.has_more };
      });
    } catch (reason) {
      setLoaded((current) => current.asked === key ? { ...current, problem: isRefused(reason) ? "unauthorized" : "error" } : current);
    } finally {
      setLoadingMore(false);
    }
  }

  return {
    items: loaded.items,
    hasMore: loaded.hasMore,
    problem: loaded.asked === key ? loaded.problem : "",
    loading: loaded.asked !== key,
    loadingMore,
    loadMore,
    reload: () => setRound((value) => value + 1),
  };
}

type List = Omit<ReturnType<typeof useAdminList>, "items"> & { items: unknown[] };

/** What stands around the rows: waiting, a problem, nothing found, and the button for more. */
export function AdminListFrame({ list, empty, children }: { list: List; empty: string; children: React.ReactNode }) {
  if (list.problem === "unauthorized") return <div className="admin-state admin-state--danger"><AlertCircle aria-hidden="true" /><h2>หน้านี้ดูได้เฉพาะผู้ดูแลระบบ</h2><p>กรุณาเข้าสู่ระบบด้วยบัญชีผู้ดูแลระบบ</p></div>;
  if (list.problem === "error") return <div className="admin-state admin-state--danger"><AlertCircle aria-hidden="true" /><h2>โหลดข้อมูลไม่สำเร็จ</h2><button className="button button--secondary" type="button" onClick={list.reload}><RefreshCw aria-hidden="true" />ลองอีกครั้ง</button></div>;
  if (list.loading && list.items.length === 0) return <div className="admin-state" role="status"><LoaderCircle className="is-spinning" aria-hidden="true" /><h2>กำลังโหลดข้อมูล</h2></div>;
  if (list.items.length === 0) return <div className="admin-state"><Inbox aria-hidden="true" /><h2>{empty}</h2></div>;
  return (
    <div className={list.loading ? "admin-list admin-list--loading" : "admin-list"} aria-busy={list.loading}>
      <div role="list">{children}</div>
      {list.hasMore && (
        <button className="button button--secondary admin-list__more" type="button" onClick={list.loadMore} disabled={list.loadingMore || list.loading}>
          {list.loadingMore ? "กำลังโหลด..." : "ดูเพิ่ม"}
        </button>
      )}
    </div>
  );
}

/** Search text is used after Enter or the button, so the server is not asked at every letter. */
export function AdminSearch({ label, placeholder, onSearch }: { label: string; placeholder: string; onSearch: (text: string) => void }) {
  return (
    <form
      className="admin-search"
      role="search"
      onSubmit={(event) => { event.preventDefault(); onSearch(String(new FormData(event.currentTarget).get("search") ?? "").trim()); }}
    >
      <input name="search" type="search" aria-label={label} placeholder={placeholder} maxLength={200} onChange={(event) => { if (!event.target.value) onSearch(""); }} />
      <button className="button button--secondary" type="submit">ค้นหา</button>
    </form>
  );
}

/** Asks why. Null when the person changed their mind; the server wants at least three letters. */
export function askReason(question: string): string | null {
  const reason = window.prompt(`${question} (อย่างน้อย 3 ตัวอักษร)`)?.trim();
  return reason && reason.length >= 3 ? reason : null;
}
