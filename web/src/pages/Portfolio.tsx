import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Portfolio as PortfolioData, type TickerInfo } from "../api";
import { ErrorBox, Loading, Pill } from "../components/Bits";
import { SERVICE, riskLabel } from "../format";
import { go, type Async } from "../hooks";

const MAX = 20;

function Results({ q, browse, tickers, busy, onAdd }: { q: string; browse: boolean; tickers: string[]; busy: boolean; onAdd: (t: string) => void }) {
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

  if (term.length === 0 && browse) return <Browse tickers={tickers} busy={busy} onAdd={onAdd} />;
  if (term.length < 2) return <div className="small muted">2자 이상 입력하면 검색합니다. 예: nv, apple. 검색창을 누르면 전 종목을 알파벳 순으로 볼 수 있습니다.</div>;
  if (state.error) return <ErrorBox message={state.error} />;
  if (state.loading && !state.results) return <Loading lines={2} label="검색 중입니다" />;
  if (state.results && state.results.length === 0) {
    return <div className="res"><span>—</span><span className="muted">"{term}" 검색 결과가 없습니다</span><span /><span />
      <span className="why">미국 상장 종목 목록에 없는 종목입니다(ETF 등). 기업 정보를 제공할 수 없습니다.</span></div>;
  }
  return <>{(state.results ?? []).map((c) => <TickerRow key={c.ticker} c={c} tickers={tickers} busy={busy} onAdd={onAdd} />)}</>;
}

function TickerRow({ c, tickers, busy, onAdd }: { c: TickerInfo; tickers: string[]; busy: boolean; onAdd: (t: string) => void }) {
  const held = tickers.includes(c.ticker);
  const extra = c.service_status === "service" ? (c.is_featured ? " · 판정·리스크 제공" : " · 공시 질의응답 제공") : "";
  return <div className="res"><b>{c.ticker}</b><span>{c.name}{c.exchange && ` · ${c.exchange}`}</span>
    <Pill v={SERVICE[c.service_status]} />
    <button className={`btn sm ${c.service_status === "service" ? "" : "ghost"}`} disabled={held || busy || tickers.length >= MAX}
      onClick={() => onAdd(c.ticker)}>{held ? "담김" : "추가"}</button>
    <span className="why">{c.service_reason}{extra}</span></div>;
}

const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");

/** 검색어 없이 찾기: 전 종목을 티커 알파벳 순으로 보여 주고, 아래로 내리면 다음 100개를 이어 받는다. */
function Browse({ tickers, busy, onAdd }: { tickers: string[]; busy: boolean; onAdd: (t: string) => void }) {
  const [start, setStart] = useState("");
  const [items, setItems] = useState<TickerInfo[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const busyRef = useRef(false);

  const load = useCallback((from: string, after: string, replace: boolean) => {
    busyRef.current = true; setLoading(true); setError(null);
    api.tickersAll(from, after)
      .then((r) => { setItems((prev) => (replace ? r.results : [...prev, ...r.results])); setNext(r.next); })
      .catch((e: Error) => setError(e.message))
      .finally(() => { busyRef.current = false; setLoading(false); });
  }, []);
  useEffect(() => { setItems([]); setNext(null); load(start, "", true); if (box.current) box.current.scrollTop = 0; }, [start, load]);

  const onScroll = () => {
    const el = box.current;
    if (el && next && !busyRef.current && el.scrollTop + el.clientHeight >= el.scrollHeight - 120) load(start, next, false);
  };
  return <>
    <div className="chips" role="group" aria-label="첫 글자로 이동">
      <button className={start === "" ? "on" : ""} aria-pressed={start === ""} onClick={() => setStart("")}>처음</button>
      {LETTERS.map((l) => <button key={l} className={start === l ? "on" : ""} aria-pressed={start === l} onClick={() => setStart(l)}>{l}</button>)}
    </div>
    <div className="scrollbox browse" ref={box} onScroll={onScroll} tabIndex={0} role="region" aria-label="전 종목 목록 (알파벳 순, 스크롤)">
      {items.map((c) => <TickerRow key={c.ticker} c={c} tickers={tickers} busy={busy} onAdd={onAdd} />)}
      {loading && <div style={{ padding: 10 }}><Loading lines={2} label="종목을 불러오는 중입니다" /></div>}
      {error && <div style={{ padding: 10 }}><ErrorBox message={error} retry={() => load(start, items.length ? next ?? "" : "", items.length === 0)} /></div>}
      {!loading && !error && next && <div style={{ padding: 10, textAlign: "center" }}>
        <button className="btn ghost sm" onClick={() => load(start, next, false)}>다음 100개 더 보기</button></div>}
      {!loading && !next && items.length > 0 && <div className="small muted" style={{ padding: 10, textAlign: "center" }}>목록의 끝입니다.</div>}
    </div>
    <div className="small muted">티커 알파벳 순 · {items.length}개 표시{next ? " · 아래로 내리면 이어집니다" : ""}</div>
  </>;
}

/** S-02 포트폴리오: 전 종목 검색, 서비스 상태와 사유, 목록 구성. 고른 사용자의 목록을 서버에 저장한다. */
export default function Portfolio({ user, tickers, pf, saving, first, onAdd, onRemove }: {
  user: string; tickers: string[]; pf: Async<PortfolioData>; saving: boolean; first: string | null;
  onAdd: (t: string) => void; onRemove: (t: string) => void;
}) {
  const [q, setQ] = useState("");
  const [browse, setBrowse] = useState(false);       // 검색창을 한 번 누르면 전 종목 목록을 연다
  const s = pf.data?.summary;
  const graded = s ? s.high + s.medium + s.low : 0;
  return <main><div className="cols" style={{ gridTemplateColumns: "5fr 7fr" }}>
    <div className="pane"><h2>종목 검색</h2>
      <input type="text" value={q} onChange={(e) => setQ(e.target.value)} onFocus={() => setBrowse(true)}
        placeholder="티커 또는 회사명 (비워 두면 전 종목 목록)" aria-label="종목 검색" />
      <div aria-live="polite"><Results q={q} browse={browse} tickers={tickers} busy={saving || !pf.data} onAdd={onAdd} /></div>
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
