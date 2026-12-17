"""회사 회계연도 달력 (C 엔진).

가이던스의 기간("first quarter of fiscal 2027", "full year")을 actual 테이블과 같은 표기(FY2027Q1, FY2027)와
실제 날짜로 바꾼다. 달력은 그 회사의 actual 행(fiscal_year, fiscal_period, 기간)에서 만들고, 아직 실적이 없는
미래 기간은 마지막 회계연도를 이어 붙여 추정한다. 연도 이름은 actual.fiscal_year와 같다(회사 자체 표기).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta


def _add_year(d: date) -> date:
    try:
        return d.replace(year=d.year + 1)
    except ValueError:  # 2/29
        return d.replace(year=d.year + 1, day=28)


def _month_end(d: date) -> bool:
    return (d + timedelta(days=1)).day == 1


def _next_month_end(d: date, months: int) -> date:
    y, m = d.year, d.month + months
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    first_next = date(y + (m == 12), m % 12 + 1, 1)
    return first_next - timedelta(days=1)


@dataclass
class FiscalCalendar:
    years: dict[int, tuple[date, date]] = field(default_factory=dict)            # FY -> (start, end)
    quarters: dict[tuple[int, int], tuple[date, date]] = field(default_factory=dict)  # (FY, q) -> (start, end)

    @classmethod
    def from_rows(cls, rows: list[tuple[int, str, date, date]], fye: str | None = None) -> "FiscalCalendar":
        """rows: (fiscal_year, fiscal_period, period_start, period_end) — actual 테이블에서.
        fye: company.fiscal_year_end (MMDD). 회계연도 말과 어긋나는 12개월 행(최근 12개월 합계 등)은 버린다."""
        cal = cls()

        def fye_ok(e: date) -> bool:
            if not fye:
                return True
            m, d = int(fye[:2]), int(fye[2:])
            for y in (e.year - 1, e.year, e.year + 1):
                try:
                    if abs((e - date(y, m, min(d, 28 if m == 2 else d))).days) <= 10:
                        return True
                except ValueError:
                    pass
            return False

        for fy, fp, s, e in rows:
            if fy is None or s is None or e is None:
                continue
            days = (e - s).days
            if fp == "FY" and 350 <= days <= 375 and fye_ok(e):
                cal.years.setdefault(fy, (s, e))
            elif fp in ("Q1", "Q2", "Q3", "Q4") and 80 <= days <= 100:
                cal.quarters.setdefault((fy, int(fp[1])), (s, e))
        # 연간 행이 없는 해는 분기 행으로 채운다
        for (fy, q), (s, e) in list(cal.quarters.items()):
            if fy not in cal.years and (fy, 1) in cal.quarters and (fy, 4) in cal.quarters and fye_ok(cal.quarters[(fy, 4)][1]):
                cal.years[fy] = (cal.quarters[(fy, 1)][0], cal.quarters[(fy, 4)][1])
        if cal.years:
            cal._extend(3)
        return cal

    def _extend(self, n: int) -> None:
        for _ in range(n):
            last = max(self.years)
            s, e = self.years[last]
            ns = e + timedelta(days=1)
            ne = _next_month_end(e, 12) if _month_end(e) else e + timedelta(days=364)
            self.years[last + 1] = (ns, ne)

    def year_of(self, d: date) -> int | None:
        for fy, (s, e) in sorted(self.years.items()):
            if s <= d <= e:
                return fy
        return None

    def quarter(self, fy: int, q: int) -> tuple[date, date] | None:
        if (fy, q) in self.quarters:
            return self.quarters[(fy, q)]
        if fy not in self.years:
            return None
        s, e = self.years[fy]
        # 같은 분기의 전년 날짜를 1년(또는 52주) 밀어서 추정, 없으면 연간을 4등분
        prev = self.quarters.get((fy - 1, q))
        if prev and (fy - 1) in self.years:
            shift = s - self.years[fy - 1][0]
            qs, qe = prev[0] + shift, prev[1] + shift
            if _month_end(prev[1]):
                qe = _next_month_end(prev[1], 12)
            return (qs, min(qe, e)) if q < 4 else (qs, e)
        if _month_end(e):
            qs = s if q == 1 else _next_month_end(s, 3 * (q - 1) - 1) + timedelta(days=1)
            return qs, (_next_month_end(s, 3 * q - 1) if q < 4 else e)
        qs = s + timedelta(weeks=13 * (q - 1))
        return qs, (qs + timedelta(weeks=13) - timedelta(days=1) if q < 4 else e)

    def quarter_of(self, d: date) -> tuple[int, int] | None:
        fy = self.year_of(d)
        if fy is None:
            return None
        for q in range(1, 5):
            r = self.quarter(fy, q)
            if r and r[0] <= d <= r[1]:
                return fy, q
        return fy, 4


@dataclass
class Period:
    label: str            # FY2027Q1 / FY2027
    start: date
    end: date
    explicit_year: bool   # 원문에 연도가 있었는가
    assumed: bool         # 원문에 기간 표현이 없어 '진행 중인 분기'로 가정했는가


def resolve(item: dict, cal: FiscalCalendar, announced: date) -> Period | None:
    """추출 항목의 기간을 회계연도 표기와 날짜로 바꾼다. 못 바꾸면 None (적재하지 않음)."""
    pt = item.get("period_type")
    fy_text = item.get("fiscal_year")
    assumed = bool(item.get("timeframe_assumed"))
    if pt == "Q":
        q = item.get("quarter")
        if q and fy_text:
            fy = fy_text
        elif q:
            # 연도 없는 "second quarter": 발표일에 진행 중인 분기이거나 바로 다음 분기일 때만 인정.
            # 그보다 앞선 분기는 방금 발표한 실적 이야기다
            now = cal.quarter_of(announced)
            if not now:
                return None
            fy0, q0 = now
            if q == q0:
                fy = fy0
            elif q == q0 % 4 + 1:
                fy = fy0 + (q0 == 4)
            else:
                return None
        else:
            # "current/next quarter" 또는 기간 표현 없음: 발표일에 진행 중인 분기
            found = cal.quarter_of(announced)
            if not found:
                return None
            fy, q = found
        r = cal.quarter(fy, q)
        if not r:
            return None
        return Period(f"FY{fy}Q{q}", r[0], r[1], bool(fy_text), assumed)
    if pt == "FY":
        fy = fy_text or cal.year_of(announced)
        if fy is None or fy not in cal.years:
            return None
        s, e = cal.years[fy]
        return Period(f"FY{fy}", s, e, bool(fy_text), assumed)
    return None  # 반기(H) 등은 이번 범위에서 제외
