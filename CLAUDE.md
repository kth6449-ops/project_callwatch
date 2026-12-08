# CallWatch

미국 상장사의 가이던스를 SEC 공시에서 파싱해 KPI로 만들고, 이후 공시와 실적으로 이행 여부를 판정해 포트폴리오 리스크를 보여주는 서비스. 금융빅데이터분석실습 팀 프로젝트.

- GitHub: https://github.com/kth6449-ops/project_callwatch (공개 저장소)
- 기획서: `docs/CallWatch 프로젝트 기획서 초안_v3.0.html` (문서ID BSL-CW-PLN-001). 이 파일과 기획서가 다르면 기획서가 우선이다.
- 협업 보드: `docs/COLLAB.md`. 파트 간 합의, 미확인 사항, 요청은 모두 여기에 쓴다.
- 참고용 기존 구현: https://github.com/haedallab/CallWatch
- 데모데이: 2026-12-09

이 파일에는 프로젝트 전체에 오래 적용되는 규칙만 둔다. 날마다 바뀌는 상태, 결정 대기, 다른 파트에 대한 요청은 `docs/COLLAB.md`에 쓴다.

## 문서 역할

| 문서 | 담는 것 | 바꾸는 사람 |
|---|---|---|
| `CLAUDE.md` | 저장소 규칙, 폴더 소유, 개발 환경, 파트별 범위 | 팀 합의 후 누구나 (PR) |
| `docs/COLLAB.md` | 파트 간 인터페이스 합의, 미확인 사항, 요청, 결정 기록 | 누구나. 자기 파트 줄을 직접 갱신 |
| 기획서 HTML | 목표, 아키텍처, 일정의 기준 | 결정이 기획서와 달라지면 갱신 |

## Claude의 작업 방식

- 설명과 문서는 한국어로 쓴다.
- B파트(Graham)는 직접 구현하며 배우는 중이다. B파트 작업에서는 요청이 없는 한 구현 코드를 대신 작성하지 않는다. 단계마다 무엇을 만들지와 개념을 먼저 설명하고, 작성한 코드를 리뷰하고, 막히면 힌트부터 준다. 설정 파일, 문서, 폴더 골격, 점검 스크립트처럼 학습 대상이 아닌 것은 요청받으면 작성한다.
- 다른 파트의 작업 방식은 해당 담당자가 정한다.
- 결정이나 요청이 생기면 `docs/COLLAB.md`에 적도록 안내한다.
- 세션을 시작하면 `docs/COLLAB.md` 6장(작업 재개 메모)에서 해당 파트의 "다시 시작할 곳"을 먼저 읽는다. 작업을 멈출 때는 그 메모를 갱신한다.

## 저장소 규칙

- `main`에는 PR로만 합친다. 직접 push하지 않는다.
- 브랜치는 `종류/내용`으로 만든다. 파트 기본 브랜치: A `feat/collect`, B `feat/embedding`, C `feat/engine`, D `feat/api`·`feat/web`. 공용 문서는 `docs/...`.
- 커밋 메시지는 `종류: 내용`. 종류는 `feat`, `fix`, `docs`, `chore`, `test`.
- 자기 파트 폴더 밖의 파일을 바꾸는 PR은 해당 소유 파트를 리뷰어로 지정한다.
- API 키와 DB 주소는 `.env`에만 둔다. 코드와 커밋에 넣지 않는다. 코드에서는 `os.getenv("변수이름")`으로 읽는다. `.env.example`에는 키 이름만 적는다.
- 공개 저장소다. 커밋 전에 `git status`로 `.env`, 가상환경, 내려받은 데이터가 포함되지 않았는지 확인한다.
- 파트 사이의 약속은 DB 테이블과 API 스키마 두 가지다. 이 둘을 바꿀 때는 `docs/COLLAB.md`에 먼저 올리고 영향받는 파트의 동의를 받는다.

## 폴더 구조와 소유 파트

