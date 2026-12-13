import type { ReactNode } from "react";
import type { Holding } from "../api";
import { go } from "../hooks";
import { riskLabel, type Insight, type Tone } from "../format";

export const Pill = ({ v }: { v: [string, Tone] }) => <span className={`pill ${v[1]}`}>{v[0]}</span>;

export function Loading({ lines = 3, label = "불러오는 중입니다" }: { lines?: number; label?: string }) {
  return <div role="status" aria-label={label}>{Array.from({ length: lines }, (_, i) =>
    <div key={i} className="skel" style={{ width: `${90 - i * 15}%` }} />)}</div>;
}

export function ErrorBox({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="err row" role="alert"><span>{message}</span>
    {retry && <button className="btn ghost sm sp" onClick={retry}>다시 시도</button>}</div>;
}

export function InsightCard({ i, children, id }: { i: Insight; children?: ReactNode; id?: string }) {
  const cls = i.tone === "warn" ? "" : i.tone;
  return <div className={`ins ${cls}`} id={id}><b>{i.title}</b>{i.body}
    {i.points && i.points.length > 0 && <ul className="pts">{i.points.map((p, k) => <li key={k}>{p}</li>)}</ul>}
    {i.actions && i.actions.length > 0 && <div className="do"><span className="dolabel">대응 방안</span>
      <ol>{i.actions.map((a, k) => <li key={k}>{a}</li>)}</ol></div>}
    {(i.action || children) && <div className="do">{i.action && <>대응: {i.action} </>}{children}</div>}</div>;
}

export function Nav({ step, user, first, enabled, onLogout }:
  { step: number; user: string; first: string | null; enabled: boolean; onLogout: () => void }) {
  const items: [number, string, string][] = [[1, "포트폴리오", "#/portfolio"], [2, "가이던스", `#/guidance/${first}`],
    [3, "실적·인사이트", `#/results/${first}`], [4, "리스크 보고서", "#/report"]];
  return <nav className="nav" aria-label="주 메뉴">
    <button className="home" onClick={() => go("#/")} aria-label="홈: 처음 화면으로">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"
        strokeLinejoin="round" aria-hidden="true"><path d="M3 11.5 12 4l9 7.5" /><path d="M5.5 10v9.5h13V10" /></svg>홈</button>
    <div className="steps">{items.map(([n, label, href]) =>
      <button key={n} className={step === n ? "on" : ""} aria-current={step === n ? "page" : undefined}
        disabled={n > 1 && !enabled} onClick={() => go(href)}>{n} {label}</button>)}</div>
    <span className="user">{user} · <button onClick={onLogout}>사용자 바꾸기</button></span></nav>;
}

export function Rail({ holdings, current, base }: { holdings: Holding[]; current: string; base: string }) {
  return <div className="pane"><h2>보유 종목</h2><div className="rail">{holdings.map((h) =>
    <button key={h.ticker} className={`${h.ticker === current ? "on" : ""} ${h.risk.risk_status === "not_covered" ? "dim" : ""}`}
      onClick={() => go(`#/${base}/${h.ticker}`)}>{h.ticker} <Pill v={riskLabel(h.risk)} /></button>)}</div></div>;
}
