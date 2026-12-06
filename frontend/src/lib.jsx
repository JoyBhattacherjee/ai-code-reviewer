import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";

// ---------- routing (tiny hash router) ----------
const currentPath = () => window.location.hash.replace(/^#/, "") || "/";
export const navigate = (to) => {
  window.location.hash = to;
};
export function useHashRoute() {
  const [path, setPath] = useState(currentPath);
  useEffect(() => {
    const on = () => {
      setPath(currentPath());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return path;
}

// ---------- toasts ----------
const toastBus = new EventTarget();
export const toast = (message, kind = "info") =>
  toastBus.dispatchEvent(new CustomEvent("toast", { detail: { message, kind, id: Math.random() } }));
export function useToasts() {
  const [items, setItems] = useState([]);
  useEffect(() => {
    const on = (e) => {
      setItems((cur) => [...cur, e.detail]);
      setTimeout(() => setItems((cur) => cur.filter((t) => t.id !== e.detail.id)), 4200);
    };
    toastBus.addEventListener("toast", on);
    return () => toastBus.removeEventListener("toast", on);
  }, []);
  return items;
}

// ---------- data hooks ----------
export function useFetch(fn, deps = [], { interval } = {}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      setData(await fnRef.current());
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    if (!interval) return undefined;
    const t = setInterval(() => load(true), interval);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, interval, ...deps]);

  return { data, error, loading, reload: load, setData };
}

export function useReview(id) {
  const [review, setReview] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let stopped = false;
    let timer;
    setReview(null);
    setError(null);
    const tick = async () => {
      try {
        const r = await api.getReview(id);
        if (stopped) return;
        setReview(r);
        if (r.status === "queued" || r.status === "running") timer = setTimeout(tick, 1200);
      } catch (e) {
        if (!stopped) setError(e.message);
      }
    };
    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id]);
  return { review, setReview, error };
}

// ---------- formatting & metadata ----------
export function timeAgo(iso) {
  if (!iso) return "";
  const s = Math.round((new Date(iso).getTime() - Date.now()) / 1000);
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  const steps = [["day", 86400], ["hour", 3600], ["minute", 60]];
  for (const [unit, secs] of steps) if (Math.abs(s) >= secs) return rtf.format(Math.round(s / secs), unit);
  return "just now";
}

export function duration(a, b) {
  if (!a || !b) return null;
  const s = Math.max(0, Math.round((new Date(b) - new Date(a)) / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

export const SEVERITIES = ["critical", "high", "medium", "low", "info"];

export const VERDICTS = {
  approve: { label: "Approve", tone: "good" },
  comment: { label: "Comment", tone: "warn" },
  request_changes: { label: "Changes requested", tone: "bad" },
};

export const STATUSES = {
  queued: { label: "Queued", tone: "muted" },
  running: { label: "Reviewing", tone: "info" },
  completed: { label: "Completed", tone: "good" },
  failed: { label: "Failed", tone: "bad" },
};
