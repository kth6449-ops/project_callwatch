// CallWatch API 호출과 응답 모양 (docs/COLLAB.md 3.3, 3.4)
const BASE = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export type ServiceStatus = "service" | "limited" | "pending" | "excluded";
export type VerdictStatus = "above" | "within" | "below" | "pending" | "reference";

export interface TickerInfo {
  ticker: string; exchange: string | null; cik: string; name: string;
  service_status: ServiceStatus; service_reason: string | null; guidance_grade: string | null; is_featured: boolean;
}
export interface Risk {
  risk_status: "graded" | "pending" | "not_covered"; risk_grade: "low" | "medium" | "high" | null;
  risk_reason: string | null; as_of: string | null; credibility: number | null; hit_rate: number | null;
  n_judged: number | null; style: string | null; risk_likelihood: number | null; risk_impact: number | null;
  counts: Record<string, number> | null;
}
export interface GuidanceHistory {
  guidance_id: number; announced_at: string; value_low: number | null; value_high: number | null;
  value_point: number | null; source_chunk_id: number | null; change: "first" | "maintain" | "up" | "down" | "changed";
}
export interface Verdict {
  status: VerdictStatus; surprise_pct: number | null; distance_grade: number | null; progress_pct: number | null;
  evidence_chunk_ids: number[]; judged_at: string | null; actual_value: number | null;
  actual_form: string | null; actual_filed_at: string | null;
}
export interface Guidance {
  guidance_id: number; metric: string; metric_label: string; direction: number; basis: string; segment: string | null;
  period_label: string; period_start: string | null; period_end: string | null; value_type: string;
  value_low: number | null; value_high: number | null; value_point: number | null; unit: string | null; quote: string;
  announced_at: string; source_accession: string; source_chunk_id: number | null; source_url: string | null;
  history: GuidanceHistory[]; verdict: Verdict;
}
export interface CompanyReport { company: TickerInfo; risk: Risk; guidance: Guidance[] }
export interface Holding { ticker: string; found: boolean; company: TickerInfo | null; risk: Risk }
export interface Portfolio { as_of: string | null; holdings: Holding[]; summary: Record<string, number> }
export interface ActualSeries {
  ticker: string; metric: string; metric_label: string; unit: string | null;
  points: { fiscal_year: number | null; fiscal_period: string | null; period_end: string; value: number; unit: string }[];
}
export interface Evidence {
  chunk_id?: number; ticker?: string | null; accession: string; form?: string; filed_at: string; section: string;
  url: string | null; text: string;
}
export interface AskSource extends Evidence { n: number; chunk_id: number; similarity: number }
export interface AskResponse { question: string; ticker: string; answer: string; sources: AskSource[]; cited: number[] }
export interface Status { status: string; as_of: string | null; last_collected_at: string | null }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function call<T>(path: string, init?: RequestInit, timeoutMs = 90_000): Promise<T> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch(BASE + path, { ...init, signal: ctl.signal });
    if (!res.ok) {
      let detail = `요청이 실패했습니다 (${res.status})`;
      try { const body = await res.json(); if (typeof body.detail === "string") detail = body.detail; } catch { /* 본문 없음 */ }
      throw new ApiError(res.status, detail);
    }
    return (await res.json()) as T;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    throw new ApiError(0, ctl.signal.aborted ? "서버 응답이 늦습니다. 잠시 뒤 다시 시도하세요." : "서버에 연결할 수 없습니다.");
  } finally {
    clearTimeout(timer);
  }
}

const post = (body: unknown): RequestInit =>
  ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

const companyCache = new Map<string, Promise<CompanyReport>>();

/** 발표용 고정 사용자. 포트폴리오는 사용자마다 서버(DB)에 따로 저장된다. */
export const USERS = [{ id: "user1", name: "유저 1" }, { id: "user2", name: "유저 2" }, { id: "user3", name: "유저 3" }] as const;
export const userName = (id: string | null) => USERS.find((u) => u.id === id)?.name ?? "";

export const api = {
  status: () => call<Status>("/status"),
  tickers: (q: string) => call<{ q: string; results: TickerInfo[] }>(`/tickers?q=${encodeURIComponent(q)}&limit=10`),
  /** 전 종목을 알파벳 순으로 한 쪽씩. start는 그 글자부터, after는 앞 쪽의 next. */
  tickersAll: (start: string, after: string) =>
    call<{ results: TickerInfo[]; next: string | null }>(`/tickers/all?start=${encodeURIComponent(start)}&after=${encodeURIComponent(after)}&limit=100`),
  portfolio: (tickers: string[]) => call<Portfolio>("/portfolio", post({ tickers })),
  /** 종목 리포트. 같은 종목을 여러 화면이 쓰므로 한 번 받은 결과를 세션 동안 재사용한다. 실패한 요청은 버린다. */
  company: (ticker: string) => {
    const key = ticker.toUpperCase();
    let hit = companyCache.get(key);
    if (!hit) {
      hit = call<CompanyReport>(`/companies/${encodeURIComponent(key)}`);
      companyCache.set(key, hit);
      hit.catch(() => companyCache.delete(key));
    }
    return hit;
  },
  userPortfolio: (userId: string) => call<Portfolio>(`/users/${encodeURIComponent(userId)}/portfolio`),
  saveUserPortfolio: (userId: string, tickers: string[]) =>
    call<Portfolio>(`/users/${encodeURIComponent(userId)}/portfolio`, { ...post({ tickers }), method: "PUT" }),
  actuals: (ticker: string, metric: string) =>
    call<ActualSeries>(`/companies/${encodeURIComponent(ticker)}/actuals?metric=${encodeURIComponent(metric)}&n=8`),
  evidence: (chunkId: number) => call<Evidence>(`/evidence/${chunkId}`),
  ask: (ticker: string, question: string) => call<AskResponse>("/ask", post({ question, ticker }), 120_000),
};
