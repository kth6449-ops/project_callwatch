"""검색·질의응답·근거 문단 API (B 작성 12-10)."""
from fastapi import APIRouter, HTTPException, Query

from app.api.schemas import AskRequest, AskResponse, Evidence, SearchResponse
from app.core.db import connect
from app.pipeline.rag import SINCE_MONTHS, answer, since_date
from app.pipeline.search import TOP_K, search, service_info

router = APIRouter(tags=["검색·질의응답"])


def _check_ticker(ticker: str) -> tuple[str, str] | None:
    info = service_info(ticker)
    if info is None:
        raise HTTPException(404, f"{ticker.upper()}: 종목을 찾을 수 없습니다")
    return info


@router.get("/search", response_model=SearchResponse, summary="종목 공시에서 질문과 가까운 문단")
def search_route(
    q: str = Query(min_length=2, description="질문 (한국어·영어)"),
    ticker: str = Query(description="종목 코드, 예: NVDA"),
    k: int = Query(TOP_K, ge=1, le=20),
    section: list[str] | None = Query(None, description="구간 제한. 예: section=outlook"),
    all_dates: bool = Query(False, description="true면 전체 기간 (기본: 최근 6개월)"),
):
    status, reason = _check_ticker(ticker)
    since = None if all_dates else since_date(SINCE_MONTHS)
    hits = search(q, ticker, k=k, sections=section, since=since)
    resp = {"ticker": ticker.upper(), "since": since, "hits": hits}
    if not hits:
        resp |= {"service_status": status, "reason": reason}
    return resp


@router.post("/ask", response_model=AskResponse, summary="공시 근거 질의응답 (RAG)")
def ask_route(req: AskRequest):
    _check_ticker(req.ticker)
    return answer(req.question, req.ticker, since_months=None if req.all_dates else SINCE_MONTHS)


@router.get("/evidence/{chunk_id}", response_model=Evidence, summary="근거 문단 원문 (가이던스 source_chunk_id, 답변 sources)")
def evidence_route(chunk_id: int):
    with connect() as conn:
        row = conn.execute(
            """select dc.id, t.ticker, dc.accession, f.form, f.filed_at, dc.section, rd.url, dc.text
               from document_chunk dc
               join filing f on f.accession = dc.accession
               join raw_document rd on rd.id = dc.document_id
               left join lateral (select ticker from ticker where cik = dc.cik order by ticker limit 1) t on true
               where dc.id = %s""",
            (chunk_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, f"문단 {chunk_id}을(를) 찾을 수 없습니다")
    keys = ["chunk_id", "ticker", "accession", "form", "filed_at", "section", "url", "text"]
    return dict(zip(keys, row))
