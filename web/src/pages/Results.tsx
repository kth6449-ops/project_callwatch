import { useState } from "react";
import { api, type CompanyReport, type Guidance as G } from "../api";
import { AskBox } from "../components/AskBox";
import { InsightCard, Pill } from "../components/Bits";
import type { EvidenceTarget } from "../components/Evidence";
import { BASIS, DISTANCE, STYLE, VERDICT, fmt, guidanceText, isGood, pct1, surpriseText } from "../format";
import { companyInsights } from "../insights";
import { useAsync } from "../hooks";

const ORDER: Record<string, number> = { above: 0, within: 0, below: 0, pending: 1, reference: 2 };
const NOTE: Record<string, string> = { pending: "기간 진행 중이거나 실적 발표 전", reference: "판정 제외 (비GAAP·부문·기준 미표기 지표)" };

/** 가이던스 범위와 실적 위치. 단일 값 가이던스는 판정 규칙의 ±10% 폭을 점선으로 보여 준다. */
function RangeFigure({ g }: { g: G }) {
  const act = g.verdict.actual_value;
  let lo = g.value_low ?? g.value_point ?? g.value_high, hi = g.value_high ?? g.value_point ?? g.value_low;
  if (act == null || lo == null || hi == null) return null;
  const point = lo === hi;
  if (point) { const w = Math.abs(lo) * 0.1; lo -= w; hi += w; }
  const min = Math.min(lo, act), max = Math.max(hi, act), pad = (max - min) * 0.35 || Math.abs(max) * 0.1 || 1;
  const a = min - pad, b = max + pad, p = (x: number) => ((x - a) / (b - a)) * 100;
  const clamp = (x: number) => Math.min(80, Math.max(20, x));
  const bad = isGood(g) === false;
  return <div className="rng" role="img" aria-label={`가이던스 ${guidanceText(g)}, 실적 ${fmt(act, g)}`}>
    <div className="ax" />
    <div className="band" style={{ left: `${p(lo)}%`, width: `${Math.max(0.8, p(hi) - p(lo))}%`, borderStyle: point ? "dashed" : "solid" }} />
    <div className={`act ${bad ? "bad" : ""}`} style={{ left: `${p(act)}%` }} />
    <span className="lb" style={{ left: `${clamp((p(lo) + p(hi)) / 2)}%`, top: -16 }}>가이던스 {guidanceText(g)}{point && " (±10% 부합 폭)"}</span>
    <span className="lb" style={{ left: `${clamp(p(act))}%`, top: 30 }}>
      실적 {fmt(act, g)}{g.verdict.actual_form && ` (${g.verdict.actual_form}, ${g.verdict.actual_filed_at})`}</span>
  </div>;
}

function Trend({ ticker, g }: { ticker: string; g: G }) {
  const s = useAsync(`act:${ticker}:${g.metric}`, () => api.actuals(ticker, g.metric));
  const pts = s.data?.points ?? [];
  if (pts.length < 2) return null;      // 값이 없으면 그림을 숨긴다 (이익률처럼 XBRL에 직접 없는 지표)
  const max = Math.max(...pts.map((p) => Math.abs(p.value))) || 1;
  const unit = { unit: s.data!.unit, value_type: "point" };
  return <>
    <div><b>분기 {s.data!.metric_label} 추이</b> <span className="small muted">최초 보고값 · 최근 {pts.length}개 분기</span></div>
    <div className="bars" role="img" aria-label={`분기 ${s.data!.metric_label} 추이`}>{pts.map((p, i) =>
      <div key={p.period_end} className={i === pts.length - 1 ? "cur" : ""} style={{ height: `${Math.max(4, (Math.abs(p.value) / max) * 100)}%` }}>
        <em>{fmt(p.value, unit)}</em></div>)}</div>
    <div className="barlb">{pts.map((p) => <span key={p.period_end}>
      {p.fiscal_year ? `FY${String(p.fiscal_year).slice(2)}${p.fiscal_period ?? ""}` : p.period_end}</span>)}</div>
  </>;
}

