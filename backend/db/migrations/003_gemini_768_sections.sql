-- 003: 임베딩을 Gemini gemini-embedding-001(768차원)에 맞추고, A → B 인터페이스로 구간 테이블을 둔다.
--
--   1. document_chunk.embedding: vector(1024) → vector(768)  (COLLAB Q-003)
--      아직 저장된 임베딩이 없을 때만 바꿀 수 있다. 하나라도 있으면 이 마이그레이션은 멈춘다.
--   2. document_chunk.text_hash: 문단 내용이 같으면 재임베딩을 건너뛰기 위한 열 (COLLAB 3.1 B 제안)
--   3. document_section: A가 원문에서 찾은 구간(가이던스·경영진 발언·MD&A 등)의 글자 위치.
--      B는 이 구간 안에서 문단을 나눈다. 문단 분할·임베딩·검색은 B의 범위다.
--   4. raw_document.guidance_grade / guidance_metrics: 문서 단위 가이던스 탐지 결과 (A/B/N)
--   5. match_chunks / hybrid_search: 768차원으로 다시 만든다 (B가 써도 되고 직접 짜도 된다)

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM document_chunk WHERE embedding IS NOT NULL) THEN
        RAISE EXCEPTION '003: document_chunk에 임베딩이 이미 있어 차원을 바꿀 수 없습니다. 임베딩을 비운 뒤 다시 실행하세요.';
    END IF;
END $$;

-- 1. 768차원 (열에 걸린 뷰·함수·인덱스를 먼저 내리고 다시 만든다)
DROP VIEW IF EXISTS v_embedding_queue;
DROP FUNCTION IF EXISTS match_chunks(vector, text, int, text[], date);
DROP FUNCTION IF EXISTS hybrid_search(text, vector, text, int, text[], int, int);
DROP INDEX IF EXISTS chunk_embedding_hnsw;
ALTER TABLE document_chunk ALTER COLUMN embedding TYPE vector(768);
COMMENT ON COLUMN document_chunk.embedding IS 'Gemini gemini-embedding-001, 768차원, 코사인';
CREATE INDEX IF NOT EXISTS chunk_embedding_hnsw ON document_chunk USING hnsw (embedding vector_cosine_ops);

-- 2. 재임베딩 생략용 해시
ALTER TABLE document_chunk ADD COLUMN IF NOT EXISTS text_hash TEXT;
CREATE INDEX IF NOT EXISTS chunk_text_hash_idx ON document_chunk (text_hash);

-- 3. A → B: 원문 구간
CREATE TABLE IF NOT EXISTS document_section (
    id              BIGSERIAL PRIMARY KEY,
    document_id     BIGINT NOT NULL REFERENCES raw_document(id) ON DELETE CASCADE,
    section         TEXT NOT NULL
                    CHECK (section IN ('outlook', 'quote', 'business', 'mdna', 'results', 'other')),
    char_start      INTEGER NOT NULL CHECK (char_start >= 0),
    char_end        INTEGER NOT NULL CHECK (char_end > char_start),
    UNIQUE (document_id, char_start)
);
CREATE INDEX IF NOT EXISTS section_doc_idx ON document_section (document_id, section);
COMMENT ON TABLE document_section IS 'A가 채움. raw_document.text[char_start:char_end] 가 해당 구간. 구간들은 겹치지 않고 문서 전체를 덮는다';

-- 4. 문서 단위 가이던스 탐지
ALTER TABLE raw_document ADD COLUMN IF NOT EXISTS guidance_grade CHAR(1)
    CHECK (guidance_grade IS NULL OR guidance_grade IN ('A', 'B', 'N'));
ALTER TABLE raw_document ADD COLUMN IF NOT EXISTS guidance_metrics TEXT[];

-- 5. 검색 함수 (768)
CREATE OR REPLACE FUNCTION match_chunks(
    query_embedding vector(768),
    p_cik           text,
    match_count     int     DEFAULT 8,
    p_sections      text[]  DEFAULT NULL,
    p_since         date    DEFAULT NULL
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

CREATE OR REPLACE FUNCTION hybrid_search(
    query_text      text,
    query_embedding vector(768),
    p_cik           text,
    match_count     int     DEFAULT 8,
    p_sections      text[]  DEFAULT NULL,
    rrf_k           int     DEFAULT 60,
    pool            int     DEFAULT 40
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

CREATE OR REPLACE VIEW v_embedding_queue AS
SELECT c.cik,
       count(*) FILTER (WHERE c.embedding IS NULL)     AS pending,
       count(*) FILTER (WHERE c.embedding IS NOT NULL) AS embedded,
       max(c.embedded_at)                               AS last_embedded_at
FROM document_chunk c
GROUP BY c.cik;
