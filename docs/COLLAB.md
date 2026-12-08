# CallWatch 협업 보드

파트 사이의 요청, 결정 대기, 인터페이스 합의, 결정 기록을 한곳에 둔다. 저장소 규칙과 폴더 소유는 `CLAUDE.md`를 본다.

**쓰는 법**

- 자기 파트 줄은 직접 고친다. 다른 파트에 부탁할 것은 "요청"에 새 줄을 추가한다.
- 번호는 이어서 붙이고 지우지 않는다. 끝난 항목은 상태만 `완료`로 바꾸고, 결정된 것은 "결정 기록"으로 옮긴다.
- 날짜는 `MM-DD`로 쓴다(2026년).
- 이 파일만 고치는 변경은 `docs/...` 브랜치에서 PR로 올린다. 급하면 PR 설명에 "COLLAB만 변경"이라고 쓰고 바로 병합해도 된다.

## 1. 담당과 진행 상태

| 파트 | 담당 | 브랜치 | 지금 하는 일 | 막힌 것 | 갱신 |
|---|---|---|---|---|---|
| A 데이터 수집·저장 | 송수원 | `feat/collect` | A 코드 PR #4(`feat/collect`): 스키마 001~003, 수집기, 종목 목록, 정기 수집, 기획서 07장 소스(10-K/10-Q 본문 구간, 8-K 7.01·8.01, 주가). Codex 리뷰 반영(12-06). Supabase에 주요 8종목 2년·S&P 500 경량 적재 | 정기 수집은 R-009 필요 | 12-06 |
| B AI 추출·검색 | Graham | `feat/embedding` | 2·3·4단계 완료(12-09): 주요 8종목 문단 4,475개 임베딩, `search.py`로 검색 확인. 검색 필터 버그 발견(R-012) | R-012 수정 전에는 나머지 13,987개 임베딩 보류 | 12-09 |
| C 판정·리스크 | 미정 | `feat/engine` | | | |
| D 서비스·UI | 미정 | `feat/api`, `feat/web` | | | |

## 2. 요청

| ID | 날짜 | 요청 → 받는 쪽 | 내용 | 필요 시점 | 상태 |
|---|---|---|---|---|---|
| R-012 | 12-09 | B → A (알림) | `match_chunks`·`hybrid_search`의 종목 필터 누락: HNSW가 전체에서 후보 40개(`ef_search`)를 먼저 뽑고 cik로 거르기 때문에 5개를 요청해도 적게 나온다(NVDA 한국어 질문 2개). 종목이 늘수록 0개가 된다. `hnsw.iterative_scan = strict_order`로 5개 확인. B가 마이그레이션 004로 두 함수에 설정을 붙인다. 적용 전 A에 공유 | 나머지 임베딩 전 | 진행 |
| R-011 | 12-06 | A → B | 검색 함수 소유: `match_chunks`·`hybrid_search`는 A가 002/003에 미리 만들어 둔 것. 검색 로직은 B 범위이므로 B가 고칠 때 새 마이그레이션으로 가져가면 됨. A는 벡터 열·인덱스·`document_section`까지만 책임 | B 4단계 전 | 진행 (12-09): 4단계에서 `match_chunks`의 종목 필터 버그 발견. B가 마이그레이션 004로 가져가 고친다(R-012) |
| R-010 | 12-06 | A → B·C | 실적 지표 이름: `actual.metric`은 `eps`(희석 EPS)로 저장 중. 3.2 제안의 `eps_diluted`와 하나로 맞추기. 나머지 이름은 3.2 예시와 같음 | B 가이던스 추출 전 | 열림. B 권고: 이미 저장 중인 `eps`로 통일하고 3.2를 고친다 |
| R-009 | 12-06 | A → 저장소 관리자 | Actions Secrets 등록: `DATABASE_URL`(Supabase Session pooler), `SEC_USER_AGENT`. 정기 수집(`collect.yml`)에 필요 | 12-08 | 완료 (12-09): Graham이 `DATABASE_URL`, `SEC_USER_AGENT` 등록 |
| R-008 | 12-06 | A → B | 문단 분할은 B 범위로 정리. A는 원문(`raw_document`)과 구간 위치(`document_section`)까지 넘긴다. 11-29에 A가 미리 만든 문단 18,462개(임베딩 없음)를 비울지, B 결과와 비교용으로 둘지 결정. B 1단계 실습용 실제 문서는 `raw_document`에서 바로 꺼내 쓸 수 있음(NVDA 8-K 등) | B 3단계 전 | 완료 (12-09): 기존 문단 유지하고 임베딩. 결정 기록 참고 |
| R-001 | 12-05 | B → A | Supabase 접속 정보(`DATABASE_URL`) 공유. 저장소에 올리지 말고 개인 메시지로 전달 | B 3단계 전 (12-06) | 완료 (12-09): B가 `backend/scripts/check_db.py`로 접속 확인 (PostgreSQL 17.12, pgvector 0.8.2) |
| R-002 | 12-05 | B → A | `document_chunk` 테이블과 pgvector 확장 생성. 제안 스키마는 3.1 | 12-06 | 완료 (12-09 B 확인): 테이블·768차원·`text_hash`·HNSW 인덱스가 003으로 반영됨. `text_hash` NOT NULL 전환은 R-008 결정 후 |
| R-003 | 12-05 | B → A | B가 `collect/edgar.py`에 실적 보도자료 수집 임시 구현을 먼저 만든다. A가 정식 구현으로 교체 | 알림 | 완료 (12-06): A 정식 구현을 `feat/collect`로 올림. B 2.5단계는 `raw_document`·`document_section`을 읽으면 됨 |
| R-004 | 12-05 | B → C | `guidance` 테이블 형식 합의(지표 이름 목록, 기간 표기). 제안은 3.2 | B 가이던스 추출 전 | 열림 |
| R-005 | 12-05 | B → D | `/search`, `/ask` 응답 JSON 합의. 제안은 3.3 | B 6.5단계 전 | 열림 |
| R-006 | 12-05 | Graham → 전원 | main을 받아 각자 파트 브랜치를 만들고, `.env.example`을 `.env`로 복사 | 즉시 | 열림 |
| R-007 | 12-06 | B → 전원 | 평가 세트 정답 달기 분담 검토: 질문 20개와 정답 문단을 1인당 5개씩. 기획서의 판정 20건은 C와 겹침 | B 5단계 전 | 제안 (분담 여부 미정) |

