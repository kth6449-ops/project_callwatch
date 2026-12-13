// 인사이트와 대응 방안. 가이던스·판정·점수 데이터에서 계산한 수치만 쓴다 (LLM이 쓰지 않는다).
// 대응 방안은 "무엇을 언제 어떤 기준으로 확인할지"로 한정한다. 투자 의견이 아니다.
import type { CompanyReport, Guidance, Portfolio, Risk } from "./api";
import { GRADE, STYLE, fmt, guidanceText, isGood, pct1, rangeText, surpriseText, type Insight, type Tone } from "./format";

const judged = (g: Guidance) => g.verdict.status === "above" || g.verdict.status === "within" || g.verdict.status === "below";
const kept = (g: Guidance) => isGood(g) !== false;
const name = (g: Guidance) => `${g.period_label} ${g.metric_label}${g.basis === "non_gaap" ? "(비GAAP)" : ""}`;
const days = (a: string, b: string) => (Date.parse(b) - Date.parse(a)) / 86_400_000;
const isQuarter = (g: Guidance) => (g.period_start && g.period_end ? days(g.period_start, g.period_end) < 120 : /Q[1-4]$/i.test(g.period_label));
const signed = (v: number, unit = "%") => `${v > 0 ? "+" : ""}${v.toFixed(1)}${unit}`;
const avg = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
const pctOf = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0);

export interface Stats {
  all: Guidance[]; judged: Guidance[]; kept: Guidance[]; misses: Guidance[]; pending: Guidance[]; reference: Guidance[];
  ups: number; downs: number; maintains: number;
}

export function stats(guidance: Guidance[]): Stats {
  const j = guidance.filter(judged);
  let ups = 0, downs = 0, maintains = 0;
  for (const g of guidance) for (const h of g.history) {
    if (h.change === "up") ups++; else if (h.change === "down") downs++; else if (h.change === "maintain") maintains++;
  }
  return {
    all: guidance, judged: j, kept: j.filter(kept),
    misses: j.filter((g) => !kept(g)).sort((a, b) => Math.abs(b.verdict.surprise_pct ?? 0) - Math.abs(a.verdict.surprise_pct ?? 0)),
    pending: guidance.filter((g) => g.verdict.status === "pending"), reference: guidance.filter((g) => g.verdict.status === "reference"),
    ups, downs, maintains,
  };
}

/** 판정 기준선: 이 값을 넘지 못하면(비용은 넘으면) 미달로 판정된다. 단일 값 가이던스는 ±10%. */
function threshold(g: Guidance): string | null {
  const lo = g.value_low ?? g.value_point, hi = g.value_high ?? g.value_point;
  if (lo == null || hi == null) return null;
  const point = lo === hi;
  if (g.direction < 0) return `${fmt(point ? hi + Math.abs(hi) * 0.1 : hi, g)}를 넘으면 초과 지출로 판정됩니다`;
  if (g.direction === 0) return `${fmt(point ? lo - Math.abs(lo) * 0.1 : lo, g)} ~ ${fmt(point ? hi + Math.abs(hi) * 0.1 : hi, g)} 안이면 부합입니다`;
  return `${g.value_type === "growth" ? "성장률이" : "실적이"} ${fmt(point ? lo - Math.abs(lo) * 0.1 : lo, g)}에 못 미치면 하회로 판정됩니다`;
}

function missLine(g: Guidance): string {
  return `${name(g)}: 가이던스 ${guidanceText(g)} → 실적 ${fmt(g.verdict.actual_value, g)} (${surpriseText(g)})`;
}

/** 방향이 있는 금액·비율 가이던스의 평균 차이(%). 성장률(%p)은 단위가 달라 뺀다. */
function bias(s: Stats): { n: number; mean: number; min: number; max: number } | null {
  const xs = s.judged.filter((g) => g.direction > 0 && g.value_type !== "growth" && g.verdict.surprise_pct != null)
    .map((g) => g.verdict.surprise_pct!);
  return xs.length >= 2 ? { n: xs.length, mean: avg(xs), min: Math.min(...xs), max: Math.max(...xs) } : null;
}

