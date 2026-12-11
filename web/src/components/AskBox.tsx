import { useEffect, useRef, useState } from "react";
import { api, type AskResponse } from "../api";
import { ErrorBox } from "./Bits";
import type { EvidenceTarget } from "./Evidence";

/** P-02 공시 질의응답. 답변의 [n]을 누르면 그 근거 문단을 연다. */
export function AskBox({ ticker, chips, onEvidence }:
  { ticker: string; chips: string[]; onEvidence: (t: EvidenceTarget) => void }) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [secs, setSecs] = useState(0);
  const [res, setRes] = useState<AskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; setRes(null); setError(null); setQ(""); return () => { alive.current = false; }; }, [ticker]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setSecs((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [busy]);

  const ask = async () => {
    const question = q.trim();
    if (question.length < 2 || busy) return;
    setBusy(true); setSecs(0); setError(null); setRes(null);
    try { const r = await api.ask(ticker, question); if (alive.current) setRes(r); }
    catch (e) { if (alive.current) setError(e instanceof Error ? e.message : String(e)); }
    finally { if (alive.current) setBusy(false); }
  };

  const parts = res ? res.answer.split(/(\[\d+\])/g) : [];
  return <>
    <form className="row" onSubmit={(e) => { e.preventDefault(); void ask(); }}>
      <input type="text" style={{ flex: 1, minWidth: 200 }} value={q} onChange={(e) => setQ(e.target.value)}
        placeholder="공시 내용을 한국어로 질문하세요" aria-label="질문" />
      <button className="btn" type="submit" disabled={busy || q.trim().length < 2}>질문</button>
    </form>
    <div className="chips">{chips.map((c) => <button key={c} type="button" onClick={() => setQ(c)}>{c}</button>)}</div>
    {busy && <div className="small muted" role="status">공시를 읽는 중입니다… {secs}초 (보통 6~16초)</div>}
    {error && <ErrorBox message={error} retry={() => void ask()} />}
    {res && <div className="quote answer" style={{ borderLeftColor: "var(--ok)", background: "var(--ok-bg)" }}>
      {parts.map((p, i) => {
        const m = /^\[(\d+)\]$/.exec(p);
        const src = m ? res.sources.find((s) => s.n === Number(m[1])) : null;
        return src ? <button key={i} className="link" onClick={() => onEvidence({ source: { ...src, ticker: res.ticker } })}>{p}</button>
          : <span key={i}>{p}</span>;
      })}
      <div className="small muted" style={{ marginTop: 6 }}>공시 근거 {res.sources.length}개 중 {res.cited.length}개 인용 · 번호를 누르면 원문</div>
    </div>}
  </>;
}
