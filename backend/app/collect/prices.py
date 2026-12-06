"""주가 수집 (A): 일별 종가 → price 테이블. 기획서 07장 데이터 소스 '주가: yfinance, Stooq'.

C가 실적 발표 전후 주가 반응과 리스크 영향도에 쓴다. 공시 원칙의 예외인 시장 데이터라
출처(source)를 행마다 남긴다.

- 1순위 Yahoo Finance chart API (yfinance가 내부에서 쓰는 것과 같은 주소). 분할·배당 조정 종가.
  추가 패키지 없이 urllib로 받는다.
- 2순위 Stooq CSV (분할 조정 종가). Yahoo가 막히거나 비면 쓴다.

    python -m app.collect.jobs --prices featured        # 주요 종목
    python -m app.collect.jobs --prices sp500           # service 상태 기업 전체 (약 416곳)
    python -m app.collect.jobs --prices all-loaded      # 공시가 적재된 기업 전체
"""
from __future__ import annotations

import csv
import io
import json
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from .jobs import FEATURED

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) CallWatch-KAIST/1.0"
PAUSE = 0.3                                     # 요청 사이 간격(초)

Fetcher = Callable[[str], bytes | None]


def _http(url: str) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt * 2)
                continue
            return None
        except (urllib.error.URLError, TimeoutError):
            time.sleep(2 ** attempt)
    return None


def parse_yahoo(data: bytes) -> list[tuple[str, float]]:
    j = json.loads(data)
    res = ((j.get("chart") or {}).get("result") or [None])[0]
    if not res or not res.get("timestamp"):
        return []
    ind = res.get("indicators", {})
    closes = ((ind.get("adjclose") or [{}])[0].get("adjclose")
              or (ind.get("quote") or [{}])[0].get("close") or [])
    out = []
    for ts, c in zip(res["timestamp"], closes):
        if c is not None:
            out.append((datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat(), round(float(c), 4)))
    return out


def parse_stooq(data: bytes) -> list[tuple[str, float]]:
    text = data.decode("utf-8", "replace")
    if not text.lower().startswith("date"):
        return []
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            out.append((row["Date"], round(float(row["Close"]), 4)))
        except (KeyError, ValueError):
            continue
    return out


def fetch_prices(ticker: str, days: int, fetch: Fetcher = _http) -> tuple[list[tuple[str, float]], str]:
    """-> ([(날짜, 종가)], 출처). 둘 다 실패하면 ([], '')."""
    end = int(time.time())
    start = end - days * 86400
    y = fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
              f"?period1={start}&period2={end}&interval=1d&events=split")
    rows = parse_yahoo(y) if y else []
    if rows:
        return rows, "yahoo_adj"
    since = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
    s = fetch(f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&d1={since}&i=d")
    rows = parse_stooq(s) if s else []
    return (rows, "stooq") if rows else ([], "")


def _targets(conn, scope: str) -> list[str]:
    if scope == "featured":
        return list(FEATURED)
    with conn.cursor() as cur:
        if scope == "sp500":
            cur.execute("""SELECT t.ticker FROM ticker t JOIN company c USING (cik)
                           WHERE t.is_primary AND c.service_status = 'service' ORDER BY c.is_featured DESC, t.ticker""")
        else:
            cur.execute("""SELECT DISTINCT t.ticker FROM ticker t JOIN filing f USING (cik)
                           WHERE t.is_primary ORDER BY t.ticker""")
        return [r[0] for r in cur.fetchall()]


def run(conn, scope: str = "featured", days: int = 760, offline: bool = False, trigger: str = "manual",
        fetch: Fetcher = _http, log=print, pause: float = PAUSE) -> tuple[int, dict]:
    tickers = _targets(conn, scope)
    with conn.cursor() as cur:
        cur.execute("INSERT INTO job_run (kind, target, trigger, params) VALUES ('price', %s, %s, %s) RETURNING id",
                    (scope, trigger, json.dumps({"tickers": len(tickers), "days": days})))
        job_id = cur.fetchone()[0]
    stats = {"tickers": len(tickers), "ok": 0, "failed": [], "rows": 0, "sources": {}}
    if offline:
        log("prices: offline mode — skipped (needs network)")
        tickers = []
    for i, t in enumerate(tickers, 1):
        rows, src = fetch_prices(t, days, fetch)
        if not rows:
            stats["failed"].append(t)
        else:
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany("""INSERT INTO price (ticker, date, close, source) VALUES (%s, %s, %s, %s)
                                   ON CONFLICT (ticker, date) DO UPDATE SET close = EXCLUDED.close,
                                       source = EXCLUDED.source""",
                                [(t, d, c, src) for d, c in rows])
            stats["ok"] += 1
            stats["rows"] += len(rows)
            stats["sources"][src] = stats["sources"].get(src, 0) + 1
        if i % 25 == 0 or i == len(tickers):
            log(f"prices [{i}/{len(tickers)}] ok={stats['ok']} rows={stats['rows']:,} failed={len(stats['failed'])}")
        if pause:
            time.sleep(pause)
    failed = stats["failed"]
    status = ("success" if not failed else "failed" if tickers and len(failed) == len(tickers) else "partial")
    if offline:
        status = "success"
    with conn.cursor() as cur:
        cur.execute("""UPDATE job_run SET status = %s, n_documents = %s, n_errors = %s, error = %s,
                           finished_at = now(), params = params || %s WHERE id = %s""",
                    (status, stats["rows"], len(failed), (", ".join(failed)[:2000] or None),
                     json.dumps({"ok": stats["ok"], "sources": stats["sources"]}), job_id))
    log(f"prices: {stats['ok']}/{len(tickers)} tickers, {stats['rows']:,} rows, sources {stats['sources']}"
        + (f", failed {', '.join(failed[:10])}" if failed else ""))
    return job_id, stats
