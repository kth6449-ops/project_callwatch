import { Fragment, useState } from "react";
import type { CompanyReport, Guidance as G } from "../api";
import { InsightCard, Pill } from "../components/Bits";
import { guidanceSummary } from "../insights";
import type { EvidenceTarget } from "../components/Evidence";
import { BASIS, CHANGE, SERVICE, VERDICT, guidanceText, rangeText } from "../format";
import { go } from "../hooks";

const isQuarter = (g: G) => {
  if (g.period_start && g.period_end) return (Date.parse(g.period_end) - Date.parse(g.period_start)) / 86_400_000 < 120;
  return /Q[1-4]$/i.test(g.period_label);
};

/** S-03 가이던스: 목표치, 발표 이력(최초·유지·상향·하향), 원문 인용과 근거. */
export default function Guidance({ report, onEvidence }: { report: CompanyReport; onEvidence: (t: EvidenceTarget) => void }) {
  const { company: c, guidance } = report;
  const [filter, setFilter] = useState<"all" | "q" | "fy">("all");
  const [selId, setSelId] = useState<number | null>(null);
  const [openHist, setOpenHist] = useState<number | null>(null);
  const list = guidance.filter((g) => filter === "all" || (filter === "q") === isQuarter(g));
  const sel = list.find((g) => g.guidance_id === selId) ?? list[0] ?? null;
  const evidence = (g: G) => g.source_chunk_id != null && onEvidence({ chunkId: g.source_chunk_id });

  const summary = guidanceSummary(report);

  return <><div className="pane">
    <div className="row"><h2>{c.ticker} · {c.name}</h2><Pill v={SERVICE[c.service_status]} />
      <span className="small muted">{c.exchange}</span>
      <div className="chips sp" role="group" aria-label="기간">{([["all", "전체"], ["q", "분기"], ["fy", "연간"]] as const).map(([k, label]) =>
        <button key={k} className={filter === k ? "on" : ""} aria-pressed={filter === k}
          onClick={() => { setFilter(k); setOpenHist(null); }}>{label}</button>)}</div></div>
    <div className="scrollbox" tabIndex={0} role="region" aria-label="가이던스 목록 (스크롤)"><table>
      <thead><tr><th>지표</th><th>기간</th><th className="num">목표치</th><th>발표일</th><th>발표 이력</th><th>판정</th><th>근거</th></tr></thead>
      <tbody>
        {list.length === 0 && <tr><td colSpan={7} className="muted">
          {guidance.length === 0 ? "적재된 가이던스가 없습니다." : "해당하는 가이던스가 없습니다."}</td></tr>}
        {list.map((g) => {
          const last = g.history[g.history.length - 1];
          const text = guidanceText(g), range = rangeText(g);
          return <Fragment key={g.guidance_id}>
            <tr className={`click ${sel?.guidance_id === g.guidance_id ? "sel" : ""}`} onClick={() => setSelId(g.guidance_id)}>
              <td><b>{g.metric_label}</b>{g.segment && ` (${g.segment})`}<div className="small muted">{BASIS[g.basis] ?? g.basis}</div></td>
              <td>{g.period_label}{g.period_start && g.period_end && <div className="small muted">{g.period_start} ~ {g.period_end}</div>}</td>
              <td className="num">{text}{text !== range && <div className="small muted">{range}</div>}</td>
              <td>{g.announced_at}</td>
              <td>{g.history.length > 1
                ? <button className="link" aria-expanded={openHist === g.guidance_id}
                    onClick={(e) => { e.stopPropagation(); setOpenHist(openHist === g.guidance_id ? null : g.guidance_id); }}>
                    {g.history.length}회 · {CHANGE[last.change]}</button>
                : "최초"}</td>
              <td><Pill v={VERDICT[g.verdict.status]} /></td>
              <td>{g.source_chunk_id != null
                ? <button className="link" onClick={(e) => { e.stopPropagation(); evidence(g); }}>원문</button>
                : g.source_url ? <a href={g.source_url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>SEC</a> : "—"}</td>
            </tr>
            {openHist === g.guidance_id && <tr><td colSpan={7} style={{ background: "var(--bg)" }}>
              <b className="small">발표 이력</b>
              <table style={{ marginTop: 6 }}><thead><tr><th>발표일</th><th>목표치</th><th>변화</th></tr></thead>
                <tbody>{g.history.map((h) => <tr key={h.guidance_id}><td>{h.announced_at}</td>
                  <td>{rangeText({ ...h, unit: g.unit, value_type: g.value_type })}</td>
                  <td>{h.change === "up" ? <Pill v={["상향", "ok"]} /> : h.change === "down" ? <Pill v={["하향", "bad"]} /> : CHANGE[h.change]}</td></tr>)}</tbody></table>
            </td></tr>}
          </Fragment>;
        })}
      </tbody>
    </table></div>
    {sel && <>
      <div><b>선택한 가이던스의 원문</b> <span className="small muted">{sel.metric_label} · {sel.period_label}</span></div>
      <div className="quote">{sel.quote} <span className="small muted">— {sel.announced_at} 발표
        {sel.source_chunk_id != null && <> · <button className="link" onClick={() => evidence(sel)}>근거 원문 열기</button></>}</span></div>
    </>}
    <div className="row"><span className="small muted">{list.length}건 · 표 안에서 스크롤</span>
      <button className="btn sp" onClick={() => go(`#/results/${c.ticker}`)}>실적과 비교하기 →</button></div>
  </div>
  {summary.length > 0 && <div className="pane"><h2>가이던스 평가</h2>
    <div className="insgrid">{summary.map((i, k) => <InsightCard key={k} i={i} />)}</div></div>}
  </>;
}
