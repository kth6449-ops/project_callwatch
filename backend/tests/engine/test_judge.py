"""C-1 판정 규칙 테스트 (12-10 합의: 범위는 그대로, 한 값은 ±10%, 최초 보고 실적)."""
from datetime import date

from app.engine.judge import Actuals, Guidance, judge

D = date(2026, 12, 10)


def _g(**kw):
    base = dict(id=1, cik="0000000001", metric="revenue", basis="unknown", segment=None, period_label="FY2026Q1",
                period_end=date(2026, 3, 31), value_type="range", low=100.0, high=110.0, point=None, unit="USD",
                announced_at=date(2026, 1, 30), quote="")
    base.update(kw)
    return Guidance(**base)


def _act(extra=()):
    rows = [(1, "revenue", 2026, "Q1", date(2026, 1, 1), date(2026, 3, 31), 112.0),
            (2, "revenue", 2025, "Q1", date(2025, 1, 1), date(2025, 3, 31), 100.0),
            (3, "revenue", 2026, "Q2", date(2026, 4, 1), date(2026, 6, 30), 120.0),
            (4, "gross_profit", 2026, "Q1", date(2026, 1, 1), date(2026, 3, 31), 84.0),
            # 10-Q의 '최근 12개월' 합계가 FY로 잘못 저장된 행: 회계연도 말(12/31)과 맞지 않아 무시돼야 한다
            (5, "revenue", 2026, "FY", date(2025, 4, 1), date(2026, 3, 31), 999.0)]
    return Actuals(list(rows) + list(extra), "1231")


def test_range_above_within_below():
    a = _act()
    assert judge(_g(), a, D).status == "above"                       # 112 > 110
    assert judge(_g(high=115.0), a, D).status == "within"
    v = judge(_g(low=115.0, high=120.0), a, D)
    assert (v.status, v.distance_grade) == ("below", 2)              # 3% 아래 = 근접


def test_point_within_ten_percent():
    a = _act()
    assert judge(_g(value_type="point", low=None, high=None, point=105.0), a, D).status == "within"   # +6.7%
    assert judge(_g(value_type="point", low=None, high=None, point=100.0), a, D).status == "above"    # +12%


def test_growth_and_margin():
    a = _act()
    v = judge(_g(value_type="growth", low=10.0, high=15.0, unit="%"), a, D)    # 112/100-1 = 12%
    assert (v.status, round(v.actual_value, 1)) == ("within", 12.0)
    v = judge(_g(metric="gross_margin", basis="gaap", value_type="range", low=74.0, high=76.0, unit="%"), a, D)
    assert (v.status, round(v.actual_value, 1)) == ("within", 75.0)            # 84/112


def test_reference_and_pending():
    a = _act()
    assert judge(_g(basis="non_gaap", metric="eps"), a, D).status == "reference"
    assert judge(_g(basis="unknown", metric="eps"), a, D).status == "reference"
    assert judge(_g(segment="aws"), a, D).status == "reference"
    assert judge(_g(metric="capex"), a, D).status == "reference"                # 비교할 실적 지표 없음
    v = judge(_g(period_label="FY2026", period_end=date(2026, 12, 31), low=440.0, high=460.0), a, D)
    assert v.status == "pending" and v.progress_pct == round(232 / 450 * 100, 1)   # 1·2분기 누적 / 중간값
