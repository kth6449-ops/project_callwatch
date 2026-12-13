# CallWatch 화면 (D)

React 18 + Vite + TypeScript. 화면설계서 `docs/CallWatch UI 화면설계서_v1.0.html`(BSL-CW-UI-001)의 5개 화면이다.
API 응답 모양은 `docs/COLLAB.md` 3.3(검색·질의응답), 3.4(종목·포트폴리오)를 따른다.

| 주소 | 화면 | 파일 |
|---|---|---|
| `#/` | S-01 처음 화면 (사용자 선택, 서버 깨우기) | `src/pages/Login.tsx` |
| `#/portfolio` | S-02 나의 포트폴리오 | `src/pages/Portfolio.tsx` |
| `#/guidance/:ticker` | S-03 가이던스 | `src/pages/Guidance.tsx` |
| `#/results/:ticker` | S-04 실적과 인사이트 | `src/pages/Results.tsx` |
| `#/report` | S-05 리스크 분석 보고서 | `src/pages/Report.tsx` |

공통: `src/api.ts`(API 호출과 타입), `src/format.ts`(표기, 인사이트·대응 문구 규칙), `src/components/`(내비게이션, 근거 원문 패널, 질의응답).
처음 화면에서 발표용 고정 사용자(유저 1~3)를 고른다. 포트폴리오는 사용자마다 서버(DB `portfolio_holding`)에 따로 저장되고, 고른 사용자만 브라우저에 기억한다.
인사이트와 대응 방안은 `src/insights.ts`가 가이던스·판정·점수 데이터에서 계산한다(LLM이 쓰지 않는다).

## 로컬 실행

```bash
# 1) API (다른 터미널, backend 폴더에서. .env에 DATABASE_URL·GEMINI_API_KEY 필요)
uvicorn app.api.main:app --reload            # http://127.0.0.1:8000/docs

# 2) 화면
cd web
cp .env.example .env.local                   # VITE_API_URL=http://127.0.0.1:8000
npm install
npm run dev                                  # http://localhost:5173
```

`npm run build`는 타입 검사(tsc) 후 `dist/`에 정적 파일을 만든다.

## Vercel 배포

1. Vercel → Add New → Project → 이 저장소 선택
2. Root Directory를 `web`으로 지정 (Framework Preset은 Vite로 자동 인식)
3. Environment Variables에 `VITE_API_URL` = Render의 API 주소 (끝에 `/` 없이)
4. 배포 후 나온 화면 주소를 Render 서비스의 환경 변수 `CORS_ORIGINS`에 넣고 다시 배포한다

화면에 들어가는 값은 API 주소 하나뿐이다. DB 주소와 Gemini 키는 화면에 넣지 않는다.
Render 무료 서버는 잠들어 있으면 첫 응답까지 10~60초가 걸린다. 로그인 화면이 `/status`를 불러 미리 깨운다.
