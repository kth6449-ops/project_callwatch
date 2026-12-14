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
| A 데이터 수집·저장 | 송수원 | `feat/collect`, `fix/*` | A-1~A-5 완료. A-5: 12-10 예약 실행(job_run #18~#20, 07:17 예정이 19:29에 실행) 사람 개입 없이 success. 관문 1 조건부 통과(기록 `7_진행현황_공유/관문1_확인기록_20261210.md`). PR 대기: #14(TXSE·ETF), `feat/migration-005`(R-018) | 005는 DB 용량 확인 후 병합(R-021) | 12-10 |
| B AI 추출·검색 | Graham | `feat/embedding` | **데모 전 범위 완료**: 1~7단계, API(`/search`·`/ask`·`/evidence`) Render 배포. 문단 23,697개, 가이던스 근거 연결 191건, 평가 Hit@5 0.90·MRR 0.817, 모델 비교(PR #23) | 데모 후: 평가 세트 확장, 새 공시 문단화 자동화(R-015) | 12-10 |
| C 판정·리스크 | 송수원 | `feat/engine` (PR #13) | G-1 가이던스 적재, C-1 판정·진행률, C-3 리스크 등급 완료. Supabase 주요 8종목: 가이던스 191, 판정 상회 40·부합 25·하회 6·대기 32·참고 88, score 8종목. 판정에 근거 문단 연결(`evidence_chunk_ids`). C-2 수정 이력은 회복안대로 기한 후 | 다음: 정기 수집 뒤 엔진 자동 실행, HD 가이던스 보완(판정 0건), S&P 500 확대(팀 결정) | 12-10 |
| D 서비스·UI | Graham (구현 Claude) | `feat/api`, `feat/web` | 12-12: API 경로 5개(3.4, PR #28)와 화면 5개(PR #29) 병합·배포 완료. 화면 https://callwatch-web.vercel.app (Vercel 프로젝트 `callwatch-web`, Root Directory `web`, main에 push하면 자동 배포). API는 Render 자동 재배포, 실데이터로 `/status`·`/companies/HD` 확인 | 화면에서 주요 8종목·HD·AAPL·없는 티커와 질문하기 확인, 리허설 | 12-12 |

## 2. 요청

| ID | 날짜 | 요청 → 받는 쪽 | 내용 | 필요 시점 | 상태 |
|---|---|---|---|---|---|
| R-024 | 12-10 | C → D | C 데이터 읽는 법. `verdict`는 `is_current = true`만(상태 `above` 상회·`within` 부합·`below` 하회·`pending` 대기·`reference` 참고, `progress_pct` 연간 진행률, `evidence_chunk_ids` 근거 문단 → B `GET /evidence/{id}`). `score`는 종목별 `as_of` 최신 1행(`credibility`, `hit_rate`, `style`, `risk_likelihood`×`risk_impact`, `risk_grade` low/medium/high). 포트폴리오는 `app.engine.score.portfolio_score(cur, owner)`. 근거 공시 링크는 `guidance.source_accession` → `filing.url`. 목록에 없는 ETF(QQQ 등)는 '목록에 없는 종목 — 서비스 외'로 표시 부탁 | D-1 응답 형식 합의 때 | 열림 |
| R-023 | 12-10 | A → B·C·D (알림) | `actual`에 10-Q의 '최근 12개월' 합계가 `fiscal_period = 'FY'`로 저장된 행이 있다(AMZN 설비투자 등, A 수집기 버그). 연간 값은 기간 끝이 회계연도 말(`company.fiscal_year_end`)과 맞는 행만 쓸 것. C 판정은 처리함. A 수집기는 데모 후 수정 | 즉시 | 열림 |
| R-024 | 12-11 | B → C | 재확인된 가이던스의 집계: 같은 가이던스를 다음 실적 발표에서 유지하면 발표마다 한 행씩 저장되고 각각 판정·집계된다(191건 중 서로 다른 것 167, 16묶음 40행. score에서 CRM 20건 중 2건, LLY 3건 중 1건, PG 4건 중 1건이 반복). 행은 지우지 말 것(유지·상향·하향 이력, C-2 원천). 제안: 신뢰도·적중률은 같은 지표·기준·기간을 1건으로 세고, 그 기간 실적 발표 직전의 마지막 가이던스로 판정. 참고: 근사 표현(“slightly under/above 12%”)이 모두 12~12로 저장됨(CRM 구독 매출 성장률) | 발표 전 | 열림 |
| R-023 | 12-11 | B → C | 판정 사유 저장: 엔진(`judge.py`)이 계산하는 `note`(대기·참고 사유)를 `verdict`에 저장하고 API로 함께 제공. 테이블 변경이라 마이그레이션 005 다음 번호로. 화면은 리스크 "판정 대기"와 가이던스별 대기·참고 사유를 보여 준다(출력 데이터 명세 06장) | UI 연결 전 | 열림 |
| R-022 | 12-10 | B → C (사후 공유) | `guidance.source_chunk_id`를 B가 채움(191건, `python -m app.pipeline.link_guidance`). B가 쓰는 `guidance` 열은 이것 하나. C가 가이던스를 다시 적재하면(rule 행 삭제 후 재삽입) 연결이 사라지므로 적재 뒤 위 명령을 실행하거나 B에 알려 주기. B는 데모 전 LLM 추출을 하지 않는다(G-1은 C 규칙 추출로 확정) | C 재적재 때 | 해결 (12-10): C 적재기가 같은 가이던스의 `id`·`source_chunk_id`를 유지하고 값만 갱신하도록 수정(PR #13 `0779b9f`). 인용문이 바뀐 행만 비움. 엔진 순서: `load_guidance` → `link_guidance`(B) → `judge` → `score`. 판정 `evidence_chunk_ids`는 `source_chunk_id`에서 채움 |
| R-021 | 12-10 | B → A (알림) | DB 용량: 358MB → 406MB(문단 5,235개 추가). 문단 1개 ≈ 10KB. 문단 없는 문서가 아직 약 290건(약 30,000문단, 300MB)이라 전부 넣으면 무료 한도 500MB 초과. B는 주요 종목 8-K + 최근 6개월 10-Q·10-K만 넣었다. 정기 수집 뒤 문단화 범위(R-015)를 정할 때 용량을 함께 볼 것 | 데모 전 | A 확인 (12-10): 005(R-018)가 문단 표를 한 벌 더 쓰므로 406MB에서 약 +50~60MB 예상(문단 23,697개). 병합 전 Supabase 용량을 보고 정한다. 정기 수집 문단화는 데모 후에 동의 |
| R-020 | 12-10 | B → A | 마이그레이션 번호: 004는 B가 사용(`004_search_iterative_scan.sql`, 적용 완료). A의 다음 마이그레이션은 005부터. 같은 번호를 두 파일이 쓰면 `migrate`가 멈춘다 | 다음 마이그레이션 전 | 확인 (12-10): A 다음 마이그레이션은 005(R-018) |
| R-019 | 12-10 | B → A (긴급) | **정기 수집 후 주요 종목이 `limited`로 강등됨.** SEC 403 해결 뒤 main 수집(run 48326134164, 12-09 14:37 UTC)에서 주요 8종목 모두 `grade=N`, `changed=16~25`, `sections=0`. `jobs.py` `_store_document`는 저장된 원문과 sha256이 다르면(`changed`) 덮어쓰지 않고 `None`을 돌려준다. 그러면 `grades`가 비어 `res.grade = "N"`이 되고, 끝에서 `company`를 `guidance_grade='N'`, `service_status='limited'`로 덮어쓴다. 확인: NVDA·AMZN·WMT·PG 모두 `limited`, 사유 "숫자 가이던스 없음". 문단·임베딩(18,462개)은 그대로다. 제안: ① `changed`일 때도 새 원문으로 `detect()`한 결과를 돌려주거나 기존 `raw_document.guidance_grade`를 쓰기 ② 등급을 하나도 얻지 못하면 기존 등급 유지(`earnings_missing`과 같게) ③ 원문 sha가 왜 바뀌었는지 확인(SEC 응답 압축·헤더 차이 등) ④ 고친 뒤 featured 재실행으로 상태 복구 | 다음 정기 수집(12-10 목 07:17 KST) 전. 못 고치면 schedule 잠시 끄기 | 완료 (12-10): PR #12 병합 후 featured 재수집, 8종목 A·B / service 복구 확인 |
| R-018 | 12-09 | B → A | `text_hash`는 아직 비어 있다(B는 `embedding`·`embed_model`·`embedded_at`만 채움). R-002의 NOT NULL 전환 전에 기존 행 값을 누가 채울지 정하기. B 제안: A가 마이그레이션에서 `md5(text)`로 일괄 채움 | NOT NULL 전환 전 | PR `feat/migration-005`(12-10): B 제안대로 `md5(text)`로 채우고 NOT NULL, 트리거로 이후 문단 자동 채움(B 코드 변경 없음). 로컬 6,000행 시험 +21%. 용량은 R-021 참고 |
| R-017 | 12-09 | B → A | DB 비밀번호 교체: `DATABASE_URL`(관리자 계정)이 채팅에 노출됨. 데모 후 교체하고 GitHub Actions Secret `DATABASE_URL`도 함께 갱신. 새 주소는 개인 메시지로 | 데모 후 | 열림 |
| R-016 | 12-09 | B → A | Supabase 대시보드 재초대: 초대 수락 후에도 Graham 대시보드(GitHub 로그인)에 프로젝트가 보이지 않음. Team 화면에서 상태(멤버/Pending)와 초대 이메일 확인 후, Graham의 Account preferences 이메일로 재초대. 역할 Developer | 12-10 | 완료 (12-10): 송수원 확인, Graham 대시보드에서 프로젝트 열림 |
| R-015 | 12-09 | B → A | 새 공시의 문단 생성 경로: A 정기 수집(`jobs.py`)은 `raw_document`·`document_section`만 만들고 `document_chunk`는 만들지 않는다. 새 공시는 B가 문단을 나누고(1단계, 미완성) 임베딩(`store.py`)해야 검색된다. 확인할 것: ① A가 11-29에 문단을 만든 코드가 남아 있는지(있으면 B가 이어받기) ② 정기 수집 뒤 B 단계(문단 생성 → `python -m app.pipeline.store --all`)를 `collect.yml`에 붙일지. 붙이면 Actions Secret `GEMINI_API_KEY` 필요 | 다음 정기 수집(월 07:17) 전 | 진행 (12-10): B `chunk.py` 완성. 주요 종목 8-K 전부와 최근 6개월 10-Q·10-K를 문단화·임베딩(5,235개). 정기 수집에 붙이는 것은 데모 후(용량, R-021). A 답: 11-29 문단 코드는 예전 저장소에만 있고 `chunk.py`로 대체됐으므로 이어받을 것 없음 |
| R-014 | 12-09 | B → A | 검색 함수 재생성 주의: 004는 함수에 설정만 붙인다. 이후 마이그레이션에서 `match_chunks`·`hybrid_search`를 `CREATE OR REPLACE`로 다시 만들면 설정이 사라진다. 다시 만들 일이 있으면 B와 먼저 협의하거나 함수 정의에 `SET hnsw.iterative_scan = 'strict_order'`를 포함 | 상시 | 확인 (12-10): A·C는 검색 함수를 다시 만들지 않음(005도 해당 없음) |
| R-013 | 12-09 | B → A | 구간 분류 오류: `section = 'outlook'`에 전망이 아닌 문단이 섞임. 예) MAR 0001048286-26-000005 면책 문구(forward-looking statements), KKR 분기 보도자료의 "전년 대비 N% 증가" 과거 실적. B가 `outlook`만 골라 검색해도 잡음이 들어온다. 면책 문구는 `other`, 과거 실적은 `results`로 | B 5·6단계 전 | 열림. A 12-11 작업 예정 |
| R-012 | 12-09 | B → A (알림) | `match_chunks`·`hybrid_search`의 종목 필터 누락: HNSW가 전체에서 후보 40개(`ef_search`)를 먼저 뽑고 cik로 거르기 때문에 5개를 요청해도 적게 나온다(NVDA 한국어 질문 2개). 종목이 늘수록 0개가 된다. `hnsw.iterative_scan = strict_order`로 5개 확인. B가 마이그레이션 004로 두 함수에 설정을 붙인다. 적용 전 A에 공유 | 12-10 | 완료 (12-10): 마이그레이션 004 적용(`3cc080e`). 두 함수 `proconfig`에 `hnsw.iterative_scan=strict_order` 확인, NVDA 질문 5개. Supabase `postgres`는 superuser가 아니어서 pgvector를 먼저 불러야(`SELECT '[1,2,3]'::vector`) `ALTER FUNCTION ... SET`이 허용됨 |
| R-011 | 12-06 | A → B | 검색 함수 소유: `match_chunks`·`hybrid_search`는 A가 002/003에 미리 만들어 둔 것. 검색 로직은 B 범위이므로 B가 고칠 때 새 마이그레이션으로 가져가면 됨. A는 벡터 열·인덱스·`document_section`까지만 책임 | B 4단계 전 | 진행 (12-09): 4단계에서 `match_chunks`의 종목 필터 버그 발견. B가 마이그레이션 004로 가져가 고친다(R-012). 완료 (12-10) |
| R-010 | 12-06 | A → B·C | 실적 지표 이름: `actual.metric`은 `eps`(희석 EPS)로 저장 중. 3.2 제안의 `eps_diluted`와 하나로 맞추기. 나머지 이름은 3.2 예시와 같음 | B 가이던스 추출 전 | 완료 (12-10): C가 12-10 양식으로 `actual.metric`과 같은 이름 사용 (PR #13) |
| R-009 | 12-06 | A → 저장소 관리자 | Actions Secrets 등록: `DATABASE_URL`(Supabase Session pooler), `SEC_USER_AGENT`. 정기 수집(`collect.yml`)에 필요 | 12-08 | 완료 (12-09): Graham이 `DATABASE_URL`, `SEC_USER_AGENT` 등록. 12-10: SEC가 403("Undeclared Automated Tool")으로 거절 → 송수원 요청으로 `SEC_USER_AGENT`를 A 담당자 연락처 값으로 갱신(12-09 14:36 UTC). main 수집 재실행 성공. 단, 결과 등급 문제는 R-019 |
| R-008 | 12-06 | A → B | 문단 분할은 B 범위로 정리. A는 원문(`raw_document`)과 구간 위치(`document_section`)까지 넘긴다. 11-29에 A가 미리 만든 문단 18,462개(임베딩 없음)를 비울지, B 결과와 비교용으로 둘지 결정. B 1단계 실습용 실제 문서는 `raw_document`에서 바로 꺼내 쓸 수 있음(NVDA 8-K 등) | B 3단계 전 | 완료 (12-09): 기존 문단 유지하고 임베딩. 결정 기록 참고 |
| R-001 | 12-05 | B → A | Supabase 접속 정보(`DATABASE_URL`) 공유. 저장소에 올리지 말고 개인 메시지로 전달 | B 3단계 전 (12-06) | 완료 (12-09): B가 `backend/scripts/check_db.py`로 접속 확인 (PostgreSQL 17.12, pgvector 0.8.2) |
| R-002 | 12-05 | B → A | `document_chunk` 테이블과 pgvector 확장 생성. 제안 스키마는 3.1 | 12-06 | 완료 (12-09 B 확인): 테이블·768차원·`text_hash`·HNSW 인덱스가 003으로 반영됨. `text_hash` NOT NULL 전환은 R-008 결정 후 |
| R-003 | 12-05 | B → A | B가 `collect/edgar.py`에 실적 보도자료 수집 임시 구현을 먼저 만든다. A가 정식 구현으로 교체 | 알림 | 완료 (12-06): A 정식 구현을 `feat/collect`로 올림. B 2.5단계는 `raw_document`·`document_section`을 읽으면 됨 |
| R-004 | 12-05 | B → C | `guidance` 테이블 형식 합의(지표 이름 목록, 기간 표기). 제안은 3.2 | B 가이던스 추출 전 | 완료 (12-10): C가 G-1 적재에서 양식 확정(지표명 = actual, 기간 FY2027Q1, basis gaap/non_gaap/unknown, USD 원단위) |
| R-005 | 12-05 | B → D | `/search`, `/ask` 응답 JSON 합의. 제안은 3.3 | B 6.5단계 전 | 열림. B 제안 갱신(12-09): 3.3에 결과 없음 응답(`service_status`, `reason`)과 `similarity` 추가 |
| R-006 | 12-05 | Graham → 전원 | main을 받아 각자 파트 브랜치를 만들고, `.env.example`을 `.env`로 복사 | 즉시 | 열림 |
| R-007 | 12-06 | B → 전원 | 평가 세트 정답 달기 분담 검토: 질문 20개와 정답 문단을 1인당 5개씩. 기획서의 판정 20건은 C와 겹침 | B 5단계 전 | 완료 (12-10): 시간 부족으로 B가 혼자 20문항 작성 |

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

### 3.2 guidance (B ↔ C) · 반영 (12-10)

테이블은 001의 `guidance`. C(송수원)가 12-10에 아래 양식으로 확정하고 G-1에서 적재했다(`app/engine/load_guidance.py`, `extractor = 'rule:v1'`).

- `metric`: `actual.metric`과 같은 이름. `revenue`, `operating_income`, `net_income`, `operating_expenses`, `capex`, `operating_cash_flow`, `eps`(희석), 비율 `gross_margin`·`operating_margin`
- `period_label`: 회사 회계연도 기준 `FY2027Q1`(분기)·`FY2027`(연간), `actual.fiscal_year`와 같은 표기. `period_start`·`period_end`는 그 회사의 실제 분기 날짜(실적이 없으면 추정)
- `basis`: `gaap` / `non_gaap` / `unknown`. non-GAAP과 GAAP 민감 지표(EPS·이익률 등)의 `unknown`은 판정하지 않고 참고
- 값: `value_type` `point`·`range`·`plus_minus`·`growth`. 금액 USD 원단위, 비율·성장률 %(75.5), EPS USD/share
- `quote`: 원문 문장 그대로(191건 모두 `raw_document.text`에 포함 확인). `source_chunk_id`는 B가 `link_guidance.py`로 채움, C 재적재 때 유지(R-022)

### 3.3 검색·질의응답 API (B ↔ D) · 구현 (12-10, PR #19)

D 담당이 미정이라 B가 `app/api/`에 먼저 만들었다(6.5단계). D가 정해지면 이 앱(`app/api/main.py`)에 다른 경로를 붙이고, 응답 모양을 바꿀 때는 이 절에 먼저 적는다. Swagger: `uvicorn app.api.main:app --reload` → `/docs`

```
GET  /search?q=...&ticker=NVDA&k=5&section=outlook&all_dates=false
  → { "ticker", "since", "hits": [{ "id", "accession", "section", "similarity", "filed_at", "url", "text" }],
      "service_status"?, "reason"? }          # 결과가 없을 때만 상태와 이유

POST /ask  { "question": "...", "ticker": "NVDA", "all_dates": false }
  → { "question", "ticker", "answer": "... [2]",
      "sources": [{ "n", "chunk_id", "accession", "filed_at", "section", "similarity", "url", "text" }],
      "cited": [1, 2], "model": "gemini-3.8-flash", "since": "2026-06-13" }

GET  /evidence/{chunk_id}                     # guidance.source_chunk_id, /ask의 chunk_id
  → { "chunk_id", "ticker", "accession", "form", "filed_at", "section", "url", "text" }

GET  /health → { "status": "ok" }
```

- 기본 검색 범위는 최근 6개월. `all_dates=true`로 전체. 없는 종목은 404
- 화면 표시 제안: 답변의 `[n]`을 누르면 `sources[n-1].text`와 `url`(SEC 원문). 가이던스 화면은 `source_chunk_id`로 `/evidence` 호출
- 배포 시 `.env`의 `CORS_ORIGINS`에 화면 주소(쉼표 구분). 비우면 모두 허용

### 3.4 종목·포트폴리오 API (D ↔ 화면) · 구현 (12-12, `feat/api`)

화면설계서(BSL-CW-UI-001) 10장의 경로다. `app/api/routes/companies.py`, 응답 모양은 `app/api/schemas.py`. DB를 읽기만 하고 C 엔진 코드를 import하지 않는다(verdict·score 테이블을 그대로 읽는다).

```
GET  /tickers?q=nv&limit=10
  → { "q", "results": [{ "ticker", "exchange", "cik", "name", "service_status", "service_reason",
                         "guidance_grade", "is_featured" }] }

GET  /companies/{ticker}
  → { "company": {종목}, "risk": {리스크}, "guidance": [{ "guidance_id", "metric", "metric_label", "direction",
        "basis", "segment", "period_label", "period_start", "period_end", "value_type", "value_low", "value_high",
        "value_point", "unit", "quote", "announced_at", "source_accession", "source_chunk_id", "source_url",
        "history": [{ "guidance_id", "announced_at", "value_low", "value_high", "value_point", "source_chunk_id", "change" }],
        "verdict": { "status", "surprise_pct", "distance_grade", "progress_pct", "evidence_chunk_ids", "judged_at",
                     "actual_value", "actual_form", "actual_filed_at" } }] }

POST /portfolio  { "tickers": ["NVDA", "HD", "AAPL"] }        # 1~20개
  → { "as_of", "holdings": [{ "ticker", "found", "company": {종목}|null, "risk": {리스크} }],
      "summary": { "high", "medium", "low", "pending", "not_covered" } }

GET  /companies/{ticker}/actuals?metric=revenue&n=8
  → { "ticker", "metric", "metric_label", "unit", "points": [{ "fiscal_year", "fiscal_period", "period_end", "value", "unit" }] }

GET  /status → { "status": "ok", "as_of", "last_collected_at" }

{리스크} = { "risk_status": graded|pending|not_covered, "risk_grade", "risk_reason", "as_of", "credibility", "hit_rate",
             "n_judged", "style", "risk_likelihood", "risk_impact", "counts" }
```

- `metric_label`은 한국어 지표 이름이다. 성장률 가이던스(`value_type = growth`)는 "매출 성장률"처럼 붙인다
- **가이던스 묶음**: 같은 `metric · basis · segment · period_label · unit`(성장률 여부 포함) 행을 하나로 묶는다. 같은 기간의 금액 가이던스와 성장률 가이던스는 따로 둔다. 값과 판정은 가장 최근 발표 행의 것이고, `history`는 발표 순이다. `change`: `first` 최초 · `maintain` 유지 · `up` 상향 · `down` 하향(범위 가운데 값 비교) · `changed` 범위만 바뀜
- **리스크 상태**: 서비스 대상이면서 주요 종목이고 `n_judged > 0`이면 `graded`, 주요 종목인데 판정 0건이면 `pending`과 사유 문구(명세 06장 규칙, 묶은 가이던스 수 기준), 그 밖은 `not_covered`와 사유(`service_reason` 또는 "판정·리스크는 주요 종목만 제공합니다…")
- **`actual_value`**: 가이던스와 같은 단위의 실적 값. 금액·EPS는 `actual.value`, 성장률·이익률은 판정의 `surprise_pct`에서 되돌린다(성장률 = 가운데 값 + %p, 그 밖 = 가운데 값 × (1 + %))
- **실적 추이**: 최초 보고값 중 기간 80~100일인 분기 값만. 12개월 합계가 FY로 저장된 행(R-023)은 빠진다
- **포트폴리오 점수**: `portfolio_score(cur, owner)`는 쓰지 않았다(엔진이 main에 없고 `portfolio_holding`에 써야 한다). 화면은 등급별 종목 수(`summary`)를 보여 준다. 비중 가중 점수가 필요하면 C와 협의
- 없는 종목은 `/companies`가 404, `/portfolio`는 `found: false`로 돌려준다
- **전 종목 넘겨 보기 (12-13)**: `GET /tickers/all?start=M&after=MSFT&limit=100` → `{ "results": [{종목}], "next": "다음 쪽의 after" | null }`. 티커 알파벳 순
- **사용자별 포트폴리오 (12-13)**: 발표용 고정 사용자 3명(`user1`·`user2`·`user3`, 화면 표기 유저 1~3). `GET /users`, `GET /users/{user_id}/portfolio`, `PUT /users/{user_id}/portfolio {"tickers": [...]}`(0~20개, 목록 전체를 바꿔 저장). 응답은 `/portfolio`와 같다. `portfolio_holding`에 `owner = 'demo:user1'`처럼 저장하고 담은 순서는 `updated_at`에 둔다. 종목 목록에 없는 티커는 저장하지 않는다. API가 DB에 쓰는 곳은 이 테이블뿐이다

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
| 12-09 | 임베딩 묶음 50 → 100 | Graham | 실측에서 재시도 없이 처리. 요청 수 절반 |
| 12-09 | 나머지 13,987개 임베딩, 전체 18,462개 완료 | Graham | 415개 종목. AAPL처럼 `limited` 종목은 문단이 없다 |
| 12-09 | 검색 필터 버그(R-012)는 `search.py` 세션 설정 + 마이그레이션 004 둘 다 적용. 004 적용 뒤에도 `search.py`의 설정 줄은 남긴다 | Graham | 함수가 다시 만들어져 설정이 사라져도 B 검색은 정확하도록(R-014) |
| 12-09 | 검색 결과가 없으면 `company.service_status`·`service_reason`을 안내 | Graham | A가 상태별 이유 문구를 이미 저장해 둠 |
| 12-10 | Actions Secret `SEC_USER_AGENT`를 A 담당자 연락처 값으로 변경 | Graham (송수원 요청) | SEC 403 해결. 값은 Secret에만 두고 저장소 파일에는 적지 않는다 |
| 12-10 | 마이그레이션 004 적용. 파일 첫 줄에서 pgvector를 불러온 뒤 함수 설정 | Graham | 공용 DB 권한(superuser 아님) 때문. R-012 |
| 12-10 | RAG 기본 검색 범위 최근 6개월(`--all-dates`로 끔) | Graham | eval MRR 0.650 → 0.817. 3개월은 직전 분기 공시가 잘려 오히려 낮음 |
| 12-10 | RAG 생성 모델 `gemini-3.8-flash`. 전망 질문이면 outlook 상위 2개를 앞에 둠 | Graham | 가이던스 MRR 0.909 → 0.955 |
| 12-10 | B 가이던스 범위: LLM 추출은 하지 않고 근거 문단 연결(`source_chunk_id`)만. 추출은 C 규칙(G-1) | Graham | 서비스에서 검색·근거로 보여 줄 수 있으면 충분. C에는 사후 공유(R-022) |
| 12-10 | 6.5단계 API는 B가 `app/api/`까지 작성 (D 미정) | Graham | 시간 부족. D가 정해지면 같은 앱에 경로 추가 |
| 12-10 | API를 Render 무료 웹 서비스로 배포 (`render.yaml` Blueprint, main 자동 배포). 주소는 팀 메신저로만 공유 | Graham | 공개 저장소에 주소를 적으면 누구나 `/ask`로 Gemini 사용량을 쓸 수 있음. DB 비밀번호 교체(R-017) 시 Render `DATABASE_URL`도 교체 |
| 12-10 | RAG 생성 모델은 gemini-3.8-flash 유지 | Graham | 7단계 비교(질문 20개): 정답률 3.8 Flash 95%·2.5 Flash 95%·3.5 Flash-Lite 90%로 구분 불가(95% 신뢰구간 76~99% 등 겹침). 응답 시간은 3.8 Flash 평균 7.5초 대 0.9초로 분명히 느림. 풍부한 비교 설명을 택하고 속도는 감수 |
| 12-10 | 평가 세트는 20문항으로 마무리, 발표에서 "시범 평가, 정확도 차이는 통계적으로 구분 안 됨"으로 한계 명시 | Graham | 5%p 차이를 가리려면 100~200문항 필요. 데모 후 C 가이던스 191건으로 자동 확장 |
| 12-11 | 새 API 경로는 UI를 만드는 사람이 필요할 때 같은 API 앱에 구현한다. 응답 모양은 3.3에 먼저 적는다 | Graham | D 미정, 화면과 API를 함께 맞추는 쪽이 빠름 |
| 12-11 | 화면은 Vercel로 배포 | Graham | 기획서 스택. 배포 후 API `CORS_ORIGINS`에 화면 주소 등록 |
| 12-11 | 가이던스별 대기·참고 사유는 DB에 저장하고 API로 함께 제공 (R-023) | Graham | 화면에 "왜 판정 대기인가"를 보여 줘야 함 |
| 12-11 | 리스크 등급이 없는 종목은 "판정 대기" + 사유 문구로 표시 (출력 데이터 명세 06장) | Graham | HD: 판정된 가이던스 0건(실적 대기 1, 판정 제외 2) |
| 12-10 | 문단 없는 문서는 주요 종목 8-K 전부 + 최근 6개월 10-Q·10-K만 문단화 | Graham | 전부 넣으면 DB 무료 한도 초과(R-021) |
| 12-10 | C 담당 송수원 (개발계획서 v1.1·v2.0 배치). G-1 가이던스 적재도 C가 수행 | 송수원 | v2.0 결정 1번 권고는 B였으나 B 일정(검증)과 C 선행 관계를 고려 |
| 12-10 | 가이던스 양식 확정(3.2) | 송수원 | R-004·R-010 |
| 12-10 | 판정 규칙 v1: 최초 보고 실적 기준, 범위는 그대로, 한 값은 ±10% 부합, 범위 밖 5% 이내는 근접. 성장률은 전년 같은 기간, 이익률은 이익/매출 | 송수원 | `app/engine/judge.py` |
| 12-10 | 리스크 v1: 적중률·신뢰도(매출·EPS 1.5배, 1년마다 절반 가중)·성향, 발생가능성(최근 미달 60% + 연간 진행률 부족 40%) × 영향도(미달 폭 + 매출·EPS 가산), ≤6 low · ≤12 medium · high. 비용 지표는 방향 반대, 설비투자는 중립 | 송수원 | `app/engine/score.py`. 경계값은 발표 전 팀 검토 |
| 12-10 | 관문 1 조건부 통과: 표본 20개·경계 사례에서 서비스 구분 논리 확인. D-1·D-2 착수 가능. 남은 것(미조사 5,546곳 분류, 제한 기업 실적, 목록에 없는 ETF)은 팀 결정 | 송수원 (PM 승인 필요) | `7_진행현황_공유/관문1_확인기록_20261210.md` |
| 12-10 | A-5 정기 수집 완료: 예약 실행이 사람 개입 없이 success(job_run #18~#20) | 송수원 | GitHub가 07:17 예약을 19:29에 실행. 데모 주간만 금요일 실행 추가(PR #12) |
| 12-10 | 평가 세트(R-007)는 B가 혼자 작성. 정답은 벡터 검색이 아니라 "공시 번호 + 답 문구"로 지정하고 스크립트가 문단 ID를 찾는다 | Graham | 시간 부족. 문단이 다시 나뉘면 `python -m eval.build_eval_set` 재실행 |
| 12-12 | 화면·API 배포: https://callwatch-web.vercel.app (PR #28·#29) | Graham | 화면설계서 BSL-CW-UI-001 v1.0. 판정·리스크는 주요 8종목 |

## 6. 작업 재개 메모

작업을 멈출 때 자기 파트의 "다시 시작할 곳"을 남긴다. 다시 시작할 때 이 절부터 읽는다.

### A·C파트 (송수원) · 12-10

- Mac 저장소는 `feat/engine`에서 작업 중. PR #13·#14·005가 병합되면 `git checkout main && git pull`
- 엔진 실행(`backend/`): `python -m app.engine.load_guidance --featured` → (B) `python -m app.pipeline.link_guidance` → `python -m app.engine.judge --featured` → `python -m app.engine.score --featured`. `--dry-run --report 파일.md`로 검토표
- 다시 시작할 곳(12-11): 금요일 예약 수집 확인 → `collect.yml`에 엔진 단계 연결 → HD 가이던스 보완(판정 0건) → R-013 → 005 병합 여부(용량, R-021) → 팀 결정 시 미조사 분류·제한 기업 실적·S&P 500 엔진 확대
- 데모 후: R-017 비밀번호 교체, R-023 수집기 수정, R-019 ③(sha 차이 원인), DART 키 재발급, `fix/sec-diagnostic` 브랜치 삭제

### D파트 (Graham, 구현 Claude) · 12-12 01:30

- 배포 완료: 화면 https://callwatch-web.vercel.app, API는 Render(`callwatch-api`). 화면의 `VITE_API_URL`은 Vercel 환경 변수에 있다. main에 병합하면 둘 다 자동으로 다시 배포된다
- 확인한 것: `check_api.py`로 주요 8종목의 등급·신뢰도가 출력 데이터 명세 06장과 일치(191행 → 128묶음. 값이 바뀐 재발표도 한 묶음의 이력으로 묶는다), 배포된 API의 `/status`·`/companies/HD`, 화면 번들에 API 주소 반영
- **다시 시작할 곳**
  1. 배포된 화면에서 주요 8종목, HD(판정 대기), AAPL(제한 서비스), 목록에 없는 티커(QQQ), 질문하기(`/ask`)를 직접 눌러 본다. 실제 브라우저로는 아직 확인하지 않았다
  2. 시연 시나리오 2회 리허설 (D-6). Render가 잠들어 있으면 첫 화면에서 최대 1분 기다린다
  3. Render `CORS_ORIGINS`는 비어 있어 모든 주소를 허용한다. 제출 뒤 화면 주소와 `http://localhost:5173`을 등록
- 남은 결정: 인사이트·대응 문구(화면설계서 09장) 팀 검토, 반복 발표를 신뢰도에서 한 건으로 셀지(명세 14장 결정 4. 화면은 "판정 수 (발표 기준)"으로 안내), 포트폴리오 가중 점수, 주가 반응 그래프
- 참고: Render API 주소는 GitHub 저장소의 Deployments 기록에 공개되어 있다

### B파트 (Graham) · 12-10 저녁

**환경**

- 저장소: OneDrive의 `04. 금융 빅데이터 분석/project_callwatch`, 작업 브랜치 `feat/embedding`
- 터미널에서 `cw`를 입력하면 프로젝트 폴더로 이동하고 가상환경이 켜진다. `python -m app...` 명령은 `backend/`에서 실행한다.
- `.env`: `GEMINI_API_KEY`, `DATABASE_URL`, `SEC_USER_AGENT` 입력 완료. 점검: `python backend/scripts/check_gemini.py`, `python backend/scripts/check_db.py`
- `DATABASE_URL`은 관리자 계정이다. B 코드는 `document_chunk`의 `embedding`, `embed_model`, `embedded_at`만 쓴다. 비밀번호 교체는 R-017.
- Supabase 대시보드 열림(12-10, R-016 완료).

**12-09 작업 이력**

| 순서 | 한 일 | 결과 | 커밋 |
|---|---|---|---|
| 1 | DB 접속 점검 스크립트 | PostgreSQL 17.12, pgvector 0.8.2, 테이블 20개 확인 | `f2d781f` |
| 2 | `embed.py` 배치 임베딩 | 768차원 확인. 키 이름 오타 수정 | `f2d781f`, `d5d5b5d` |
| 3 | `store.py` 빈 임베딩 채우기 | 주요 8종목 4,475개(약 3분) → 전체 18,462개 완료 | `c8fdb80` |
| 4 | `search.py` 종목별 검색 | NVDA·WMT·UNH·MAR·KKR 상위 5개 확인 | `09878ff` |
| 5 | 검색 필터 버그 발견·수정 | 세션 설정 `hnsw.iterative_scan = strict_order` | `87c73eb` |
| 6 | 묶음 크기 100 | | `1886b62` |
| 7 | 결과 없음 안내 | AAPL: limited + 이유 출력 | `f41f678` |
| 8 | 마이그레이션 004 시험 | 트랜잭션에서 0개 → 5개 확인 후 롤백. 파일은 아직 없음 | - |

**검색 품질에서 본 것 (5단계에서 숫자로 측정)**

- 최신순이 아니다: NVDA 1위는 2025-11 공시, 가장 최근 2026-08 공시는 3~4위. 6단계에서 날짜를 함께 쓰거나 `p_since`로 거른다.
- 거의 같은 문단이 상위를 차지한다: KKR은 분기마다 같은 문장이라 5개가 사실상 1개. 공시당 1개만 남기기 또는 `p_since` 검토.
- 구간 분류 오류(R-013): 면책 문구·과거 실적이 `outlook`에 섞임.
- 문단이 문장 중간에서 시작(UNH): 글자 수 기준 분할의 한계. B `chunk.py`와 비교할 근거.
- 상위 5개 유사도가 0.70~0.75에 몰려 순위가 불안정하다.
- 768차원 벡터는 길이가 1이 아니다(0.57~0.59). 코사인 거리에서는 문제없다.

**12-10 작업 이력**

| 순서 | 한 일 | 결과 | 커밋 |
|---|---|---|---|
| 1 | Actions Secret `SEC_USER_AGENT` 갱신 (송수원 요청) | main 수집 성공, SEC 403 해결. 대신 주요 종목 강등 발견(R-019) | - |
| 2 | 마이그레이션 004 작성·적용 | 첫 시도는 권한 오류(`permission denied to set parameter`), pgvector 먼저 불러 해결. 두 함수 설정 확인, NVDA 5개 | `3cc080e` |

참고: `search.py` 실행 순서는 `python -m app.pipeline.search 종목 "질문"`. 출력은 문단 앞 200자만 보여 준다(데이터는 전체).

| 3 | B 코드 PR #10 (2~4단계 + 004) | main 병합 | - |
| 4 | 평가 세트 20문항 | 8종목, 가이던스 11·실적 6·발언/전략 3, 한국어 15·영어 5 | PR #14 |
| 5 | 적중률 `eval.py`, 검색 기간 필터 `since` | 전체 MRR 0.650, 최근 6개월 0.817 (3개월 0.675, 12개월 0.721) | PR #14 |
| 6 | RAG `rag.py` | 근거 번호 답변. NVDA·WMT·AMZN·META·CRM 시험 통과 | PR #15 |
| 7 | 문단 분할 `chunk.py` | 주요 종목 8-K + 최근 6개월 10-Q·10-K 5,235문단, 임베딩 3분 50초. DB 406MB | PR #17 |
| 8 | 근거 연결 `link_guidance.py` | `guidance.source_chunk_id` 191/191 | PR #17 |

**평가 (최근 6개월, 10-Q 추가 후)**: Hit@5 0.90, MRR 0.817. 가이던스 MRR 0.909(RAG의 outlook 우선 적용 시 0.955), 실적 0.556. 못 찾는 q13·q15는 같은 공시 안 비슷한 문단에 밀리는 문제.

**명령 모음** (`backend/`에서)

- 질의응답: `python -m app.pipeline.rag NVDA "다음 분기 매출 가이던스는?"` (`--all-dates`)
- 평가: `python -m app.pipeline.eval --since-months 6 --label 이름`
- 새 문단: `python -m app.pipeline.chunk --featured --forms 8-K --dry-run` → 실행 → `python -m app.pipeline.store --all`
- 근거 연결: `python -m app.pipeline.link_guidance` (C 재적재 후)

| 9 | API 배포 (Render, `render.yaml`) | `/health`·`/search`·`/ask`·`/evidence` 정상. `/ask` 약 13초. 환경변수 두 개가 바뀌어 들어가 500 → 수정 | PR #20 |
| 10 | 7단계 모델 비교 `compare_llm.py` | 3.8 Flash 정답 95%·7.5초, 2.5 Flash 95%·0.9초, 3.5 Flash-Lite 90%·0.9초. 3.8 Flash 유지 결정. 보고서는 Claude artifact(팀 메신저로 공유) | PR #23 |

**다시 시작할 곳: 데모 준비 → 데모 후 과제**

1. PR #23 병합. A의 PR #22(마이그레이션 005, `text_hash`)는 B `chunk.py`가 같은 `md5` 값을 이미 채우므로 충돌 없음
2. 데모 직전: Render 서버 깨우기(`/health`), Swagger `/docs`에서 `/ask` 시연 질문 미리 실행
3. 데모 후: 평가 세트를 C 가이던스로 100~200문항 확장 → 5·7단계 재측정 / 새 공시 문단화를 정기 수집에 연결(R-015, 용량 R-021) / 중복 문단 처리

**Graham이 결정할 것**

| 무엇 | 선택지 | 언제 |
|---|---|---|
| 중복 문단 처리 | 공시당 1개 / 그대로 | 시간 남으면 |
