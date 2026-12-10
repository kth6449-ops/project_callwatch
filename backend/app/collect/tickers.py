"""상장 종목 목록과 서비스 대상 판정 (A): SEC에 등록된 미국 상장사 전체 → company/ticker.

Source: https://www.sec.gov/files/company_tickers_exchange.json (one request, ~10k tickers).

Status rules (company.service_status / service_reason, shown by D next to search results)
  excluded  traded OTC or no exchange listed
  pending   listed on NYSE / Nasdaq / Cboe, guidance not assessed yet (analysed when requested)
  service / limited   companies with a guidance grade: from the S&P 500 scan seed file
                      (collect/seed/sp500_guidance_by_company.csv) or from a jobs.py run.
A grade or status set by a later run is never overwritten by an older one
(guidance_grade_at decides), and A3-ingested companies keep their own status.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .edgar import SecClient, SecError
from .jobs import _service_status

LISTED = {"NYSE", "NASDAQ", "CBOE", "TXSE"}   # TXSE: 2026년 개장한 텍사스 증권거래소 (DDS 등, 관문 1에서 발견)
SEED = Path(__file__).resolve().parent / "seed" / "sp500_guidance_by_company.csv"
SEED_DATE = "2026-11-26"   # date of the S&P 500 scan that produced the seed file
PENDING_REASON = "가이던스 미조사 — 조회하면 분석"
EXCLUDED_REASON = "장외(OTC) 또는 거래소 정보 없음 — 실적 발표 8-K가 드물어 대상에서 제외"
FUND_REASON = "ETF·펀드 — 기업 실적·가이던스가 없어 서비스 외 (검색과 포트폴리오 비중에만 표시)"
# 기획서 07장: ETF·펀드는 '서비스 외'. SEC 목록에는 업종 정보가 없어 이름으로 가린다(리츠 'Trust'는 제외하지 않음)
_FUND = re.compile(r"\bETFS?\b|\bETNS?\b|\bFUNDS?\b|^(?:SPDR|ISHARES|VANGUARD|PROSHARES|DIREXION|INVESCO QQQ|"
                   r"GRAYSCALE|GLOBAL X|SCHWAB STRATEGIC|SELECT SECTOR SPDR)\b", re.I)


def is_fund(name: str) -> bool:
    return bool(_FUND.search(name or ""))


@dataclass
class UniverseResult:
    companies: int = 0
    tickers: int = 0
    listed: int = 0
    excluded: int = 0
    new_companies: int = 0
    graded: int = 0


def parse(data: dict) -> tuple[dict[str, dict], list[tuple]]:
    """-> ({cik: {name, listed}}, [(ticker, cik, exchange, is_primary)]) ; first row of a CIK is its primary ticker."""
    fields = data["fields"]
    companies: dict[str, dict] = {}
    tickers: list[tuple] = []
    seen: set[str] = set()
    for row in data["data"]:
        rec = dict(zip(fields, row))
        cik = f"{int(rec['cik']):010d}"
        t = str(rec["ticker"]).upper().replace(".", "-")
        if not t or t in seen:
            continue
        seen.add(t)
        exch = rec.get("exchange") or None
        listed = (exch or "").upper() in LISTED
        c = companies.setdefault(cik, {"name": rec["name"], "listed": False, "n": 0, "fund": is_fund(rec["name"])})
        c["listed"] = c["listed"] or listed
        tickers.append((t, cik, exch, c["n"] == 0))
        c["n"] += 1
    return companies, tickers


def load_seed(path: Path | str = SEED) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if r.get("cik") and r.get("grade") in ("A", "B", "N", "X")]


def run(conn, sec: SecClient, seed_path: Path | str | None = SEED, seed_date: str | None = None,
        trigger: str = "manual", log=print) -> tuple[int, UniverseResult]:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO job_run (kind, target, trigger, params) VALUES ('universe', 'all', %s, %s) RETURNING id",
                    (trigger, json.dumps({"seed": str(seed_path) if seed_path else None})))
        job_id = cur.fetchone()[0]
    res = UniverseResult()
    try:
        data = sec.tickers_exchange()
        if not data:
            raise SecError("company_tickers_exchange.json not available")
        companies, tickers = parse(data)
        res.companies, res.tickers = len(companies), len(tickers)
        res.listed = sum(c["listed"] for c in companies.values())
        res.excluded = res.companies - res.listed
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM company")
            before = cur.fetchone()[0]
            cur.executemany(
                """INSERT INTO company (cik, name, service_status, service_reason) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (cik) DO UPDATE SET
                       name = CASE WHEN company.filer_type = 'unknown' THEN EXCLUDED.name ELSE company.name END,
                       service_status = CASE WHEN company.guidance_grade IS NULL THEN EXCLUDED.service_status
                                             ELSE company.service_status END,
                       service_reason = CASE WHEN company.guidance_grade IS NULL THEN EXCLUDED.service_reason
                                             ELSE company.service_reason END,
                       updated_at = now()""",
                [(cik, c["name"], "pending" if c["listed"] and not c["fund"] else "excluded",
                  FUND_REASON if c["fund"] else (PENDING_REASON if c["listed"] else EXCLUDED_REASON))
                 for cik, c in companies.items()])
            cur.executemany(
                """INSERT INTO ticker (ticker, cik, exchange, is_primary) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (ticker) DO UPDATE SET cik = EXCLUDED.cik, exchange = EXCLUDED.exchange,
                       is_primary = EXCLUDED.is_primary, updated_at = now()""",
                tickers)
            cur.execute("SELECT count(*) FROM company")
            res.new_companies = cur.fetchone()[0] - before

            seed = load_seed(seed_path) if seed_path else []
            when = seed_date or SEED_DATE
            for r in seed:
                cik = f"{int(r['cik']):010d}"
                if cik not in companies:
                    continue
                status, reason = _service_status("domestic", None, r["grade"])
                cur.execute("""UPDATE company SET guidance_grade = %s, guidance_grade_at = %s, service_status = %s,
                                   service_reason = %s, updated_at = now()
                               WHERE cik = %s AND (guidance_grade_at IS NULL OR guidance_grade_at < %s)""",
                            (r["grade"], when, status, reason, cik, when))
                res.graded += cur.rowcount
        status = "success"
        err = None
    except Exception as e:
        status, err = "failed", f"{type(e).__name__}: {e}"[:2000]
    with conn.cursor() as cur:
        cur.execute("""UPDATE job_run SET status = %s, error = %s, n_new_filings = 0, n_documents = %s,
                           n_errors = %s, finished_at = now(), params = params || %s WHERE id = %s""",
                    (status, err, res.companies, int(err is not None),
                     json.dumps({"tickers": res.tickers, "listed": res.listed, "excluded": res.excluded,
                                 "new_companies": res.new_companies, "graded": res.graded, "sec": sec.stats}),
                     job_id))
    log(f"universe: {res.companies:,} companies / {res.tickers:,} tickers | listed {res.listed:,}, "
        f"OTC/none {res.excluded:,} | new {res.new_companies:,} | S&P 500 grades applied {res.graded}"
        + (f" | ERROR {err}" if err else ""))
    return job_id, res
