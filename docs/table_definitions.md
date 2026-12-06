# CallWatch 테이블 정의서 (A 소유, v0.7)

- 작성: A 파트(데이터 수집·저장) · 2026-12-06 갱신 (새 저장소 `project_callwatch`로 이전)
- 마이그레이션: `backend/db/migrations/001_normalized_schema.sql`, `002_vector_search.sql`, `003_gemini_768_sections.sql`
- 적용: `cd backend && python -m app.core.migrate` (`--status`는 목록만). `.env`의 `DATABASE_URL`을 읽는다
- 검증: PostgreSQL 16 + pgvector에서 001~003 적용·재실행 확인. Supabase에는 001·002 적용(2026-11-29), 003은 이 PR 병합 후 적용. `tests/collect` 32건 통과
- 이전 저장소(haedallab/CallWatch)의 테이블(`kv_cache`, `holdings`, `transcripts`, `reports`)은 이 DB에 만들지 않는다
- 기존 테이블(`kv_cache`, `holdings`, `transcripts`, `reports`)은 그대로 두고 병행한다. 화면이 새 테이블로 옮겨 가면 정리한다.

## 1. 설계 원칙

1. **원천은 덮어쓰지 않는다.** 공시는 접수번호(`accession`), 문서는 (접수번호, 파일명)으로 한 번만 저장한다. 원본 HTML의 SHA-256을 남겨 변경을 감지한다.
2. **판단 결과는 이력으로 쌓는다.** 가이던스 수정은 `guidance_revision`, 판정은 `verdict.is_current`, 점수는 `score.as_of`로 시점을 남긴다.
3. **실적은 최초 보고값을 보존한다.** 같은 지표·기간이 정정되면 새 행을 넣고 `is_first_reported`로 구분한다.
4. **모든 배치는 `job_run`에 기록한다.** 수집 실패와 처리량을 이 표로 보여준다(데이터 안정성 근거).
5. **원본 HTML은 DB에 넣지 않는다.** 추출 텍스트와 URL만 둔다(무료 500MB 한도). 원본은 SEC에서 다시 받을 수 있다.

## 2. 테이블 한눈에

| 테이블 | 채우는 파트 | 읽는 파트 | 키 | 한 줄 설명 |
|---|---|---|---|---|
| `company` | A | 전체 | cik | 기업, 서비스 대상 판정, 가이던스 등급 |
| `ticker` | A | D | ticker | 티커 → 기업 (한 기업 여러 티커) |
| `filing` | A | B, C | accession | 공시 1건 (8-K, 10-Q, 10-K ...) |
| `raw_document` | A | B | id / (accession, name) | 공시 속 문서의 추출 텍스트와 해시 |
| `document_section` | A | B | id / (document_id, char_start) | 원문 구간(가이던스·발언·MD&A 등)의 글자 위치. A → B 인터페이스 |
| `document_chunk` | B | B, D | id / (document_id, chunk_index) | 문단과 768차원 벡터 (분할·임베딩 모두 B) |
| `actual` | A | C | id | XBRL 실적 값 |
| `guidance` | B | C, D | id | 구조화된 가이던스 |
| `guidance_revision` | C | D | id | 상향·하향·유지 이력 |
| `narrative` | B | D | id | 경영진 서술 요약과 근거 문단 |
| `verdict` | C | D | id | 판정과 근거, 이력 |
| `score` | C | D | (cik, as_of) | 신뢰도·리스크 등급 |
| `portfolio_holding` | D | C, D | (owner, ticker) | 사용자 보유 종목 |
| `price` | A | C | (ticker, date) | 일별 종가 |
| `job_run` | 전체 | D(운영 화면) | id | 배치 실행 기록 |

뷰: `v_ticker_search`(종목 검색, D), `v_actual_first`(최초 보고 실적, C).

## 3. 테이블 상세