function revenueTrend(s: Stats): { labels: string[]; values: number[]; delta: number; early: number; late: number } | null {
  const q = s.judged.filter((g) => g.metric === "revenue" && g.value_type !== "growth" && isQuarter(g) && !g.segment
    && g.verdict.surprise_pct != null && g.period_end)
    .sort((a, b) => a.period_end!.localeCompare(b.period_end!)).slice(-4);
  if (q.length < 3) return null;
  const v = q.map((g) => g.verdict.surprise_pct!);
  const half = Math.floor(v.length / 2);
  const late = avg(v.slice(-half)), early = avg(v.slice(0, v.length - half));
  return { labels: q.map((g) => g.period_label), values: v, delta: late - early, early, late };
}

function lastChange(guidance: Guidance[], only?: "up" | "down"): string | null {
  let best: { at: string; text: string } | null = null;
  for (const g of guidance) g.history.forEach((h, i) => {
    if (i === 0 || (h.change !== "up" && h.change !== "down") || (only && h.change !== only)) return;
    const prev = g.history[i - 1];
    const text = `${h.announced_at} ${name(g)}: ${rangeText({ ...prev, unit: g.unit, value_type: g.value_type })} → `
      + `${rangeText({ ...h, unit: g.unit, value_type: g.value_type })} (${h.change === "up" ? "상향" : "하향"})`;
    if (!best || h.announced_at > best.at) best = { at: h.announced_at, text };
  });
  return best ? (best as { text: string }).text : null;
}

interface Progress { g: Guidance; elapsed: number; prog: number; gap: number }
function progressOf(s: Stats, today: Date): Progress[] {
  return s.pending.filter((g) => g.verdict.progress_pct != null && g.period_start && g.period_end).map((g) => {
    const total = days(g.period_start!, g.period_end!);
    const elapsed = Math.min(100, Math.max(0, ((today.getTime() - Date.parse(g.period_start!)) / 86_400_000 / total) * 100));
    return { g, elapsed, prog: g.verdict.progress_pct!, gap: g.verdict.progress_pct! - elapsed };
  });
}

const nextPending = (s: Stats) => s.pending.filter((g) => g.period_end).sort((a, b) => a.period_end!.localeCompare(b.period_end!));

function byMetric(s: Stats): string[] {
  const m = new Map<string, Guidance[]>();
  for (const g of s.judged) m.set(g.metric_label, [...(m.get(g.metric_label) ?? []), g]);
  return [...m.entries()].sort((a, b) => b[1].length - a[1].length).slice(0, 4).map(([label, gs]) => {
    const xs = gs.filter((g) => g.verdict.surprise_pct != null).map((g) => g.verdict.surprise_pct!);
    const unit = gs[0].value_type === "growth" ? "%p" : "%";
    return `${label}: ${gs.length}건 중 ${gs.filter(kept).length}건 이행${xs.length ? `, 가이던스 대비 평균 ${signed(avg(xs), unit)}` : ""}`;
  });
}

// ------------------------------------------------------------------ 종목 (S-03, S-04)
function overall(risk: Risk, s: Stats): Insight {
  if (risk.risk_status !== "graded") {
    return { tone: "hold", title: "종합 평가: 아직 이행 여부를 판단할 수 없습니다",
      body: (risk.risk_reason ?? "").replace(/^판정 대기 — /, "") };
  }
  const J = s.judged.length, K = s.kept.length, rate = pctOf(K, J);
  const word = risk.risk_grade === "high" ? "미흡" : risk.risk_grade === "medium" ? "주의 필요"
    : rate >= 90 ? "양호" : rate >= 75 ? "대체로 양호" : "엇갈림";
  const tone: Tone = risk.risk_grade === "high" ? "bad" : risk.risk_grade === "medium" ? "warn" : "ok";
  return { tone, title: `종합 평가: 가이던스 이행 ${word}`,
    body: `판정된 가이던스 ${J}건 중 ${K}건을 지켰습니다(${rate}%). 발표 단위로 집계한 엔진 점수는 신뢰도 ${risk.credibility}, 적중률 ${pct1(risk.hit_rate)}, `
      + `리스크 ${GRADE[risk.risk_grade ?? ""]?.[0] ?? "—"}(발생가능성 ${risk.risk_likelihood} × 영향도 ${risk.risk_impact})입니다.`,
    points: byMetric(s) };
}

