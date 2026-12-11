import { useEffect } from "react";
import { api, type Evidence } from "../api";
import { SECTION } from "../format";
import { useAsync } from "../hooks";
import { ErrorBox, Loading } from "./Bits";

export type EvidenceTarget = { chunkId: number } | { source: Evidence };

/** P-01 근거 원문 패널: 가이던스 원문, 판정 근거, 질의응답 [n]에서 연다. 원문은 영문 그대로 둔다. */
export function EvidenceDrawer({ target, onClose }: { target: EvidenceTarget; onClose: () => void }) {
  const chunkId = "chunkId" in target ? target.chunkId : null;
  const fetched = useAsync(chunkId == null ? null : `ev:${chunkId}`, () => api.evidence(chunkId!));
  const ev = "source" in target ? target.source : fetched.data;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return <>
    <div className="scrim" onClick={onClose} />
    <aside className="drawer" role="dialog" aria-modal="true" aria-label="근거 원문">
      <div className="row"><h2>근거 원문</h2><button className="btn ghost sm sp" onClick={onClose} autoFocus>닫기</button></div>
      {fetched.loading && <Loading />}
      {fetched.error && <ErrorBox message={fetched.error} retry={fetched.reload} />}
      {ev && <>
        <div className="small muted">{[ev.ticker, ev.form, ev.filed_at, SECTION[ev.section] ?? ev.section].filter(Boolean).join(" · ")}</div>
        <div className="quote answer">{ev.text}</div>
        <div className="small muted">공시 번호 {ev.accession}{ev.chunk_id != null && ` · 문단 번호 ${ev.chunk_id}`}</div>
        {ev.url && <div><a href={ev.url} target="_blank" rel="noreferrer">SEC 원문 열기</a></div>}
      </>}
    </aside>
  </>;
}