### company — 기업 (A)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| cik | text PK | ✓ | 10자리, 앞자리 0 포함 (`0001045810`) |
| name | text | ✓ | 회사명 |
| filer_type | text | ✓ | `domestic`(10-K) · `foreign`(20-F·40-F) · `other` · `unknown` |
| fiscal_year_end | text | | MMDD. NVIDIA `0126` |
| sic | text | | 업종 코드 |
| has_xbrl | boolean | | companyfacts 존재 여부 |
| service_status | text | ✓ | `service` · `limited` · `excluded` · `pending` |
| service_reason | text | | 화면에 보여줄 사유 ("콘퍼런스콜에서만 가이던스 제공") |
| guidance_grade | text | | 8-K 숫자 가이던스 탐지 등급 `A`·`B`·`N`·`X` (S&P 500 전수 조사 값으로 초기 적재) |
| guidance_grade_at | date | | 등급 산정일 |
| is_featured | boolean | ✓ | 미리 분석해 두는 주요 종목 |

서비스 대상 판정 규칙(A5에서 구현): `service` = 10-K/10-Q 제출 + XBRL 있음 + 등급 A/B · `limited` = 20-F·6-K 제출 또는 등급 N · `excluded` = CIK·실적 데이터 없음.

### ticker — 티커 (A)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| ticker | text PK | ✓ | 대문자, SEC 표기(`BRK-B`) |
| cik | text FK | ✓ | company |
| exchange | text | | Nasdaq, NYSE, OTC … (`company_tickers_exchange.json`) |
| is_primary | boolean | ✓ | 대표 티커 |

### filing — 공시 (A)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| accession | text PK | ✓ | `0001045810-26-000001` 형식 검사 |
| cik | text FK | ✓ | |
| form | text | ✓ | 8-K, 8-K/A, 10-Q, 10-K, 6-K, 20-F |
| items | text[] | ✓ | 8-K 항목 `{2.02,9.01}` |
| filed_at | date | ✓ | 제출일 |
| accepted_at | timestamptz | | 접수 시각(장 마감 전후 판별) |
| period_end | date | | 보고 기간 말일 |
| primary_doc, url | text | url ✓ | 주 문서 |
| is_earnings | boolean | ✓ | 실적 발표 공시(2.02, 없으면 7.01 대체) |

### raw_document — 문서 원문 (A → B)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| id | bigserial PK | ✓ | |
| accession | text FK | ✓ | |
| name | text | ✓ | 파일명. (accession, name) 유일 |
| doc_role | text | ✓ | `primary` · `press_release` · `cfo_commentary` · `presentation` · `shareholder_letter` · `other` |
| url | text | ✓ | |
| size_bytes | int | | |
| sha256 | text | ✓ | 원본 HTML 해시 |
| text | text | ✓ | 추출 텍스트(표의 값 칸은 항목명 줄에 붙임) |
| fetched_at | timestamptz | ✓ | |

### raw_document 추가 열 (003)
| 컬럼 | 타입 | 설명 |
|---|---|---|
| guidance_grade | char(1) | 문서 단위 가이던스 탐지 `A`·`B`·`N` |
| guidance_metrics | text[] | 탐지된 지표 (`revenue`, `eps`, `gross_margin` ...) |

### document_section — 원문 구간 (A → B, 003)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| id | bigserial PK | ✓ | |
| document_id | bigint FK | ✓ | raw_document |
| section | text | ✓ | `outlook`(가이던스) · `quote`(경영진 발언) · `business`(10-K Item 1) · `mdna`(Item 7) · `results`(그 밖의 본문) · `other`(면책·회사 소개·연락처) |
| char_start, char_end | int | ✓ | `raw_document.text[char_start:char_end]`. 한 문서의 구간들은 겹치지 않고 문서 전체를 덮는다 |

B는 구간 안에서 문단을 나누면 문단이 구간 경계를 넘지 않고, 문단의 section을 그대로 물려받을 수 있다.

