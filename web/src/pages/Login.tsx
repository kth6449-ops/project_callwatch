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
