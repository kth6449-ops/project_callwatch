"""종목 검색·종목 리포트·포트폴리오·실적 추이 API (D, 12-12). 화면설계서 BSL-CW-UI-001 10장.

DB는 사용자 포트폴리오(portfolio_holding)에만 쓰고 나머지는 읽기만 한다. 판정·점수는 C 엔진이 저장한 verdict(is_current)와 score(as_of 최신)를 그대로 쓴다.
같은 가이던스를 다음 실적 발표에서 다시 밝힌 행(유지·상향·하향)은 지표·기준·부문·기간으로 묶어
한 가이던스의 발표 이력으로 돌려준다 (출력 데이터 명세 04장).
"""
from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from app.api.schemas import (ActualSeries, CompanyReport, PortfolioRequest, PortfolioResponse, ServiceStatus,
                             TickerBrowseResponse, TickerSearchResponse, UserInfo,
                             UserPortfolioRequest)
from app.core.db import connect

router = APIRouter(tags=["종목·포트폴리오"])

METRIC_KO = {
    "revenue": "매출", "eps": "주당순이익(EPS)", "gross_margin": "매출총이익률", "operating_margin": "영업이익률",
    "operating_expenses": "영업비용", "operating_income": "영업이익", "net_income": "순이익", "capex": "설비투자",
    "operating_cash_flow": "영업현금흐름", "net_interest_income": "순이자이익", "noninterest_expense": "비이자비용",
    "gross_profit": "매출총이익", "cost_of_revenue": "매출원가",
}
# 1: 클수록 좋음, -1: 작을수록 좋음(비용), 0: 중립(설비투자). C 엔진 metrics.DIRECTION과 같은 값
DIRECTION = {"operating_expenses": -1, "noninterest_expense": -1, "capex": 0}
NOT_FEATURED_REASON = "판정·리스크는 주요 종목만 제공합니다. 공시 질의응답은 이용할 수 있습니다."
TICKER_COLS = "ticker, exchange, cik, name, service_status, service_reason, guidance_grade, is_featured"


def _f(v):
    return None if v is None else float(v)


def _rows(cur) -> list[dict]:
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def metric_label(metric: str, value_type: str | None = None) -> str:
    label = METRIC_KO.get(metric, metric)
    return label + " 성장률" if value_type == "growth" else label


# ------------------------------------------------------------------ 종목 검색
def search_tickers(cur, q: str, limit: int = 10) -> list[dict]:
    """티커 앞부분, 회사명 앞부분, 회사명 속 단어 앞부분이 일치하는 종목. 주요 종목과 서비스 대상이 먼저."""
    q = q.strip()
    like = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    cur.execute(
        f"""select {TICKER_COLS} from v_ticker_search
            where ticker ilike %(p)s or name ilike %(p)s or name ilike %(w)s
            order by (upper(ticker) = upper(%(q)s)) desc, (ticker ilike %(p)s) desc, is_featured desc,
                     array_position(array['service','limited','pending','excluded'], service_status), ticker
            limit %(n)s""",
        {"q": q, "p": like + "%", "w": "% " + like + "%", "n": limit})
    return _rows(cur)


def browse_tickers(cur, start: str = "", after: str = "", limit: int = 100) -> tuple[list[dict], str | None]:
    """전 종목을 티커 알파벳 순으로 한 쪽씩. start는 그 글자(들)부터, after는 그 티커 다음부터(다음 쪽).
    돌려주는 next는 다음 쪽의 after 값이고, 마지막 쪽이면 None이다."""
    cur.execute(
        f"""select {TICKER_COLS} from v_ticker_search
            where upper(ticker) >= upper(%(start)s) and (%(after)s = '' or upper(ticker) > upper(%(after)s))
            order by upper(ticker), ticker limit %(n)s""",
        {"start": start.strip(), "after": after.strip(), "n": limit + 1})
    rows = _rows(cur)
    more = len(rows) > limit
    rows = rows[:limit]
    return rows, (rows[-1]["ticker"] if more and rows else None)