```
project_callwatch/
├── backend/
│   ├── app/
│   │   ├── core/          공용  설정 읽기(.env), DB 연결         소유 A
│   │   ├── collect/       A     EDGAR 커넥터, 파서, 종목 목록, 수집 작업
│   │   ├── pipeline/      B     청크, 임베딩, 저장, 검색, RAG, 가이던스 추출, 서술 요약
│   │   ├── engine/        C     기간 정렬, 이행 판정, 진행률, 수정 이력, 신뢰도, 리스크
│   │   └── api/           D     FastAPI 경로와 응답 스키마
│   ├── db/migrations/     A     테이블 생성·변경 SQL (번호순 파일)
│   ├── eval/              B     평가 세트(정답 라벨), 모델 비교 결과
│   ├── scripts/           공용  점검·일회성 스크립트
│   ├── tests/
│   │   ├── collect/       A
│   │   ├── pipeline/      B
│   │   ├── engine/        C     실데이터 회귀 테스트 40건
│   │   └── api/           D
│   └── requirements.txt   공용  추가 시 PR 설명에 적는다
├── web/                   D     React 화면
├── .github/workflows/     A     주 1~2회 정기 수집 (GitHub Actions)
├── data/samples/          개인  연습용 공시 텍스트 (커밋 제외)
├── docs/                  공용  기획서, COLLAB.md, 판정 규칙서, 테이블 정의서
├── .env.example           공용
└── .gitignore             공용
```

파일 수준의 세부 배치 (예정):

| 파트 | 폴더 | 파일 |
|---|---|---|
| A | `app/collect/` | `edgar.py`(티커→CIK, 공시 목록, 원문, XBRL), `parser.py`(Outlook·경영진 발언·Item 1·Item 7 절 분리), `tickers.py`(상장 종목 목록, 서비스 대상 판정), `jobs.py`(정기 수집 진입점) |
| A | `app/core/` | `config.py`(.env 읽기), `db.py`(DB 연결) |
| B | `app/pipeline/` | `chunk.py`, `embed.py`, `store.py`, `search.py`, `rag.py`, `extract.py`(가이던스 추출), `narrative.py`(서술 요약), `run.py`(적재 실행기), `eval.py` |
| C | `app/engine/` | `align.py`(회계 달력), `verdict.py`(이행 판정), `progress.py`(진행률), `revision.py`(수정 이력), `scoring.py`(신뢰도), `risk.py`(리스크 등급) |
| D | `app/api/` | `main.py`(앱), `routes/`(report, portfolio, search, risk, ask), `schemas.py`(응답 모양) |

다른 파트 폴더에 먼저 파일을 만들어야 할 때는 `docs/COLLAB.md`에 적고, 소유 파트가 나중에 교체할 수 있게 함수 모양을 단순하게 둔다.

## 개발 환경

- 가상환경: `source ~/.venvs/callwatch/bin/activate` (Mac, Python 3.15). 저장소가 OneDrive 안에 있어 가상환경은 OneDrive 밖에 둔다. VS Code 인터프리터도 같은 경로로 지정한다.
- 의존성: `pip install -r backend/requirements.txt`
- 비밀값: `cp .env.example .env` 후 값을 채운다. `DATABASE_URL`은 Supabase Session pooler 주소(5432)다.
- 점검: `python backend/scripts/check_gemini.py`(Gemini 키), `python backend/scripts/check_db.py`(DB 접속, pgvector, 테이블. 읽기 전용)
- 모듈 실행: `backend/` 폴더에서 `python -m app.pipeline.chunk`처럼 실행한다. 그래야 `from app.core.config import ...` 같은 import가 동작한다.

## 스택

Python + FastAPI, TypeScript + React 18 + Vite, PostgreSQL(Supabase) + pgvector(HNSW, 코사인), Gemini API(임베딩 `gemini-embedding-001` 768차원, 생성은 Flash 계열), SEC EDGAR API(httpx, BeautifulSoup). 배포는 Vercel, Render, Supabase 무료 등급.

SEC 요청은 연락처가 담긴 User-Agent 헤더(`.env`의 `SEC_USER_AGENT`)를 넣고 초당 10회 이하로 보낸다.

## 파트별 범위

담당자와 진행 상태는 `docs/COLLAB.md`에 있다.

### A. 데이터 수집·저장

