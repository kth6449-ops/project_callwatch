"""1단계 문단 분할: 구간(document_section)은 있는데 문단(document_chunk)이 없는 문서를 나눠 넣는다 (R-015).

규칙 (CLAUDE.md 1단계 조건)
- 조각은 약 900자 이내. 줄(문단) 경계에서 나눈다.
- 한 줄이 900자를 넘으면 자르되, 앞 조각의 끝 150자가 다음 조각 앞에 겹치게 한다.
- 구간을 넘나들지 않는다. 한 조각은 한 구간(outlook·results·mdna ...)에만 속한다.
- 위치는 raw_document.text 안의 글자 번호(char_start, char_end)로 저장한다. A가 만든 기존 문단과 같은 방식.
- chunk_index는 문서 안에서 0부터 이어진다. 문서 단위로 한 번에 넣어 중간에 멈춰도 반쪽 문서가 남지 않는다.

임베딩은 넣지 않는다. 넣은 뒤 `python -m app.pipeline.store --all`로 채운다.

    cd backend
    python -m app.pipeline.chunk --dry-run            # 몇 개가 생길지 보기만
    python -m app.pipeline.chunk --featured           # 주요 종목만
    python -m app.pipeline.chunk --featured --forms 8-K                 # 주요 종목 8-K 전부
    python -m app.pipeline.chunk --featured --forms 10-Q 10-K --since-months 6

용량 주의 (12-10): 문단 1개가 벡터·인덱스 포함 약 10KB. Supabase 무료 한도 500MB에서
DB가 358MB였고, 문단 없는 문서 294건을 전부 넣으면 약 35,000개(350MB)라 한도를 넘는다.
그래서 서식·종목·기간으로 골라 넣는다.
"""
import argparse
import hashlib
import re
from datetime import date, timedelta

from app.core.db import connect

SIZE = 900
OVERLAP = 150
_LINE = re.compile(r"[^\n]+")          # 빈 줄이 아닌 한 줄 = 문단 하나
_BREAK = re.compile(r"[.!?;|]\s|\s")  # 긴 줄을 자를 때 고를 경계 (문장 끝 우선, 없으면 공백)


def _cut_long(start: int, end: int, text: str) -> list[tuple[int, int]]:
    """SIZE보다 긴 줄 하나를 OVERLAP만큼 겹치게 자른다. 가능하면 문장 끝이나 공백에서 자른다."""
    spans, s = [], start
    while end - s > SIZE:
        e = s + SIZE
        window = text[s + SIZE // 2:e]                      # 뒤쪽 절반에서 경계를 찾는다
        cuts = [m.end() for m in _BREAK.finditer(window)]
        if cuts:
            e = s + SIZE // 2 + cuts[-1]
        spans.append((s, e))
        s = max(e - OVERLAP, s + 1)
    spans.append((s, end))
    return spans


def split_span(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """원문의 [start, end) 구간을 조각 위치 목록으로 나눈다."""
    lines = [(start + m.start(), start + m.end()) for m in _LINE.finditer(text[start:end])]
    lines = [(s, e) for s, e in lines if text[s:e].strip()]

    spans: list[tuple[int, int]] = []
    cur_s = cur_e = None
    for s, e in lines:
        if e - s > SIZE:                                     # 혼자 너무 긴 줄
            if cur_s is not None:
                spans.append((cur_s, cur_e))
                cur_s = None
            spans.extend(_cut_long(s, e, text))
        elif cur_s is None:
            cur_s, cur_e = s, e
        elif e - cur_s <= SIZE:                              # 현재 조각에 이어 붙여도 SIZE 이내
            cur_e = e
        else:
            spans.append((cur_s, cur_e))
            cur_s, cur_e = s, e
    if cur_s is not None:
        spans.append((cur_s, cur_e))

    # 앞뒤 공백을 걷어 내고 위치를 맞춘다
    out = []
    for s, e in spans:
        piece = text[s:e]
        s2 = s + len(piece) - len(piece.lstrip())
        e2 = e - (len(piece) - len(piece.rstrip()))
        if e2 > s2:
            out.append((s2, e2))
    return out


def chunk_document(text: str, sections: list[tuple[str, int, int]]) -> list[dict]:
    """문서 한 건의 구간 목록 → 넣을 문단 목록."""
    rows = []
    for section, start, end in sorted(sections, key=lambda x: x[1]):
        for s, e in split_span(text, start, min(end, len(text))):
            piece = text[s:e]
            rows.append({"section": section, "char_start": s, "char_end": e, "text": piece,
                         "text_hash": hashlib.md5(piece.encode("utf-8")).hexdigest()})
    for i, r in enumerate(rows):
        r["chunk_index"] = i
    return rows


def pending_documents(conn, featured_only: bool, limit: int | None, forms: list[str] | None = None,
                      since: date | None = None) -> list[tuple]:
    """구간은 있는데 문단이 하나도 없는 문서."""
    return conn.execute(
        """select rd.id, rd.accession, f.cik
           from raw_document rd
           join filing f on f.accession = rd.accession
           join company co on co.cik = f.cik
           where exists (select 1 from document_section s where s.document_id = rd.id)
             and not exists (select 1 from document_chunk c where c.document_id = rd.id)
             and (not %s or co.is_featured)
             and (%s::text[] is null or split_part(f.form, '/', 1) = any(%s::text[]))
             and (%s::date is null or f.filed_at >= %s::date)
           order by f.filed_at desc, rd.id
           limit %s""",
        (featured_only, forms, forms, since, since, limit),
    ).fetchall()


def run(featured_only: bool = False, limit: int | None = None, dry_run: bool = False,
        forms: list[str] | None = None, since_months: int | None = None) -> None:
    since = date.today() - timedelta(days=30 * since_months) if since_months else None
    with connect() as conn:
        docs = pending_documents(conn, featured_only, limit, forms, since)
        print(f"문단이 없는 문서 {len(docs)}건")
        total = 0
        for doc_id, accession, cik in docs:
            text = conn.execute("select text from raw_document where id = %s", (doc_id,)).fetchone()[0] or ""
            sections = conn.execute(
                "select section, char_start, char_end from document_section where document_id = %s",
                (doc_id,),
            ).fetchall()
            rows = chunk_document(text, sections)
            total += len(rows)
            longest = max((len(r["text"]) for r in rows), default=0)
            print(f"  문서 {doc_id:<6} {accession}  문단 {len(rows):>4}개  최대 {longest}자")
            if dry_run or not rows:
                continue
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(
                        """insert into document_chunk
                           (document_id, cik, accession, section, chunk_index, char_start, char_end, text, text_hash)
                           values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        [(doc_id, cik, accession, r["section"], r["chunk_index"], r["char_start"],
                          r["char_end"], r["text"], r["text_hash"]) for r in rows],
                    )
        verb = "만들 예정" if dry_run else "저장"
        print(f"\n문단 {total}개 {verb}. 다음: python -m app.pipeline.store --all")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="문단이 없는 문서를 900자 규칙으로 나눠 document_chunk에 넣는다")
    p.add_argument("--featured", action="store_true", help="주요 종목만")
    p.add_argument("--limit", type=int, help="문서 수 제한")
    p.add_argument("--forms", nargs="+", help="공시 서식만 (예: 8-K 10-Q 10-K). 8-K/A는 8-K에 포함")
    p.add_argument("--since-months", type=int, help="최근 N개월 공시만")
    p.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 개수만 보기")
    a = p.parse_args()
    run(featured_only=a.featured, limit=a.limit, dry_run=a.dry_run, forms=a.forms, since_months=a.since_months)
