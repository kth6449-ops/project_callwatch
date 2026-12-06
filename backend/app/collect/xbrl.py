"""XBRL companyfacts → `actual` 테이블 행 (A). DB를 쓰지 않는 순수 함수.

Rules
- Metrics and XBRL concepts: METRICS below (concept order = priority). Metric keys are the
  `actual.metric` values C joins on (COLLAB 3.2).
  For each period the highest-priority concept that has a value is used, so a company that
  switched tags (SalesRevenueNet -> RevenueFromContract...) still gets one series.
- Only 10-Q / 10-K (and amendments) facts; 3-month (80-100 days) and fiscal-year (350-380 days).
- Every filing that reported the value is kept (original + later comparatives/restatements);
  is_first_reported marks the earliest one, which is what guidance is judged against.
- Missing quarters are derived (is_derived): Q = YTD(n) - YTD(n-1) (cash-flow items are reported
  year-to-date), and Q4 = FY - Q1 - Q2 - Q3. EPS is not additive, so it is never derived.
- fiscal_year / fiscal_period come from the company's fiscal year end (submissions.fiscalYearEnd),
  not from the fact's fy/fp, which describe the filing that carried the number. The year is named
  after the calendar year the fiscal year ends in, shifted by the company's own convention when its
  filings say otherwise (Home Depot calls the year ending Feb-2027 "fiscal 2026"; Walmart calls the
  year ending Jan-2027 "fiscal 2027").
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

# metric -> (kind, XBRL us-gaap concepts in priority order). Ratios (margins) are computed by C
# from these components, so they have no concept of their own.
METRICS: dict[str, dict] = {
    "revenue": {"kind": "amount", "concepts": [
        "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"]},
    "gross_profit": {"kind": "amount", "concepts": ["GrossProfit"]},
    "cost_of_revenue": {"kind": "amount", "concepts": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"]},
    "operating_expenses": {"kind": "amount", "concepts": ["OperatingExpenses", "CostsAndExpenses"]},
    "operating_income": {"kind": "amount", "concepts": ["OperatingIncomeLoss"]},
    "net_income": {"kind": "amount", "concepts": ["NetIncomeLoss", "ProfitLoss"]},
    "eps": {"kind": "per_share", "concepts": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted",
                                             "EarningsPerShareBasic"]},
    "capex": {"kind": "amount", "concepts": ["PaymentsToAcquirePropertyPlantAndEquipment",
                                            "PaymentsToAcquireProductiveAssets"]},
    "operating_cash_flow": {"kind": "amount", "concepts": ["NetCashProvidedByUsedInOperatingActivities"]},
    "net_interest_income": {"kind": "amount", "concepts": ["InterestIncomeExpenseNet",
                                                          "InterestIncomeExpenseAfterProvisionForLoanLoss"]},
    "noninterest_expense": {"kind": "amount", "concepts": ["NoninterestExpense"]},
}

Q_DAYS = (80, 100)
FY_DAYS = (350, 380)
YTD_DAYS = (80, 380)


@dataclass
class ActualRow:
    metric: str
    concept: str
    period_start: str
    period_end: str
    value: float
    unit: str
    accession: str
    form: str
    filed_at: str
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    is_first_reported: bool = False
    is_derived: bool = False
    derived_from: list[tuple] = field(default_factory=list)   # keys of component rows (resolved to ids on insert)

    @property
    def key(self) -> tuple:
        return (self.metric, self.concept, self.period_start, self.period_end, self.accession)


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _days(start: str, end: str) -> int:
    return (_d(end) - _d(start)).days


def infer_fiscal_year_end(facts: dict) -> str | None:
    """MMDD of the most common fiscal-year end among annual revenue/net-income facts."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    ends = Counter()
    for c in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss"):
        for f in gaap.get(c, {}).get("units", {}).get("USD", []):
            if "start" in f and FY_DAYS[0] <= _days(f["start"], f["end"]) <= FY_DAYS[1]:
                ends[f["end"][5:7] + f["end"][8:10]] += 1
    return ends.most_common(1)[0][0] if ends else None


def fiscal_label(period_end: str, duration: int, fye: str | None) -> tuple[int | None, str | None]:
    """(fiscal_year, 'Q1'..'Q4' | 'FY') for a period, given fiscal year end 'MMDD' (52/53-week years tolerated)."""
    if not fye:
        return None, None
    end = _d(period_end)
    mm, dd = int(fye[:2]), int(fye[2:])
    fy_end = None
    for y in (end.year - 1, end.year, end.year + 1):
        try:
            cand = date(y, mm, min(dd, 28 if mm == 2 else dd))
        except ValueError:
            continue
        if cand >= end - timedelta(days=10):
            fy_end = cand
            break
    if fy_end is None:
        return None, None
    if FY_DAYS[0] <= duration <= FY_DAYS[1]:
        return fy_end.year, "FY"
    q = 4 - round((fy_end - end).days / 91.3)
    return fy_end.year, f"Q{q}" if 1 <= q <= 4 else None