def get_ticker(cur, ticker: str) -> dict | None:
    cur.execute(f"select {TICKER_COLS} from v_ticker_search where ticker = %s", (ticker.strip().upper(),))
    rows = _rows(cur)
    return rows[0] if rows else None


# ------------------------------------------------------------------ 가이던스 묶음
def _mid(low, high, point):
    if point is not None:
        return point
    if low is not None and high is not None:
        return (low + high) / 2
    return low if low is not None else high


def _change(prev: dict, cur_: dict) -> str:
    """직전 발표와 비교: maintain 유지 / up 상향 / down 하향 / changed 범위만 바뀜."""
    same = all(prev[k] == cur_[k] for k in ("value_low", "value_high", "value_point"))
    if same:
        return "maintain"
    a, b = _mid(prev["value_low"], prev["value_high"], prev["value_point"]), \
        _mid(cur_["value_low"], cur_["value_high"], cur_["value_point"])
    if a is None or b is None or a == b:
        return "changed"
    return "up" if b > a else "down"


def _actual_value(r: dict) -> float | None:
    """판정에 쓰인 실적 값을 가이던스와 같은 단위로. 금액·EPS는 actual 행의 값, 성장률·이익률은 판정의 차이에서 되돌린다
    (C 엔진: 성장률은 %p 차이, 그 밖은 가운데 값 대비 %)."""
    if r["status"] not in ("above", "within", "below"):
        return None
    ratio_like = r["value_type"] == "growth" or r["unit"] == "%"
    if not ratio_like and r["actual_value"] is not None:
        return r["actual_value"]
    mid, sur = _mid(r["value_low"], r["value_high"], r["value_point"]), r["surprise_pct"]
    if mid is None or sur is None:
        return None
    return round(mid + sur, 4) if r["value_type"] == "growth" else round(mid + abs(mid) * sur / 100, 4)


def load_guidance(cur, cik: str) -> list[dict]:
    cur.execute(
        """select g.id, g.metric, g.basis, g.segment, g.period_label, g.period_start, g.period_end, g.value_type,
                  g.value_low::float as value_low, g.value_high::float as value_high, g.value_point::float as value_point,
                  g.unit, g.quote, g.announced_at, g.source_accession, g.source_chunk_id, f.url as source_url,
                  v.status, v.surprise_pct::float as surprise_pct, v.distance_grade, v.progress_pct::float as progress_pct,
                  v.evidence_chunk_ids, v.judged_at, v.rule_version,
                  a.value::float as actual_value, a.form as actual_form, a.filed_at as actual_filed_at
           from guidance g
           left join filing f on f.accession = g.source_accession
           left join verdict v on v.guidance_id = g.id and v.is_current
           left join actual a on a.id = v.actual_id
           where g.cik = %s and g.status <> 'withdrawn'
           order by g.period_end desc nulls last, g.metric, g.basis, g.segment nulls first, g.announced_at, g.id""",
        (cik,))
    return group_guidance(_rows(cur))


