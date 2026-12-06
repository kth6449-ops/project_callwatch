-- 002_vector_search.sql
-- A2: pgvector 검색 기능 (001에서 만든 document_chunk.embedding 위에 얹는다)
--   1. 키워드 검색용 tsvector 컬럼 + GIN 색인 (티커·숫자·고유명사 같은 정확 일치)
--   2. match_chunks: 종목·절로 거른 뒤 코사인 유사도 상위 k개
--   3. hybrid_search: 벡터 순위와 키워드 순위(질문 단어 OR 매칭)를 RRF(Reciprocal Rank Fusion)로 결합
--   4. v_storage_usage: 테이블별 용량 (Supabase 무료 500MB 감시)
--   5. v_embedding_queue: 임베딩 대기 현황 (B의 배치가 사용)

-- ---------------------------------------------------------------- 키워드 색인
ALTER TABLE document_chunk
    ADD COLUMN IF NOT EXISTS tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('english', text)) STORED;
CREATE INDEX IF NOT EXISTS chunk_tsv_gin ON document_chunk USING gin (tsv);

-- ---------------------------------------------------------------- 벡터 검색
-- 종목(cik) 필터가 필수다: 다른 종목 문서가 근거로 섞이지 않게 한다.
-- 데모 규모(약 20종목, 수만 문단)에서는 종목 필터 후 정확 탐색도 충분히 빠르다.
CREATE OR REPLACE FUNCTION match_chunks(
    query_embedding vector(1024),
    p_cik           text,
    match_count     int     DEFAULT 8,
    p_sections      text[]  DEFAULT NULL,      -- NULL = 모든 절
    p_since         date    DEFAULT NULL       -- 이 날짜 이후 공시만
)
RETURNS TABLE (
    id bigint, accession text, section text, chunk_index int,
    char_start int, char_end int, text text, similarity double precision
)
LANGUAGE sql STABLE
AS $$
    SELECT c.id, c.accession, c.section, c.chunk_index, c.char_start, c.char_end, c.text,
           1 - (c.embedding <=> query_embedding) AS similarity
    FROM document_chunk c
    JOIN filing f ON f.accession = c.accession
    WHERE c.cik = p_cik
      AND c.embedding IS NOT NULL
      AND (p_sections IS NULL OR c.section = ANY (p_sections))
      AND (p_since IS NULL OR f.filed_at >= p_since)
    ORDER BY c.embedding <=> query_embedding
    LIMIT match_count
$$;

-- ---------------------------------------------------------------- 결합 검색 (벡터 + 키워드)
-- RRF 점수 = Σ 1 / (rrf_k + 순위). 두 목록 중 한쪽에만 있어도 후보가 된다.
CREATE OR REPLACE FUNCTION hybrid_search(
    query_text      text,
    query_embedding vector(1024),
    p_cik           text,
    match_count     int     DEFAULT 8,
    p_sections      text[]  DEFAULT NULL,
    rrf_k           int     DEFAULT 60,
    pool            int     DEFAULT 40         -- 각 방식에서 먼저 뽑는 후보 수
)
RETURNS TABLE (
    id bigint, accession text, section text, text text,
    score double precision, vector_rank int, keyword_rank int
)
LANGUAGE sql STABLE
AS $$
    WITH v AS (
        SELECT c.id, row_number() OVER (ORDER BY c.embedding <=> query_embedding)::int AS r
        FROM document_chunk c
        WHERE c.cik = p_cik AND c.embedding IS NOT NULL
          AND (p_sections IS NULL OR c.section = ANY (p_sections))
        ORDER BY c.embedding <=> query_embedding
        LIMIT pool
    ),
    k AS (
        SELECT c.id,
               row_number() OVER (ORDER BY ts_rank_cd(c.tsv, q) DESC)::int AS r
        FROM document_chunk c,
             -- 질문 단어 중 하나라도 있으면 후보(OR). 많이·가깝게 맞을수록 순위가 높다
             to_tsquery('english', coalesce(nullif(replace(plainto_tsquery('english', query_text)::text, ' & ', ' | '), ''), 'xqzv')) q
        WHERE c.cik = p_cik AND c.tsv @@ q
          AND (p_sections IS NULL OR c.section = ANY (p_sections))
        ORDER BY ts_rank_cd(c.tsv, q) DESC
        LIMIT pool
    ),
    fused AS (
        SELECT coalesce(v.id, k.id) AS id,
               coalesce(1.0 / (rrf_k + v.r), 0) + coalesce(1.0 / (rrf_k + k.r), 0) AS score,
               v.r AS vector_rank, k.r AS keyword_rank
        FROM v FULL OUTER JOIN k ON v.id = k.id
    )
    SELECT c.id, c.accession, c.section, c.text, f.score, f.vector_rank, f.keyword_rank
    FROM fused f JOIN document_chunk c ON c.id = f.id
    ORDER BY f.score DESC, c.id
    LIMIT match_count
$$;

-- ---------------------------------------------------------------- 운영 뷰
CREATE OR REPLACE VIEW v_embedding_queue AS
SELECT c.cik,
       count(*) FILTER (WHERE c.embedding IS NULL)     AS pending,
       count(*) FILTER (WHERE c.embedding IS NOT NULL) AS embedded,
       max(c.embedded_at)                               AS last_embedded_at
FROM document_chunk c
GROUP BY c.cik;

CREATE OR REPLACE VIEW v_storage_usage AS
SELECT c.relname                                        AS table_name,
       pg_total_relation_size(c.oid)                    AS total_bytes,
       pg_size_pretty(pg_total_relation_size(c.oid))    AS total,
       pg_size_pretty(pg_indexes_size(c.oid))           AS indexes,
       c.reltuples::bigint                              AS approx_rows,
       round(100.0 * pg_total_relation_size(c.oid) / (500 * 1024 * 1024), 1) AS pct_of_500mb
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY pg_total_relation_size(c.oid) DESC;
