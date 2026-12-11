import { useState } from "react";
import { api } from "../api";
import { useAsync } from "../hooks";

/** S-01 로그인(형식상). 화면이 열리면 /status를 불러 잠든 서버를 깨운다. */
export default function Login({ user, onLogin }: { user: string | null; onLogin: (name: string) => void }) {
  const [name, setName] = useState(user ?? "");
  const st = useAsync("status", api.status);
  return <main><form className="pane login" onSubmit={(e) => { e.preventDefault(); onLogin(name.trim() || "게스트"); }}>
    <div style={{ fontSize: 24, fontWeight: 700 }}>CallWatch</div>
    <div className="muted">기업의 가이던스를 추적하고 검증합니다.</div>
    <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="이름 또는 별명"
      aria-label="이름 또는 별명" maxLength={20} autoFocus />
    <button className="btn" type="submit">시작하기</button>
    <div className="small muted" role="status">
      {st.loading && "서버 준비 중입니다 (처음에는 최대 1분)…"}
      {st.data && `서버 준비 완료${st.data.as_of ? ` · 데이터 기준 ${st.data.as_of}` : ""}`}
      {st.error && <>서버에 연결하지 못했습니다. <button type="button" className="link" onClick={st.reload}>다시 시도</button></>}
    </div>
    <div className="small muted">데모용 로그인입니다. 비밀번호를 받지 않으며, 포트폴리오는 이 브라우저에만 저장됩니다.</div>
  </form></main>;
}
