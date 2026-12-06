-- 001_normalized_schema.sql
-- CallWatch 정규화 스키마 (A 파트: 데이터 수집·저장)
--
-- 원칙
--   1. 원천(공시)은 덮어쓰지 않는다: filing·raw_document는 접수번호(accession)·해시로 한 번만 저장.
--   2. 판단 결과는 이력으로 쌓는다: guidance_revision, verdict(is_current), score(as_of).
--   3. 실적은 최초 보고값을 보존한다: actual.is_first_reported, 정정값은 별도 행.
--   4. 모든 배치는 job_run에 기록한다.
-- 테이블을 채우는 파트: A = company, ticker, filing, raw_document, document_chunk(본문), actual, price, job_run
--                       B = document_chunk.embedding, guidance, narrative
--                       C = guidance_revision, verdict, score
--                       D = portfolio_holding
-- 기존 테이블(kv_cache, holdings, transcripts, reports)은 그대로 두고 병행한다.

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------- 기업·종목
CREATE TABLE IF NOT EXISTS company (
    cik                 TEXT PRIMARY KEY CHECK (cik ~ '^[0-9]{10}$'),   -- 10자리, 앞자리 0 포함
    name                TEXT NOT NULL,
    filer_type          TEXT NOT NULL DEFAULT 'unknown'
                        CHECK (filer_type IN ('domestic', 'foreign', 'other', 'unknown')),  -- 10-K / 20-F·40-F / 기타
    fiscal_year_end     TEXT CHECK (fiscal_year_end ~ '^[0-9]{4}$'),    -- MMDD, 예: 0126 (NVIDIA)
    sic                 TEXT,
    has_xbrl            BOOLEAN,                                        -- companyfacts 존재 여부
    service_status      TEXT NOT NULL DEFAULT 'pending'
                        CHECK (service_status IN ('service', 'limited', 'excluded', 'pending')),
    service_reason      TEXT,                                           -- 화면에 보여줄 판정 사유
    guidance_grade      TEXT CHECK (guidance_grade IN ('A', 'B', 'N', 'X')),  -- 8-K 숫자 가이던스 탐지 등급
    guidance_grade_at   DATE,
    is_featured         BOOLEAN NOT NULL DEFAULT FALSE,                 -- 미리 분석해 두는 주요 종목
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 한 기업에 티커가 여럿일 수 있다 (GOOGL/GOOG, BRK-A/BRK-B)
CREATE TABLE IF NOT EXISTS ticker (
    ticker      TEXT PRIMARY KEY,                                       -- 대문자, SEC 표기(BRK-B)
    cik         TEXT NOT NULL REFERENCES company(cik) ON DELETE CASCADE,
    exchange    TEXT,                                                   -- Nasdaq, NYSE, OTC ...
    is_primary  BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ticker_cik_idx ON ticker (cik);

-- ---------------------------------------------------------------- 공시·원문
CREATE TABLE IF NOT EXISTS filing (
    accession       TEXT PRIMARY KEY CHECK (accession ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}$'),
    cik             TEXT NOT NULL REFERENCES company(cik) ON DELETE CASCADE,
    form            TEXT NOT NULL,                                      -- 8-K, 8-K/A, 10-Q, 10-K, 6-K, 20-F ...
    items           TEXT[] NOT NULL DEFAULT '{}',                       -- 8-K 항목 코드 {2.02, 9.01}
    filed_at        DATE NOT NULL,
    accepted_at     TIMESTAMPTZ,                                        -- 장 마감 전후 판별
    period_end      DATE,                                               -- reportDate
    primary_doc     TEXT,
    url             TEXT NOT NULL,
    is_earnings     BOOLEAN NOT NULL DEFAULT FALSE,                     -- 실적 발표 공시(2.02, 없으면 7.01 대체)
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS filing_cik_date_idx ON filing (cik, filed_at DESC);
CREATE INDEX IF NOT EXISTS filing_earnings_idx ON filing (cik, filed_at DESC) WHERE is_earnings;

-- 공시 1건 안의 문서(본문, Ex-99.1 보도자료, CFO 코멘터리 ...)
CREATE TABLE IF NOT EXISTS raw_document (
    id              BIGSERIAL PRIMARY KEY,
    accession       TEXT NOT NULL REFERENCES filing(accession) ON DELETE CASCADE,
    name            TEXT NOT NULL,                                      -- 파일명
    doc_role        TEXT NOT NULL DEFAULT 'other'
                    CHECK (doc_role IN ('primary', 'press_release', 'cfo_commentary', 'presentation',
                                        'shareholder_letter', 'other')),
    url             TEXT NOT NULL,
    size_bytes      INTEGER,
    sha256          TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),    -- 원본 HTML 해시(변경 감지)
    text            TEXT NOT NULL,                                      -- 추출 텍스트. 원본 HTML은 DB에 두지 않음
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (accession, name)
);

-- 문단 + 임베딩 (B가 embedding을 채움)
CREATE TABLE IF NOT EXISTS document_chunk (
    id              BIGSERIAL PRIMARY KEY,
    document_id     BIGINT NOT NULL REFERENCES raw_document(id) ON DELETE CASCADE,
    cik             TEXT NOT NULL REFERENCES company(cik) ON DELETE CASCADE,  -- 종목 필터용(비정규화)
    accession       TEXT NOT NULL,
    section         TEXT NOT NULL DEFAULT 'other'
                    CHECK (section IN ('outlook', 'quote', 'business', 'mdna', 'results', 'other')),
    chunk_index     INTEGER NOT NULL,
    char_start      INTEGER NOT NULL,
    char_end        INTEGER NOT NULL,
    text            TEXT NOT NULL,
    embedding       vector(1024),                                       -- bge-m3. 차원 변경 시 새 마이그레이션
    embed_model     TEXT,
    embedded_at     TIMESTAMPTZ,
    UNIQUE (document_id, chunk_index)
);
CREATE INDEX IF NOT EXISTS chunk_cik_section_idx ON document_chunk (cik, section);
CREATE INDEX IF NOT EXISTS chunk_embedding_hnsw ON document_chunk
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunk_pending_embed_idx ON document_chunk (id) WHERE embedding IS NULL;

-- ---------------------------------------------------------------- 실적 (C가 읽음)
CREATE TABLE IF NOT EXISTS actual (
    id                  BIGSERIAL PRIMARY KEY,
    cik                 TEXT NOT NULL REFERENCES company(cik) ON DELETE CASCADE,
    metric              TEXT NOT NULL,                                  -- metrics.py 키: revenue, eps, capex ...
    concept             TEXT NOT NULL,                                  -- XBRL 태그: us-gaap:Revenues ...
    period_start        DATE,                                           -- 시점 값(재무상태표)이면 NULL
    period_end          DATE NOT NULL,
    duration_days       INTEGER GENERATED ALWAYS AS (period_end - period_start) STORED,
    fiscal_year         INTEGER,
    fiscal_period       TEXT CHECK (fiscal_period IN ('Q1', 'Q2', 'Q3', 'Q4', 'FY', 'H1', 'H2')),
    value               NUMERIC NOT NULL,
    unit                TEXT NOT NULL,                                  -- USD, USD/shares, pure ...
    accession           TEXT NOT NULL,                                  -- 값을 보고한 공시
    form                TEXT,
    filed_at            DATE NOT NULL,
    is_first_reported   BOOLEAN NOT NULL DEFAULT FALSE,                 -- 같은 지표·기간 중 최초 보고값
    is_derived          BOOLEAN NOT NULL DEFAULT FALSE,                 -- Q4 = FY - 9M 같은 계산값
    derived_from        BIGINT[],                                       -- 계산에 쓴 actual.id
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (cik, metric, concept, period_start, period_end, accession)
);
CREATE INDEX IF NOT EXISTS actual_lookup_idx ON actual (cik, metric, period_end);
CREATE INDEX IF NOT EXISTS actual_first_idx ON actual (cik, metric, period_end) WHERE is_first_reported;

-- ---------------------------------------------------------------- 가이던스 (B가 씀, C가 읽음)
CREATE TABLE IF NOT EXISTS guidance (
    id                  BIGSERIAL PRIMARY KEY,
    cik                 TEXT NOT NULL REFERENCES company(cik) ON DELETE CASCADE,
    metric              TEXT NOT NULL,
    basis               TEXT NOT NULL DEFAULT 'gaap' CHECK (basis IN ('gaap', 'non_gaap', 'unknown')),
    segment             TEXT,                                           -- NULL = 전사
    period_label        TEXT NOT NULL,                                  -- 원문 표현: "Q4 FY2027", "full year 2026"
    period_start        DATE,
    period_end          DATE,
    value_type          TEXT NOT NULL
                        CHECK (value_type IN ('point', 'range', 'plus_minus', 'floor', 'ceiling',
                                              'growth', 'margin', 'qualitative')),
    value_low           NUMERIC,
    value_high          NUMERIC,
    value_point         NUMERIC,
    unit                TEXT,
    quote               TEXT NOT NULL,                                  -- 원문 인용(검증용)
    source_accession    TEXT NOT NULL REFERENCES filing(accession),
    source_document_id  BIGINT REFERENCES raw_document(id),
    source_chunk_id     BIGINT REFERENCES document_chunk(id),
    announced_at        DATE NOT NULL,
    extractor           TEXT NOT NULL,                                  -- 'rule', 'llm:gemini-flash' ...
    confidence          REAL,
    status              TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'withdrawn')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (value_type = 'qualitative' OR value_low IS NOT NULL OR value_high IS NOT NULL OR value_point IS NOT NULL),
    UNIQUE NULLS NOT DISTINCT (cik, metric, basis, segment, period_label, source_accession)
);
CREATE INDEX IF NOT EXISTS guidance_lookup_idx ON guidance (cik, metric, period_end);

-- 같은 지표·기간 가이던스의 상향·하향·유지 (C)
CREATE TABLE IF NOT EXISTS guidance_revision (
    id              BIGSERIAL PRIMARY KEY,
    guidance_id     BIGINT NOT NULL REFERENCES guidance(id) ON DELETE CASCADE,  -- 새 가이던스
    prev_id         BIGINT NOT NULL REFERENCES guidance(id) ON DELETE CASCADE,  -- 직전 가이던스
    direction       TEXT NOT NULL CHECK (direction IN ('up', 'down', 'maintain', 'widen', 'narrow')),
    change_pct      NUMERIC,                                                    -- 중간값 기준 변화율
    revised_at      DATE NOT NULL,
    UNIQUE (guidance_id, prev_id)
);

-- 경영진 서술 요약 (B)
CREATE TABLE IF NOT EXISTS narrative (
    id              BIGSERIAL PRIMARY KEY,
    cik             TEXT NOT NULL REFERENCES company(cik) ON DELETE CASCADE,
    accession       TEXT NOT NULL REFERENCES filing(accession),
    topic           TEXT NOT NULL,                                  -- strategy, growth, risk ...
    summary         TEXT NOT NULL,
    quote_chunk_ids BIGINT[] NOT NULL DEFAULT '{}',                 -- 근거 문단(필수 표시)
    model           TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- 판정·점수 (C)
CREATE TABLE IF NOT EXISTS verdict (
    id                  BIGSERIAL PRIMARY KEY,
    guidance_id         BIGINT NOT NULL REFERENCES guidance(id) ON DELETE CASCADE,
    actual_id           BIGINT REFERENCES actual(id),               -- 대기 중이면 NULL
    status              TEXT NOT NULL CHECK (status IN ('above', 'within', 'below', 'pending', 'reference')),
    distance_grade      SMALLINT CHECK (distance_grade BETWEEN 1 AND 5),
    surprise_pct        NUMERIC,
    progress_pct        NUMERIC,                                    -- 연간 가이던스 진행률
    evidence_chunk_ids  BIGINT[] NOT NULL DEFAULT '{}',
    rule_version        TEXT NOT NULL,
    is_current          BOOLEAN NOT NULL DEFAULT TRUE,              -- 이전 판정은 FALSE로 남김
    judged_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS verdict_current_uq ON verdict (guidance_id) WHERE is_current;

CREATE TABLE IF NOT EXISTS score (
    cik                 TEXT NOT NULL REFERENCES company(cik) ON DELETE CASCADE,
    as_of               DATE NOT NULL,
    credibility         NUMERIC,
    hit_rate            NUMERIC,
    n_judged            INTEGER NOT NULL DEFAULT 0,
    style               TEXT,                                       -- conservative, aggressive ...
    risk_likelihood     SMALLINT CHECK (risk_likelihood BETWEEN 1 AND 5),
    risk_impact         SMALLINT CHECK (risk_impact BETWEEN 1 AND 5),
    risk_grade          TEXT,
    rule_version        TEXT NOT NULL,
    PRIMARY KEY (cik, as_of)
);

-- ---------------------------------------------------------------- 사용자·시세 (D, A)
CREATE TABLE IF NOT EXISTS portfolio_holding (
    owner       TEXT NOT NULL,                                      -- 브라우저 id 또는 계정 id
    ticker      TEXT NOT NULL,                                      -- 서비스 외 종목도 허용(FK 없음)
    shares      NUMERIC,
    weight      NUMERIC,
    note        TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (owner, ticker)
);

CREATE TABLE IF NOT EXISTS price (
    ticker  TEXT NOT NULL,
    date    DATE NOT NULL,
    close   NUMERIC NOT NULL,
    source  TEXT NOT NULL DEFAULT 'yfinance',
    PRIMARY KEY (ticker, date)
);

-- ---------------------------------------------------------------- 실행 기록
CREATE TABLE IF NOT EXISTS job_run (
    id              BIGSERIAL PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('ingest', 'parse', 'embed', 'extract', 'judge', 'universe', 'price')),
    target          TEXT,                                           -- cik, 'featured', 'all' ...
    trigger         TEXT NOT NULL DEFAULT 'manual' CHECK (trigger IN ('schedule', 'manual', 'request')),
    status          TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'success', 'partial', 'failed')),
    n_new_filings   INTEGER NOT NULL DEFAULT 0,
    n_documents     INTEGER NOT NULL DEFAULT 0,
    n_errors        INTEGER NOT NULL DEFAULT 0,
    error           TEXT,
    params          JSONB NOT NULL DEFAULT '{}',
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS job_run_recent_idx ON job_run (kind, started_at DESC);

-- ---------------------------------------------------------------- 조회용 뷰
-- 종목 검색: 티커 → 기업 + 서비스 상태 (D가 사용)
CREATE OR REPLACE VIEW v_ticker_search AS
SELECT t.ticker, t.exchange, c.cik, c.name, c.filer_type, c.service_status, c.service_reason,
       c.guidance_grade, c.is_featured
FROM ticker t JOIN company c USING (cik);

-- 지표·기간별 최초 보고 실적 (C가 사용)
CREATE OR REPLACE VIEW v_actual_first AS
SELECT * FROM actual WHERE is_first_reported;
