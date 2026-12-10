"""C-1 판정·진행률: 가이던스를 XBRL 최초 보고 실적과 맞대어 verdict를 만든다 (C 소유).

판정 규칙 (12-10 송수원 합의, rule_version v1)
- above / within / below: 실적이 가이던스 범위 위 / 안 / 아래
  · 범위(range)·플러스마이너스는 범위 그대로, 한 값(point)은 ±10%를 부합으로 본다
- pending: 기간이 아직 끝나지 않았거나 실적이 아직 없음. 연간 금액 가이던스는 진행률(progress_pct)을 함께 계산
- reference: 판정하지 않고 참고로만 — non-GAAP, 부문 가이던스, GAAP 여부가 없는 GAAP 민감 지표(EPS·이익률·이익·비용),
  그 회사에 비교할 실적 지표가 아예 없는 경우
- 기준 실적은 최초 보고값(actual.is_first_reported). 성장률은 전년 같은 기간 최초 보고값으로 계산
- 이익률은 이익 / 매출 x 100 (같은 기간 최초 보고값)

실행 (backend 폴더):
    python -m app.engine.judge --featured --dry-run --report ../verdict_report.md
    python -m app.engine.judge --featured
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .metrics import GAAP_SENSITIVE, METRICS

RULE_VERSION = "v1"
POINT_TOLERANCE = 0.10        # 한 값 가이던스의 부합 폭 (±10%)
NEAR = 0.05                   # 범위 밖이어도 5% 이내면 '근접'(distance_grade 2·4)
ADDITIVE = {"revenue", "operating_income", "net_income", "capex", "operating_expenses", "operating_cash_flow",
            "eps", "gross_profit", "noninterest_expense", "net_interest_income"}
STATUS_KO = {"above": "상회", "within": "부합", "below": "하회", "pending": "대기", "reference": "참고"}


@dataclass
class Guidance:
    id: int
    cik: str
    metric: str
    basis: str
    segment: str | None
    period_label: str
    period_end: date
    value_type: str
    low: float | None
    high: float | None
    point: float | None
    unit: str
    announced_at: date
    quote: str
    source_chunk_id: int | None = None

    @property
    def fy(self) -> int:
        return int(self.period_label[2:6])

    @property
    def fp(self) -> str:
        return self.period_label[6:] or "FY"

    def bounds(self) -> tuple[float, float]:
        if self.value_type == "point" or (self.low is None and self.high is None):
            p = self.point
            d = abs(p) * POINT_TOLERANCE
            return p - d, p + d
        lo = self.low if self.low is not None else self.point
        hi = self.high if self.high is not None else self.point
        return min(lo, hi), max(lo, hi)

    def mid(self) -> float:
        if self.point is not None:
            return self.point
        return (self.low + self.high) / 2


@dataclass
class Verdict:
    guidance_id: int
    actual_id: int | None
    status: str
    distance_grade: int | None
    surprise_pct: float | None
    progress_pct: float | None
    actual_value: float | None      # 검토표용 (테이블에는 actual_id로 남는다)
    note: str
    evidence: list[int] = field(default_factory=list)   # 근거 문단: B가 연결한 guidance.source_chunk_id


def _at_fye(e: date, fye: str | None) -> bool:
    if not fye:
        return True
    m, d = int(fye[:2]), int(fye[2:])
    for y in (e.year - 1, e.year, e.year + 1):
        try:
            if abs((e - date(y, m, min(d, 28) if m == 2 else d)).days) <= 10:
                return True
        except ValueError:
            pass
    return False


class Actuals:
    """한 회사의 최초 보고 실적. (metric, fiscal_year, fiscal_period) -> (id, value)"""

    def __init__(self, rows, fye: str | None = None):
        self.v: dict[tuple, tuple[int, float]] = {}
        self.metrics: set[str] = set()
        for aid, metric, fy, fp, s, e, value in rows:
            if fy is None or fp is None or s is None:
                continue
            days = (e - s).days
            if (fp == "FY" and not 350 <= days <= 375) or (fp.startswith("Q") and not 80 <= days <= 100):
                continue
            if fp == "FY" and not _at_fye(e, fye):
                continue        # 10-Q의 '최근 12개월' 합계가 FY로 저장된 행(AMZN 설비투자 등)은 쓰지 않는다
            self.v.setdefault((metric, fy, fp), (aid, float(value)))
            self.metrics.add(metric)

    def get(self, metric: str, fy: int, fp: str) -> tuple[int | None, float | None]:
        if metric in METRICS and METRICS[metric].get("kind") == "ratio":
            num = self.v.get((METRICS[metric]["numerator"], fy, fp))
            den = self.v.get((METRICS[metric]["denominator"], fy, fp))
            if metric == "gross_margin" and num is None:            # 매출총이익 태그가 없으면 매출 - 매출원가
                rev, cost = self.v.get(("revenue", fy, fp)), self.v.get(("cost_of_revenue", fy, fp))
                if rev and cost:
                    num = (cost[0], rev[1] - cost[1])
            if num and den and den[1]:
                return num[0], num[1] / den[1] * 100
            return None, None
        hit = self.v.get((metric, fy, fp))
        return (hit[0], hit[1]) if hit else (None, None)

    def has(self, metric: str) -> bool:
        if metric in METRICS and METRICS[metric].get("kind") == "ratio":
            return METRICS[metric]["denominator"] in self.metrics and (
                METRICS[metric]["numerator"] in self.metrics or
                (metric == "gross_margin" and "cost_of_revenue" in self.metrics))
        return metric in self.metrics


def judge(g: Guidance, act: Actuals, today: date) -> Verdict:
    def ref(note: str) -> Verdict:
        return Verdict(g.id, None, "reference", None, None, None, None, note)

    if g.basis == "non_gaap" and (g.metric in GAAP_SENSITIVE or g.metric == "revenue"):
        return ref("non-GAAP: XBRL은 GAAP 숫자라 비교하지 않음")      # 매출의 non-GAAP = 환율 고정·유기적 성장
    if g.segment:
        return ref(f"부문 가이던스({g.segment})")
    if g.basis == "unknown" and g.metric in GAAP_SENSITIVE:
        return ref("GAAP 여부 미표기 + GAAP·non-GAAP 차이가 큰 지표")
    if not act.has(g.metric):
        return ref("비교할 실적 지표 없음")

    growth = g.value_type == "growth"
    aid, val = act.get(g.metric, g.fy, g.fp)
    if growth and val is not None:
        _, prev = act.get(g.metric, g.fy - 1, g.fp)
        val = None if not prev else (val / prev - 1) * 100

    if val is None:
        progress = None
        if g.fp == "FY" and not growth and g.metric in ADDITIVE and g.unit != "%":
            qs = [act.get(g.metric, g.fy, f"Q{q}")[1] for q in range(1, 5)]
            done = [x for x in qs if x is not None]
            if done and len(done) < 4 and g.mid():
                progress = round(sum(done) / g.mid() * 100, 1)
        note = "기간 진행 중" if g.period_end >= today else "실적 미공시"
        if progress is not None:
            note += f" ({len(done)}개 분기 누적)"
        return Verdict(g.id, None, "pending", None, None, progress, None, note)

    lo, hi = g.bounds()
    mid = g.mid()
    surprise = round((val - mid) / abs(mid) * 100, 2) if mid else None
    if growth:                                   # 성장률은 %p 차이를 그대로 surprise로
        surprise = round(val - mid, 2)
    if lo <= val <= hi:
        status, grade = "within", 3
    else:
        status = "above" if val > hi else "below"
        edge = hi if status == "above" else lo
        gap = abs(val - edge) / abs(edge) if edge else 1
        if growth:
            gap = abs(val - edge) / 100
        near = gap <= NEAR
        grade = (4 if near else 5) if status == "above" else (2 if near else 1)
    return Verdict(g.id, aid, status, grade, surprise, None, round(val, 4), "")


def load(cur, cik: str) -> tuple[list[Guidance], Actuals]:
    cur.execute("""SELECT id, cik, metric, basis, segment, period_label, period_end, value_type,
                          value_low::float, value_high::float, value_point::float, unit, announced_at, quote,
                          source_chunk_id
                   FROM guidance WHERE cik = %s AND status = 'active' AND value_type <> 'qualitative'
                   ORDER BY announced_at, id""", (cik,))
    gs = [Guidance(*r) for r in cur.fetchall()]
    cur.execute("SELECT fiscal_year_end FROM company WHERE cik = %s", (cik,))
    fye = (cur.fetchone() or [None])[0]
    cur.execute("""SELECT id, metric, fiscal_year, fiscal_period, period_start, period_end, value FROM actual
                   WHERE cik = %s AND is_first_reported ORDER BY period_end, id""", (cik,))
    return gs, Actuals(cur.fetchall(), fye)


def write(cur, vs: list[Verdict]) -> int:
    """현재 판정과 다르면 이전 것을 is_current = FALSE로 남기고 새로 넣는다."""
    changed = 0
    for v in vs:
        cur.execute("""SELECT status, actual_id, progress_pct::float, evidence_chunk_ids FROM verdict
                       WHERE guidance_id = %s AND is_current""", (v.guidance_id,))
        cur_row = cur.fetchone()
        if cur_row and cur_row[0] == v.status and cur_row[1] == v.actual_id and \
                (cur_row[2] or None) == (v.progress_pct or None):
            if list(cur_row[3] or []) != v.evidence:        # 근거 문단만 새로 연결된 경우: 이력 없이 채운다
                cur.execute("UPDATE verdict SET evidence_chunk_ids = %s WHERE guidance_id = %s AND is_current",
                            (v.evidence, v.guidance_id))
                changed += 1
            continue
        cur.execute("UPDATE verdict SET is_current = FALSE WHERE guidance_id = %s AND is_current", (v.guidance_id,))
        cur.execute("""INSERT INTO verdict (guidance_id, actual_id, status, distance_grade, surprise_pct, progress_pct,
                                            evidence_chunk_ids, rule_version, is_current)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)""",
                    (v.guidance_id, v.actual_id, v.status, v.distance_grade, v.surprise_pct, v.progress_pct,
                     v.evidence, RULE_VERSION))
        changed += 1
    return changed


def _fmt(v: float | None, unit: str, growth: bool) -> str:
    if v is None:
        return ""
    if growth or unit == "%":
        return f"{v:.2f}%"
    if unit == "USD/share":
        return f"${v:.2f}"
    return f"${v / 1e9:,.2f}B" if abs(v) >= 1e9 else f"${v / 1e6:,.0f}M"


def report(path: Path, results: list[tuple[str, list[tuple[Guidance, Verdict]]]], as_of: date) -> None:
    tot = Counter(v.status for _, pairs in results for _, v in pairs)
    lines = [f"# 가이던스 판정 검토표 (rule {RULE_VERSION}, 기준일 {as_of})", "",
             "- 합계: " + ", ".join(f"{STATUS_KO[k]} {n}" for k, n in tot.most_common()), ""]
    for ticker, pairs in results:
        c = Counter(v.status for _, v in pairs)
        lines += [f"## {ticker} ({len(pairs)}건: " + ", ".join(f"{STATUS_KO[k]} {n}" for k, n in c.most_common()) + ")", "",
                  "| 발표일 | 기간 | 지표 | 가이던스 | 실적 | 판정 | 차이·진행률 | 비고 |", "|---|---|---|---|---|---|---|---|"]
        for g, v in pairs:
            growth = g.value_type == "growth"
            lo, hi = g.bounds()
            gtxt = f"{_fmt(lo, g.unit, growth)} ~ {_fmt(hi, g.unit, growth)}"
            if growth:
                gtxt += " 성장"
            extra = ""
            if v.surprise_pct is not None:
                extra = f"{v.surprise_pct:+.1f}{'%p' if growth else '%'}"
            if v.progress_pct is not None:
                extra = f"진행률 {v.progress_pct:.0f}%"
            lines.append(f"| {g.announced_at} | {g.period_label} | {g.metric}·{g.basis} | {gtxt} | "
                         f"{_fmt(v.actual_value, g.unit, growth)} | {STATUS_KO[v.status]} | {extra} | {v.note} |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="C-1 가이던스 판정·진행률")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--featured", action="store_true")
    g.add_argument("--tickers", nargs="+")
    g.add_argument("--all-service", action="store_true")
    ap.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path)
    a = ap.parse_args(argv)

    from app.core.db import DatabaseUrlMissing, connect
    from .load_guidance import targets
    try:
        conn = connect(autocommit=False)
    except DatabaseUrlMissing as e:
        print(e)
        return 2
    results, total = [], Counter()
    with conn, conn.cursor() as cur:
        for i, (cik, ticker, _name) in enumerate(targets(cur, a.featured, a.tickers, a.all_service), 1):
            gs, act = load(cur, cik)
            pairs = []
            for gd in gs:
                v = judge(gd, act, a.as_of)
                v.evidence = [gd.source_chunk_id] if gd.source_chunk_id else []
                pairs.append((gd, v))
            results.append((ticker, pairs))
            c = Counter(v.status for _, v in pairs)
            total.update(c)
            changed = 0 if a.dry_run else write(cur, [v for _, v in pairs])
            if not a.dry_run:
                conn.commit()
            print(f"[{i}] {ticker:6} " + " ".join(f"{STATUS_KO[k]}={c.get(k, 0)}" for k in STATUS_KO) +
                  ("" if a.dry_run else f"  (변경 {changed})"))
        if a.dry_run:
            conn.rollback()
    print("\n합계: " + ", ".join(f"{STATUS_KO[k]} {n}" for k, n in total.most_common()) +
          (" (시험)" if a.dry_run else ""))
    if a.report:
        report(a.report, results, a.as_of)
        print("검토표:", a.report.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
