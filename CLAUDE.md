# CallWatch

미국 상장사의 가이던스를 SEC 공시에서 파싱해 KPI로 만들고, 이후 공시와 실적으로 이행 여부를 판정해 포트폴리오 리스크를 보여주는 서비스. 금융빅데이터분석실습 팀 프로젝트.

- GitHub: https://github.com/kth6449-ops/project_callwatch (공개 저장소)
- 로컬 경로: OneDrive의 `04. 금융 빅데이터 분석/project_callwatch`. 가상환경은 동기화 충돌을 피하려고 OneDrive 밖 `~/.venvs/callwatch`에 둔다
- 기획서: `docs/CallWatch 프로젝트 기획서 초안_v3.0.html` (문서ID BSL-CW-PLN-001). 이 파일과 기획서가 다르면 기획서가 우선이다.
- 참고용 기존 구현: https://github.com/haedallab/CallWatch
- 데모데이: 2026-12-09

## Claude의 작업 방식

Graham이 B파트를 직접 구현하며 배우는 중이다. 요청이 없는 한 Claude는 구현 코드를 대신 작성하지 않는다.

- 단계마다 무엇을 만들지와 필요한 개념을 먼저 설명한다.
- Graham이 작성한 코드를 리뷰하고, 오류의 원인을 설명한다.
- 막히면 힌트부터 준다. 코드는 Graham이 요청할 때만 보여준다.
- 설정 파일, 문서, 폴더 골격처럼 학습 대상이 아닌 것은 요청받으면 작성한다.
- 설명은 한국어로 한다.

## 저장소 규칙

- `main`에는 PR로만 합친다. 직접 push하지 않는다.
- 파트별 브랜치에서 작업한다. B파트는 `feat/embedding`.
- API 키와 DB 주소는 `.env`에만 둔다. 커밋하지 않는다. `.env.example`에는 키 이름만 적고 값은 비운다.
- 공개 저장소다. 커밋 전에 `git status`로 `.env`, `.venv/`, 개인 데이터가 포함되지 않았는지 확인한다.
- 파트 사이의 약속은 DB 테이블과 API 스키마 두 가지다. 이 둘을 바꿀 때는 영향받는 파트와 먼저 협의한다.

## 폴더 구조

```
project_callwatch/
├── backend/
│   ├── app/
│   │   ├── collect/     A파트 (수집·저장)
│   │   ├── pipeline/    B파트 (청크·임베딩·검색)
│   │   ├── engine/      C파트 (판정·점수·리스크)
│   │   └── api/         D파트 (FastAPI)
│   ├── tests/
│   └── requirements.txt
├── web/                 D파트 (화면)
├── data/samples/        연습용 공시 텍스트 (커밋 제외)
├── docs/                기획서
├── .env.example
└── .gitignore
```

## 개발 환경

- 가상환경: `source ~/.venvs/callwatch/bin/activate` (Mac, Python 3.15). VS Code 인터프리터도 `~/.venvs/callwatch/bin/python`으로 지정
- 의존성: `pip install -r backend/requirements.txt`
- 비밀값: `cp .env.example .env` 후 값을 채운다

## 스택

Python + FastAPI, TypeScript + React 18 + Vite, PostgreSQL(Supabase) + pgvector(HNSW, 코사인), Gemini API(Flash 계열), SEC EDGAR API(httpx, BeautifulSoup). 배포는 Vercel, Render, Supabase 무료 등급.

SEC 요청은 연락처가 담긴 User-Agent 헤더를 넣고 초당 10회 이하로 보낸다.

## 파트별 작업

담당자는 미정이다(기획서 12장 결정 사항 8번). Graham은 B파트를 맡는다.

### A. 데이터 수집·저장 (`backend/app/collect/`)

- 범위: EDGAR 커넥터, 문서 파서, 상장 종목 목록, 스케줄러, DB 스키마와 마이그레이션
- 데모 전: 정규화 스키마 설계와 마이그레이션, pgvector 설정과 벡터 테이블, 경영진 발언·전략 절 파서(8-K 첨부, 10-K), 주 1~2회 정기 수집, 상장 종목 목록 적재와 서비스 대상 판정
- 데모 후: 6-K·20-F(외국 기업) 대응
- 산출물: 테이블 정의서, 수집 작업, 적재된 데이터
- 넘겨주는 것: B에 문단과 원문, C에 실적 값과 공시 목록

### B. AI 추출·검색 (`backend/app/pipeline/`)