R-001~R-006 메시지 전송 여부는 12-06 기준 기록되지 않았다. 보냈으면 상태를 `보냄`으로 바꾼다.

## 3. 인터페이스 합의

상태: `제안` → `합의` → `반영`(마이그레이션이나 코드에 들어감). 합의된 뒤에 바꾸려면 요청을 새로 올린다.

### 3.1 document_chunk (A ↔ B) · 반영

```sql
create extension if not exists vector;

create table document_chunk (
  id           bigserial primary key,
  cik          text    not null,
  accession    text    not null,   -- 접수번호
  section      text,               -- 예: ex99_outlook, 10k_item7
  chunk_index  int     not null,
  text         text    not null,
  text_hash    text    not null,   -- 내용이 같으면 재임베딩 생략
  embedding    vector(768),
  created_at   timestamptz default now(),
  unique (accession, chunk_index)
);
create index on document_chunk using hnsw (embedding vector_cosine_ops);
```

**A 의견 (12-06)**: 테이블은 이미 Supabase에 있고(001), 003에서 768차원과 `text_hash`를 반영했다. 다른 점은 세 가지다.

- 유일 키는 `(document_id, chunk_index)`. 공시 하나에 문서가 여럿(보도자료, CFO 코멘터리 등)이라 `(accession, chunk_index)`는 겹친다.
- `document_id`, `char_start`, `char_end`가 필수다. 원문 위치가 있어야 인용 확인과 화면 하이라이트를 할 수 있다.
- `section` 값은 `outlook`·`quote`·`business`·`mdna`·`results`·`other`. A가 `document_section`에 구간을 넣으므로, 문단을 구간 안에서 나누면 section을 그대로 물려받는다.

상세: `docs/table_definitions.md`.

**B 확인 (12-09)**: A 안으로 합의. B는 임베딩할 때 `embedding`, `embed_model`(`gemini-embedding-001`), `embedded_at`을 채운다. DB는 768차원만 강제하고 모델 이름은 확인하지 않으므로, 한 열에 다른 모델의 벡터를 섞지 않는다. 문서는 `RETRIEVAL_DOCUMENT`, 질문은 `RETRIEVAL_QUERY`로 임베딩한다.

### 3.2 guidance (B ↔ C) · 제안

기획서 06장 컬럼을 따른다: `id, cik, metric, period, low, high, basis, segment, quote, source_accession, announced_at`. 합의할 것:

- `metric` 값 목록: 예) `revenue`, `gross_margin`, `operating_income`, `eps_diluted`, `capex`
- `period` 표기: 예) `FY2026Q4`, `FY2026` (회사 회계연도 기준. 실제 날짜 변환은 C의 `align.py`)
- `basis`: `GAAP` 또는 `non-GAAP`

### 3.3 검색·질의응답 API (B ↔ D) · 제안

