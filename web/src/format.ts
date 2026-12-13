// 화면 표기와 문구 규칙 (화면설계서 BSL-CW-UI-001 03장, 09장)
import type { Guidance, Risk, ServiceStatus, VerdictStatus } from "./api";

export type Tone = "ok" | "warn" | "bad" | "hold";
export const SERVICE: Record<ServiceStatus, [string, Tone]> = {
  service: ["서비스", "ok"], limited: ["제한 서비스", "warn"], pending: ["분석 전", "hold"], excluded: ["서비스 외", "bad"],
};
export const VERDICT: Record<VerdictStatus, [string, Tone]> = {
  above: ["상회", "ok"], within: ["부합", "ok"], below: ["하회", "bad"], pending: ["대기", "hold"], reference: ["참고", "hold"],
};
export const GRADE: Record<string, [string, Tone]> = { low: ["낮음", "ok"], medium: ["보통", "warn"], high: ["높음", "bad"] };
export const STYLE: Record<string, string> = { accurate: "정확", conservative: "보수적", aggressive: "공격적", mixed: "혼재" };
export const DISTANCE: Record<number, string> = { 1: "큰 하회", 2: "근접 하회", 3: "부합", 4: "근접 상회", 5: "큰 상회" };
export const BASIS: Record<string, string> = { gaap: "GAAP", non_gaap: "비GAAP", unknown: "기준 미표기" };
export const CHANGE: Record<string, string> = { first: "최초", maintain: "유지", up: "상향", down: "하향", changed: "범위 변경" };
export const SECTION: Record<string, string> = {
  outlook: "전망", results: "실적", quote: "경영진 발언", mdna: "경영진 분석", business: "사업", other: "기타",
};

export function riskLabel(r: Risk): [string, Tone] {
  if (r.risk_status === "graded" && r.risk_grade) return GRADE[r.risk_grade] ?? [r.risk_grade, "hold"];
  return r.risk_status === "pending" ? ["판정 대기", "hold"] : ["서비스 외", "hold"];
}

const isPct = (g: Pick<Guidance, "unit" | "value_type">) => g.unit === "%" || g.value_type === "growth";

export function money(v: number): string {
  const a = Math.abs(v);
  if (a >= 1e9) return `$${(v / 1e9).toFixed(1)}B`;
  if (a >= 1e6) return `$${(v / 1e6).toFixed(0)}M`;
  return `$${v.toFixed(2)}`;
}

export function fmt(v: number | null | undefined, g: Pick<Guidance, "unit" | "value_type">): string {
  if (v == null) return "—";
  if (isPct(g)) return `${v.toFixed(1)}%`;
  if (g.unit && g.unit.toLowerCase().includes("share")) return `$${v.toFixed(2)}`;
  return money(v);
}

type Val = Pick<Guidance, "unit" | "value_type" | "value_low" | "value_high" | "value_point">;

export function rangeText(g: Val): string {
  const { value_low: lo, value_high: hi, value_point: pt } = g;
  if (lo != null && hi != null) return lo === hi ? fmt(lo, g) : `${fmt(lo, g)} ~ ${fmt(hi, g)}`;
  if (pt != null) return fmt(pt, g);
  if (lo != null) return `${fmt(lo, g)} 이상`;
  if (hi != null) return `${fmt(hi, g)} 이하`;
  return "—";
}

/** "$108.0B ± 2%"처럼 원문 표현에 가깝게. ±가 아니면 범위 그대로. */
export function guidanceText(g: Val): string {
  const { value_low: lo, value_high: hi, value_point: pt } = g;
  if (g.value_type === "plus_minus" && pt != null && hi != null && lo != null && !isPct(g) && pt !== 0) {
    const pct = ((hi - pt) / Math.abs(pt)) * 100;
    return `${fmt(pt, g)} ± ${Number(pct.toFixed(1))}%`;
  }
  return rangeText(g);
}

export function surpriseText(g: Guidance): string {
  const s = g.verdict.surprise_pct;
  if (s == null) return "—";
  return `${s > 0 ? "+" : ""}${s.toFixed(2)}${g.value_type === "growth" ? "%p" : "%"}`;
}

export const pct1 = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);
export const hitCount = (r: Risk) => Math.round((r.hit_rate ?? 0) * (r.n_judged ?? 0));

/** 좋은 방향인지: 비용 지표는 덜 쓰면 좋은 쪽, 중립 지표(설비투자)는 판단하지 않는다. */
export function isGood(g: Guidance): boolean | null {
  const st = g.verdict.status;
  if (st === "within") return true;
  if (st !== "above" && st !== "below") return null;
  if (g.direction === 0) return null;
  return (st === "above") === (g.direction > 0);
}

export interface Insight { tone: Tone; title: string; body?: string; action?: string; points?: string[]; actions?: string[] }

/** 점검 우선순위: 등급 높은 순 → 신뢰도 낮은 순 → 판정 대기 → 서비스 외 → 낮음. */
export function riskRank(r: Risk): [number, number] {
  if (r.risk_status === "graded") return [{ high: 0, medium: 1, low: 4 }[r.risk_grade ?? "low"] ?? 4, r.credibility ?? 0];
  return [r.risk_status === "pending" ? 2 : 3, 0];
}
