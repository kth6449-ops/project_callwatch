"""G-1 가이던스 규칙 추출·기간 해석 테스트 (12-10 주요 8종목 검토에서 나온 사례)."""
from datetime import date

from app.engine import fiscal
from app.engine.guidance_rules import extract_rules, parse_values, segment_of
from app.engine.load_guidance import Row, plausible, swap_period, to_row


def _cal():
    # 회계연도 = 달력연도. FY2025 실적까지 있고 FY2026은 추정
    rows = [(2025, "FY", date(2025, 1, 1), date(2025, 12, 31))]
    for q, (s, e) in enumerate([((1, 1), (3, 31)), ((4, 1), (6, 30)), ((7, 1), (9, 30)), ((10, 1), (12, 31))], 1):
        rows.append((2025, f"Q{q}", date(2025, *s), date(2025, *e)))
    return fiscal.FiscalCalendar.from_rows(rows, "1231")


def _items(text):
    return {(i["metric"], i["basis"]): i for i in extract_rules(text)}


def test_gaap_non_gaap_respectively_and_plus_minus():
    it = _items("Outlook for the first quarter of fiscal 2027. Revenue is expected to be $78.0 billion, plus or minus 2%. "
                "GAAP and non-GAAP gross margins are expected to be 74.9% and 75.0%, respectively, plus or minus 50 basis points.")
    rev = it[("revenue", "unspecified")]
    assert (rev["low"], rev["high"], rev["pm"]) == (78e9 * 0.98, 78e9 * 1.02, True)
    assert it[("gross_margin", "GAAP")]["mid"] == 74.9 and it[("gross_margin", "non-GAAP")]["mid"] == 75.0


def test_range_without_dollar_on_second_number():
    pv = parse_values("total revenue to be in the range of $53.5-56.5 billion.", "revenue", "")
    assert (pv["low"], pv["high"]) == (53.5e9, 56.5e9)


def test_not_guidance_values():
    assert parse_values("Rufus was used by 300 million+ customers", "revenue", "") is None
    assert not extract_rules("NVIDIA is increasing its quarterly cash dividend from $0.01 per share to $0.25 per share.")
    assert not extract_rules("Raises FY27 revenue guidance by $200M, $300M in CC.")
    its = extract_rules("P&G expects fiscal 2026 diluted net earnings per share growth in the range of 3% to 9% "
                        "versus fiscal 2025 EPS of $6.51.")
    assert [(i["kind"], i["low"], i["high"]) for i in its] == [("growth_yoy", 3.0, 9.0)]


def test_low_mid_high_percent():
    pv = parse_values("operating expense growth is expected to be in the mid-30% range", "operating_expenses", "")
    assert (pv["kind"], pv["low"], pv["high"]) == ("growth_yoy", 34.0, 36.0)


def test_segment_only_for_clear_cues():
    assert segment_of("• Raises full year FY26 revenue guidance to $41.1 billion") is None
    assert segment_of("• Initiates subscription & support revenue growth guidance of 8.5%") == "subscription & support"


def test_period_resolution():
    cal = _cal()
    assert cal.years[2026] == (date(2026, 1, 1), date(2026, 12, 31))          # 마지막 해를 이어 붙여 추정
    p = fiscal.resolve({"period_type": "Q", "quarter": 2}, cal, date(2026, 4, 29))  # 연도 없는 '진행 중' 분기
    assert p.label == "FY2026Q2"
    assert fiscal.resolve({"period_type": "Q", "quarter": 1}, cal, date(2026, 4, 29)) is None  # 방금 끝난 분기 = 실적
    assert fiscal.resolve({"period_type": "FY", "fiscal_year": 2026}, cal, date(2026, 2, 1)).label == "FY2026"


def test_twelve_month_rows_off_fiscal_year_end_are_ignored():
    rows = [(2027, "FY", date(2026, 4, 1), date(2027, 3, 31)), (2025, "FY", date(2025, 1, 1), date(2025, 12, 31))]
    cal = fiscal.FiscalCalendar.from_rows(rows, "1231")
    assert 2025 in cal.years and cal.years.get(2027) == (date(2027, 1, 1), date(2027, 12, 31))


def test_to_row_and_period_swap_by_scale():
    cal = _cal()
    it = {"metric": "revenue", "basis": "unspecified", "kind": "level", "low": 12.14e9, "high": 12.29e9,
          "mid": 12.215e9, "unit": "USD", "pm": False, "period_type": "FY", "fiscal_year": 2026,
          "quarter": None, "timeframe_assumed": False, "quote": "Revenue / $12.14 - $12.29 billion"}
    row, why = to_row(it, "0000000001", "0000000001-26-000001", 1, date(2026, 10, 29), cal, segment_of)
    assert row.period_label == "FY2026" and row.value_type == "range"
    scale = {("revenue", True): 41.5e9, ("revenue", False): 11.6e9}
    assert not plausible(row, scale)
    fixed = swap_period(row, cal, scale)
    assert fixed.period_label == "FY2026Q4" and fixed.confidence == 0.6