function biasInsight(s: Stats): Insight | null {
  const b = bias(s);
  if (!b) return null;
  const range = `매출·이익 지표 ${b.n}건 기준이며 차이는 ${signed(b.min)} ~ ${signed(b.max)} 사이였습니다.`;
  if (b.mean > 2) return { tone: "ok", title: `가이던스를 낮게 잡는 편입니다: 실적이 평균 ${b.mean.toFixed(1)}% 웃돌았습니다`,
    body: `${range} 과거 패턴대로라면 현재 가이던스도 실제보다 낮게 제시됐을 수 있습니다.` };
  if (b.mean < -2) return { tone: "bad", title: `가이던스를 높게 잡는 편입니다: 실적이 평균 ${Math.abs(b.mean).toFixed(1)}% 밑돌았습니다`,
    body: `${range} 가이던스 가운데 값보다 하단을 기준으로 보는 편이 안전합니다.` };
  return { tone: "ok", title: `가이던스가 실적과 가깝습니다: 평균 차이 ${signed(b.mean)}`,
    body: `${range} 가이던스 가운데 값을 예상치로 봐도 과거에는 크게 벗어나지 않았습니다.` };
}

function missInsight(s: Stats): Insight | null {
  if (!s.judged.length) return null;
  if (!s.misses.length) return { tone: "ok", title: `판정된 ${s.judged.length}건 중 미달이 없습니다`,
    body: "모든 판정이 부합이거나 좋은 쪽으로 벗어났습니다." };
  const [w, ...rest] = s.misses;
  return { tone: "bad", title: `${w.direction < 0 ? "가장 큰 초과 지출" : "가장 큰 미달"}: ${name(w)} ${surpriseText(w)}`,
    body: `가이던스 ${guidanceText(w)}에 실적 ${fmt(w.verdict.actual_value, w)}였습니다. 미달은 판정 ${s.judged.length}건 중 ${s.misses.length}건입니다.`,
    points: rest.slice(0, 2).map(missLine) };
}

function trendInsight(s: Stats): Insight | null {
  const t = revenueTrend(s);
  if (!t) return null;
  const path = t.labels.map((l, i) => `${l} ${signed(t.values[i])}`).join(" → ");
  const last = t.values[t.values.length - 1];
  const cmp = `최근 분기 평균(${signed(t.late)})이 앞선 분기 평균(${signed(t.early)})보다`;
  if (t.delta < -1) return { tone: last < 0 ? "bad" : "warn", title: "분기 매출이 가이던스를 웃도는 폭이 이전보다 작아졌습니다",
    body: `${path}. ${cmp} ${Math.abs(t.delta).toFixed(1)}%p 낮습니다. 이 폭이 더 줄면 부합·하회로 넘어갑니다.` };
  if (t.delta > 1) return { tone: "ok", title: "분기 매출이 가이던스를 웃도는 폭이 이전보다 커졌습니다",
    body: `${path}. ${cmp} ${t.delta.toFixed(1)}%p 높습니다.` };
  return { tone: "ok", title: "분기 매출의 가이던스 대비 차이가 일정합니다", body: `${path}.` };
}

