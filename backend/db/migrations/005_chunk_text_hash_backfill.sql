-- 005: document_chunk.text_hash 채우기와 NOT NULL (R-018, B 제안대로 A가 처리). 004는 B 사용(R-020)
--
-- 1. 기존 문단의 text_hash를 md5(text)로 채운다 (R-008: 기존 18,462개 문단을 그대로 쓰기로 함)
-- 2. NOT NULL로 바꾼다 (R-002 합의: R-008 결정 후 전환)
-- 3. 앞으로 문단을 넣거나 text를 고치면 트리거가 md5(text)를 넣는다 → B 적재 코드는 바꿀 것 없음
--
-- 크기: UPDATE로 문단 표(heap)가 한 벌 더 쓰인다. 벡터는 별도 저장(TOAST)이라 다시 쓰지 않는다.
-- 로컬 6,000행 시험에서 +21%(58→70MB). 12-10 DB 358MB 기준 약 +30~40MB 예상(무료 한도 500MB).
-- 검색 함수는 다시 만들지 않으므로 004의 iterative_scan 설정은 그대로다(R-014).

UPDATE document_chunk SET text_hash = md5(text)
WHERE text_hash IS DISTINCT FROM md5(text);

ALTER TABLE document_chunk ALTER COLUMN text_hash SET NOT NULL;

CREATE OR REPLACE FUNCTION chunk_set_text_hash() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.text_hash := md5(NEW.text);
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS chunk_text_hash_trg ON document_chunk;
CREATE TRIGGER chunk_text_hash_trg BEFORE INSERT OR UPDATE OF text ON document_chunk
    FOR EACH ROW EXECUTE FUNCTION chunk_set_text_hash();
