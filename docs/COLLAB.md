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
| B AI 추출·검색 | Graham | `feat/embedding` | DB 접속 확인(12-09). 2단계 `embed.py` → 3단계 `store.py`로 A가 만든 문단 18,462개에 임베딩 채우기 → `match_chunks` 검색 확인 | R-008 결정(B) | 12-09 |
| C 판정·리스크 | 미정 | `feat/engine` | | | |
| D 서비스·UI | 미정 | `feat/api`, `feat/web` | | | |

## 2. 요청

| ID | 날짜 | 요청 → 받는 쪽 | 내용 | 필요 시점 | 상태 |
|---|---|---|---|---|---|
| R-011 | 12-06 | A → B | 검색 함수 소유: `match_chunks`·`hybrid_search`는 A가 002/003에 미리 만들어 둔 것. 검색 로직은 B 범위이므로 B가 고칠 때 새 마이그레이션으로 가져가면 됨. A는 벡터 열·인덱스·`document_section`까지만 책임 | B 4단계 전 | 열림. B 계획: 4단계는 `match_chunks`를 그대로 써서 확인하고, 고칠 일이 생기면 B가 새 마이그레이션으로 가져간다 |
| R-010 | 12-06 | A → B·C | 실적 지표 이름: `actual.metric`은 `eps`(희석 EPS)로 저장 중. 3.2 제안의 `eps_diluted`와 하나로 맞추기. 나머지 이름은 3.2 예시와 같음 | B 가이던스 추출 전 | 열림. B 권고: 이미 저장 중인 `eps`로 통일하고 3.2를 고친다 |
| R-009 | 12-06 | A → 저장소 관리자 | Actions Secrets 등록: `DATABASE_URL`(Supabase Session pooler), `SEC_USER_AGENT`. 정기 수집(`collect.yml`)에 필요 | 12-08 | 열림 |
| R-008 | 12-06 | A → B | 문단 분할은 B 범위로 정리. A는 원문(`raw_document`)과 구간 위치(`document_section`)까지 넘긴다. 11-29에 A가 미리 만든 문단 18,462개(임베딩 없음)를 비울지, B 결과와 비교용으로 둘지 결정. B 1단계 실습용 실제 문서는 `raw_document`에서 바로 꺼내 쓸 수 있음(NVDA 8-K 등) | B 3단계 전 | B 검토 중 (12-09). B 권고: 기존 문단을 유지하고 먼저 임베딩. 기존 문단은 최대 899자로 900자 규칙에 맞음. B의 `chunk.py` 결과는 5단계 적중률로 비교. 결정: Graham |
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

## 6. 작업 재개 메모

작업을 멈출 때 자기 파트의 "다시 시작할 곳"을 남긴다. 다시 시작할 때 이 절부터 읽는다.

### A파트 (송수원) · 12-06

- PR: #4 `feat/collect`(A 코드, 기획서 07장 소스·Codex 리뷰 반영 포함), #5 `docs/collab-a`(이 갱신). Supabase에는 003까지 적용
- 적재 명령: `python -m app.collect.jobs --featured` / `--universe` / `--sp500`. 정기 수집은 `.github/workflows/collect.yml`(R-009 Secrets 필요)
- 다음 작업: 정기 수집 1회 확인(R-009 후), Codex 리뷰 남은 항목(출처 컬럼 일관성 제약, 기업별 대표 티커 1개 제약, 7.01 실적 판정을 공시 단위로) 검토, C 담당 확정 시 가이던스 적재와 판정 테이블 연결

### B파트 (Graham) · 12-09

**환경**

- 저장소: OneDrive의 `04. 금융 빅데이터 분석/project_callwatch`, 작업 브랜치 `feat/embedding`
- 터미널에서 `cw`를 입력하면 프로젝트 폴더로 이동하고 가상환경이 켜진다.
- `.env`: `GEMINI_API_KEY`, `DATABASE_URL`(Session pooler) 입력 완료. 점검: `python backend/scripts/check_gemini.py`, `python backend/scripts/check_db.py`
- `DATABASE_URL`은 관리자 계정이라 모든 테이블을 바꿀 수 있다. B 코드는 `document_chunk`의 `embedding`, `embed_model`, `embedded_at`만 쓴다. 데모 후 송수원과 비밀번호를 바꾼다(채팅에 노출됨).

**DB 현황 (12-09 조회)**

- 문단 18,462개(A가 11-29 생성, 최대 899자), 임베딩 0개. 섹션: outlook 9,497 · quote 4,852 · results 3,402 · other 711
- 인덱스: HNSW(코사인), `(document_id, chunk_index)` 유일, `tsv` GIN, 임베딩 대기 부분 인덱스
- 검색 함수 `match_chunks(query_embedding, p_cik, match_count, p_sections, p_since)`, `hybrid_search` 준비됨
- 진행 확인 뷰: `v_embedding_queue`(종목별 pending/embedded)

**진행**

| 단계 | 상태 |
|---|---|
| 0 Gemini 키 점검 | 완료 |
| 1 청크 분할 | 보류. 실습용 `chunk.py`는 커밋 전, 본문이 비어 있다. 입력은 샘플 파일 대신 `raw_document`+`document_section` |
| 2 임베딩 `embed.py` | **다음 작업** |
| 2.5 EDGAR 수집 | 취소 (A가 구현) |
| 3 저장 `store.py` | 2단계 다음. 기존 문단의 빈 `embedding`을 채운다(UPDATE) |
| 4 검색 | 3단계 다음. 주요 8종목으로 `match_chunks` 확인 |

**다시 시작할 곳: 2단계 `backend/app/pipeline/embed.py`**

- 만들 것: `embed_texts(texts, task="RETRIEVAL_DOCUMENT") -> list[list[float]]`. 한 요청에 최대 100개씩 묶어 보낸다.
- 확인: 문단 3개를 넣으면 길이 768인 벡터 3개가 돌아온다.

**Graham이 결정할 것**

| 무엇 | 선택지 | 언제 |
|---|---|---|
| R-008 기존 문단 18,462개 | 유지하고 임베딩(권고) / 비우고 B가 다시 분할 | 3단계 전 |
| 한 요청에 묶을 개수 | 100(최대) / 더 작게 | 2단계 |
| 요청 실패 시 재시도 | 몇 번, 몇 초 쉬고 | 2단계 |
| 임베딩할 범위와 순서 | 주요 8종목 먼저(권고) / 전체 | 3단계 |
| R-010 지표 이름 | `eps`(권고) / `eps_diluted` | 가이던스 추출 전 |
| PR #4·#5 병합, R-009 Secrets 등록 | 저장소 관리자 작업 | 오늘 |
