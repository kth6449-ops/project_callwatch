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
      <div className="brand">CallWatch</div>
      <h1><span className="says">“올해는 두 자릿수 성장을 자신합니다.”</span>그 약속, 지켜졌는지 확인해 보셨나요?</h1>
      <p className="lead">
        <span>실적 발표 때마다 경영진은 다음 분기와 올해의 목표를 내놓고, 주가는 그 말에 먼저 움직입니다.</span>
        <span>하지만 석 달 뒤 그 숫자가 정말 지켜졌는지까지 챙기기는 쉽지 않습니다.</span>
        <span>약속은 지난 공시에, 결과는 새 공시에 따로 있고, 챙겨야 할 종목은 한둘이 아니니까요.</span>
      </p>
      <p className="turn">그래서 CallWatch가 대신 맞대어 봅니다.</p>
      <ul className="flow">
        <li><b>약속을 기록합니다</b><span>SEC 공시에서 경영진의 가이던스를 숫자로 뽑아 둡니다.</span></li>
        <li><b>실적으로 확인합니다</b><span>결과가 나오면 지켰는지, 얼마나 벗어났는지 판정합니다.</span></li>
        <li><b>먼저 볼 종목을 알려 드립니다</b><span>내 포트폴리오에서 약속을 자주 놓치는 기업과 다음 확인 시점을 짚어 드립니다.</span></li>
      </ul>
    </section>
    <form className="pane login" onSubmit={(e) => { e.preventDefault(); onLogin(id); }}>
      <div style={{ fontSize: 19, fontWeight: 700 }}>내 보유 종목은 약속을 지키고 있을까요?</div>
      <div className="muted">사용자를 고르고 포트폴리오를 담아 확인해 보세요.</div>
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
    <div className="credit">이행 판정과 리스크 등급은 주요 8개 종목, 공시 질의응답은 400여 개 종목을 지원합니다. SEC 공시에 기반한 정보이며 투자 권유가 아닙니다.</div>
    {!import.meta.env.VITE_LOGIN_BG && <div className="credit">배경 사진: 뉴욕증권거래소 ·{" "}
      <a href={BG_PAGE} target="_blank" rel="noreferrer">Wikimedia Commons</a></div>}
  </div>;
}
