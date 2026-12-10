"""수집 작업 (A): SEC → PostgreSQL. 정기 수집(GitHub Actions)과 수동 실행의 진입점.

    cd backend
    python -m app.collect.jobs --featured                 # 주요 종목 (원문·구간·실적)
    python -m app.collect.jobs --tickers NVDA,MSFT        # 원하는 종목
    python -m app.collect.jobs --universe                 # 전 종목 목록·서비스 상태 (tickers.py)
    python -m app.collect.jobs --sp500                    # S&P 500 가이던스 기업, 경량, 이어하기
    python -m app.collect.jobs --featured --offline       # 캐시만 사용 (네트워크 없음)

기업 하나 = 트랜잭션 하나:
  1. submissions   → company, ticker
  2. 공시 목록     → filing (실적 8-K: Item 2.02, 없으면 7.01 / 같은 기간 10-Q·10-K 메타데이터)
  3. 8-K 부속서류  → raw_document (원본 HTML sha256, 같으면 건너뜀, 문서 단위 가이던스 등급)
                     → document_section (가이던스·발언·면책·본문 구간의 글자 위치. 문단 분할은 B)
  4. companyfacts  → actual (모든 보고, 첫 발표값 표시, 계산한 분기)
  5. company       → 가이던스 등급, 서비스 상태
실행 1회 = job_run 1행 (kind='ingest').
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.core.config import database_url, sec_cache_dir
from app.core.db import connect

from . import parser as sec_mod
from . import xbrl as actuals_mod
from .edgar import SecClient, SecError
from .parser import doc_role, exhibit_type, html_to_text

MAX_DOC_BYTES = 3_000_000
MAX_DOCS_PER_FILING = 6
MAX_OTHER_8K = 12                       # 기업당 실적 외 8-K(7.01·8.01) 최대 확인 건수
GRADE_ORDER = "ABNX"

# Demo set (provisional until the team decides): every one gives numeric guidance in its 8-K
FEATURED = {
    "NVDA": "0001045810", "AMZN": "0001018724", "META": "0001326801", "WMT": "0000104169",
    "LLY": "0000059478", "HD": "0000354950", "CRM": "0001108524", "PG": "0000080424",
}


@dataclass
class CompanyResult:
    ticker: str
    cik: str = ""
    name: str = ""
    grade: str = "X"
    metrics: list[str] = field(default_factory=list)
    new_filings: int = 0
    earnings_filings: int = 0
    documents_new: int = 0
    documents_unchanged: int = 0
    documents_changed: int = 0          # 이미 저장된 문서인데 내용이 달라짐 → 덮어쓰지 않음
    grade_kept: bool = False            # 첨부 누락으로 등급 갱신을 건너뜀
    documents_missing: int = 0
    documents_skipped: int = 0          # light mode: exhibits without guidance are not stored
    sections: int = 0
    periodic_docs: int = 0              # 10-K / 10-Q 본문 (business·mdna 구간)
    other_8k_docs: int = 0              # 실적 발표 외 8-K(7.01·8.01) 중 가이던스가 있는 첨부
    actual_rows: int = 0
    error: str = ""
    skipped_done: bool = False


# ---------------------------------------------------------------- SEC side
def resolve_cik(sec: SecClient, ticker: str) -> str:
    t = ticker.upper().strip().replace(".", "-")
    if t in FEATURED:
        return FEATURED[t]
    data = sec.tickers_exchange()
    if data:
        fields = data["fields"]
        for row in data["data"]:
            rec = dict(zip(fields, row))
            if str(rec["ticker"]).upper() == t:
                return f"{int(rec['cik']):010d}"
    raise SecError(f"ticker {ticker} not found in SEC company_tickers_exchange.json")


def _recent(subs: dict) -> list[dict]:
    r = subs.get("filings", {}).get("recent", {})
    keys = ["form", "filingDate", "reportDate", "accessionNumber", "primaryDocument", "items", "acceptanceDateTime"]
    n = len(r.get("form", []))
    return [{k: (r.get(k) or [""] * n)[i] for k in keys} for i in range(n)]


def earnings_8ks(rows: list[dict], since: str, max_n: int) -> list[dict]:
    for item in ("2.02", "7.01"):
        out = [r for r in rows if r["form"] in ("8-K", "8-K/A") and item in (r["items"] or "").split(",")
               and r["filingDate"] >= since]
        if out:
            return sorted(out, key=lambda r: r["filingDate"], reverse=True)[:max_n]
    return []


def other_8ks(rows: list[dict], since: str, max_n: int) -> list[dict]:
    """실적 발표가 아닌 8-K 중 Item 7.01(Reg FD·투자자 자료)·8.01(기타) — 투자자의 날 목표, 가이던스 수정."""
    out = []
    for r in rows:
        items = set((r["items"] or "").split(","))
        if r["form"] in ("8-K", "8-K/A") and r["filingDate"] >= since and "2.02" not in items and items & {"7.01", "8.01"}:
            out.append(r)
    return sorted(out, key=lambda r: r["filingDate"], reverse=True)[:max_n]


def exhibit_list(sec: SecClient, cik: str, acc: str, primary: str) -> list[dict]:
    docs = []
    for it in sec.filing_index(cik, acc):
        name = it.get("name", "")
        if (not re.search(r"\.html?$", name, re.I) or name == primary or "index" in name.lower()
                or re.match(r"(?i)^R\d+\.htm", name)):
            continue
        try:
            size = int(it.get("size") or 0)
        except ValueError:
            size = 0
        if size > MAX_DOC_BYTES:
            continue
        pri = 0 if re.search(r"ex-?99|exhibit-?99|ex99", name, re.I) else 1
        docs.append((pri, name, size))
    docs.sort()
    base = sec.archive_base(cik, acc)
    return [{"name": n, "size": s, "url": f"{base}/{n}"} for _, n, s in docs[:MAX_DOCS_PER_FILING]]


def filer_type(rows: list[dict]) -> str:
    forms = {r["form"] for r in rows}
    if forms & {"10-K", "10-Q"}:
        return "domestic"
    if forms & {"20-F", "40-F", "6-K"}:
        return "foreign"
    return "other" if forms else "unknown"


# ---------------------------------------------------------------- DB side
def _upsert_company(cur, cik: str, subs: dict, rows: list[dict], featured: bool) -> None:
    fye = subs.get("fiscalYearEnd") or None
    cur.execute("""INSERT INTO company (cik, name, filer_type, fiscal_year_end, sic, is_featured)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (cik) DO UPDATE SET name = EXCLUDED.name, filer_type = EXCLUDED.filer_type,
                       fiscal_year_end = EXCLUDED.fiscal_year_end, sic = EXCLUDED.sic,
                       is_featured = company.is_featured OR EXCLUDED.is_featured, updated_at = now()""",
                (cik, subs.get("name") or cik, filer_type(rows), fye if fye and len(fye) == 4 else None,
                 subs.get("sic") or None, featured))
    tickers = subs.get("tickers") or []
    exchanges = subs.get("exchanges") or []
    for i, t in enumerate(tickers):
        cur.execute("""INSERT INTO ticker (ticker, cik, exchange, is_primary) VALUES (%s, %s, %s, %s)
                       ON CONFLICT (ticker) DO UPDATE SET cik = EXCLUDED.cik, exchange = EXCLUDED.exchange,
                           is_primary = EXCLUDED.is_primary, updated_at = now()""",
                    (t.upper().replace(".", "-"), cik, exchanges[i] if i < len(exchanges) else None, i == 0))


def _upsert_filing(cur, sec: SecClient, cik: str, r: dict, is_earnings: bool) -> bool:
    items = [x for x in (r["items"] or "").split(",") if x]
    url = f"{sec.archive_base(cik, r['accessionNumber'])}/{r['primaryDocument']}"
    cur.execute("""INSERT INTO filing (accession, cik, form, items, filed_at, accepted_at, period_end, primary_doc,
                                       url, is_earnings)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (accession) DO UPDATE SET is_earnings = filing.is_earnings OR EXCLUDED.is_earnings
                   RETURNING (xmax = 0)""",
                (r["accessionNumber"], cik, r["form"], items, r["filingDate"], r["acceptanceDateTime"] or None,
                 r["reportDate"] or None, r["primaryDocument"], url, is_earnings))
    return bool(cur.fetchone()[0])


def _write_sections(cur, doc_id: int, spans: list[tuple[int, int, str]]) -> int:
    cur.execute("DELETE FROM document_section WHERE document_id = %s", (doc_id,))
    rows = [(doc_id, lab, a, b) for a, b, lab in spans if b > a]
    cur.executemany("INSERT INTO document_section (document_id, section, char_start, char_end) VALUES (%s, %s, %s, %s)",
                    rows)
    return len(rows)


def _store_document(cur, accession: str, doc: dict, raw: bytes, res: CompanyResult,
                    light: bool = False, periodic_form: str | None = None,
                    require_guidance: bool = False) -> sec_mod.Detection | None:
    """원문 1건 저장. periodic_form이 있으면 10-K/10-Q 본문(구간 business·mdna), 아니면 8-K 첨부.
    원문이 같으면 다시 쓰지 않지만, 구간이 없는 문서(예전 적재분)는 구간만 채운다."""
    sha = hashlib.sha256(raw).hexdigest()
    html = raw.decode("utf-8", "replace")
    text = html_to_text(html)
    if periodic_form:
        det = sec_mod.Detection("N", [], "")
        spans = sec_mod.periodic_sections(text, periodic_form)
    else:
        det = sec_mod.detect(text)
        spans = sec_mod.sections(text)
    cur.execute("SELECT id, sha256 FROM raw_document WHERE accession = %s AND name = %s", (accession, doc["name"]))
    row = cur.fetchone()
    if row and row[1] != sha:
        # SEC 원문은 accession 단위로 바뀌지 않는다. 내용이 달라졌다면 덮어쓰지 않는다:
        # B가 만든 청크·임베딩이 기존 text의 글자 위치를 가리키기 때문이다.
        res.documents_changed += 1
        return det                                      # 원문은 그대로 두되, 등급 판정에는 새 원문의 탐지 결과를 쓴다
    if row and row[1] == sha:
        res.documents_unchanged += 1
        cur.execute("SELECT 1 FROM document_section WHERE document_id = %s LIMIT 1", (row[0],))
        if cur.fetchone() is None:                      # 구간 채우기 (003 이전 적재분)
            cur.execute("UPDATE raw_document SET guidance_grade = %s, guidance_metrics = %s WHERE id = %s",
                        (None if periodic_form else det.grade, det.metrics or None, row[0]))
            res.sections += _write_sections(cur, row[0], spans)
        return det
    role = "primary" if periodic_form else doc_role(doc["name"], exhibit_type(html), text)
    if (light and det.grade == "N" and role != "press_release") or (require_guidance and det.grade == "N"):
        res.documents_skipped += 1
        return det
    cur.execute("""INSERT INTO raw_document (accession, name, doc_role, url, size_bytes, sha256, text,
                                             guidance_grade, guidance_metrics)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (accession, name) DO UPDATE SET doc_role = EXCLUDED.doc_role, url = EXCLUDED.url,
                       size_bytes = EXCLUDED.size_bytes, sha256 = EXCLUDED.sha256, text = EXCLUDED.text,
                       guidance_grade = EXCLUDED.guidance_grade, guidance_metrics = EXCLUDED.guidance_metrics,
                       fetched_at = now()
                   RETURNING id""",
                (accession, doc["name"], role, doc["url"], len(raw), sha, text,
                 None if periodic_form else det.grade, det.metrics or None))
    doc_id = cur.fetchone()[0]
    res.sections += _write_sections(cur, doc_id, spans)
    res.documents_new += 1
    return det


def _store_actuals(cur, cik: str, rows: list[actuals_mod.ActualRow], since: str | None = None) -> int:
    """Batched upsert (one round trip per batch matters over the network). Returns rows newly inserted."""
    sql = """INSERT INTO actual (cik, metric, concept, period_start, period_end, fiscal_year, fiscal_period, value,
                                 unit, accession, form, filed_at, is_first_reported, is_derived, derived_from)
             VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
             ON CONFLICT (cik, metric, concept, period_start, period_end, accession)
             DO UPDATE SET fiscal_year = EXCLUDED.fiscal_year, fiscal_period = EXCLUDED.fiscal_period,
                           is_first_reported = EXCLUDED.is_first_reported, derived_from = EXCLUDED.derived_from
             RETURNING id, (xmax = 0)"""
    ids: dict[tuple, int] = {}
    written = 0
    # originals first so derived rows can point at their components
    for batch in ([r for r in rows if not r.is_derived], [r for r in rows if r.is_derived]):
        if not batch:
            continue
        params = [(cik, r.metric, r.concept, r.period_start, r.period_end, r.fiscal_year, r.fiscal_period,
                   r.value, r.unit, r.accession, r.form or None, r.filed_at, r.is_first_reported, r.is_derived,
                   [ids[k] for k in r.derived_from if k in ids] or None) for r in batch]
        cur.executemany(sql, params, returning=True)
        for r in batch:
            rid, inserted = cur.fetchone()
            ids[r.key] = rid
            written += int(inserted)
            cur.nextset()
    if since and ids:
        # 이번 규칙으로 더 이상 만들어지지 않는 예전 행(바뀐 태그 우선순위, 뺀 대체 태그)은 지우지 않고
        # 최초 보고 표시만 내린다. verdict가 actual.id를 참조할 수 있기 때문이다.
        cur.execute("""UPDATE actual SET is_first_reported = FALSE
                       WHERE cik = %s AND period_end >= %s AND is_first_reported AND NOT (id = ANY(%s))""",
                    (cik, since, list(ids.values())))
    return written


def _service_status(ftype: str, has_xbrl: bool | None, grade: str) -> tuple[str, str]:
    if ftype == "foreign":
        return "limited", "해외 기업(20-F/6-K) — 분기 실적·가이던스 형식이 달라 데모 이후 지원"
    if has_xbrl is False:
        return "excluded", "XBRL 재무 데이터가 없어 실적 대조 불가"
    if grade in ("A", "B"):
        return "service", "8-K 실적 발표에 숫자 가이던스 있음" + ("" if grade == "A" else " (제목 없이 문장으로 제시)")
    if grade == "N":
        return "limited", "8-K 실적 발표에 숫자 가이던스 없음 (컨퍼런스콜에서만 제시하거나 미제공)"
    return "limited", "최근 1년 실적 발표 8-K 없음"


# ---------------------------------------------------------------- one company
def ingest_company(conn, sec: SecClient, ticker: str, since: str, max_8k: int = 4,
                   actuals_since: str = "2021-01-01", featured: bool = False, light: bool = False,
                   periodic: bool = True, other_8k: bool = True) -> CompanyResult:
    """light=True: only exhibits with guidance (and press releases) are stored, and XBRL from 2023;
    for wide coverage (S&P 500) within the free database size."""
    res = CompanyResult(ticker=ticker.upper())
    cik = resolve_cik(sec, ticker)
    res.cik = cik
    subs = sec.submissions(cik)
    if not subs:
        raise SecError(f"submissions not available for CIK {cik}")
    res.name = subs.get("name", "")
    rows = _recent(subs)
    with conn.transaction(), conn.cursor() as cur:
        _upsert_company(cur, cik, subs, rows, featured)

        earnings = earnings_8ks(rows, since, max_8k)
        periodic_rows = [r for r in rows if r["form"].split("/")[0] in ("10-Q", "10-K") and r["filingDate"] >= since]
        for r in earnings:
            res.new_filings += _upsert_filing(cur, sec, cik, r, True)
        for r in periodic_rows:
            res.new_filings += _upsert_filing(cur, sec, cik, r, False)
        res.earnings_filings = len(earnings)

        grades: list[sec_mod.Detection] = []          # 회사 등급은 실적 발표 공시로만 정한다
        earnings_missing = 0
        for r in earnings:
            for doc in exhibit_list(sec, cik, r["accessionNumber"], r["primaryDocument"]):
                raw = sec.get(doc["url"])
                if raw is None:
                    res.documents_missing += 1
                    earnings_missing += 1
                    continue
                det = _store_document(cur, r["accessionNumber"], doc, raw, res, light)
                if det:
                    grades.append(det)
        if periodic and not light:                       # 10-K Item 1·7, 10-Q Item 2 (기획서 07장)
            for r in periodic_rows:
                doc = {"name": r["primaryDocument"],
                       "url": f"{sec.archive_base(cik, r['accessionNumber'])}/{r['primaryDocument']}"}
                raw = sec.get(doc["url"])
                if raw is None:
                    res.documents_missing += 1
                    continue
                before = res.documents_new
                _store_document(cur, r["accessionNumber"], doc, raw, res, periodic_form=r["form"])
                res.periodic_docs += res.documents_new - before

        if other_8k and not light:                       # 8-K 7.01·8.01 중 가이던스가 있는 첨부만
            for r in other_8ks(rows, since, MAX_OTHER_8K):
                docs = []
                for doc in exhibit_list(sec, cik, r["accessionNumber"], r["primaryDocument"]):
                    raw = sec.get(doc["url"])
                    if raw is not None:
                        docs.append((doc, raw))
                keep = [(d, raw) for d, raw in docs if sec_mod.detect(html_to_text(raw.decode("utf-8", "replace"))).grade != "N"]
                if not keep:
                    continue
                res.new_filings += _upsert_filing(cur, sec, cik, r, False)
                for d, raw in keep:
                    before = res.documents_new
                    _store_document(cur, r["accessionNumber"], d, raw, res, require_guidance=True)
                    res.other_8k_docs += res.documents_new - before

        if grades:
            best = min(grades, key=lambda d: GRADE_ORDER.index(d.grade))
            res.grade = best.grade
            res.metrics = sorted({m for d in grades if d.grade in "AB" for m in d.metrics})
        else:
            res.grade = "X" if not earnings else "N"

        facts = sec.companyfacts(cik)
        has_xbrl = bool(facts and facts.get("facts", {}).get("us-gaap")) if (facts or not sec.offline) else None
        if facts:
            built = actuals_mod.build(facts, fye=subs.get("fiscalYearEnd") or None, since=actuals_since)
            res.actual_rows = _store_actuals(cur, cik, built, since=actuals_since)

        status, reason = _service_status(filer_type(rows), has_xbrl, res.grade)
        if not earnings and sec.offline:
            status, reason = "pending", "오프라인 실행 — 캐시에 공시 없음"
        if (earnings_missing or res.documents_changed) and res.grade in ("N", "X"):
            # 첨부를 다 받지 못했거나 원문이 달라진 채 '가이던스 없음'으로 판정되면 기존 등급을 유지한다 (R-019)
            res.grade_kept = True
            cur.execute("UPDATE company SET has_xbrl = COALESCE(%s, has_xbrl), updated_at = now() WHERE cik = %s",
                        (has_xbrl, cik))
        else:
            cur.execute("""UPDATE company SET has_xbrl = COALESCE(%s, has_xbrl), guidance_grade = %s,
                               guidance_grade_at = %s, service_status = %s, service_reason = %s, updated_at = now()
                           WHERE cik = %s""",
                        (has_xbrl, res.grade, date.today(), status, reason, cik))
    return res


# ---------------------------------------------------------------- run
def _db_mb(conn) -> float:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_database_size(current_database())")
        return cur.fetchone()[0] / 1024 / 1024


def _done_today(conn, ticker: str, sec: SecClient) -> bool:
    """resume support: the company already has a document fetched in the last 20 hours."""
    try:
        cik = resolve_cik(sec, ticker)
    except SecError:
        return False
    with conn.cursor() as cur:
        cur.execute("""SELECT 1 FROM raw_document d JOIN filing f USING (accession)
                       WHERE f.cik = %s AND d.fetched_at > now() - interval '20 hours' LIMIT 1""", (cik,))
        return cur.fetchone() is not None


def run(conn, sec: SecClient, tickers: list[str], since: str, max_8k: int = 4, actuals_since: str = "2021-01-01",
        featured: bool = False, trigger: str = "manual", log=print, light: bool = False,
        skip_done: bool = False, max_db_mb: float | None = None, target: str | None = None,
        periodic: bool = True, other_8k: bool = True) -> tuple[int, list[CompanyResult]]:
    params = {"tickers": tickers if len(tickers) <= 50 else f"{len(tickers)} tickers", "since": since,
              "max_8k": max_8k, "actuals_since": actuals_since, "offline": sec.offline, "light": light,
              "max_db_mb": max_db_mb}
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO job_run (kind, target, trigger, params) VALUES ('ingest', %s, %s, %s) RETURNING id""",
                    (target or ("featured" if featured else ",".join(tickers)[:200]), trigger, json.dumps(params)))
        job_id = cur.fetchone()[0]
    results: list[CompanyResult] = []
    stopped = ""
    for i, t in enumerate(tickers, 1):
        if max_db_mb:                                    # 기업마다 적재 전에 검사
            size = _db_mb(conn)
            if size > max_db_mb:
                stopped = f"stopped before {t}: database {size:,.0f} MB > limit {max_db_mb:,.0f} MB"
                log(stopped)
                break
        if skip_done and _done_today(conn, t, sec):
            results.append(CompanyResult(ticker=t.upper(), skipped_done=True))
            log(f"[{i}/{len(tickers)}] {t.upper():<6} skipped (already loaded today)")
            continue
        try:
            r = ingest_company(conn, sec, t, since, max_8k, actuals_since, featured, light, periodic, other_8k)
        except Exception as e:                       # one company failing must not stop the batch
            r = CompanyResult(ticker=t.upper(), error=f"{type(e).__name__}: {e}"[:500])
        results.append(r)
        log(f"[{i}/{len(tickers)}] {r.ticker:<6} grade={r.grade} 8-K={r.earnings_filings} "
            f"docs new={r.documents_new} same={r.documents_unchanged} missing={r.documents_missing} changed={r.documents_changed} "
            f"sections={r.sections} actual={r.actual_rows}"
            + (f" 10K/Q={r.periodic_docs} other8K={r.other_8k_docs}" if not light else "") + (f" skipped={r.documents_skipped}" if light else "")
            + (f"  ERROR {r.error}" if r.error else ""))
    n_err = sum(bool(r.error) for r in results)
    status = ("success" if n_err == 0 and not stopped else "failed" if results and n_err == len(results)
              else "partial")
    with conn.cursor() as cur:
        cur.execute("""UPDATE job_run SET status = %s, n_new_filings = %s, n_documents = %s, n_errors = %s,
                           error = %s, finished_at = now(), params = params || %s WHERE id = %s""",
                    (status, sum(r.new_filings for r in results), sum(r.documents_new for r in results), n_err,
                     ("; ".join([stopped] * bool(stopped) + [f"{r.ticker}: {r.error}" for r in results if r.error])
                      )[:2000] or None,
                     json.dumps({"sec": sec.stats}), job_id))
    return job_id, results


