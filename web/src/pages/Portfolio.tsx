import { useEffect, useState } from "react";
import { api, type Portfolio as PortfolioData, type TickerInfo } from "../api";
import { ErrorBox, Loading, Pill } from "../components/Bits";
import { SERVICE, riskLabel } from "../format";
import { go, type Async } from "../hooks";

const MAX = 20;

function Results({ q, tickers, busy, onAdd }: { q: string; tickers: string[]; busy: boolean; onAdd: (t: string) => void }) {
  const [state, setState] = useState<{ results: TickerInfo[] | null; error: string | null; loading: boolean }>(
    { results: null, error: null, loading: false });
  const term = q.trim();
  useEffect(() => {
    if (term.length < 2) { setState({ results: null, error: null, loading: false }); return; }
    let alive = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    const timer = setTimeout(() => {          // 입력이 멈춘 뒤 0.3초에 검색
      api.tickers(term).then((r) => { if (alive) setState({ results: r.results, error: null, loading: false }); })
        .catch((e: Error) => { if (alive) setState({ results: null, error: e.message, loading: false }); });
    }, 300);
    return () => { alive = false; clearTimeout(timer); };
  }, [term]);

  if (term.length < 2) return <div className="small muted">2자 이상 입력하면 검색합니다. 예: nv, apple</div>;
  if (state.error) return <ErrorBox message={state.error} />;
  if (state.loading && !state.results) return <Loading lines={2} label="검색 중입니다" />;
  if (state.results && state.results.length === 0) {
    return <div className="res"><span>—</span><span className="muted">"{term}" 검색 결과가 없습니다</span><span /><span />
      <span className="why">미국 상장 종목 목록에 없는 종목입니다(ETF 등). 기업 정보를 제공할 수 없습니다.</span></div>;
  }
  return <>{(state.results ?? []).map((c) => {
    const held = tickers.includes(c.ticker);
    const extra = c.service_status === "service" ? (c.is_featured ? " · 판정·리스크 제공" : " · 공시 질의응답 제공") : "";
    return <div className="res" key={c.ticker}><b>{c.ticker}</b><span>{c.name}{c.exchange && ` · ${c.exchange}`}</span>
      <Pill v={SERVICE[c.service_status]} />
      <button className={`btn sm ${c.service_status === "service" ? "" : "ghost"}`} disabled={held || busy || tickers.length >= MAX}
        onClick={() => onAdd(c.ticker)}>{held ? "담김" : "추가"}</button>
      <span className="why">{c.service_reason}{extra}</span></div>;
  })}</>;
}

/** S-02 포트폴리오: 전 종목 검색, 서비스 상태와 사유, 목록 구성. 고른 사용자의 목록을 서버에 저장한다. */
export default function Portfolio({ user, tickers, pf, saving, first, onAdd, onRemove }: {
  user: string; tickers: string[]; pf: Async<PortfolioData>; saving: boolean; first: string | null;
  onAdd: (t: string) => void; onRemove: (t: string) => void;
}) {
  const [q, setQ] = useState("");
  const s = pf.data?.summary;
  const graded = s ? s.high + s.medium + s.low : 0;
  return <main><div className="cols" style={{ gridTemplateColumns: "5fr 7fr" }}>
    <div className="pane"><h2>종목 검색</h2>
      <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="티커 또는 회사명" aria-label="종목 검색" />
      <div aria-live="polite"><Results q={q} tickers={tickers} busy={saving || !pf.data} onAdd={onAdd} /></div>
      {tickers.length >= MAX && <div className="small muted">포트폴리오는 최대 {MAX}종목까지 담을 수 있습니다.</div>}
    </div>
    <div className="pane">
      <div className="row"><h2>{user}의 포트폴리오</h2><span className="small muted" role="status">{tickers.length}종목 · {saving ? "저장 중…" : "사용자별로 서버에 저장됨"}</span></div>
      {pf.data && tickers.length === 0 && <div className="muted">종목을 검색해 추가하세요.</div>}
      {pf.error && <ErrorBox message={pf.error} retry={pf.reload} />}
      {!pf.data && pf.loading && <Loading />}
      {tickers.length > 0 && pf.data && <>
        <div className="tbox"><table>
          <thead><tr><th>종목</th><th>회사명</th><th>서비스 상태</th><th>리스크</th><th /></tr></thead>
          <tbody>{pf.data.holdings.map((h) =>
            <tr key={h.ticker} className="click" onClick={() => go(`#/guidance/${h.ticker}`)}>
              <td><b>{h.ticker}</b></td><td>{h.company?.name ?? "목록에 없는 종목"}</td>
              <td>{h.company ? <Pill v={SERVICE[h.company.service_status]} /> : "—"}</td>
              <td><Pill v={riskLabel(h.risk)} /></td>
              <td><button className="link small" disabled={saving} onClick={(e) => { e.stopPropagation(); onRemove(h.ticker); }}
                aria-label={`${h.ticker} 삭제`}>삭제</button></td></tr>)}</tbody>
        </table></div>
        <div className="row"><span className="small muted">리스크 등급 {graded}종목 · 판정 대기 {s!.pending} · 서비스 외 {s!.not_covered}</span>
          <button className="btn sp" onClick={() => go(`#/guidance/${first}`)}>가이던스 보기 →</button></div>
      </>}
    </div>
  </div></main>;
}