function changeInsight(s: Stats): Insight | null {
  if (s.ups + s.downs + s.maintains === 0) return null;
  const last = lastChange(s.all);
  const tone: Tone = s.downs > s.ups ? "bad" : s.downs > 0 ? "warn" : s.ups > 0 ? "ok" : "hold";
  const read = s.downs > 0 ? "하향은 회사가 스스로 목표 달성이 어려워졌다고 알린 신호입니다."
    : s.ups > 0 ? "기간 중 목표를 올렸다는 것은 실적이 처음 계획보다 좋게 가고 있다는 뜻입니다."
      : "기간 중 목표를 바꾸지 않고 반복해서 확인했습니다.";
  return { tone, title: `가이던스 변경 이력: 상향 ${s.ups}회 · 하향 ${s.downs}회 · 유지 ${s.maintains}회`,
    body: read, points: last ? [`가장 최근 변경 — ${last}`] : undefined };
}

function progressInsights(s: Stats, today: Date): Insight[] {
  return progressOf(s, today).slice(0, 2).map(({ g, elapsed, prog, gap }) => {
    const head = `${name(g)}: 기간 ${elapsed.toFixed(0)}% 경과, ${g.direction > 0 ? "달성률" : "집행률"} ${prog.toFixed(1)}%`;
    if (g.direction <= 0) return { tone: "hold" as Tone, title: head,
      body: `가이던스 ${guidanceText(g)} 대비 누적 ${prog.toFixed(1)}%를 썼습니다. ${prog > elapsed + 5 ? "기간 경과보다 빠르게 집행되고 있어 연간 가이던스를 넘길 수 있습니다." : "기간 경과와 비슷한 속도입니다."}` };
    if (prog >= 100) return { tone: "ok" as Tone, title: head, body: "기간이 끝나기 전에 가이던스 가운데 값을 이미 넘었습니다." };
    if (gap >= -5) return { tone: "ok" as Tone, title: head, body: `기간 경과에 맞춰 진행 중입니다. 남은 기간에 목표의 ${(100 - prog).toFixed(1)}%가 남았습니다.` };
    return { tone: "warn" as Tone, title: head,
      body: `기간 경과보다 ${Math.abs(gap).toFixed(1)}%p 뒤처져 있습니다. 남은 ${(100 - elapsed).toFixed(0)}%의 기간에 목표의 ${(100 - prog).toFixed(1)}%를 채워야 합니다.` };
  });
}

function nextInsight(s: Stats): Insight | null {
  const [g, ...rest] = nextPending(s);
  if (!g) return null;
  const th = threshold(g);
  return { tone: "hold", title: `다음 판정: ${name(g)} (${g.period_end} 종료)`,
    body: `가이던스는 ${guidanceText(g)}입니다.${th ? ` ${th}.` : ""} 기간 종료 뒤 실적 발표에서 판정됩니다.`,
    points: rest.slice(0, 3).map((x) => `${x.period_end} 종료 — ${name(x)} ${guidanceText(x)}`) };
}

function coverageInsight(s: Stats): Insight | null {
  if (!s.reference.length) return null;
  const labels = [...new Set(s.reference.map((g) => (g.basis === "non_gaap" ? "비GAAP " : "") + g.metric_label))].slice(0, 4).join(", ");
  return { tone: "hold", title: `가이던스 ${s.all.length}건 중 ${s.reference.length}건(${pctOf(s.reference.length, s.all.length)}%)은 판정에서 빠져 있습니다`,
    body: `비GAAP·부문·회계 기준이 표기되지 않은 지표입니다(${labels}). 위 평가는 나머지 ${s.all.length - s.reference.length}건만 반영하므로, 회사가 강조하는 조정 지표의 달성 여부는 원문에서 따로 확인해야 합니다.` };
}

const compact = (xs: (Insight | null)[]) => xs.filter((x): x is Insight => x != null);