# ---------------------------------------------------------------- command line
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.collect.jobs")
    ap.add_argument("--tickers", default="", help="comma separated, e.g. NVDA,AMZN")
    ap.add_argument("--featured", action="store_true", help=f"the demo set: {','.join(FEATURED)}")
    ap.add_argument("--universe", action="store_true",
                    help="load every SEC company/ticker with service status (company_tickers_exchange.json)")
    ap.add_argument("--seed", default=None, help="guidance grades CSV for --universe (default app/collect/seed/...)")
    ap.add_argument("--sp500", action="store_true",
                    help="S&P 500 companies graded A/B in the seed file (except --featured ones), light mode, "
                         "2 years, resumable")
    ap.add_argument("--light", action="store_true", help="store only exhibits with guidance (and press releases), XBRL from 2023")
    ap.add_argument("--max-db-mb", type=float, default=None,
                    help="stop before the next company when the database is larger (default 400 with --sp500)")
    ap.add_argument("--skip-done", action="store_true", help="skip companies already loaded in the last 20 hours")
    ap.add_argument("--skip-periodic", action="store_true", help="do not store 10-K/10-Q bodies (Item 1, 7 / Item 2)")
    ap.add_argument("--skip-other-8k", action="store_true", help="do not check 8-K Items 7.01/8.01")
    ap.add_argument("--prices", choices=["featured", "sp500", "all-loaded"], default=None,
                    help="daily closes into price (Yahoo chart, Stooq fallback)")
    ap.add_argument("--price-days", type=int, default=760, help="days of price history (default about 2 years)")
    ap.add_argument("--since", default=(date.today() - timedelta(days=365)).isoformat(),
                    help="earnings 8-K / 10-Q / 10-K filed on or after (default: one year ago)")
    ap.add_argument("--max-8k", type=int, default=4, help="latest earnings 8-Ks per company (default 4)")
    ap.add_argument("--actuals-since", default="2021-01-01", help="XBRL periods ending on or after")
    ap.add_argument("--offline", action="store_true", help="use the cache only, never call sec.gov")
    ap.add_argument("--cache-dir", default=str(sec_cache_dir()))
    ap.add_argument("--trigger", default="manual", choices=["manual", "schedule", "request"])
    ap.add_argument("--database-url", default=database_url())
    a = ap.parse_args(argv)

    tickers = list(FEATURED) if a.featured else [t.strip().upper() for t in a.tickers.split(",") if t.strip()]
    target = None
    if a.sp500:
        from .tickers import load_seed
        seen: set[str] = set()
        tickers = []
        for r in load_seed(a.seed or None) if a.seed else load_seed():
            t = r["ticker"].upper().replace(".", "-")
            if r["grade"] in ("A", "B") and t not in FEATURED and r["cik"] not in seen:
                seen.add(r["cik"])
                tickers.append(t)
        a.light, a.skip_done, target = True, True, "sp500-light"
        if a.max_db_mb is None:
            a.max_db_mb = 400.0
        if a.since == ap.get_default("since"):
            a.since = (date.today() - timedelta(days=730)).isoformat()
        if a.max_8k == ap.get_default("max_8k"):
            a.max_8k = 8
        if a.actuals_since == ap.get_default("actuals_since"):
            a.actuals_since = "2023-01-01"      # two years of guidance + the year before for comparison
    if not tickers and not a.universe and not a.prices:
        ap.error("give --universe, --featured, --sp500, --tickers or --prices")
    if not a.database_url.startswith(("postgres://", "postgresql://")):
        ap.error("DATABASE_URL must point at PostgreSQL (Supabase session pooler or local)")
    try:
        sec = SecClient(cache_dir=a.cache_dir, offline=a.offline)
    except SecError as e:
        ap.error(str(e))

    t0 = time.time()
    with connect(a.database_url) as conn:
        if a.universe:
            from . import tickers as universe
            job_id, _ = universe.run(conn, sec, a.seed or universe.SEED, trigger=a.trigger)
        if tickers:
            job_id, results = run(conn, sec, tickers, a.since, a.max_8k, a.actuals_since, a.featured, a.trigger,
                                  light=a.light, skip_done=a.skip_done, max_db_mb=a.max_db_mb, target=target,
                                  periodic=not a.skip_periodic, other_8k=not a.skip_other_8k)
        if a.prices:
            from . import prices
            job_id, _ = prices.run(conn, a.prices, days=a.price_days, offline=a.offline, trigger=a.trigger)
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM job_run WHERE id = %s", (job_id,))
            status = cur.fetchone()[0]
            cur.execute("SELECT pg_database_size(current_database())")
            size = cur.fetchone()[0]
    print(f"\njob_run #{job_id}: {status} in {time.time() - t0:,.0f}s | SEC requests {sec.stats['requests']}, "
          f"cache hits {sec.stats['cache_hits']}, cache misses {sec.stats['misses']} | "
          f"database {size / 1024 / 1024:,.1f} MB ({100 * size / (500 * 1024 * 1024):.1f}% of 500 MB)")
    return 0 if status != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
