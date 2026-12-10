"""G-1 가이던스 적재: 8-K 문서에서 수치 가이던스를 뽑아 guidance 테이블에 넣는다 (C 소유).

양식(12-10 합의)
- metric: actual.metric과 같은 이름 (revenue, eps, gross_margin ...)
- period_label: 회사 회계연도 기준 FY2027Q1 / FY2027 (actual.fiscal_year와 같은 표기)
- basis: gaap / non_gaap / unknown. non-GAAP은 판정하지 않고 참고로만 쓴다(C)
- 단위: 금액 USD 원단위, 비율 %, EPS USD/share

같은 종목을 다시 돌리면 같은 가이던스는 행을 유지하고 값만 갱신한다(멱등). B의 근거 문단 연결과 판정 이력이 남는다.

실행 (backend 폴더):
    python -m app.engine.load_guidance --featured --dry-run --report ../guidance_report.md
    python -m app.engine.load_guidance --featured
    python -m app.engine.load_guidance --tickers NVDA WMT
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from . import fiscal
from .guidance_rules import extract_rules
from .metrics import METRICS

EXTRACTOR = "rule:v1"
ROLE_ORDER = {"press_release": 0, "cfo_commentary": 1, "shareholder_letter": 2, "presentation": 3, "other": 4,
              "primary": 5}
BASIS = {"GAAP": "gaap", "non-GAAP": "non_gaap", "unspecified": "unknown"}


@dataclass
class Row:
    cik: str
    metric: str
    basis: str
    segment: str | None
    period_label: str
    period_start: date
    period_end: date
    value_type: str
    value_low: float | None
    value_high: float | None
    value_point: float | None
    unit: str
    quote: str
    source_accession: str
    source_document_id: int
    announced_at: date
    confidence: float

    def key(self) -> tuple:
        return (self.cik, self.metric, self.basis, self.segment, self.period_label, self.source_accession)


@dataclass
class Stats:
    docs: int = 0
    extracted: int = 0
    kept: int = 0
    dropped: Counter = field(default_factory=Counter)


def to_row(it: dict, cik: str, acc: str, doc_id: int, announced: date, cal: fiscal.FiscalCalendar,
           seg_fn) -> tuple[Row | None, str | None]:
    """추출 항목 하나를 테이블 행으로. 못 쓰면 (None, 이유)."""
    if it["metric"] not in METRICS or METRICS[it["metric"]].get("helper"):
        return None, "helper_metric"
    p = fiscal.resolve(it, cal, announced)
    if p is None:
        return None, "period_unresolved"
    if p.assumed:
        return None, "no_period_in_text"      # 기간 표현이 없는 문장: 검토 결과 대부분 연간 가이던스·과거 실적이었다
    if it["metric"] == "operating_cash_flow" and p.label[-2:-1] == "Q":
        fy = int(p.label[2:6])                 # 영업현금흐름은 연간으로만 가이던스를 준다(CRM 표의 칸 혼동)
        if fy in cal.years:
            p = fiscal.Period(f"FY{fy}", *cal.years[fy], p.explicit_year, p.assumed)
    if p.end < announced - timedelta(days=5):
        return None, "past_period"           # 이미 끝난 기간: 과거 실적이나 지난 가이던스 언급
    if p.start > announced + timedelta(days=800):
        return None, "too_far"
    low, high, mid = it["low"], it["high"], it["mid"]
    if it["kind"] == "growth_yoy":
        vtype, unit = "growth", "%"
    else:
        unit = it["unit"]
        vtype = "plus_minus" if it.get("pm") else ("point" if low == high else "range")
    if vtype == "point":
        vlow = vhigh = None
        vpoint = mid
    else:
        vlow, vhigh, vpoint = low, high, (mid if vtype == "plus_minus" else None)
    conf = 0.9 if p.explicit_year else 0.75
    return Row(cik, it["metric"], BASIS.get(it["basis"], "unknown"), seg_fn(it["quote"]), p.label, p.start, p.end,
               vtype, vlow, vhigh, vpoint, unit, it["quote"][:2000], acc, doc_id, announced, conf), None


def plausible(r: Row, scale: dict) -> bool:
    """값의 규모가 말이 되는지. 성장률·비율은 범위로, 금액·EPS는 같은 지표의 최근 실적과 비교한다."""
    vals = [v for v in (r.value_low, r.value_high, r.value_point) if v is not None]
    if not vals:
        return False
    if r.unit == "%":
        lo, hi = (-60, 150) if r.value_type == "growth" else (0, 100)
        return all(lo <= v <= hi for v in vals)
    ref = scale.get((r.metric, not r.period_label[-2:-1] == "Q"))
    if not ref or r.segment:
        return True                           # 비교할 실적이 없거나 부문 가이던스면 통과
    mid = sum(vals) / len(vals)
    if ref < 0 or mid < 0:
        return True
    return 0.3 <= mid / ref <= 3.0


def swap_period(r: Row, cal: fiscal.FiscalCalendar, scale: dict) -> Row | None:
    """규모가 안 맞는 금액 가이던스를 분기<->연간으로 바꿔 본다. 맞으면 고친 행(신뢰도 0.6), 아니면 None."""
    import dataclasses
    if r.unit == "%":
        return None
    if r.period_label[-2:-1] == "Q":
        fy = int(r.period_label[2:6])
        if fy not in cal.years:
            return None
        s, e = cal.years[fy]
        alt = dataclasses.replace(r, period_label=f"FY{fy}", period_start=s, period_end=e, confidence=0.6)
    else:
        found = cal.quarter_of(r.announced_at)
        if not found:
            return None
        fy, q = found
        rng = cal.quarter(fy, q)
        if not rng:
            return None
        alt = dataclasses.replace(r, period_label=f"FY{fy}Q{q}", period_start=rng[0], period_end=rng[1], confidence=0.6)
    return alt if plausible(alt, scale) else None


def extract_company(cur, cik: str, stats: Stats) -> list[Row]:
    from .guidance_rules import segment_of

    cur.execute("SELECT fiscal_year_end FROM company WHERE cik = %s", (cik,))
    fye = (cur.fetchone() or [None])[0]
    cur.execute("""SELECT fiscal_year, fiscal_period, period_start, period_end FROM actual
                   WHERE cik = %s AND period_start IS NOT NULL
                   ORDER BY is_first_reported DESC, period_end""", (cik,))
    cal = fiscal.FiscalCalendar.from_rows(cur.fetchall(), fye)
    if not cal.years:
        stats.dropped["no_calendar"] += 1
        return []
    # 규모 점검용: 지표별 최근 실적(분기·연간). 금액 가이던스가 이 값의 0.3~3배 밖이면 잘못 뽑힌 숫자로 본다
    cur.execute("""SELECT DISTINCT ON (metric, fiscal_period = 'FY') metric, fiscal_period = 'FY', value
                   FROM actual WHERE cik = %s AND is_first_reported AND fiscal_period IN ('Q1','Q2','Q3','Q4','FY')
                   ORDER BY metric, fiscal_period = 'FY', period_end DESC""", (cik,))
    scale = {(m, fy): float(v) for m, fy, v in cur.fetchall() if v}
    cur.execute("""SELECT r.id, r.accession, r.doc_role, r.text, f.filed_at
                   FROM raw_document r JOIN filing f USING (accession)
                   WHERE f.cik = %s AND f.form LIKE '8-K%%'
                     AND (f.is_earnings OR r.guidance_grade IN ('A', 'B'))
                     AND r.doc_role <> 'presentation' 
                   ORDER BY f.filed_at, r.accession, r.id""", (cik,))
    docs = sorted(cur.fetchall(), key=lambda d: (d[4], d[1], ROLE_ORDER.get(d[2], 9), d[0]))
    rows: dict[tuple, Row] = {}
    for doc_id, acc, _role, text, filed in docs:
        stats.docs += 1
        for it in extract_rules(text or ""):
            stats.extracted += 1
            row, why = to_row(it, cik, acc, doc_id, filed, cal, segment_of)
            if row is not None and not plausible(row, scale):
                row = swap_period(row, cal, scale)   # 표에서 분기·연간 칸이 뒤바뀐 경우가 많다(12-10 검토)
                why = "implausible_value"
            if row is None:
                stats.dropped[why] += 1
                continue
            if row.key() in rows:                # 같은 공시의 보도자료·CFO 코멘터리 중복: 먼저 나온 것 유지
                stats.dropped["duplicate"] += 1
                continue
            rows[row.key()] = row
    stats.kept += len(rows)
    return list(rows.values())


def write(cur, cik: str, rows: list[Row]) -> tuple[int, int, int]:
    """같은 가이던스(종목·지표·기준·부문·기간·출처 공시)는 행을 지우지 않고 값만 갱신한다.
    그래야 B가 연결한 근거 문단(source_chunk_id, link_guidance.py)과 판정(verdict) 이력이 남는다.
    인용문이 바뀐 행만 근거 문단을 비워 B가 다시 연결하게 한다. 더 이상 뽑히지 않는 rule 행은 지운다.
    -> (새로 넣음, 갱신, 지움)"""
    cur.execute("""SELECT id, metric, basis, segment, period_label, source_accession FROM guidance
                   WHERE cik = %s AND extractor LIKE 'rule:%%'""", (cik,))
    old = {(cik, m, b, sg, pl, acc): gid for gid, m, b, sg, pl, acc in cur.fetchall()}
    new_keys = set()
    added = updated = 0
    for r in rows:
        k = r.key()
        if k in new_keys:
            continue
        new_keys.add(k)
        vals = (r.period_start, r.period_end, r.value_type, r.value_low, r.value_high, r.value_point, r.unit,
                r.quote, r.source_document_id, r.announced_at, EXTRACTOR, r.confidence)
        if k in old:
            cur.execute("""UPDATE guidance SET period_start=%s, period_end=%s, value_type=%s, value_low=%s,
                                  value_high=%s, value_point=%s, unit=%s,
                                  source_chunk_id = CASE WHEN quote = %s THEN source_chunk_id END,
                                  quote=%s, source_document_id=%s, announced_at=%s, extractor=%s, confidence=%s
                           WHERE id = %s""",
                        vals[:7] + (r.quote,) + vals[7:] + (old[k],))
            updated += 1
        else:
            cur.execute(
                """INSERT INTO guidance (cik, metric, basis, segment, period_label, period_start, period_end,
                                         value_type, value_low, value_high, value_point, unit, quote, source_accession,
                                         source_document_id, announced_at, extractor, confidence)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (r.cik, r.metric, r.basis, r.segment, r.period_label, r.period_start, r.period_end, r.value_type,
                 r.value_low, r.value_high, r.value_point, r.unit, r.quote, r.source_accession,
                 r.source_document_id, r.announced_at, EXTRACTOR, r.confidence))
            added += 1
    gone = [gid for k, gid in old.items() if k not in new_keys]
    if gone:
        cur.execute("DELETE FROM guidance WHERE id = ANY(%s)", (gone,))
    return added, updated, len(gone)


