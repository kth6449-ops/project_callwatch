"""C-3 신뢰도·리스크 등급 테스트."""
from datetime import date

from app.engine.score import Item, compute, outcome

D = date(2026, 12, 10)


def _i(metric="revenue", status="within", grade=3, surprise=0.0, progress=None, label="FY2026Q3",
       end=date(2026, 9, 30), q=0):
    return Item(metric, status, grade, surprise, progress, label, end, date(2026, 7, 30), q)


def test_direction_for_cost_metrics():
    assert outcome(_i(status="above", grade=5)) == "hit"                                   # 매출 상회 = 좋음
    assert outcome(_i(metric="operating_expenses", status="below", grade=1)) == "hit"     # 비용 덜 씀 = 좋음
    assert outcome(_i(metric="operating_expenses", status="above", grade=4)) == "near_miss"
    assert outcome(_i(metric="capex", status="above", grade=5)) == "miss"                 # 중립 지표는 범위 안만 적중


def test_reliable_conservative_company_is_low_risk():
    s = compute("c", [_i(status="above", grade=4, surprise=3.0) for _ in range(4)] + [_i()], D)
    assert (s.hit_rate, s.style, s.risk_grade, s.credibility) == (1.0, "conservative", "low", 100.0)


def test_repeated_eps_misses_raise_risk():
    items = [_i(metric="eps", status="below", grade=1, surprise=-12.0) for _ in range(3)] + [_i()]
    s = compute("c", items, D)
    assert s.style == "aggressive" and s.risk_impact == 5 and s.risk_grade in ("medium", "high")
    assert s.credibility < 40


def test_progress_shortfall_counts_toward_likelihood():
    base = [_i() for _ in range(3)]
    ok = compute("c", base + [_i(label="FY2026", status="pending", grade=None, surprise=None, progress=76.0, q=3)], D)
    short = compute("c", base + [_i(label="FY2026", status="pending", grade=None, surprise=None, progress=60.0, q=3)], D)
    assert short.risk_likelihood > ok.risk_likelihood


def test_no_judged_guidance_gives_empty_score():
    s = compute("c", [_i(status="pending", grade=None, surprise=None)], D)
    assert s.n_judged == 0 and s.credibility is None and s.risk_grade is None