def group_guidance(rows: list[dict]) -> list[dict]:
    """같은 지표·기준·부문·기간의 행을 한 묶음으로. 값과 판정은 가장 최근 발표 행의 것, history는 발표 순.
    같은 기간의 금액 가이던스와 성장률 가이던스(예: 매출 $46B와 매출 성장률 9%)는 서로 다른 가이던스이므로
    단위와 성장률 여부도 묶음 기준에 넣는다."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        key = (r["metric"], r["basis"], r["segment"], r["period_label"], r["unit"], r["value_type"] == "growth")
        groups.setdefault(key, []).append(r)
    out = []
    for rs in groups.values():
        rs.sort(key=lambda r: (r["announced_at"], r["id"]))
        last = rs[-1]
        history = []
        for i, r in enumerate(rs):
            history.append({"guidance_id": r["id"], "announced_at": r["announced_at"], "value_low": r["value_low"],
                            "value_high": r["value_high"], "value_point": r["value_point"],
                            "source_chunk_id": r["source_chunk_id"],
                            "change": "first" if i == 0 else _change(rs[i - 1], r)})
        status = last["status"] or "pending"
        out.append({
            "guidance_id": last["id"], "metric": last["metric"], "metric_label": metric_label(last["metric"], last["value_type"]),
            "direction": DIRECTION.get(last["metric"], 1), "basis": last["basis"], "segment": last["segment"],
            "period_label": last["period_label"], "period_start": last["period_start"], "period_end": last["period_end"],
            "value_type": last["value_type"], "value_low": last["value_low"], "value_high": last["value_high"],
            "value_point": last["value_point"], "unit": last["unit"], "quote": last["quote"],
            "announced_at": last["announced_at"], "source_accession": last["source_accession"],
            "source_chunk_id": last["source_chunk_id"], "source_url": last["source_url"], "history": history,
            "verdict": {"status": status, "surprise_pct": last["surprise_pct"], "distance_grade": last["distance_grade"],
                        "progress_pct": last["progress_pct"], "evidence_chunk_ids": last["evidence_chunk_ids"] or [],
                        "judged_at": last["judged_at"], "actual_value": _actual_value(last),
                        "actual_form": last["actual_form"], "actual_filed_at": last["actual_filed_at"]},
        })
    return out


# ------------------------------------------------------------------ 점수·리스크 상태
def latest_scores(cur, ciks: list[str]) -> dict[str, dict]:
    if not ciks:
        return {}
    cur.execute(
        """select distinct on (cik) cik, as_of, credibility::float as credibility, hit_rate::float as hit_rate, n_judged,
                  style, risk_likelihood, risk_impact, risk_grade, rule_version
           from score where cik = any(%s) order by cik, as_of desc""", (ciks,))
    return {r["cik"]: r for r in _rows(cur)}


def pending_reason(groups: list[dict]) -> tuple[str, dict]:
    """판정된 가이던스가 0건인 종목의 사유 문구 (명세 06장 규칙). 묶은 가이던스 수로 센다."""
    pend = [g for g in groups if g["verdict"]["status"] == "pending"]
    ref = [g for g in groups if g["verdict"]["status"] == "reference"]
    counts = {"guidance": len(groups), "pending": len(pend), "reference": len(ref), "judged": 0}
    if not groups:
        return "판정 대기 — 적재된 가이던스가 아직 없습니다.", counts
    parts = []
    if pend:
        first = min(pend, key=lambda g: g["period_end"] or date.max)
        when = f", {first['period_end']} 종료 후 발표" if first["period_end"] else ""
        parts.append(f"{len(pend)}건은 실적 발표 대기({first['period_label']} {first['metric_label']}{when})")
    if ref:
        names = list(dict.fromkeys(("비GAAP " if g["basis"] == "non_gaap" else "") + g["metric_label"] for g in ref))
        parts.append(f"{len(ref)}건은 판정 제외 지표({', '.join(names[:4])})")
    return (f"판정 대기 — 판정 가능한 가이던스가 아직 없습니다. 가이던스 {len(groups)}건 중 "
            + ", ".join(parts) + "입니다."), counts


def risk_block(company: dict, score: dict | None, groups_loader) -> dict:
    """리스크 상태: graded 등급 산정 / pending 판정 대기 / not_covered 서비스 외. 등급이 없으면 사유를 함께."""
    base = {"risk_status": "not_covered", "risk_grade": None, "risk_reason": None, "as_of": None, "credibility": None,
            "hit_rate": None, "n_judged": None, "style": None, "risk_likelihood": None, "risk_impact": None,
            "counts": None}
    if company["service_status"] != "service":
        return base | {"risk_reason": company["service_reason"]}
    if not company["is_featured"]:
        return base | {"risk_reason": NOT_FEATURED_REASON}
    if score and score["n_judged"]:
        keys = ("as_of", "credibility", "hit_rate", "n_judged", "style", "risk_likelihood", "risk_impact", "risk_grade")
        return base | {k: score[k] for k in keys} | {"risk_status": "graded"}
    reason, counts = pending_reason(groups_loader())
    return base | {"risk_status": "pending", "risk_reason": reason, "counts": counts, "n_judged": 0,
                   "as_of": score["as_of"] if score else None}


# ------------------------------------------------------------------ 경로
@router.get("/tickers", response_model=TickerSearchResponse, summary="종목 검색 (미국 상장 전 종목, 서비스 상태와 사유)")
def tickers_route(q: str = Query(min_length=2, max_length=40, description="티커 또는 회사명 앞부분"),
                  limit: int = Query(10, ge=1, le=30)):
    with connect() as conn, conn.cursor() as cur:
        return {"q": q, "results": search_tickers(cur, q, limit)}


@router.get("/tickers/all", response_model=TickerBrowseResponse,
            summary="전 종목을 알파벳 순으로 넘겨 보기 (검색어 없이 찾을 때)")
def tickers_all_route(start: str = Query("", max_length=12, description="이 글자(들)부터. 예: M"),
                      after: str = Query("", max_length=12, description="이 티커 다음부터 (응답의 next)"),
                      limit: int = Query(100, ge=1, le=200)):
    with connect() as conn, conn.cursor() as cur:
        rows, nxt = browse_tickers(cur, start, after, limit)
        return {"results": rows, "next": nxt}


@router.get("/companies/{ticker}", response_model=CompanyReport,
            summary="종목 리포트: 서비스 상태, 신뢰도·리스크, 가이던스(발표 이력)와 판정")
def company_route(ticker: str):
    with connect() as conn, conn.cursor() as cur:
        company = get_ticker(cur, ticker)
        if company is None:
            raise HTTPException(404, f"{ticker.upper()}: 종목을 찾을 수 없습니다")
        covered = company["service_status"] == "service" and company["is_featured"]
        groups = load_guidance(cur, company["cik"]) if covered else []
        score = latest_scores(cur, [company["cik"]]).get(company["cik"]) if covered else None
        return {"company": company, "risk": risk_block(company, score, lambda: groups), "guidance": groups}


def build_portfolio(cur, tickers: list[str]) -> dict:
    """종목 목록 → 종목마다 서비스 상태와 리스크 상태·등급·사유, 등급별 종목 수. 순서는 입력 순서."""
    wanted = list(dict.fromkeys(t.strip().upper() for t in tickers if t.strip()))
    found: dict[str, dict] = {}
    if wanted:
        cur.execute(f"select {TICKER_COLS} from v_ticker_search where ticker = any(%s)", (wanted,))
        found = {r["ticker"]: r for r in _rows(cur)}
    scores = latest_scores(cur, [c["cik"] for c in found.values() if c["is_featured"]])
    holdings = []
    for t in wanted:
        c = found.get(t)
        if c is None:
            holdings.append({"ticker": t, "found": False, "risk": {
                "risk_status": "not_covered", "risk_reason": "미국 상장 종목 목록에 없는 종목입니다(ETF 등)."}})
            continue
        risk = risk_block(c, scores.get(c["cik"]), lambda c=c: load_guidance(cur, c["cik"]))
        holdings.append({"ticker": t, "found": True, "company": c, "risk": risk})
    summary = {"high": 0, "medium": 0, "low": 0, "pending": 0, "not_covered": 0}
    for h in holdings:
        r = h["risk"]
        key = r.get("risk_grade") if r["risk_status"] == "graded" else r["risk_status"]
        summary[key if key in summary else "not_covered"] += 1
    as_of = max((h["risk"]["as_of"] for h in holdings if h["risk"].get("as_of")), default=None)
    return {"as_of": as_of, "holdings": holdings, "summary": summary}


@router.post("/portfolio", response_model=PortfolioResponse,
             summary="포트폴리오: 종목마다 서비스 상태와 리스크 상태·등급·사유, 등급별 종목 수")
def portfolio_route(req: PortfolioRequest):
    with connect() as conn, conn.cursor() as cur:
        return build_portfolio(cur, req.tickers)


# ------------------------------------------------------------------ 사용자별 포트폴리오 (발표용 고정 사용자 3명)
USERS = {"user1": "유저 1", "user2": "유저 2", "user3": "유저 3"}
MAX_HOLDINGS = 20
_TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")


def _owner(user_id: str) -> str:
    if user_id not in USERS:
        raise HTTPException(404, f"{user_id}: 없는 사용자입니다 (user1, user2, user3)")
    return f"demo:{user_id}"          # portfolio_holding.owner. 다른 용도의 owner와 섞이지 않게 접두어를 둔다


def stored_tickers(cur, owner: str) -> list[str]:
    cur.execute("select ticker from portfolio_holding where owner = %s order by updated_at, ticker", (owner,))
    return [r[0] for r in cur.fetchall()]


def replace_tickers(cur, owner: str, tickers: list[str]) -> list[str]:
    """그 사용자의 보유 종목을 주어진 목록으로 바꾼다. 종목 목록(v_ticker_search)에 있는 티커만 저장한다."""
    wanted = list(dict.fromkeys(t.strip().upper() for t in tickers if t.strip()))
    bad = [t for t in wanted if not _TICKER_RE.match(t)]
    if bad:
        raise HTTPException(422, f"티커 형식이 아닙니다: {', '.join(bad[:3])}")
    known: set[str] = set()
    if wanted:
        cur.execute("select ticker from v_ticker_search where ticker = any(%s)", (wanted,))
        known = {r[0] for r in cur.fetchall()}
    keep = [t for t in wanted if t in known]
    cur.execute("delete from portfolio_holding where owner = %s", (owner,))
    for i, t in enumerate(keep):       # updated_at에 순서를 담아 담은 순서대로 돌려준다
        cur.execute("insert into portfolio_holding (owner, ticker, updated_at) "
                    "values (%s, %s, now() + %s * interval '1 millisecond')", (owner, t, i))
    return keep


@router.get("/users", response_model=list[UserInfo], summary="발표용 고정 사용자 3명")
def users_route():
    return [{"id": k, "name": v} for k, v in USERS.items()]


@router.get("/users/{user_id}/portfolio", response_model=PortfolioResponse,
            summary="사용자의 저장된 포트폴리오 (사용자마다 따로 저장)")
def user_portfolio_route(user_id: str):
    owner = _owner(user_id)
    with connect() as conn, conn.cursor() as cur:
        return build_portfolio(cur, stored_tickers(cur, owner))


@router.put("/users/{user_id}/portfolio", response_model=PortfolioResponse,
            summary="사용자의 포트폴리오를 주어진 종목 목록으로 저장 (0~20개)")
def save_user_portfolio_route(user_id: str, req: UserPortfolioRequest):
    owner = _owner(user_id)
    with connect(autocommit=False) as conn, conn.cursor() as cur:     # 지우고 넣는 동안 실패하면 되돌린다
        keep = replace_tickers(cur, owner, req.tickers)
        conn.commit()
        return build_portfolio(cur, keep)


@router.get("/companies/{ticker}/actuals", response_model=ActualSeries,
            summary="분기 실적 추이 (최초 보고값, 최근 n개 분기)")
def actuals_route(ticker: str, metric: str = Query("revenue"), n: int = Query(8, ge=1, le=20)):
    with connect() as conn, conn.cursor() as cur:
        company = get_ticker(cur, ticker)
        if company is None:
            raise HTTPException(404, f"{ticker.upper()}: 종목을 찾을 수 없습니다")
        # 분기 값만(약 90일). 10-Q의 '최근 12개월' 합계가 FY로 저장된 행(R-023)과 누적 값은 기간 길이로 걸러진다
        cur.execute(
            """select * from (
                 select distinct on (period_end) fiscal_year, fiscal_period, period_end, value::float as value, unit
                 from actual
                 where cik = %s and metric = %s and is_first_reported and duration_days between 80 and 100
                 order by period_end desc, filed_at, id
               ) x order by period_end desc limit %s""", (company["cik"], metric, n))
        points = list(reversed(_rows(cur)))
    return {"ticker": company["ticker"], "metric": metric, "metric_label": metric_label(metric),
            "unit": points[-1]["unit"] if points else None, "points": points}


@router.get("/status", response_model=ServiceStatus, summary="데이터 기준일과 마지막 수집 시각")
def status_route():
    with connect() as conn, conn.cursor() as cur:
        cur.execute("select (select max(as_of) from score), "
                    "(select max(finished_at) from job_run where status in ('success', 'partial'))")
        as_of, collected = cur.fetchone()
    return {"status": "ok", "as_of": as_of, "last_collected_at": collected}