```
GET  /search?q=...&ticker=AAPL&k=5
  → [{ "accession", "section", "chunk_index", "text", "distance", "url" }]

POST /ask  { "question": "...", "ticker": "AAPL" }
  → { "answer": "... [1] ...", "sources": [{ "n": 1, "accession", "text", "url" }] }
```

## 4. 미확인·결정 대기

| ID | 질문 | 결정할 사람 | 기한 | 권고 |
|---|---|---|---|---|
| Q-001 | 파트별 담당자 확정 (기획서 12장 #8) | 팀 | 12-05 | 이 보드 1장에 이름을 채운다 |
| Q-002 | 데모데이 12-09 확인 | 팀 | 12-05 | |
| Q-003 | 임베딩 모델·차원 | Graham | 12-06 | 확정 (12-09) → 결정 기록. 기획서 06·09장 갱신은 남음 |
| Q-004 | C·D가 기존 `haedallab/CallWatch` 코드를 가져올지 | C·D 담당 | 12-06 | 판정·화면은 가져오는 쪽이 빠르다 |
| Q-005 | main 보호 규칙의 승인 인원 | Graham | 12-05 | 데모 전까지 0~1명 |
| Q-006 | 기획서 12장의 나머지 결정(#1 종목 수, #4 리스크 산식, #5 갱신 주기, #6 외국 기업, #7 어닝콜 기능) | 팀 | 12-06 | 기획서 권고안을 그대로 채택 |

12-09 기준 Q-002(데모일)·Q-005·Q-006이 열려 있다. 기획서상 데모일이 12-09이므로 Q-002를 먼저 확인한다.

## 5. 결정 기록

| 날짜 | 결정 | 결정자 | 근거·비고 |
|---|---|---|---|
| 12-06 | A 담당 송수원 확정. 문단 분할·임베딩은 B, A는 원문과 구간(`document_section`)까지 | 송수원 | CLAUDE.md 폴더 소유(청크는 `pipeline/`). R-008 |
| 12-04 | 저장소 `kth6449-ops/project_callwatch`, 빈 저장소에서 시작, main은 PR로만 병합 | Graham | |
| 12-05 | 프로젝트 골격 병합 (PR #1) | Graham | 폴더 구조, `.gitignore`, `.env.example`, 기획서 |
| 12-05 | 규칙은 `CLAUDE.md`, 협업 사항은 `docs/COLLAB.md`로 분리 | Graham | |
| 12-05 | Gemini 임베딩 연결 확인 | Graham | 768차원. 영어 원문 ↔ 한국어 같은 뜻 0.922, 무관한 문장 0.720 |
| 12-05 | 협업 보드 병합 (PR #2), 파트별 폴더(`core`, `db/migrations`, `eval`, `tests/*`, `.github/workflows`) 추가 | Graham | |
| 12-09 | 임베딩은 Gemini `gemini-embedding-001` 768차원, 코사인 (Q-003) | Graham | A 마이그레이션 003으로 DB에 반영된 것을 B가 확인 |
| 12-09 | B 2.5단계(EDGAR 임시 수집) 취소. B는 A의 `raw_document`·`document_section`·`document_chunk`를 읽는다 | Graham | R-003 |
| 12-09 | A가 만든 기존 문단 18,462개를 유지하고 그대로 임베딩 (R-008) | Graham | 최대 899자로 900자 규칙에 맞음. B의 분할 방식은 5단계 적중률로 따로 비교 |
| 12-09 | 임베딩 설정: 묶음 50개, 재시도 5회, 지수 백오프 2초부터, 끝까지 실패하면 멈춤. 주요 8종목 먼저 | Graham | 실측: 문단당 약 185토큰, 4,375개가 3분(재시도 없음). 한도가 넉넉해 묶음 100 검토 중 |
| 12-09 | 검색은 A의 `match_chunks` 사용(4단계). 질문은 한국어도 가능 | Graham | NVDA 영어·한국어 질문 1·2위 동일, 유사도 0.716 / 0.708 |

## 6. 작업 재개 메모

작업을 멈출 때 자기 파트의 "다시 시작할 곳"을 남긴다. 다시 시작할 때 이 절부터 읽는다.

### A파트 (송수원) · 12-06

- PR: #4 `feat/collect`(A 코드, 기획서 07장 소스·Codex 리뷰 반영 포함), #5 `docs/collab-a`(이 갱신). Supabase에는 003까지 적용
- 적재 명령: `python -m app.collect.jobs --featured` / `--universe` / `--sp500`. 정기 수집은 `.github/workflows/collect.yml`(R-009 Secrets 필요)
- 다음 작업: 정기 수집 1회 확인(R-009 후), Codex 리뷰 남은 항목(출처 컬럼 일관성 제약, 기업별 대표 티커 1개 제약, 7.01 실적 판정을 공시 단위로) 검토, C 담당 확정 시 가이던스 적재와 판정 테이블 연결

### B파트 (Graham) · 12-09 (2)

**환경**

- 저장소: OneDrive의 `04. 금융 빅데이터 분석/project_callwatch`, 작업 브랜치 `feat/embedding`
- 터미널에서 `cw`를 입력하면 프로젝트 폴더로 이동하고 가상환경이 켜진다.
- `.env`: `GEMINI_API_KEY`, `DATABASE_URL`, `SEC_USER_AGENT` 입력 완료. 점검: `python backend/scripts/check_gemini.py`, `python backend/scripts/check_db.py`
- `DATABASE_URL`은 관리자 계정이라 모든 테이블을 바꿀 수 있다. B 코드는 `document_chunk`의 `embedding`, `embed_model`, `embedded_at`만 쓴다. 데모 후 송수원과 비밀번호를 바꾼다(채팅에 노출됨).
- Supabase 대시보드: 초대 수락했으나 프로젝트가 보이지 않음. GitHub 로그인 계정의 이메일(Account preferences)로 재초대 요청 중. DB 작업은 `.env` 주소로 대시보드 없이 가능하다.

**진행**

| 단계 | 상태 | 파일 |
|---|---|---|
| 0 Gemini 키 점검 | 완료 | `scripts/check_gemini.py` |
| 1 청크 분할 | 보류(R-008로 기존 문단 사용). 실습용 `chunk.py`는 커밋 전, 본문 비어 있음 | `pipeline/chunk.py` |
| 2 임베딩 | 완료 | `pipeline/embed.py` |
| 3 저장 | 완료. 주요 8종목(AMZN, CRM, HD, LLY, META, NVDA, PG, WMT) 4,475개, 모두 768차원·`gemini-embedding-001` | `pipeline/store.py` |
| 4 검색 | 완료. 단 종목 필터 버그(R-012) 수정 필요 | `pipeline/search.py` |
| 나머지 13,987개 임베딩 | R-012 수정 후 `python -m app.pipeline.store --all` | |

**4단계에서 확인한 것**

- 검색 결과 상위가 모두 `outlook` 섹션이고 실제 매출·EPS 전망 숫자를 담고 있다.
- 최신순이 아니다: NVDA 1위는 2025-11 공시, 가장 최근 2026-08 공시는 3위. 6단계에서 날짜를 함께 쓰거나 `p_since`로 거른다.
- 상위 5개의 유사도가 0.703~0.716에 몰려 순위가 불안정하다. 5단계 적중률로 측정한다.
- WMT 전망은 표가 `| Adj. EPS | $2.75 to $2.85 |`처럼 글자로 풀려 있다. 6단계 답변 품질에 영향이 있으면 A 파서와 협의한다.
- 768차원 벡터는 길이가 1이 아니다(0.57~0.59). 코사인 거리에서는 문제없지만 내적(`<#>`)으로 바꾸면 정규화가 필요하다.

**다시 시작할 곳: R-012 검색 필터 수정**

1. `search.py`에서 쿼리 전에 `conn.execute("set hnsw.iterative_scan = strict_order")`를 넣고, `python -m app.pipeline.search NVDA "다음 분기 매출 전망"`이 5개를 돌려주는지 확인한다.
2. 마이그레이션 `backend/db/migrations/004_search_iterative_scan.sql`로 `match_chunks`·`hybrid_search`에 같은 설정을 붙인다. 적용 방법은 A의 `app/core/migrate.py`를 따른다. 적용 전 송수원에게 알린다.
3. 나머지 13,987개 임베딩: `python -m app.pipeline.store --all`
4. 5단계: 평가 질문 20개로 Hit@5, MRR 측정 (R-007 분담 여부 결정)

**Graham이 결정할 것**

| 무엇 | 선택지 | 언제 |
|---|---|---|
| R-012 고치는 방법 | `search.py` 세션 설정만 / 마이그레이션 004로 함수 수정(권고) / 인덱스 없이 전수 비교 | 나머지 임베딩 전 |
| 묶음 크기 | 50 유지 / 100으로 변경(작업 폴더에서 수정했고 커밋 전) | 다음 커밋 |
| 최신 공시 우선 | `p_since` 날짜 필터 / 6단계에서 LLM이 날짜로 판단 | 6단계 전 |
| R-010 지표 이름 | `eps`(권고) / `eps_diluted` | 가이던스 추출 전 |
| R-007 평가 세트 분담 | 팀과 나눔 / 혼자 | 5단계 전 |
