import { useEffect, useState } from "react";
import { api, type Portfolio } from "../api";
import { InsightCard, Pill } from "../components/Bits";
import { STYLE, pct1, riskLabel, riskRank } from "../format";
import { holdingInsight, portfolioInsights, type Reports } from "../insights";
import { go } from "../hooks";

/** S-05 리스크 분석 보고서: 등급별 종목 수, 5×5 매트릭스, 종목별 평가, 점검 순서와 대응 방안. */
export default function Report({ pf }: { pf: Portfolio }) {
  // 인사이트 계산에 쓸 종목 리포트(가이던스·판정). 판정 데이터가 있는 종목만 받는다
  const covered = pf.holdings.filter((h) => h.company?.service_status === "service" && h.company.is_featured).map((h) => h.ticker);
  const coveredKey = covered.join(",");
  const [reports, setReports] = useState<Reports>({});
  useEffect(() => {
    let alive = true;
    for (const t of covered) {
      api.company(t).then((r) => { if (alive) setReports((prev) => ({ ...prev, [t]: r })); }).catch(() => { /* 점수만으로 요약 */ });
    }
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [coveredKey]);
  const loadingReports = covered.some((t) => !reports[t]);
  const overall = portfolioInsights(pf, reports);
  const order = [...pf.holdings].sort((a, b) => {
    const x = riskRank(a.risk), y = riskRank(b.risk);
    return x[0] - y[0] || x[1] - y[1];
  });
  const by: Record<string, string[]> = { high: [], medium: [], low: [], none: [] };
  for (const h of pf.holdings) (h.risk.risk_status === "graded" && h.risk.risk_grade ? by[h.risk.risk_grade] : by.none).push(h.ticker);
  const graded = pf.holdings.filter((h) => h.risk.risk_status === "graded");
  const cells = [];
  for (let l = 5; l >= 1; l--) {
    cells.push(<div className="axl" key={`y${l}`}>{l}</div>);
    for (let i = 1; i <= 5; i++) {
      const p = l * i, cls = p <= 6 ? "lo" : p <= 12 ? "me" : "hi";
      const here = graded.filter((h) => h.risk.risk_likelihood === l && h.risk.risk_impact === i);
      cells.push(<div className={`c ${cls}`} key={`${l}-${i}`}>{here.map((h) =>
        <button key={h.ticker} className="link" style={{ fontWeight: 700, color: "inherit", textDecoration: "none" }}
          onClick={() => document.getElementById(`it-${h.ticker}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}>{h.ticker}</button>)}</div>);
    }
  }
  const kp = (label: string, arr: string[]) => <div><span>{label}</span><b>{arr.length} <span>{arr.join(" · ")}</span></b></div>;

  return <main>
    <div className="row pagehead"><h1>포트폴리오 리스크 분석 보고서</h1>
      <span className="small muted">{pf.as_of && `기준일 ${pf.as_of} · `}보유 {pf.holdings.length}종목</span>
      <button className="btn ghost sm sp noprint" onClick={() => window.print()}>인쇄 · PDF 저장</button></div>
    <div className="kp">{kp("리스크 높음", by.high)}{kp("리스크 보통", by.medium)}{kp("리스크 낮음", by.low)}{kp("등급 없음 (대기·서비스 외)", by.none)}</div>
    <div className="cols" style={{ gridTemplateColumns: "5fr 7fr" }}>
      <div className="pane"><h2>리스크 매트릭스 <span className="small muted">세로 발생가능성 · 가로 영향도</span></h2>
        <div className="mx">{cells}<div className="axl" />{[1, 2, 3, 4, 5].map((i) => <div className="axl" key={i}>{i}</div>)}</div>
        <div className="small muted">곱이 6 이하 낮음 · 12 이하 보통 · 그 위 높음</div></div>
      <div className="pane"><h2>종목별 평가</h2><div className="tbox"><table>
        <thead><tr><th>종목</th><th className="num">신뢰도</th><th className="num">적중률</th><th className="num">판정</th><th>성향</th>
          <th className="num">가능성×영향</th><th>등급</th></tr></thead>
        <tbody>{order.map((h) => {
          const r = h.risk, g = r.risk_status === "graded";
          return <tr key={h.ticker} className="click" onClick={() => go(`#/results/${h.ticker}`)}>
            <td><b>{h.ticker}</b></td><td className="num">{g ? r.credibility ?? "—" : "—"}</td><td className="num">{g ? pct1(r.hit_rate) : "—"}</td>
            <td className="num">{r.n_judged ?? "—"}</td><td>{g && r.style ? STYLE[r.style] ?? r.style : "—"}</td>
            <td className="num">{g ? `${r.risk_likelihood} × ${r.risk_impact}` : "—"}</td><td><Pill v={riskLabel(r)} /></td></tr>;
        })}</tbody></table></div></div>
    </div>
    <div className="pane"><h2>포트폴리오 인사이트 <span className="small muted">{loadingReports ? "종목 데이터를 불러오는 중…" : "판정·점수 데이터에서 계산"}</span></h2>
      {overall.map((i, k) => <InsightCard key={k} i={i} />)}</div>
    <div className="pane"><h2>종목별 인사이트와 대응 방안 <span className="small muted">점검 우선순위 순</span></h2>
      {order.map((h, k) => {
        const ins = holdingInsight(h.ticker, h.risk, reports[h.ticker]);
        return <InsightCard key={h.ticker} id={`it-${h.ticker}`} i={{ ...ins, title: `${k + 1}. ${ins.title}` }}>
          {h.risk.risk_status !== "not_covered" &&
            <button className="link noprint" onClick={() => go(`#/results/${h.ticker}`)}>실적·인사이트 보기</button>}
        </InsightCard>;
      })}</div>
  </main>;
}
