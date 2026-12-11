import { useEffect, useState } from "react";

export interface Async<T> { data: T | null; error: string | null; loading: boolean; reload: () => void }

/** key가 바뀔 때마다 다시 불러온다. key가 null이면 부르지 않는다. */
export function useAsync<T>(key: string | null, fn: () => Promise<T>): Async<T> {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>(
    { data: null, error: null, loading: key != null });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (key == null) { setState({ data: null, error: null, loading: false }); return; }
    let alive = true;
    setState((s) => ({ ...s, error: null, loading: true }));
    fn().then((data) => { if (alive) setState({ data, error: null, loading: false }); })
      .catch((e: unknown) => { if (alive) setState({ data: null, error: e instanceof Error ? e.message : String(e), loading: false }); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}

const mem: Record<string, unknown> = {};
/** 브라우저 저장소. 막혀 있으면(사생활 보호 모드 등) 메모리에만 둔다. */
export const store = {
  get<T>(k: string, d: T): T {
    try { const v = localStorage.getItem(k); return v == null ? (k in mem ? (mem[k] as T) : d) : (JSON.parse(v) as T); }
    catch { return k in mem ? (mem[k] as T) : d; }
  },
  set(k: string, v: unknown) { mem[k] = v; try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 메모리만 */ } },
};

export function useHash(): string {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => { setHash(window.location.hash || "#/"); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}
export const go = (h: string) => { window.location.hash = h; };
