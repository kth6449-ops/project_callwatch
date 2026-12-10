"""질문을 벡터로 바꿔 해당 종목에서 가장 가까운 문단을 찾는다 (A의 match_chunks 사용)."""

import sys
from datetime import date

from pgvector.psycopg import register_vector

from app.core.db import connect
from app.pipeline.embed import embed_texts

TOP_K = 5                     # 결정 1


def ticker_to_cik(conn, ticker: str) -> str | None:
    row = conn.execute(
        "select cik from ticker where ticker = %s",
        (ticker.upper(),),          # 빈칸 A
    ).fetchone()
    return row[0] if row else None

def service_info(ticker: str) -> tuple[str, str] | None:
    """종목의 서비스 상태와 이유를 돌려준다. 종목이 없으면 None."""
    with connect() as conn:
        return conn.execute(
            "select co.service_status, co.service_reason "
            "from ticker t join company co on co.cik = t.cik "
            "where t.ticker = %s",
            (ticker.upper(),),
        ).fetchone()

def search(question: str, ticker: str, k: int = TOP_K, sections: list[str] | None = None,
           since: date | None = None) -> list[dict]:
    """since: 이 날짜 이후에 제출된 공시만 검색한다 (최신 공시 우선). None이면 전체."""
    qvec = embed_texts([question], task="RETRIEVAL_QUERY")[0]          # 빈칸 B
    with connect() as conn:
        register_vector(conn)
        conn.execute("set hnsw.iterative_scan = strict_order")   # 종목 필터 누락 방지 (R-012)
        cik = ticker_to_cik(conn, ticker)
        if cik is None:
            raise ValueError(f"{ticker}: 종목을 찾을 수 없습니다")
        rows = conn.execute(
            "select m.id, m.accession, m.section, m.similarity, m.text, f.filed_at, rd.url "
            "from match_chunks(%s::vector, %s, %s, %s, %s) m "
            "join filing f on f.accession = m.accession "
            "join document_chunk dc on dc.id = m.id "
            "join raw_document rd on rd.id = dc.document_id "
            "order by m.similarity desc",
            (qvec, cik, k, sections, since),                  # 빈칸 C
        ).fetchall()
    return [
        {"id": r[0], "accession": r[1], "section": r[2], "similarity": r[3], "text": r[4], "filed_at": r[5], "url": r[6]}
        for r in rows
    ]

if __name__ == "__main__":
    ticker, question = sys.argv[1], sys.argv[2]
    hits = search(question, ticker)
    if not hits:
        info = service_info(ticker)
        status, reason = info if info else ("unknown", "종목 정보 없음")
        print(f"{ticker}: 검색 결과가 없습니다. (서비스 상태: {status})")
        print(f"    이유: {reason}")
    for n, hit in enumerate(hits, 1):
        print(f"[{n}] {hit['similarity']:.3f}  {hit['section']:<8} {hit['accession']}  {hit['filed_at']}")
        print(f"    {hit['text'][:200]}")