/** S-04 실적과 인사이트. */
export function companyInsights(report: CompanyReport, today = new Date()): Insight[] {
  const s = stats(report.guidance);
  return compact([overall(report.risk, s), biasInsight(s), missInsight(s), trendInsight(s), ...progressInsights(s, today),
    changeInsight(s), nextInsight(s), coverageInsight(s)]);
}

/** S-03 가이던스 요약: 무엇을 약속했고, 얼마나 바꿨고, 다음에 언제 확인되는지. */
export function guidanceSummary(report: CompanyReport): Insight[] {
  const s = stats(report.guidance);
  if (!s.all.length) return [];
  const m = new Map<string, number>();
  for (const g of s.all) m.set(g.metric_label, (m.get(g.metric_label) ?? 0) + 1);
  const mix = [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5).map(([k, v]) => `${k} ${v}건`).join(", ");
  const latest = s.all.map((g) => g.announced_at).sort().pop();
  const q = s.all.filter(isQuarter).length;
  return compact([
    { tone: "hold", title: `가이던스 ${s.all.length}건: 판정 완료 ${s.judged.length} · 실적 대기 ${s.pending.length} · 판정 제외 ${s.reference.length}`,
      body: `분기 ${q}건, 연간 ${s.all.length - q}건입니다. 지표는 ${mix} 순이며, 가장 최근 발표는 ${latest}입니다.` },
    changeInsight(s), nextInsight(s), coverageInsight(s)]);
}

// ------------------------------------------------------------------ 포트폴리오 (S-05)
export type Reports = Record<string, CompanyReport | undefined>;

/** 종목별 인사이트와 대응 방안. 종목 리포트가 아직 없으면 점수만으로 요약한다. */
export function holdingInsight(ticker: string, risk: Risk, report: CompanyReport | undefined, today = new Date()): Insight {
  if (risk.risk_status === "not_covered") {
    return { tone: "hold", title: `${ticker} · 서비스 외`, body: risk.risk_reason ?? "제공되는 데이터가 없습니다.",
      actions: ["이 서비스로는 가이던스 이행을 추적할 수 없습니다. 회사 IR 자료와 실적 발표를 직접 확인해야 합니다.",
        "등급이 없다는 것은 위험이 낮다는 뜻이 아닙니다. 포트폴리오 전체 판단에서 이 종목은 '모름'으로 두세요."] };
  }
  const s = report ? stats(report.guidance) : null;
  const next = s ? nextPending(s)[0] : undefined;
  const nextAction = next ? `${next.period_end} 종료하는 ${name(next)}(${guidanceText(next)}): ${threshold(next) ?? "실적 발표에서 판정됩니다"}` : null;
  if (risk.risk_status === "pending") {
    const steady = s && s.maintains > 0 && s.downs === 0 ? `가이던스를 ${s.maintains}회 그대로 유지했고 하향은 없었습니다.` : "";
    return { tone: "hold", title: `${ticker} · 판정 대기`,
      body: `${(risk.risk_reason ?? "").replace(/^판정 대기 — /, "")} ${steady}`.trim(),
      actions: compact2([nextAction, "첫 판정이 나오기 전까지는 등급 없이 '모름'으로 두고, 판정 뒤 등급을 다시 확인하세요."]) };
  }
  const [gradeKo, tone] = GRADE[risk.risk_grade ?? ""] ?? ["—", "hold" as Tone];
  const head = `${ticker} · 리스크 ${gradeKo} (발생가능성 ${risk.risk_likelihood} × 영향도 ${risk.risk_impact})`;
  if (!s) return { tone, title: head, body: `신뢰도 ${risk.credibility}, 적중률 ${pct1(risk.hit_rate)}, 판정 ${risk.n_judged}건(발표 기준). 세부 내용을 불러오는 중입니다.` };
  const b = bias(s), t = revenueTrend(s), prog = progressOf(s, today).filter((p) => p.g.direction > 0 && p.prog < 100 && p.gap < -5);
  const style = risk.style ? STYLE[risk.style] ?? risk.style : null;
  const body = `판정된 가이던스 ${s.judged.length}건 중 ${s.kept.length}건을 지켰습니다(신뢰도 ${risk.credibility}${style ? `, 성향 "${style}"` : ""}).`
    + (b ? ` 매출·이익 가이던스 대비 실적은 평균 ${signed(b.mean)}였습니다.` : "");
  const points = compact2([
    s.misses[0] ? `가장 큰 미달 — ${missLine(s.misses[0])}` : s.judged.length ? "판정된 가이던스 중 미달 없음" : null,
    t ? `분기 매출 차이 추이 — ${t.labels.map((l, i) => `${l} ${signed(t.values[i])}`).join(" → ")}` : null,
    s.ups + s.downs > 0 ? `가이던스 변경 — 상향 ${s.ups}회, 하향 ${s.downs}회${lastChange(s.all) ? ` (최근: ${lastChange(s.all)})` : ""}` : null,
    ...prog.map((p) => `${name(p.g)} 달성률 ${p.prog.toFixed(1)}% — 기간 ${p.elapsed.toFixed(0)}% 경과 대비 ${Math.abs(p.gap).toFixed(1)}%p 지연`),
  ]);
  const actions = compact2([
    nextAction,
    s.misses[0] && risk.risk_grade !== "low" ? `미달한 ${s.misses[0].metric_label}의 다음 가이던스가 이전보다 낮아졌는지 원문에서 확인` : null,
    s.downs > 0 ? `하향 이력 ${s.downs}회 — 다음 실적 발표에서 추가 하향 여부 확인` : null,
    b && b.mean < -2 ? "가이던스 가운데 값 대신 하단을 예상치로 놓고 볼 것 (과거 실적이 평균적으로 가이던스에 못 미침)" : null,
    t && t.delta < -1 ? "분기 매출이 가이던스를 웃도는 폭이 작아졌으므로 다음 분기에 부합·하회로 넘어가는지 확인" : null,
    ...prog.map((p) => `${name(p.g)}: 다음 분기 실적에서 달성률 격차(${Math.abs(p.gap).toFixed(1)}%p)가 줄었는지 확인`),
  ]);
  if (actions.length <= 1 && risk.risk_grade === "low") actions.push("정기 갱신(월·목) 때 등급과 신뢰도 변동만 확인");
  return { tone, title: head, body, points, actions };
}
const compact2 = (xs: (string | null | undefined)[]) => xs.filter((x): x is string => !!x);