def build(facts: dict, fye: str | None = None, since: str = "2021-01-01",
          metrics: list[str] | None = None) -> list[ActualRow]:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    fye = fye or infer_fiscal_year_end(facts)
    out: list[ActualRow] = []
    offsets: Counter = Counter()
    for metric in metrics or list(METRICS):
        spec = METRICS[metric]
        concepts = spec.get("concepts") or []
        if not concepts:            # ratios (gross_margin ...) are computed by C from components
            continue
        unit = "USD/shares" if spec["kind"] == "per_share" else "USD"
        # (start, end) -> concept chosen by priority, and all reports of it
        chosen: dict[tuple, str] = {}
        reports: dict[tuple, dict[str, dict]] = defaultdict(dict)   # period -> accn -> fact
        for concept in concepts:
            for f in gaap.get(concept, {}).get("units", {}).get(unit, []):
                form = (f.get("form") or "").split("/")[0]
                if "start" not in f or form not in ("10-Q", "10-K") or f["end"] < since:
                    continue
                d = _days(f["start"], f["end"])
                if not (YTD_DAYS[0] <= d <= YTD_DAYS[1]):
                    continue
                p = (f["start"], f["end"])
                if chosen.setdefault(p, concept) != concept:
                    continue
                prev = reports[p].get(f["accn"])
                if prev is None:
                    reports[p][f["accn"]] = {**f, "concept": concept}

        first: dict[tuple, ActualRow] = {}      # every period's first-reported row (incl. YTD, used for derivation)
        for p, by_accn in reports.items():
            d = _days(*p)
            keep = Q_DAYS[0] <= d <= Q_DAYS[1] or FY_DAYS[0] <= d <= FY_DAYS[1]
            ordered = sorted(by_accn.values(), key=lambda f: (f.get("filed", ""), f["accn"]))
            for i, f in enumerate(ordered):
                fy, fp = fiscal_label(p[1], d, fye)
                row = ActualRow(metric, f["concept"], p[0], p[1], float(f["val"]), unit, f["accn"],
                                f.get("form", ""), f.get("filed", ""), fy, fp, is_first_reported=(i == 0))
                if i == 0:
                    first[p] = row
                if keep:
                    out.append(row)

        if spec["kind"] != "per_share":
            out.extend(_derive(first, fye))
        offsets.update(_year_offsets(first, reports, fye))
    shift = offsets.most_common(1)[0][0] if offsets else 0
    if shift:
        for r in out:
            if r.fiscal_year is not None:
                r.fiscal_year += shift
    return out


def _year_offsets(first: dict[tuple, "ActualRow"], reports: dict, fye: str | None) -> Counter:
    """company naming convention: fact fy (from the period's own filing) minus end-year label."""
    c = Counter()
    for p, row in first.items():
        f = reports[p].get(row.accession, {})
        if row.fiscal_year and f.get("fy") and f.get("fp") == row.fiscal_period:
            c[int(f["fy"]) - row.fiscal_year] += 1
    return c


def _derive(first: dict[tuple, ActualRow], fye: str | None) -> list[ActualRow]:
    """Missing quarters from year-to-date differences, then Q4 = FY - (Q1+Q2+Q3)."""
    quarters = {p[1]: r for p, r in first.items() if Q_DAYS[0] <= _days(*p) <= Q_DAYS[1]}
    derived: list[ActualRow] = []

    def has_quarter(end: str) -> bool:
        return any(abs((_d(e) - _d(end)).days) <= 5 for e in quarters)

    def make(start: str, end: str, value: float, src: ActualRow, parts: list[ActualRow]) -> ActualRow:
        fy, fp = fiscal_label(end, _days(start, end), fye)
        r = ActualRow(src.metric, src.concept, start, end, value, src.unit, src.accession, src.form, src.filed_at,
                      fy, fp, is_first_reported=True, is_derived=True, derived_from=[x.key for x in parts])
        quarters[end] = r
        derived.append(r)
        return r

    by_start: dict[str, list[ActualRow]] = defaultdict(list)
    for p, r in first.items():
        by_start[p[0]].append(r)
    for start, rows in by_start.items():
        rows = sorted(rows, key=lambda r: r.period_end)
        for prev, cur in zip(rows, rows[1:]):
            if has_quarter(cur.period_end):
                continue
            if Q_DAYS[0] <= (_d(cur.period_end) - _d(prev.period_end)).days <= Q_DAYS[1]:
                q_start = (_d(prev.period_end) + timedelta(days=1)).isoformat()
                make(q_start, cur.period_end, cur.value - prev.value, cur, [cur, prev])

    for p, fy in first.items():
        if not (FY_DAYS[0] <= _days(*p) <= FY_DAYS[1]) or has_quarter(p[1]):
            continue
        inside = sorted((r for r in quarters.values() if r.period_start >= p[0] and r.period_end <= p[1]),
                        key=lambda r: r.period_end)
        if len(inside) == 3:
            q_start = (_d(inside[-1].period_end) + timedelta(days=1)).isoformat()
            make(q_start, p[1], fy.value - sum(r.value for r in inside), fy, [fy, *inside])
    return derived