/** S-04 실적과 인사이트: 가이던스 대비 실적, 판정, 진행률, 공시 질의응답. */
export default function Results({ report, onEvidence }: { report: CompanyReport; onEvidence: (t: EvidenceTarget) => void }) {
  const { company: c, risk, guidance } = report;
  const list = [...guidance].sort((x, y) => ORDER[x.verdict.status] - ORDER[y.verdict.status]);
  const [selId, setSelId] = useState<number | null>(null);
  const sel = list.find((g) => g.guidance_id === selId) ?? list[0] ?? null;
  const progress = guidance.filter((g) => g.verdict.progress_pct != null);
  const insights = companyInsights(report);
  const openEvidence = (g: G) => {
    const id = g.verdict.evidence_chunk_ids[0] ?? g.source_chunk_id;
    if (id != null) onEvidence({ chunkId: id });
  };
  const hasEvidence = (g: G) => g.verdict.evidence_chunk_ids.length > 0 || g.source_chunk_id != null;

  return <>
    <div className="row pagehead"><h1>{c.ticker} · {c.name}</h1>
      {risk.as_of && <span className="small muted sp">판정 기준일 {risk.as_of} · 규칙 v1</span>}</div>
    <div className="kp">
      {risk.risk_status === "graded" ? <>
        <div><span>판정 수 (발표 기준)</span><b>{risk.n_judged}건</b></div>
        <div><span>적중률</span><b>{pct1(risk.hit_rate)}</b></div>
        <div><span>신뢰도</span><b>{risk.credibility ?? "—"}</b></div>
        <div><span>가이던스 성향</span><b>{risk.style ? STYLE[risk.style] ?? risk.style : "판정 3건 미만"}</b></div>
      </> : <>
        <div><span>판정된 가이던스</span><b>0건</b></div>
        <div style={{ gridColumn: "span 3" }}><span>신뢰도 · 리스크</span><b style={{ fontSize: 15 }}>판정 대기</b>
          <span>{(risk.risk_reason ?? "").replace(/^판정 대기 — /, "")}</span></div>
      </>}
    </div>
    <div className="cols" style={{ gridTemplateColumns: "7fr 5fr" }}>
      <div className="pane"><h2>가이던스 대비 실적</h2>
        {list.length === 0 ? <div className="muted">적재된 가이던스가 없습니다.</div> : <div className="scrollbox" tabIndex={0} role="region" aria-label="가이던스 대비 실적 (스크롤)"><table>
          <thead><tr><th>지표 · 기간</th><th className="num">가이던스</th><th className="num">실적</th><th className="num">차이</th><th>판정</th></tr></thead>
          <tbody>{list.map((g) =>
            <tr key={g.guidance_id} className={`click ${sel?.guidance_id === g.guidance_id ? "sel" : ""}`} onClick={() => setSelId(g.guidance_id)}>
              <td><b>{g.metric_label}</b> {g.period_label}{g.segment && ` (${g.segment})`}<div className="small muted">{BASIS[g.basis] ?? g.basis}</div></td>
              <td className="num">{guidanceText(g)}</td>
              <td className="num">{fmt(g.verdict.actual_value, g)}</td>
              <td className="num">{surpriseText(g)}</td>
              <td><Pill v={VERDICT[g.verdict.status]} />
                <div className="small muted">{g.verdict.distance_grade ? DISTANCE[g.verdict.distance_grade] : NOTE[g.verdict.status]}</div></td>
            </tr>)}</tbody>
        </table></div>}
        {guidance.some((g) => g.history.length > 1) && <div className="small muted">
          같은 가이던스를 여러 번 발표한 경우 표에는 가장 최근 발표값 한 줄로 묶어 보여 줍니다. 위의 판정 수·적중률·신뢰도는 발표마다 집계한 값입니다.</div>}
        {sel && <>
          <div><b>선택한 가이던스: {sel.metric_label} {sel.period_label}</b>
            {hasEvidence(sel) && <> · <button className="link" onClick={() => openEvidence(sel)}>근거 원문</button></>}</div>
          {sel.verdict.actual_value != null ? <RangeFigure g={sel} />
            : <div className="small muted">{NOTE[sel.verdict.status] ?? "비교할 실적이 없습니다."}</div>}
          <Trend ticker={c.ticker} g={sel} />
        </>}
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 16, minWidth: 0 }}>
        
        {progress.length > 0 && <div className="pane"><h2>연간 가이던스 진행률</h2>{progress.map((g) =>
          <div key={g.guidance_id}><div className="row"><span>{g.period_label} {g.metric_label}</span>
            <b className="sp">{g.verdict.progress_pct!.toFixed(1)}%</b></div>
            <div className="pg" role="progressbar" aria-valuenow={g.verdict.progress_pct!} aria-valuemin={0} aria-valuemax={100}
              aria-label={`${g.period_label} ${g.metric_label} 누적 달성률`}>
              <i style={{ width: `${Math.min(100, Math.max(0, g.verdict.progress_pct!))}%` }} /></div></div>)}</div>}
        <div className="pane"><h2>공시에 질문하기</h2>
          <AskBox ticker={c.ticker} onEvidence={onEvidence} chips={[
            sel ? `${c.ticker}의 ${sel.period_label} ${sel.metric_label} 가이던스와 실제 값을 비교해서 상회·부합·하회 중 어디인지 알려주세요`
              : "가이던스 대비 실적을 비교해 주세요",
            "다음 분기 매출 가이던스는 얼마인가요?", "경영진은 무엇을 강조했나요?"]} /></div>
      </div>
    </div>
    {insights.length > 0 && <div className="pane"><h2>평가와 인사이트 <span className="small muted">판정·점수 데이터에서 계산</span></h2>
      <div className="insgrid">{insights.map((i, k) => <InsightCard key={k} i={i} />)}</div></div>}
  </>;
}