def _fmt(r: Row) -> str:
    def f(v):
        if v is None:
            return ""
        if r.unit == "USD" and abs(v) >= 1e6:
            return f"${v / 1e9:,.2f}B" if abs(v) >= 1e9 else f"${v / 1e6:,.1f}M"
        if r.unit == "USD/share":
            return f"${v:,.2f}"
        return f"{v:g}%"
    if r.value_type == "point":
        return f(r.value_point)
    if r.value_type == "plus_minus":
        return f"{f(r.value_point)} ({f(r.value_low)}~{f(r.value_high)})"
    return f"{f(r.value_low)}~{f(r.value_high)}" + (" 성장률" if r.value_type == "growth" else "")


def report(path: Path, results: list[tuple[str, str, list[Row]]], stats: Stats) -> None:
    lines = ["# 가이던스 추출 검토표 (rule:v1)", "",
             f"- 문서 {stats.docs}개에서 추출 {stats.extracted}건 → 적재 대상 {stats.kept}건",
             "- 제외 사유: " + ", ".join(f"{k} {v}" for k, v in stats.dropped.most_common()), ""]
    for ticker, name, rows in results:
        by = Counter(r.metric for r in rows)
        lines += [f"## {ticker} · {name} ({len(rows)}건)", "",
                  "지표별: " + ", ".join(f"{k} {v}" for k, v in by.most_common()), "",
                  "| 발표일 | 기간 | 지표 | 기준 | 부문 | 값 | 신뢰 | 인용(앞부분) |", "|---|---|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: (r.announced_at, r.period_label, r.metric)):
            q = r.quote.replace("|", "/").replace("\n", " ")
            lines.append(f"| {r.announced_at} | {r.period_label} | {r.metric} | {r.basis} | {r.segment or ''} | "
                         f"{_fmt(r)} | {r.confidence} | {q[:160]} |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def targets(cur, featured: bool, tickers: list[str] | None, all_service: bool) -> list[tuple[str, str, str]]:
    if tickers:
        cur.execute("""SELECT c.cik, t.ticker, c.name FROM ticker t JOIN company c USING (cik)
                       WHERE t.ticker = ANY(%s) ORDER BY t.ticker""", ([t.upper() for t in tickers],))
    elif featured:
        cur.execute("""SELECT DISTINCT ON (c.cik) c.cik, t.ticker, c.name FROM company c
                       JOIN ticker t USING (cik) WHERE c.is_featured ORDER BY c.cik, t.is_primary DESC, t.ticker""")
    elif all_service:
        cur.execute("""SELECT DISTINCT ON (c.cik) c.cik, t.ticker, c.name FROM company c
                       JOIN ticker t USING (cik) WHERE c.service_status = 'service'
                       ORDER BY c.cik, t.is_primary DESC, t.ticker""")
    else:
        return []
    return cur.fetchall()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="G-1 가이던스 적재 (규칙 추출)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--featured", action="store_true", help="주요 8종목")
    g.add_argument("--tickers", nargs="+")
    g.add_argument("--all-service", action="store_true", help="서비스 대상 전체(S&P 500 경량 포함)")
    ap.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 결과만 본다")
    ap.add_argument("--report", type=Path, help="검토표(markdown) 저장 위치")
    a = ap.parse_args(argv)

    from app.core.db import DatabaseUrlMissing, connect
    try:
        conn = connect(autocommit=False)
    except DatabaseUrlMissing as e:
        print(e)
        return 2
    stats, results = Stats(), []
    with conn, conn.cursor() as cur:
        tg = targets(cur, a.featured, a.tickers, a.all_service)
        for i, (cik, ticker, name) in enumerate(tg, 1):
            rows = extract_company(cur, cik, stats)
            results.append((ticker, name, rows))
            wrote = ""
            if not a.dry_run:
                n_add, n_upd, n_del = write(cur, cik, rows)
                conn.commit()
                wrote = f"  (신규 {n_add}, 유지·갱신 {n_upd}, 삭제 {n_del})"
            by = Counter(r.period_label[:6] for r in rows)
            print(f"[{i}/{len(tg)}] {ticker:6} guidance={len(rows):3}  " +
                  " ".join(f"{k}:{v}" for k, v in sorted(by.items())) + wrote)
        if a.dry_run:
            conn.rollback()
    print(f"\n문서 {stats.docs}개, 추출 {stats.extracted}건 → {'(시험) ' if a.dry_run else ''}적재 {stats.kept}건 | "
          "제외: " + ", ".join(f"{k} {v}" for k, v in stats.dropped.most_common()))
    if a.report:
        report(a.report, results, stats)
        print("검토표:", a.report.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
