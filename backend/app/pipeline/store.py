import argparse

from pgvector.psycopg import register_vector

from app.core.db import connect
from app.pipeline.embed import MODEL, embed_texts

FETCH_SIZE = 50

def fetch_pending(conn, limit: int, featured_only: bool) -> list[tuple[int, str]]:
    sql = """
        select c.id, c.text
        from document_chunk c
        join company co on co.cik = c.cik
        where c.embedding is null
          and (not %s or co.is_featured)
        order by c.id
        limit %s
    """
    return conn.execute(sql, (featured_only, limit)).fetchall()

def save_vectors(conn, ids: list[int], vectors: list[list[float]]) -> None:
    sql = """
        update document_chunk
        set embedding = %s, embed_model = %s, embedded_at = now()
        where id = %s
    """
    rows = [(v, MODEL, i) for i, v in zip(ids, vectors)]
    with conn.cursor() as cur:
        cur.executemany(sql, rows)

def run(limit_total: int | None, featured_only: bool) -> None:
    done = 0
    with connect() as conn:
        register_vector(conn)
        while limit_total is None or done < limit_total:
            size = FETCH_SIZE if limit_total is None else min(FETCH_SIZE, limit_total - done)
            rows = fetch_pending(conn, size, featured_only)
            if not rows:
                break
            ids = [r[0] for r in rows]
            texts = [r[1] for r in rows]
            vectors = embed_texts(texts)
            save_vectors(conn, ids, vectors)
            done += len(rows)
            print(f"{done}개 저장 (마지막 id {ids[-1]})")
    print(f"완료: {done}개")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=None, help="최대 몇 개까지 (시험용)")
    p.add_argument("--all", action="store_true", help="주요 종목뿐 아니라 전체")
    a = p.parse_args()
    run(a.limit, featured_only=not a.all)