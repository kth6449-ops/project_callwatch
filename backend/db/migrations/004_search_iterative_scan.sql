-- 004: 종목(cik) 필터를 건 벡터 검색에서 결과가 모자라거나 비는 문제 해결 (R-012, B 제안)
--
-- HNSW 인덱스는 후보를 ef_search(기본 40)개만 먼저 꺼낸 뒤 where 조건으로 거른다.
-- 다른 종목 문단이 후보를 채우면 요청한 종목은 0건이 될 수 있다.
-- pgvector 0.8의 iterative_scan을 켜면 조건을 만족하는 행이 k개 찰 때까지 인덱스를 더 읽는다.
-- 함수 정의는 바꾸지 않고, 함수가 실행될 때만 이 설정을 쓰게 한다.

-- pgvector 라이브러리를 이 세션에 먼저 올린다. 올리기 전에는 hnsw.* 설정이 '모르는 이름'으로
-- 취급되어, superuser가 아닌 Supabase의 postgres 역할은 ALTER FUNCTION ... SET을 거절당한다.
SELECT '[1,2,3]'::vector;

ALTER FUNCTION match_chunks(vector, text, int, text[], date)
    SET hnsw.iterative_scan = 'strict_order';

ALTER FUNCTION hybrid_search(text, vector, text, int, text[], int, int)
    SET hnsw.iterative_scan = 'strict_order';