```sql
-- 한 기업의 가이던스 구간 원문
SELECT d.id, f.filed_at, substr(d.text, s.char_start + 1, s.char_end - s.char_start) AS outlook
FROM document_section s JOIN raw_document d ON d.id = s.document_id JOIN filing f USING (accession)
WHERE f.cik = '0001045810' AND s.section = 'outlook' ORDER BY f.filed_at DESC;
```

### document_chunk — 문단과 벡터 (B)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| id | bigserial PK | ✓ | |
| document_id | bigint FK | ✓ | raw_document |
| cik, accession | text | ✓ | 종목 필터용 |
| section | text | ✓ | `outlook` · `quote` · `business` · `mdna` · `results` · `other` |
| chunk_index | int | ✓ | (document_id, chunk_index) 유일 |
| char_start, char_end | int | ✓ | 원문 위치(인용 검증) |
| text | text | ✓ | 900자, 150자 겹침 (CLAUDE.md B 1단계) |
| text_hash | text | | 내용이 같으면 재임베딩 생략 (003, COLLAB 3.1) |
| embedding | vector(768) | | Gemini `gemini-embedding-001`. HNSW 코사인 인덱스. 다른 차원은 거부됨 (003) |
| embed_model, embedded_at | | | |

COLLAB 3.1 제안의 `unique (accession, chunk_index)`는 공시 하나에 문서가 여럿(보도자료, CFO 코멘터리 등)이라 번호가 겹친다. 그래서 `(document_id, chunk_index)`를 유일 키로 둔다.

B는 `WHERE embedding IS NULL`(부분 인덱스 있음)로 임베딩 대기 문단을 가져간다. 검색은 반드시 `cik`로 거른 뒤 `ORDER BY embedding <=> :q`.

### actual — 실적 (A → C)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| id | bigserial PK | ✓ | |
| cik, metric | text | ✓ | metric = `metrics.py` 키(revenue, eps, capex …) |
| concept | text | ✓ | XBRL 태그(`us-gaap:Revenues`) |
| period_start | date | | 시점 값이면 NULL |
| period_end | date | ✓ | |
| duration_days | int (계산) | | 자동 계산. 분기 ≈ 90, 연간 ≈ 365 |
| fiscal_year, fiscal_period | | | `Q1`…`Q4`, `FY`, `H1`, `H2` |
| value | numeric | ✓ | |
| unit | text | ✓ | USD, USD/shares, pure |
| accession, form, filed_at | | ✓ | 값을 보고한 공시 |
| is_first_reported | boolean | ✓ | 판정은 이 값만 사용 |
| is_derived, derived_from | | | Q4 = FY − 9개월 누적 같은 계산값과 그 재료 |

유일 키: (cik, metric, concept, period_start, period_end, accession), NULL도 같은 값으로 취급.

### guidance — 가이던스 (B → C)
| 컬럼 | 타입 | 필수 | 설명 |
|---|---|---|---|
| id | bigserial PK | ✓ | |
| cik, metric | text | ✓ | |
| basis | text | ✓ | `gaap` · `non_gaap` · `unknown` |
| segment | text | | NULL = 전사 |
| period_label | text | ✓ | 원문 표현("Q1 FY2027") |
| period_start, period_end | date | | C가 회계 달력으로 채움 |
| value_type | text | ✓ | `point` · `range` · `plus_minus` · `floor` · `ceiling` · `growth` · `margin` · `qualitative` |
| value_low / value_high / value_point | numeric | 하나 이상 | ±%는 범위로 환산해 low/high, 중간값은 point |
| unit | text | | |
| quote | text | ✓ | 원문 인용(원문에 있어야 저장) |
| source_accession | text FK | ✓ | |
| source_document_id, source_chunk_id | FK | | 근거 위치 |
| announced_at | date | ✓ | |
| extractor | text | ✓ | `rule`, `llm:gemini-flash` … |
| confidence | real | | |
| status | text | ✓ | `active` · `superseded` · `withdrawn` |

