"""SEC EDGAR 커넥터 (A): 티커→CIK, 공시 목록(submissions), 공시 원문, XBRL companyfacts.

- No key; SEC requires a User-Agent with a contact e-mail (SEC_USER_AGENT).
- Throttled to 8 requests/second (SEC limit is 10).
- Every response is kept gzip-compressed in a cache folder, named by sha1(url). This is the
  same layout as the S&P 500 scan (sp500_scan/sec_cache), so pointing SEC_CACHE_DIR at that
  folder reuses everything already downloaded.
- offline=True answers only from the cache (tests, or machines that cannot reach sec.gov).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from app.core.config import sec_cache_dir, sec_user_agent

MIN_INTERVAL = 0.125
# submissions/companyfacts change after every filing; documents in an accession never change
_VOLATILE = ("data.sec.gov/submissions/", "data.sec.gov/api/xbrl/", "/files/company_tickers")


class SecError(RuntimeError):
    pass


class SecClient:
    def __init__(self, user_agent: str | None = None, cache_dir: str | os.PathLike | None = None,
                 offline: bool = False, volatile_ttl_hours: float = 12.0):
        self.user_agent = user_agent or sec_user_agent()
        if not offline:
            if "@" not in self.user_agent:
                raise SecError("SEC_USER_AGENT must contain a contact e-mail, e.g. 'CallWatch KAIST you@kaist.ac.kr'")
            try:
                self.user_agent.encode("ascii")
            except UnicodeEncodeError as e:
                raise SecError("SEC_USER_AGENT must be ASCII (no Korean characters)") from e
        self.cache = Path(cache_dir or sec_cache_dir())
        self.offline = offline
        self.volatile_ttl = volatile_ttl_hours * 3600
        self.stats = {"requests": 0, "cache_hits": 0, "misses": 0, "errors": 0}
        self._last = 0.0

    # ------------------------------------------------------------ cache
    def _path(self, url: str) -> Path:
        return self.cache / (hashlib.sha1(url.encode()).hexdigest() + ".gz")

    def _fresh(self, p: Path, url: str) -> bool:
        if not p.exists():
            return False
        if self.offline or not any(v in url for v in _VOLATILE):
            return True
        return time.time() - p.stat().st_mtime < self.volatile_ttl

    # ------------------------------------------------------------ fetch
    def get(self, url: str) -> bytes | None:
        """Raw bytes, or None for 404 / not cached in offline mode."""
        p = self._path(url)
        if self._fresh(p, url):
            self.stats["cache_hits"] += 1
            with gzip.open(p, "rb") as f:
                return f.read()
        if self.offline:
            self.stats["misses"] += 1
            return None
        data = self._download(url)
        if data is not None:
            self.cache.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            with gzip.open(tmp, "wb") as f:
                f.write(data)
            tmp.replace(p)
        return data

    def get_json(self, url: str):
        data = self.get(url)
        return json.loads(data) if data else None

    def _download(self, url: str) -> bytes | None:
        last = ""                                   # SEC가 마지막으로 돌려준 상태와 본문 앞부분 (원인 진단용)
        for attempt in range(4):
            wait = MIN_INTERVAL - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.stats["requests"] += 1
            req = urllib.request.Request(url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        data = gzip.decompress(data)
                    return data
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code in (403, 429, 500, 502, 503, 504):  # 403 = SEC rate block, 5xx = SEC busy; back off
                    try:
                        raw = e.read()
                        if raw[:2] == b"\x1f\x8b":            # 요청에 gzip을 허용해서 오류 본문도 압축돼 온다
                            raw = gzip.decompress(raw)
                        body = raw[:4000].decode("utf-8", "replace").replace("\x00", "")
                    except Exception:
                        body = ""
                    body = " ".join(re.sub(r"<[^>]+>", " ", body).split())[:240]
                    last = f"HTTP {e.code}: {body}" if body else f"HTTP {e.code}"
                    time.sleep(2 ** attempt * 2)
                    continue
                self.stats["errors"] += 1
                raise SecError(f"SEC HTTP {e.code}: {url}") from e
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt == 3:
                    self.stats["errors"] += 1
                    raise SecError(f"SEC unreachable: {e}") from e
                time.sleep(2 ** attempt)
        self.stats["errors"] += 1
        raise SecError(f"SEC kept refusing ({last or 'no response'}): {url}")

    # ------------------------------------------------------------ endpoints
    @staticmethod
    def cik10(cik: str | int) -> str:
        return f"{int(cik):010d}"

    def submissions(self, cik: str | int) -> dict | None:
        return self.get_json(f"https://data.sec.gov/submissions/CIK{self.cik10(cik)}.json")

    def companyfacts(self, cik: str | int) -> dict | None:
        return self.get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{self.cik10(cik)}.json")

    def tickers_exchange(self) -> dict | None:
        return self.get_json("https://www.sec.gov/files/company_tickers_exchange.json")

    @staticmethod
    def archive_base(cik: str | int, accession: str) -> str:
        return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"

    def filing_index(self, cik: str | int, accession: str) -> list[dict]:
        idx = self.get_json(self.archive_base(cik, accession) + "/index.json")
        return (idx or {}).get("directory", {}).get("item", [])