- 범위: EDGAR 커넥터, 문서 파서, 상장 종목 목록, 스케줄러, DB 스키마와 마이그레이션
- 데모 전: 정규화 스키마 설계와 마이그레이션, pgvector 설정과 벡터 테이블, 경영진 발언·전략 절 파서(8-K 첨부, 10-K), 주 1~2회 정기 수집, 상장 종목 목록 적재와 서비스 대상 판정
- 데모 후: 6-K·20-F(외국 기업) 대응
- 산출물: 테이블 정의서, 수집 작업, 적재된 데이터
- 넘겨주는 것: B에 문단과 원문, C에 실적 값과 공시 목록

### B. AI 추출·검색

- 범위: 가이던스 추출(규칙 + LLM), 임베딩, 벡터 검색, RAG 질의응답, 모델 비교
- 데모 전: 평가 세트 작성과 경량 LLM 비교, 임베딩 배치 파이프라인, 벡터 검색으로 RAG 교체, 경영진 발언·전략 서술 요약 추출
- 데모 후: 가이던스와 근거 문단 매칭
- 산출물: 임베딩 작업, 검색 모듈, 평가 세트와 모델 비교표
- 넘겨주는 것: C에 구조화된 가이던스와 근거 후보, D에 질의응답 API

구현 순서 (단계마다 눈으로 확인할 결과가 하나씩 나온다. 진행 상태는 COLLAB.md):

| 순서 | 만들 것 | 확인할 결과 |
|---|---|---|
| 0 | Gemini 키 점검 (`scripts/check_gemini.py`) | 차원 768, 유사도 비교 |
| 1 | 청크 분할 (`pipeline/chunk.py`). 입력은 A의 `raw_document`+`document_section` | 청크 개수와 내용 출력 |
| 2 | 임베딩 (`pipeline/embed.py`) | 벡터가 돌아옴 |
| 3 | DB 저장 (`pipeline/store.py`). `document_chunk`의 빈 `embedding`을 채운다 | `v_embedding_queue`에서 embedded 증가 |
| 3.5 | 적재 실행기 (`pipeline/run.py`) | 명령 한 줄로 종목 적재 |
| 4 | 유사도 검색 (`pipeline/search.py`, A가 만든 `match_chunks` 활용) | 질문에 맞는 문단 5개 |
| 5 | 적중률 측정 (`pipeline/eval.py`, `eval/`) | Hit@5, MRR |
| 6 | RAG 답변 (`pipeline/rag.py`) | 근거 번호가 붙은 답변 |
| 6.5 | 검색·질의응답 API (`api/routes/`, D와 협의) | Swagger에서 호출 성공 |
| 7 | 한국어 서술 요약, LLM 비교 | 모델별 비교표 |

임베딩 규칙: 모델 `gemini-embedding-001`, 768차원. 문서는 `RETRIEVAL_DOCUMENT`, 질문은 `RETRIEVAL_QUERY`. 저장할 때 `embed_model`과 `embedded_at`을 함께 채운다. DB는 차원만 검사하고 모델은 검사하지 않으므로 한 열에 다른 모델의 벡터를 섞지 않는다. B 코드가 쓰는 열은 `document_chunk`의 `embedding`, `embed_model`, `embedded_at`뿐이다.

1단계 조건: 조각은 약 900자 이내. 문단 경계에서 나눈다. 한 문단이 900자를 넘으면 자르되 앞 조각의 끝 150자가 다음 조각 앞에 겹치게 한다.

### C. 판정·리스크 엔진

- 범위: 회계 달력 정렬, 이행 판정, 진행률 신호, 가이던스 수정 이력, 신뢰도, 리스크 등급, 주가 반응
- 데모 전: 연중 진행률 신호, 가이던스 상향·하향 이력, 리스크 등급 산정(발생가능성 × 영향도)
- 데모 후: 비GAAP 조정표 대조, 정성·일정 가이던스 판정
- 산출물: 판정 규칙서, 점수 산식, 회귀 테스트
- 넘겨주는 것: D에 판정·점수·등급

### D. 서비스·UI

- 범위: API, 화면, 포트폴리오, 모니터링 피드, 발표 모드, 배포와 운영
- 데모 전: API 확장(종목 검색, 리스크, 피드), 전 종목 검색과 서비스 외 기업 표시, 리스크 화면, 모니터링 피드와 진행률 표시, 배포·시연 준비·리허설
- 산출물: 배포된 서비스, API 문서, 발표 자료
- 받는 것: A·B·C의 결과를 API 스키마로 받는다