### guidance_revision (C), narrative (B), verdict (C), score (C)
- **guidance_revision**: guidance_id(새) · prev_id(직전) · direction(`up`·`down`·`maintain`·`widen`·`narrow`) · change_pct · revised_at. 미국은 대부분 다음 분기 8-K 2.02에서 갱신된다(7.01은 보조).
- **narrative**: cik · accession · topic · summary · quote_chunk_ids(근거 문단, 필수 표시) · model.
- **verdict**: guidance_id · actual_id(대기면 NULL) · status(`above`·`within`·`below`·`pending`·`reference`) · distance_grade(1~5) · surprise_pct · progress_pct · evidence_chunk_ids · rule_version · is_current · judged_at. 가이던스당 `is_current = TRUE`는 1건만 허용.
- **score**: (cik, as_of) · credibility · hit_rate · n_judged · style · risk_likelihood(1~5) · risk_impact(1~5) · risk_grade · rule_version.

### portfolio_holding (D), price (A), job_run (전체)
- **portfolio_holding**: (owner, ticker) · shares · weight · note. 서비스 외 종목도 담을 수 있게 FK 없음.
- **price**: (ticker, date) · close · source(`yfinance`·`stooq`).
- **job_run**: kind(`ingest`·`parse`·`embed`·`extract`·`judge`·`universe`·`price`) · target · trigger(`schedule`·`manual`·`request`) · status(`running`·`success`·`partial`·`failed`) · n_new_filings · n_documents · n_errors · error · params · started_at · finished_at.

## 4. 검색 보조 기능 (002·003, B가 써도 되고 직접 짜도 된다)

| 구성 | 내용 |
|---|---|
| `document_chunk.tsv` + GIN 색인 | 영어 키워드 색인(자동 계산 컬럼) |
| `match_chunks(벡터768, cik, k, 절[], 기준일)` | 종목·절로 거른 뒤 코사인 유사도 상위 k |
| `hybrid_search(질문, 벡터768, cik, k, 절[])` | 벡터 순위 + 키워드 순위를 RRF로 결합 |
| `v_embedding_queue` | 종목별 임베딩 대기·완료 수 |
| `v_storage_usage` | 테이블별 용량과 500MB 대비 비율 |

## 4-1. 수집기가 테이블을 채우는 규칙 (`app/collect/jobs.py`)

실행: `cd backend && python -m app.collect.jobs --featured` (또는 `--tickers NVDA,MSFT`). 정기 실행은 `.github/workflows/collect.yml`(월·목 07:17 KST). 기업 1곳 = 트랜잭션 1개, 실행 1회 = `job_run` 1행.

| 테이블 | 채우는 규칙 |
|---|---|
| `company`, `ticker` | SEC submissions의 이름·SIC·회계연도 말일·티커·거래소. `filer_type`은 10-K/10-Q 제출 여부로 판정 |
| `filing` | 최근 1년(`--since`)의 실적 8-K(Item 2.02, 한 건도 없으면 7.01) 최신 4건 + 같은 기간 10-Q·10-K(메타데이터만) |
| `raw_document` | 실적 8-K의 부속서류(.htm, 3MB 이하, 최대 6개). 원본 HTML의 sha256이 같으면 다시 쓰지 않음. `doc_role`은 파일명·EX 번호로 판정, `guidance_grade`는 문서 단위 탐지 |
| `document_section` | `outlook`(Outlook/Guidance 제목 아래 블록, 없으면 가이던스 문장), `quote`(경영진 인용), `other`(면책 조항·회사 소개·연락처), 나머지 `results`. 보도자료 첫머리의 "Raises Guidance" 같은 부제는 제목으로 보지 않음. 10-K/10-Q의 `business`·`mdna`는 다음 단계 |
| `actual` | XBRL companyfacts, 2021년 이후 3개월·연간 값. 같은 기간·지표를 보고한 모든 공시를 저장하고 가장 먼저 낸 값에 `is_first_reported`. 빠진 분기는 계산해 `is_derived`(누적 차감, Q4 = 연간 − 1~3분기; EPS는 계산하지 않음) |
| `company.guidance_grade` | 문서별 탐지 등급 중 최고값(A/B/N, 실적 8-K 없으면 X) → `service_status`·`service_reason` |

