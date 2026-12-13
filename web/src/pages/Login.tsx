import { useState } from "react";
import { api, USERS } from "../api";
import { useAsync } from "../hooks";

// 배경: 뉴욕증권거래소(월스트리트). 바꾸려면 Vercel 환경 변수 VITE_LOGIN_BG에 이미지 주소를 넣는다.
const BG = import.meta.env.VITE_LOGIN_BG
  || "https://commons.wikimedia.org/wiki/Special:FilePath/NYC_-_New_York_Stock_Exchange.JPG?width=1920";
const BG_PAGE = "https://commons.wikimedia.org/wiki/File:NYC_-_New_York_Stock_Exchange.JPG";

/** S-01 처음 화면. 발표용 고정 사용자 3명 중 하나를 고른다. 화면이 열리면 /status를 불러 잠든 서버를 깨운다. */
export default function Login({ user, onLogin }: { user: string | null; onLogin: (userId: string) => void }) {
  const [id, setId] = useState(user ?? USERS[0].id);
  const st = useAsync("status", api.status);
  return <div className="login-wrap" style={{ ["--login-bg" as string]: `url("${BG}")` }}>
    <section className="intro" aria-label="서비스 소개">
      <div className="eyebrow">미국 상장사 가이던스 추적과 리스크 관리</div>
      <h1>경영진이 제시한 목표, 실적으로 지켜졌습니까?</h1>
      <div className="intro-grid">
        <div><h2>배경</h2><p>미국 상장사는 실적을 발표할 때 다음 분기와 연간 목표(가이던스)를 함께 공시합니다. 주가는 이 목표에 먼저 반응하지만, 목표가 지켜졌는지는 몇 달 뒤 실적이 나와야 알 수 있습니다.</p></div>
        <div><h2>시장의 문제</h2><p>가이던스와 실제 실적은 서로 다른 공시에 흩어져 있어 투자자가 직접 맞춰 보기 어렵습니다. 어느 기업이 목표를 자주 놓치는지, 기간 중에 목표를 낮췄는지 한눈에 볼 방법이 없습니다.</p></div>
        <div><h2>서비스 목적</h2><p>SEC 공시에서 가이던스를 뽑아 이후 실적과 대조하고 이행 여부를 판정합니다. 보유 종목마다 신뢰도와 리스크 등급, 다음에 확인할 시점과 기준선을 보여 줍니다.</p></div>
      </div>
    </section>
    <form className="pane login" onSubmit={(e) => { e.preventDefault(); onLogin(id); }}>
      <div style={{ fontSize: 24, fontWeight: 700 }}>CallWatch</div>
      <div className="muted">기업의 가이던스를 추적하고 검증합니다.</div>
      <label className="small muted" htmlFor="user" style={{ textAlign: "left" }}>사용자 선택</label>
      <select id="user" value={id} onChange={(e) => setId(e.target.value)} autoFocus>
        {USERS.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
      </select>
      <button className="btn" type="submit">시작하기</button>
      <div className="small muted" role="status">
        {st.loading && "서버 준비 중입니다 (처음에는 최대 1분)…"}
        {st.data && `서버 준비 완료${st.data.as_of ? ` · 데이터 기준 ${st.data.as_of}` : ""}`}
        {st.error && <>서버에 연결하지 못했습니다. <button type="button" className="link" onClick={st.reload}>다시 시도</button></>}
      </div>
      <div className="small muted">발표용 화면입니다. 비밀번호 없이 사용자를 고르며, 포트폴리오는 사용자마다 따로 저장됩니다.</div>
    </form>
    {!import.meta.env.VITE_LOGIN_BG && <div className="credit">배경 사진: 뉴욕증권거래소 ·{" "}
      <a href={BG_PAGE} target="_blank" rel="noreferrer">Wikimedia Commons</a></div>}
  </div>;
}
