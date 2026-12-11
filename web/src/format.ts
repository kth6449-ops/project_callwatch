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

export interface Insight { tone: Tone; title: string; body?: string; action?: string }

/** S-04 인사이트: 판정·점수 값에 문장 틀을 적용한다. 새 판단을 더하지 않는다. */
export function companyInsights(risk: Risk, guidance: Guidance[]): Insight[] {
  const out: Insight[] = [];
  if (risk.risk_status === "pending") {
    out.push({ tone: "hold", title: "판정 대기", body: (risk.risk_reason ?? "").replace(/^판정 대기 — /, "") });
  } else if (risk.risk_status === "graded" && risk.n_judged) {
    const style = risk.style ? STYLE[risk.style] ?? risk.style : null;
    const tail = risk.style === "conservative" ? " 가이던스를 낮게 잡고 웃도는 경향이 있습니다."
      : risk.style === "aggressive" ? " 가이던스를 실적보다 높게 제시하는 경향이 있습니다." : "";
    out.push({
      tone: risk.risk_grade === "low" ? "ok" : risk.risk_grade === "high" ? "bad" : "warn",
      title: `최근 판정 ${risk.n_judged}건 중 ${hitCount(risk)}건을 지켰습니다 (적중률 ${pct1(risk.hit_rate)}).`,
      body: style ? `가이던스 성향은 "${style}"입니다.${tail}` : "판정이 3건 미만이라 성향은 아직 판단하지 않습니다.",
    });
  }
  const judged = guidance.filter((g) => g.verdict.status === "above" || g.verdict.status === "below")
    .sort((a, b) => (b.period_end ?? "").localeCompare(a.period_end ?? ""));
  for (const g of judged.slice(0, 2)) {
    const up = g.verdict.status === "above";
    const good = isGood(g);
    const amount = `${Math.abs(g.verdict.surprise_pct ?? 0).toFixed(2)}${g.value_type === "growth" ? "%p" : "%"}`;
    const title = g.direction <= 0
      ? `${g.period_label} ${g.metric_label}: 가이던스보다 ${amount} ${up ? "많이" : "적게"} 지출했습니다.`
      : `${g.period_label} ${g.metric_label}: 가이던스 가운데 값을 ${amount} ${up ? "웃돌았습니다" : "밑돌았습니다"}.`;
    out.push({ tone: good == null ? "hold" : good ? "ok" : "bad", title });
  }
  const prog = guidance.find((g) => g.verdict.status === "pending" && g.verdict.progress_pct != null);
  if (prog) {
    out.push({ tone: "hold", title: `${prog.period_label} ${prog.metric_label} 누적 달성률은 ${prog.verdict.progress_pct!.toFixed(1)}%입니다.`,
      body: "기간이 끝난 뒤 판정됩니다." });
  } else {
    const pend = guidance.find((g) => g.verdict.status === "pending");
    if (pend) out.push({ tone: "hold", title: `${pend.period_label} ${pend.metric_label} 가이던스는 실적 발표 대기 중입니다.` });
  }
  return out.slice(0, 4);
}

/** S-05 종목별 인사이트와 대응 방안. 대응은 "무엇을 언제 확인할지"로 한정한다 (투자 의견 아님). */
export function reportInsight(ticker: string, risk: Risk): Insight {
  if (risk.risk_status === "not_covered") {
    return { tone: "hold", title: `${ticker} · 서비스 외 — ${risk.risk_reason ?? "제공되는 데이터가 없습니다."}`,
      action: "이 서비스로는 가이던스 이행을 추적할 수 없습니다." };
  }
  if (risk.risk_status === "pending") {
    return { tone: "hold", title: `${ticker} · 판정 대기 — 판정 가능한 가이던스가 아직 없습니다.`,
      body: (risk.risk_reason ?? "").replace(/^판정 대기 — 판정 가능한 가이던스가 아직 없습니다\.\s*/, ""),
      action: "등급이 없다는 것은 위험이 없다는 뜻이 아닙니다. 해당 기간의 실적 발표 뒤에 다시 확인하세요." };
  }
  const [gradeKo] = GRADE[risk.risk_grade ?? ""] ?? ["—"];
  const head = `${ticker} · ${gradeKo} (${risk.risk_likelihood} × ${risk.risk_impact})`;
  const n = risk.n_judged ?? 0, hit = pct1(risk.hit_rate), cred = risk.credibility;
  const style = risk.style ? STYLE[risk.style] ?? risk.style : "판정 3건 미만";
  if (risk.risk_grade === "high") {
    return { tone: "bad", title: `${head} — 최근 가이던스 미달이 잦고 폭이 큽니다 (판정 ${n}건, 적중률 ${hit}).`,
      action: "미달한 가이던스의 원문과 실적을 먼저 확인하고, 진행 중인 가이던스의 진행률을 점검하세요." };
  }
  if (risk.risk_grade === "medium" && risk.style === "aggressive") {
    return { tone: "warn", title: `${head} — 판정 ${n}건 중 ${hitCount(risk)}건만 지켰습니다 (적중률 ${hit}, 신뢰도 ${cred}, 성향 "공격적").`,
      body: "가이던스를 실적보다 높게 제시하는 경향이 있습니다.",
      action: "다음 실적 발표에서 매출·EPS 가이던스 달성 여부를 먼저 확인하세요." };
  }
  if (risk.risk_grade === "medium") {
    return { tone: "warn", title: `${head} — 신뢰도는 ${cred}이지만 최근 미달이 있습니다 (판정 ${n}건, 적중률 ${hit}).`,
      action: "미달한 지표와 폭을 확인하고, 진행 중인 가이던스의 다음 발표를 지켜보세요." };
  }
  return { tone: "ok", title: `${head} — 판정 ${n}건 중 ${hitCount(risk)}건을 지켰습니다 (신뢰도 ${cred}, 성향 "${style}").`,
    action: "특별한 점검 사항이 없습니다. 다음 정기 갱신 때 변동만 확인하세요." };
}

/** 점검 우선순위: 등급 높은 순 → 신뢰도 낮은 순 → 판정 대기 → 서비스 외 → 낮음. */
export function riskRank(r: Risk): [number, number] {
  if (r.risk_status === "graded") return [{ high: 0, medium: 1, low: 4 }[r.risk_grade ?? "low"] ?? 4, r.credibility ?? 0];
  return [r.risk_status === "pending" ? 2 : 3, 0];
}