회계연도 표기: 회계연도 말일 기준으로 분기를 정하고, 연도는 회사 공시의 관행을 따른다(Home Depot은 2027년 1월에 끝나는 해를 "fiscal 2026", Walmart는 "fiscal 2027").

캐시: SEC 응답은 `SEC_CACHE_DIR`에 URL별 gzip으로 저장(전수 조사 스크립트와 같은 형식이라 기존 `sp500_scan/sec_cache`를 그대로 재사용). 제출 목록·XBRL은 12시간이 지나면 다시 받고, 공시 문서는 바뀌지 않으므로 계속 재사용.



## 4-2. 전 종목 목록과 서비스 상태 (`app/collect/tickers.py`, `--universe`)

SEC `company_tickers_exchange.json`(요청 1건)으로 SEC에 등록된 미국 상장 기업 전체를 `company`·`ticker`에 넣는다. 한 기업의 첫 번째 티커가 대표(`is_primary`), 나머지(우선주·다른 클래스)는 보조.

| service_status | 대상 | 화면 표시(service_reason) |
|---|---|---|
| `service` | 가이던스 등급 A·B | 8-K 실적 발표에 숫자 가이던스 있음 |
| `limited` | 등급 N·X, 해외 기업(20-F/6-K) | 숫자 가이던스 없음(콜에서만 제시) 등 |
| `pending` | NYSE·Nasdaq·Cboe 상장, 아직 조사 전 | 가이던스 미조사 — 조회하면 분석 |
| `excluded` | 장외(OTC)·거래소 없음, XBRL 없음 | 대상에서 제외 사유 |

등급 출처: S&P 500 전수 조사 결과(`backend/app/collect/seed/sp500_guidance_by_company.csv`, 2026-11-26)를 초기값으로 넣고, A3 수집기가 돌면 그 결과로 갱신한다. 날짜(`guidance_grade_at`)가 더 최근인 등급이 이기므로 목록을 다시 적재해도 수집기 결과를 덮어쓰지 않는다.

## 4-3. 적재 범위와 용량 (두 단계)

| 구분 | 대상 | 명령 | 넣는 것 |
|---|---|---|---|
| 주요 종목(전체) | 주요 8종목(합의 후 최대 20) | `--featured --since 2024-11-01 --max-8k 8` | 실적 8-K 2년치 부속서류 전부, 구간, 2021년 이후 실적 |
| S&P 500(경량) | 시드 파일 A·B 등급 408곳 | `--sp500` | 2년치 8-K 중 가이던스가 있는 부속서류와 보도자료만, 구간, 2023년 이후 실적 |

현재 Supabase(2026-11-29 적재): 기업 415곳, 원문 3,802건, 실적 90,679행, 종목 목록 7,988곳, 156MB(31%). 이때는 A가 문단까지 만들어 `document_chunk`에 18,462개가 있다(임베딩 없음). 문단은 이제 B 범위이므로 B가 자기 분할기로 다시 만들 때 비우거나 비교용으로 쓴다(COLLAB 참조). `--sp500`은 DB가 400MB를 넘으면 다음 기업 전에 멈추고, 다시 실행하면 최근 20시간 안에 넣은 기업은 건너뛴다.

## 4-4. 기획서 07장 데이터 소스와 수집 현황 (12-06)