- 범위: 가이던스 추출(규칙 + LLM), 임베딩, 벡터 검색, RAG 질의응답, 모델 비교
- 데모 전: 평가 세트 작성과 경량 LLM 비교, 임베딩 배치 파이프라인, 벡터 검색으로 RAG 교체, 경영진 발언·전략 서술 요약 추출
- 데모 후: 가이던스와 근거 문단 매칭
- 산출물: 임베딩 작업, 검색 모듈, 평가 세트와 모델 비교표
- 넘겨주는 것: C에 구조화된 가이던스와 근거 후보, D에 질의응답 API

구현 순서 (단계마다 눈으로 확인할 결과가 하나씩 나온다):

백엔드가 비어 있어 B파트가 최소한의 수집(2.5)과 실행기(3.5), API(6.5)도 만든다. 2.5는 A파트 영역이므로 `collect/`에 두고 A파트가 나중에 교체할 수 있게 함수 모양을 단순하게 유지한다.

| 순서 | 만들 것 | 확인할 결과 | 상태 |
|---|---|---|---|
| 0 | Gemini 키 점검 (`scripts/check_gemini.py`, 제공됨) | 차원 768, 유사도 비교 | 키 발급 중 |
| 1 | 공시 텍스트를 청크로 자르는 함수 (`pipeline/chunk.py`) | 청크 개수와 내용 출력 | 시작 전 |
| 2 | 청크 묶음을 임베딩하는 함수 (`pipeline/embed.py`) | 벡터가 돌아옴 | |
| 2.5 | EDGAR에서 실적 보도자료 받기 (`collect/edgar.py`) | 티커로 Ex-99.1 텍스트 확보 | |
| 3 | 청크와 벡터를 DB 테이블에 저장 (`pipeline/store.py`) | DB에서 행 조회 | DB 키 대기 |
| 3.5 | 수집→청크→임베딩→저장 실행기 (`pipeline/run.py`) | 명령 한 줄로 종목 적재 | |
| 4 | 질문을 벡터로 바꿔 가까운 청크 5개 찾기 (`pipeline/search.py`) | 질문에 맞는 문단이 나옴 | |
| 5 | 평가 질문 20개로 적중률 측정 (`pipeline/eval.py`) | Hit@5, MRR | |
| 6 | 찾은 청크를 근거로 LLM이 답하게 하기 (`pipeline/rag.py`) | 근거 번호가 붙은 답변 | |
| 6.5 | 검색·질의응답 API (`api/main.py`, FastAPI) | Swagger에서 호출 성공 | |
| 7 | 한국어 서술 요약, LLM 비교 | 모델별 비교표 | |

모듈은 `backend/`에서 `python -m app.pipeline.chunk`처럼 실행한다. 그래야 `from app.pipeline.chunk import chunk_text` 같은 import가 동작한다.

1단계 조건: 조각은 약 900자 이내. 문단 경계에서 나눈다. 한 문단이 900자를 넘으면 자르되 앞 조각의 끝 150자가 다음 조각 앞에 겹치게 한다.

### C. 판정·리스크 엔진 (`backend/app/engine/`)

- 범위: 회계 달력 정렬, 이행 판정, 진행률 신호, 가이던스 수정 이력, 신뢰도, 리스크 등급, 주가 반응
- 데모 전: 연중 진행률 신호, 가이던스 상향·하향 이력, 리스크 등급 산정(발생가능성 × 영향도)
- 데모 후: 비GAAP 조정표 대조, 정성·일정 가이던스 판정
- 산출물: 판정 규칙서, 점수 산식, 회귀 테스트
- 넘겨주는 것: D에 판정·점수·등급

### D. 서비스·UI (`backend/app/api/`, `web/`)

- 범위: API, 화면, 포트폴리오, 모니터링 피드, 발표 모드, 배포와 운영
- 데모 전: API 확장(종목 검색, 리스크, 피드), 전 종목 검색과 서비스 외 기업 표시, 리스크 화면, 모니터링 피드와 진행률 표시, 배포·시연 준비·리허설
- 산출물: 배포된 서비스, API 문서, 발표 자료
- 받는 것: A·B·C의 결과를 API 스키마로 받는다

## 정해지지 않은 것

- 임베딩 모델과 차원: Graham이 결정한다. 권고는 Gemini `gemini-embedding-001`, 768차원(GPU 불필요, 질의 임베딩도 API로 처리). 기획서의 bge-m3(1,024차원)와 다르므로 확정하면 기획서 06·09장을 갱신하고, 벡터 테이블을 `vector(768)`로 만든다.
- DB: 송수원이 Supabase로 구축 중이다(저장소 collaborator). 접속 정보를 받으면 `.env`의 `DATABASE_URL`에 넣는다. 3단계부터 필요하다.
- Gemini API 키: Graham이 발급해 `.env`의 `GEMINI_API_KEY`에 넣는다.
- 시작점: 빈 저장소에서 시작했다. C·D파트가 기존 `haedallab/CallWatch` 코드를 가져올지는 팀 결정.