/** 포트폴리오 전체 인사이트. */
export function portfolioInsights(pf: Portfolio, reports: Reports): Insight[] {
  const n = pf.holdings.length;
  const graded = pf.holdings.filter((h) => h.risk.risk_status === "graded");
  const of = (grade: string) => graded.filter((h) => h.risk.risk_grade === grade).map((h) => h.ticker);
  const high = of("high"), medium = of("medium"), low = of("low");
  const blind = pf.holdings.filter((h) => h.risk.risk_status !== "graded");
  const out: Insight[] = [];
  if (graded.length) {
    const byCred = [...graded].sort((a, b) => (a.risk.credibility ?? 0) - (b.risk.credibility ?? 0));
    const mean = avg(graded.map((h) => h.risk.credibility ?? 0));
    const weakest = byCred[0], strongest = byCred[byCred.length - 1];
    out.push({
      tone: high.length ? "bad" : medium.length ? "warn" : "ok",
      title: high.length ? `종합: 보유 ${n}종목 중 ${high.length}종목(${high.join(", ")})이 리스크 높음 — 먼저 점검할 대상입니다`
        : medium.length ? `종합: 리스크 높음은 없고, 보통이 ${medium.length}종목(${medium.join(", ")})입니다`
          : `종합: 등급이 나온 ${graded.length}종목 모두 리스크 낮음입니다`,
      body: `등급이 산정된 ${graded.length}종목의 평균 신뢰도는 ${mean.toFixed(1)}입니다. 가장 낮은 종목은 ${weakest.ticker}(${weakest.risk.credibility}), `
        + `가장 높은 종목은 ${strongest.ticker}(${strongest.risk.credibility})입니다. 등급 분포는 높음 ${high.length} · 보통 ${medium.length} · 낮음 ${low.length}입니다.`,
    });
    const wr = reports[weakest.ticker];
    if (wr && (weakest.risk.risk_grade !== "low" || (weakest.risk.credibility ?? 100) < 90)) {
      const s = stats(wr.guidance);
      out.push({ tone: weakest.risk.risk_grade === "high" ? "bad" : "warn",
        title: `가장 취약한 종목: ${weakest.ticker} — 판정 ${s.judged.length}건 중 ${s.kept.length}건만 이행`,
        body: s.misses[0] ? `가장 큰 미달은 ${missLine(s.misses[0])}입니다.` : "미달 폭은 작지만 적중률이 낮습니다.",
        points: s.misses.slice(1, 3).map(missLine) });
    }
  }
  if (blind.length) {
    out.push({ tone: "hold", title: `보유 ${n}종목 중 ${blind.length}종목(${pctOf(blind.length, n)}%)은 이행 여부를 판단할 수 없습니다`,
      body: "등급 분포만 보고 포트폴리오 전체가 안전하다고 볼 수 없습니다. 아래 종목은 '낮음'이 아니라 '모름'입니다.",
      points: blind.map((h) => `${h.ticker} — ${h.risk.risk_status === "pending" ? "판정 대기" : "서비스 외"}: ${(h.risk.risk_reason ?? "").replace(/^판정 대기 — /, "").slice(0, 90)}`) });
  }
  const loaded = pf.holdings.map((h) => [h.ticker, reports[h.ticker]] as const).filter((x): x is readonly [string, CompanyReport] => !!x[1]);
  const cut = loaded.map(([t, r]) => [t, stats(r.guidance)] as const).filter(([, s]) => s.downs > 0);
  const raised = loaded.map(([t, r]) => [t, stats(r.guidance)] as const).filter(([, s]) => s.ups > 0 && s.downs === 0);
  if (cut.length) {
    out.push({ tone: "warn", title: `가이던스를 내린 적이 있는 종목: ${cut.map(([t, s]) => `${t}(${s.downs}회)`).join(", ")}`,
      body: "하향은 회사가 스스로 알린 가장 이른 경고입니다. 이 종목들은 다음 발표에서 추가 하향 여부를 먼저 확인하세요.",
      points: compact2(cut.slice(0, 3).map(([t, s]) => { const c = lastChange(s.all, "down"); return c ? `${t} — ${c}` : null; })) });
  } else if (raised.length) {
    out.push({ tone: "ok", title: `가이던스 하향 이력이 있는 종목은 없습니다`,
      body: `기간 중 목표를 올린 종목은 ${raised.map(([t, s]) => `${t}(${s.ups}회)`).join(", ")}입니다.` });
  }
  const upcoming = loaded.flatMap(([t, r]) => nextPending(stats(r.guidance)).slice(0, 2).map((g) => ({ t, g })))
    .sort((a, b) => a.g.period_end!.localeCompare(b.g.period_end!)).slice(0, 5);
  if (upcoming.length) {
    out.push({ tone: "hold", title: `다가오는 판정 일정 ${upcoming.length}건 — 가장 이른 것은 ${upcoming[0].g.period_end} 종료 ${upcoming[0].t}`,
      body: "기간이 끝나고 실적이 발표되면 판정이 갱신됩니다. 아래 기준선을 미리 알고 있으면 발표 직후 바로 판단할 수 있습니다.",
      points: upcoming.map(({ t, g }) => `${g.period_end} · ${t} ${name(g)} ${guidanceText(g)} — ${threshold(g) ?? "실적 발표 후 판정"}`) });
  }
  return out;
}
