"""질문을 벡터로 바꿔 해당 종목에서 가장 가까운 문단을 찾는다 (A의 match_chunks 사용)."""

import sys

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


def search(question: str, ticker: str, k: int = TOP_K, sections: list[str] | None = None) -> list[dict]:
    qvec = embed_texts([question], task="RETRIEVAL_QUERY")[0]          # 빈칸 B
    with connect() as conn:
        register_vector(conn)
        conn.execute("set hnsw.iterative_scan = strict_order")   # 종목 필터 누락 방지 (R-012)
        cik = ticker_to_cik(conn, ticker)
        if cik is None:
            raise ValueError(f"{ticker}: 종목을 찾을 수 없습니다")
        rows = conn.execute(
            "select id, accession, section, similarity, text "
            "from match_chunks(%s::vector, %s, %s, %s)",
            (qvec, cik, k, sections),                         # 빈칸 C
        ).fetchall()
    return [
        {"id": r[0], "accession": r[1], "section": r[2], "similarity": r[3], "text": r[4]}
        for r in rows
    ]


if __name__ == "__main__":
    ticker, question = sys.argv[1], sys.argv[2]
    for n, hit in enumerate(search(question, ticker), 1):
        print(f"[{n}] {hit['similarity']:.3f}  {hit['section']:<8} {hit['accession']}")
        print(f"    {hit['text'][:200]}")