| 원천 | 내용 | 수집 | 저장 위치 |
|---|---|---|---|
| SEC submissions | 8-K·10-Q·10-K 공시 목록 | 주요 종목·S&P 500 경량 | `filing` |
| 8-K Item 2.02 첨부 | 실적 보도자료, CFO 코멘터리, 발표자료 (가이던스 주 원천) | 주요 종목 2년 전부, 경량은 가이던스 있는 문서 | `raw_document` + `document_section`(outlook·quote·other·results) |
| 8-K Item 7.01·8.01 첨부 | 투자자의 날 장기 목표, 가이던스 수정 | 주요 종목, 가이던스가 탐지된 첨부만 | 같음 (`filing.is_earnings = false`) |
| 10-K 본문 | Item 1 사업(전략), Item 7 MD&A | 주요 종목 2년 | `raw_document`(`doc_role = 'primary'`) + `document_section`(business·mdna·other) |
| 10-Q 본문 | Part I Item 2 MD&A | 주요 종목 2년 | 같음 (mdna·other) |
| SEC XBRL companyfacts | 실적 수치 | 주요 종목 2021~, 경량 2023~ | `actual` |
| SEC 종목 디렉터리 | 전 상장사 티커 | 전체 | `company`, `ticker` |
| 주가 | 일별 종가 (Yahoo 조정 종가, 실패 시 Stooq) | `--prices featured` / `sp500` (service 기업) | `price` (`source` = `yahoo_adj` · `stooq`) |
| 6-K·20-F | 외국 기업 | 데모 후 | — |
| 어닝콜 원문 | — | 기획서에서 제외 | — |

10-K·10-Q 구간은 목차에도 같은 항목 제목이 나오므로, 같은 항목이 여러 번 나오면 다음 항목 제목까지가 가장 긴 것을 본문으로 본다. 원문이 같아 다시 쓰지 않는 문서라도 `document_section`이 없으면 구간을 채운다(003 이전 적재분).

## 5. 파트 간 합의가 필요한 항목 (12/06)

| # | 항목 | 초안 값 | 합의 대상 |
|---|---|---|---|
| 1 | 임베딩 차원·모델 | 768 / Gemini `gemini-embedding-001` (003 반영) | B |
| 2 | 문단 분할 주체 | B (A는 `document_section`까지) | B |
| 3 | section 분류 값 | outlook·quote·business·mdna·results·other | B |
| 4 | metric 이름 | `actual.metric` 값: revenue, gross_profit, cost_of_revenue, operating_expenses, operating_income, net_income, eps(희석. 기본 EPS로 대체하지 않음), capex, operating_cash_flow, net_interest_income, noninterest_expense (`app/collect/xbrl.py`). COLLAB 3.2의 `eps_diluted`와 맞출 것 | B, C |
| 5 | ±% 가이던스 저장 방식 | low/high로 환산 + point에 중간값 | B, C |
| 6 | 판정 상태·거리 등급 | above·within·below·pending·reference, 1~5 | C, D |
| 7 | 포트폴리오 owner 값 | 브라우저 id(기존 `user_id`와 동일) | D |
| 8 | 주요 종목 8개 | NVDA·AMZN·META·WMT·LLY·HD·CRM·PG (모두 8-K 숫자 가이던스 있음). 기존 앱 기본값(AAPL·MSFT·GOOGL 등)은 8-K 가이던스가 없음 | 전원 |

## 6. 변경 규칙

- 적용된 마이그레이션 파일은 고치지 않는다. 바꿀 것은 `002_….sql`처럼 새 번호로 추가한다. `app/core/migrate.py`가 해시를 비교해 수정된 옛 파일을 경고한다.
- Supabase에서 pgvector 확장이 꺼져 있으면 001이 실패한다: 대시보드 Database → Extensions에서 `vector`를 켜거나, 마이그레이션의 `CREATE EXTENSION`이 권한으로 실행되는지 확인한다.
