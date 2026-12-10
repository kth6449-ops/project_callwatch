"""가이던스 → 근거 문단 연결: guidance.source_chunk_id를 채운다 (B, 12-10).

C가 넣은 가이던스의 인용문(quote)은 원문 그대로다. 같은 문서(source_document_id)의 문단 중
인용문을 통째로 포함한 것을 찾아 연결한다. 겹침 때문에 여러 문단에 들어 있으면
outlook 구간 → 앞쪽 문단 순으로 하나를 고른다.

B가 쓰는 guidance 열은 source_chunk_id 하나뿐이다. 이미 채워진 행은 건드리지 않는다.
C가 가이던스를 다시 적재하면(rule 행을 지우고 새로 넣음) 연결이 사라지므로 이 스크립트를 다시 실행한다.

    cd backend
    python -m app.pipeline.link_guidance --dry-run
    python -m app.pipeline.link_guidance
"""
import argparse

from app.core.db import connect

MATCH = """
    select g.id,
           (select dc.id from document_chunk dc
             where dc.document_id = g.source_document_id
               and position(g.quote in dc.text) > 0
             order by (dc.section = 'outlook') desc, dc.chunk_index
             limit 1) as chunk_id
    from guidance g
    where g.source_chunk_id is null and g.quote is not null and g.source_document_id is not null
"""


def run(dry_run: bool = False) -> None:
    with connect() as conn:
        rows = conn.execute(MATCH).fetchall()
        found = [(chunk_id, gid) for gid, chunk_id in rows if chunk_id]
        missing = [gid for gid, chunk_id in rows if not chunk_id]
        print(f"연결할 가이던스 {len(rows)}건: 문단 찾음 {len(found)}, 못 찾음 {len(missing)}")
        if missing:
            print(f"  못 찾은 guidance.id: {missing[:20]}{' ...' if len(missing) > 20 else ''}"
                  " (문서에 문단이 없으면 chunk.py 먼저)")
        if dry_run or not found:
            return
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany("update guidance set source_chunk_id = %s where id = %s and source_chunk_id is null", found)
        print(f"저장: {len(found)}건")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="guidance.source_chunk_id 채우기")
    p.add_argument("--dry-run", action="store_true")
    run(dry_run=p.parse_args().dry_run)
