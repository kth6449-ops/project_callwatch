"""A 수집: 텍스트 변환, 구간, 가이던스 등급, XBRL 실적, 종목 목록, DB 적재.

The pipeline test runs offline from a temporary SEC cache (same layout as the real one) and,
like the other PostgreSQL tests, needs TEST_DATABASE_URL; it uses a throwaway CIK and deletes
what it wrote.
"""
from __future__ import annotations

import gzip
import json
import os

import pytest

from app.collect import parser as S
from app.collect import xbrl as A
from app.collect.edgar import SecClient
from app.collect.parser import doc_role, exhibit_type, html_to_text
from collect_fixtures import nvda_facts

RELEASE = """<DOCUMENT>
<TYPE>EX-99.1
<SEQUENCE>2
<FILENAME>tstx-ex991.htm
<TEXT>
<html><body>
<p>TESTCO REPORTS THIRD QUARTER RESULTS</p>
<p>Raises Full-Year Guidance</p>
<p>Revenue for the third quarter was $10.2 billion, up 12% from a year ago.</p>
<p>“We delivered another strong quarter and our pipeline has never been better,” said Jane Doe, chief executive officer.</p>
<p>Outlook</p>
<p>For the fourth quarter, the company expects:</p>
<ul><li>Revenue is expected to be $11.0 billion, plus or minus 2%.</li>
<li>Gross margin is expected to be approximately 61%.</li></ul>
<table><tr><td>Full-year EPS</td><td>$4.10 to $4.30</td></tr></table>
<p>Conference Call</p>
<p>The company will host a webcast today at 5 p.m. ET.</p>
<p>Forward-Looking Statements</p>
<p>This release contains forward-looking statements that involve risks and uncertainties.</p>
</body></html>
</TEXT>
</DOCUMENT>"""


# ---------------------------------------------------------------- text
def test_html_to_text_strips_sgml_and_merges_table_rows():
    text = html_to_text(RELEASE)
    assert not text.startswith("<") and "EX-99.1" not in text and "tstx-ex991" not in text
    assert "Full-year EPS | $4.10 to $4.30 |" in text          # value cell glued to its label
    assert exhibit_type(RELEASE) == "EX-99.1"


@pytest.mark.parametrize("name,ex_type,role", [
    ("q3fy27cfocommentary.htm", "EX-99.2", "cfo_commentary"),
    ("earningspresentationfy27.htm", "EX-99.2", "presentation"),
    ("amzn-20260930xex991.htm", "EX-99.1", "press_release"),
    ("hd_exhibit991x11012026.htm", "EX-99.1", "press_release"),
    ("q3fy27pr.htm", "EX-99.1", "press_release"),
    ("exhibit992.htm", "EX-99.2", "other"),
])
def test_doc_role(name, ex_type, role):
    assert doc_role(name, ex_type) == role


# ---------------------------------------------------------------- sections / grade
def test_detect_grades():
    assert S.detect(html_to_text(RELEASE)).grade == "A"
    b = S.detect("Results were strong.\nThe company now expects full-year revenue of $40 billion to $41 billion in fiscal 2027.")
    assert b.grade == "B" and "revenue" in b.metrics
    assert S.detect("Revenue was $10 billion in the quarter, up 5%.").grade == "N"


def test_sections_cover_text_and_label_parts():
    text = html_to_text(RELEASE)
    spans = S.sections(text)
    assert spans[0][0] == 0 and spans[-1][1] == len(text)
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:]))            # contiguous, no overlap
    label = {text[s:e].split("\n")[0]: lab for s, e, lab in spans}
    assert label["Outlook"] == "outlook"
    outlook = next(text[s:e] for s, e, lab in spans if lab == "outlook")
    assert "$11.0 billion" in outlook and "$4.30" in outlook and "webcast" not in outlook
    assert any(lab == "quote" and "said Jane Doe" in text[s:e] for s, e, lab in spans)
    assert any(lab == "other" and "risks and uncertainties" in text[s:e] for s, e, lab in spans)
    # the sub-headline 'Raises Full-Year Guidance' must not open the outlook block
    assert not any(lab == "outlook" and "third quarter was" in text[s:e] for s, e, lab in spans)


# ---------------------------------------------------------------- actuals
def test_actuals_nvda_q4_derived_from_fiscal_year():
    rows = A.build(nvda_facts(), since="2024-01-01")
    rev = {(r.fiscal_year, r.fiscal_period): r for r in rows if r.metric == "revenue" and r.is_first_reported}
    q4 = rev[(2025, "Q4")]
    assert q4.is_derived and q4.value == 130497e6 - 26044e6 - 30040e6 - 35082e6   # 39,331M
    assert rev[(2026, "Q4")].value == 68127e6
    assert rev[(2027, "Q1")].period_end == "2026-04-26"
    assert not any(r.is_derived for r in rows if r.metric == "eps")        # EPS is not additive


def _fact(start, end, val, accn, filed, form="10-Q"):
    return {"start": start, "end": end, "val": val, "accn": accn, "filed": filed, "form": form}


def test_first_reported_kept_and_restatement_stored():
    facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        _fact("2025-01-01", "2025-03-31", 100, "0000000001-25-000001", "2025-05-01"),
        _fact("2025-01-01", "2025-03-31", 104, "0000000001-26-000001", "2026-05-01"),   # restated next year
    ]}}}}}
    rows = A.build(facts, fye="1231", since="2025-01-01", metrics=["revenue"])
    assert len(rows) == 2
    first = [r for r in rows if r.is_first_reported]
    assert len(first) == 1 and first[0].value == 100 and (first[0].fiscal_year, first[0].fiscal_period) == (2025, "Q1")


def test_first_report_under_older_tag_is_kept():
    # 최초 10-Q는 옛 태그(SalesRevenueNet=100), 이듬해 비교 공시는 우선순위가 높은 새 태그(104)
    facts = {"facts": {"us-gaap": {
        "SalesRevenueNet": {"units": {"USD": [
            _fact("2025-01-01", "2025-03-31", 100, "0000000001-25-000001", "2025-05-01")]}},
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
            _fact("2025-01-01", "2025-03-31", 104, "0000000001-26-000001", "2026-05-01")]}},
    }}}
    rows = A.build(facts, fye="1231", since="2025-01-01", metrics=["revenue"])
    first = [r for r in rows if r.is_first_reported]
    assert len(rows) == 2 and len(first) == 1
    assert (first[0].value, first[0].concept) == (100, "SalesRevenueNet")


def test_basic_eps_and_costs_and_expenses_not_used_as_fallback():
    facts = {"facts": {"us-gaap": {
        "EarningsPerShareBasic": {"units": {"USD/shares": [
            _fact("2025-01-01", "2025-03-31", 1.1, "0000000001-25-000001", "2025-05-01")]}},
        "CostsAndExpenses": {"units": {"USD": [
            _fact("2025-01-01", "2025-03-31", 900, "0000000001-25-000001", "2025-05-01")]}},
    }}}
    assert A.build(facts, fye="1231", since="2025-01-01", metrics=["eps", "operating_expenses"]) == []


def test_migrate_refuses_when_applied_file_changed(tmp_path):
    import hashlib

    from app.core import migrate

    (tmp_path / "001_a.sql").write_text("SELECT 1;", encoding="utf-8")
    (tmp_path / "002_b.sql").write_text("SELECT 2;", encoding="utf-8")
    ran: list[str] = []

    class Conn:
        def execute(self, sql, params=None):
            ran.append(sql)
            return self

        def fetchall(self):
            return [("001", hashlib.sha256(b"SELECT 0;").hexdigest())]   # DB에는 다른 내용으로 적용됨

    with pytest.raises(migrate.MigrationMismatch):
        migrate.apply(Conn(), folder=tmp_path, log=lambda *_: None)
    assert "SELECT 2;" not in ran                                       # 다음 파일을 적용하지 않음
    migrate.apply(Conn(), status_only=True, folder=tmp_path, log=lambda *_: None)   # --status는 보여만 준다


def test_cash_flow_quarter_derived_from_year_to_date():
    facts = {"facts": {"us-gaap": {"PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
        _fact("2025-01-01", "2025-03-31", 10, "0000000001-25-000001", "2025-05-01"),
        _fact("2025-01-01", "2025-06-30", 25, "0000000001-25-000002", "2025-08-01"),
        _fact("2025-01-01", "2025-09-30", 45, "0000000001-25-000003", "2025-11-01"),
        _fact("2025-01-01", "2025-12-31", 70, "0000000001-26-000001", "2026-02-01", "10-K"),
    ]}}}}}
    rows = A.build(facts, fye="1231", since="2025-01-01", metrics=["capex"])
    q = {r.fiscal_period: r.value for r in rows if r.fiscal_year == 2025}
    assert q == {"Q1": 10, "Q2": 15, "Q3": 20, "Q4": 25, "FY": 70}


def test_fiscal_year_follows_company_convention():
    """Home Depot calls the year ending 2027-01-31 'fiscal 2026'; the filing's own fy wins."""
    facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {**_fact("2026-08-03", "2026-11-01", 43.4e9, "0000354950-26-000100", "2026-11-25"), "fy": 2026, "fp": "Q3"},
        {**_fact("2025-02-03", "2026-02-01", 165e9, "0000354950-26-000020", "2026-03-20", "10-K"), "fy": 2025, "fp": "FY"},
    ]}}}}}
    rows = {(r.fiscal_year, r.fiscal_period) for r in A.build(facts, fye="0131", since="2025-01-01", metrics=["revenue"])}
    assert rows == {(2026, "Q3"), (2025, "FY")}


@pytest.mark.parametrize("end,days,fye,expected", [
    ("2026-03-31", 90, "1231", (2026, "Q1")),
    ("2025-10-26", 91, "0125", (2026, "Q3")),      # NVIDIA 52/53-week year
    ("2026-01-25", 364, "0125", (2026, "FY")),
    ("2026-09-30", 92, "0630", (2027, "Q1")),      # P&G
    ("2026-10-31", 92, "0131", (2027, "Q3")),      # Walmart: year ending Jan-2027 = fiscal 2027
])
def test_fiscal_label(end, days, fye, expected):
    assert A.fiscal_label(end, days, fye) == expected


# ---------------------------------------------------------------- SEC cache client
def test_sec_client_offline_reads_scan_cache(tmp_path):
    url = "https://data.sec.gov/submissions/CIK0009999999.json"
    sec = SecClient(cache_dir=tmp_path, offline=True)
    assert sec.get(url) is None and sec.stats["misses"] == 1
    with gzip.open(sec._path(url), "wb") as f:
        f.write(b'{"name": "x"}')
    assert sec.get_json(url) == {"name": "x"}
    with pytest.raises(Exception):
        SecClient(user_agent="no email here", cache_dir=tmp_path)


# ---------------------------------------------------------------- pipeline (PostgreSQL)
URL = os.environ.get("TEST_DATABASE_URL", "")
CIK = "0009999997"
ACC = "0009999997-26-000002"
ACC_Q = "0009999997-26-000001"


def _seed_cache(sec: SecClient) -> None:
    def put(url, obj):
        data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        with gzip.open(sec._path(url), "wb") as f:
            f.write(data)

    put("https://www.sec.gov/files/company_tickers_exchange.json",
        {"fields": ["cik", "name", "ticker", "exchange"], "data": [[int(CIK), "TESTCO", "TSTX", "Nasdaq"]]})
    put(f"https://data.sec.gov/submissions/CIK{CIK}.json", {
        "name": "TESTCO INC", "sic": "3674", "fiscalYearEnd": "0125", "tickers": ["TSTX"], "exchanges": ["Nasdaq"],
        "filings": {"recent": {
            "form": ["8-K", "10-Q", "8-K"],
            "filingDate": ["2026-11-18", "2026-11-25", "2026-06-01"],
            "reportDate": ["2026-11-18", "2026-10-25", "2026-06-01"],
            "accessionNumber": [ACC, ACC_Q, "0009999997-26-000000"],
            "primaryDocument": ["tstx-8k.htm", "tstx-10q.htm", "tstx-8k2.htm"],
            "items": ["2.02,9.01", "", "5.07"],
            "acceptanceDateTime": ["2026-11-18T21:20:00.000Z", "2026-11-25T21:00:00.000Z", ""],
        }}})
    base = sec.archive_base(CIK, ACC)
    put(base + "/index.json", {"directory": {"item": [
        {"name": "tstx-8k.htm", "size": "5000"}, {"name": "tstx-ex991.htm", "size": "9000"},
        {"name": "R1.htm", "size": "100"}, {"name": "0009999997-26-000002-index.html", "size": "1"}]}})
    put(base + "/tstx-ex991.htm", RELEASE.encode())
    facts = nvda_facts()
    facts["cik"] = int(CIK)
    put(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json", facts)


@pytest.mark.skipif(not URL.startswith("postgres"), reason="TEST_DATABASE_URL not set")
def test_pipeline_offline_end_to_end(tmp_path):
    import psycopg

    from app.collect import jobs as pipeline

    sec = SecClient(cache_dir=tmp_path, offline=True)
    _seed_cache(sec)
    with psycopg.connect(URL, autocommit=True, prepare_threshold=None) as conn:
        try:
            job, res = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", log=lambda *_: None, periodic=False, other_8k=False)
            r = res[0]
            assert not r.error, r.error
            assert (r.grade, r.earnings_filings, r.documents_new) == ("A", 1, 1)
            assert r.sections >= 1 and r.actual_rows > 0
            with conn.cursor() as cur:
                cur.execute("SELECT name, fiscal_year_end, has_xbrl, guidance_grade, service_status FROM company WHERE cik=%s", (CIK,))
                assert cur.fetchone() == ("TESTCO INC", "0125", True, "A", "service")
                cur.execute("SELECT accession, is_earnings FROM filing WHERE cik=%s ORDER BY 1", (CIK,))
                assert cur.fetchall() == [(ACC_Q, False), (ACC, True)]          # 5.07 8-K skipped
                cur.execute("SELECT name, doc_role FROM raw_document WHERE accession=%s", (ACC,))
                assert cur.fetchall() == [("tstx-ex991.htm", "press_release")]
                cur.execute("""SELECT substr(d.text, s.char_start + 1, s.char_end - s.char_start), d.guidance_grade
                               FROM document_section s JOIN raw_document d ON d.id = s.document_id
                               WHERE d.accession = %s AND s.section = 'outlook'""", (ACC,))
                rows = cur.fetchall()
                assert len(rows) == 1 and "$11.0 billion" in rows[0][0] and rows[0][1] == "A"
                cur.execute("SELECT count(*) FROM document_chunk WHERE cik=%s", (CIK,))
                assert cur.fetchone()[0] == 0          # 문단 분할은 B
                cur.execute("""SELECT value FROM actual WHERE cik=%s AND metric='revenue' AND fiscal_year=2026
                               AND fiscal_period='Q4' AND is_first_reported""", (CIK,))
                assert float(cur.fetchone()[0]) == 68127e6
                cur.execute("SELECT status, n_documents FROM job_run WHERE id=%s", (job,))
                assert cur.fetchone() == ("success", 1)

            # second run: nothing new, nothing duplicated
            job2, res2 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", log=lambda *_: None, periodic=False, other_8k=False)
            assert (res2[0].documents_new, res2[0].documents_unchanged, res2[0].actual_rows) == (0, 1, 0)

            # resume: a company loaded in the last hours is skipped
            _, res3 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", skip_done=True, log=lambda *_: None, periodic=False, other_8k=False)
            assert res3[0].skipped_done

            # light mode on a fresh load: the press release (grade A) is still stored
            with conn.cursor() as cur:
                cur.execute("DELETE FROM company WHERE cik=%s", (CIK,))
            _, res4 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", light=True, log=lambda *_: None, periodic=False, other_8k=False)
            assert res4[0].documents_new == 1 and res4[0].sections == r.sections

            # size guard stops before loading
            _, res5 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", max_db_mb=0.001, log=lambda *_: None, periodic=False, other_8k=False)
            assert res5 == []
        finally:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM company WHERE cik=%s", (CIK,))
                cur.execute("DELETE FROM job_run WHERE target='TSTX'")


# ---------------------------------------------------------------- A5 universe
UNIVERSE = {"fields": ["cik", "name", "ticker", "exchange"], "data": [
    [9999991, "ALPHA CORP", "ALPX", "Nasdaq"],
    [9999991, "ALPHA CORP", "ALPX.B", "Nasdaq"],      # second class -> not primary, '.' -> '-'
    [9999992, "BETA HOLDINGS", "BETQ", "OTC"],
    [9999993, "GAMMA INC", "GMMA", None],
    [9999994, "DELTA CO", "DLTA", "NYSE"],
]}


def test_universe_parse_primary_and_listing():
    from app.collect import tickers as U

    companies, tickers = U.parse(UNIVERSE)
    assert [t[0] for t in tickers] == ["ALPX", "ALPX-B", "BETQ", "GMMA", "DLTA"]
    assert [t[3] for t in tickers] == [True, False, True, True, True]
    assert {c: v["listed"] for c, v in companies.items()} == {
        "0009999991": True, "0009999992": False, "0009999993": False, "0009999994": True}


def test_universe_txse_listed_and_funds_excluded():
    """관문 1(12-10): DDS(TXSE)가 장외로 제외되고 SPY 같은 ETF가 '미조사'로 남던 문제."""
    from app.collect import tickers as U

    companies, _ = U.parse({"fields": ["cik", "name", "ticker", "exchange"], "data": [
        [9999981, "DILLARD'S, INC.", "DDS", "TXSE"],
        [9999982, "SPDR S&P 500 ETF TRUST", "SPY", "NYSE"],
        [9999983, "FEDERAL REALTY INVESTMENT TRUST", "FRT", "NYSE"],
        [9999984, "iShares Gold Trust", "IAU", "NYSE"],
        [9999985, "Gabelli Equity Trust Fund", "GAB", "NYSE"]]})
    assert companies["0009999981"]["listed"] and not companies["0009999981"]["fund"]
    assert [companies[c]["fund"] for c in ("0009999982", "0009999983", "0009999984", "0009999985")] == \
        [True, False, True, True]


def test_seed_file_shipped_with_repo():
    from app.collect import tickers as U

    rows = U.load_seed()
    assert len(rows) == 500 and {r["grade"] for r in rows} == {"A", "B", "N"}


@pytest.mark.skipif(not URL.startswith("postgres"), reason="TEST_DATABASE_URL not set")
def test_universe_run_statuses_and_seed(tmp_path):
    import psycopg

    from app.collect import tickers as U

    sec = SecClient(cache_dir=tmp_path, offline=True)
    with gzip.open(sec._path("https://www.sec.gov/files/company_tickers_exchange.json"), "wb") as f:
        f.write(json.dumps(UNIVERSE).encode())
    seed = tmp_path / "seed.csv"
    seed.write_text("ticker,cik,grade\nDLTA,9999994,N\nALPX,9999991,A\n", encoding="utf-8")
    ciks = ["0009999991", "0009999992", "0009999993", "0009999994"]
    with psycopg.connect(URL, autocommit=True, prepare_threshold=None) as conn:
        try:
            with conn.cursor() as cur:   # ALPHA was already ingested by A3 on a later date: must be kept
                cur.execute("""INSERT INTO company (cik, name, filer_type, guidance_grade, guidance_grade_at,
                               service_status, service_reason) VALUES ('0009999991', 'Alpha Corp.', 'domestic',
                               'B', '2026-11-29', 'service', 'from A3')""")
            job, res = U.run(conn, sec, seed, seed_date="2026-11-26", log=lambda *_: None)
            assert (res.companies, res.tickers, res.listed, res.excluded, res.new_companies, res.graded) == (4, 5, 2, 2, 3, 1)
            with conn.cursor() as cur:
                cur.execute("SELECT cik, name, guidance_grade, service_status, service_reason FROM company "
                            "WHERE cik = ANY(%s) ORDER BY cik", (ciks,))
                rows = cur.fetchall()
                assert rows[0] == ("0009999991", "Alpha Corp.", "B", "service", "from A3")
                assert rows[1][2:4] == (None, "excluded") and rows[2][2:4] == (None, "excluded")
                assert rows[3][2:4] == ("N", "limited")
                cur.execute("""SELECT v.ticker, t.is_primary, v.service_status FROM v_ticker_search v
                               JOIN ticker t USING (ticker) WHERE v.cik = '0009999991' ORDER BY 1""")
                assert cur.fetchall() == [("ALPX", True, "service"), ("ALPX-B", False, "service")]
                cur.execute("SELECT kind, status FROM job_run WHERE id = %s", (job,))
                assert cur.fetchone() == ("universe", "success")
            # rerun: nothing new
            _, res2 = U.run(conn, sec, seed, seed_date="2026-11-26", log=lambda *_: None)
            assert (res2.new_companies, res2.graded) == (0, 0)
        finally:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM company WHERE cik = ANY(%s)", (ciks,))
                cur.execute("DELETE FROM job_run WHERE kind = 'universe' AND target = 'all' AND params->>'seed' = %s", (str(seed),))


# ---------------------------------------------------------------- 기획서 07장 추가 원천
TENQ_BODY = "Demand remained strong across segments. " * 80
TENQ = ("<html><body><p>PART I. FINANCIAL INFORMATION</p><p>Item 1. Financial Statements</p>"
        f"<p>{TENQ_BODY}</p>"
        "<p>Item 2. Management's Discussion and Analysis of Financial Condition and Results of Operations</p>"
        f"<p>{TENQ_BODY} We expect data center revenue to grow.</p>"
        "<p>Item 3. Quantitative and Qualitative Disclosures About Market Risk</p><p>Short.</p>"
        "<p>PART II. OTHER INFORMATION</p><p>Item 2. Unregistered Sales of Equity Securities</p><p>None.</p>"
        "</body></html>")
INVESTOR_DAY = ("<html><body><p>TESTCO INVESTOR DAY</p><p>Long-Term Targets</p>"
                "<p>The company expects fiscal 2029 revenue of $60 billion to $65 billion.</p></body></html>")
ACC_701 = "0009999997-26-000003"
ACC_801 = "0009999997-26-000004"


def test_periodic_sections_10k_picks_body_not_table_of_contents():
    body = "Our strategy is accelerated computing. " * 80
    text = ("Item 1. | Business | 4 |\nItem 7. | Management's Discussion and Analysis | 35 |\n"
            f"ITEM 1. BUSINESS\n{body}\nITEM 1A. RISK FACTORS\n{body}\n"
            f"ITEM 7.\nMANAGEMENT’S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION\n{body}\n"
            f"ITEM 7A. MARKET RISK\n{body}")
    spans = S.periodic_sections(text, "10-K")
    assert spans[0][0] == 0 and spans[-1][1] == len(text)
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:]))
    got = {lab: text[a:b] for a, b, lab in spans if lab != "other"}
    assert got["business"].startswith("ITEM 1. BUSINESS") and "RISK FACTORS" not in got["business"]
    assert got["mdna"].startswith("ITEM 7.") and "MARKET RISK" not in got["mdna"]


def test_periodic_sections_10q_uses_part_one_item_two():
    text = html_to_text(TENQ)
    spans = S.periodic_sections(text, "10-Q")
    mdna = [text[a:b] for a, b, lab in spans if lab == "mdna"]
    assert len(mdna) == 1 and "We expect data center revenue" in mdna[0] and "Unregistered" not in mdna[0]


def test_other_8ks_only_701_801_without_earnings():
    from app.collect.jobs import other_8ks

    rows = [{"form": "8-K", "filingDate": "2026-09-01", "items": "7.01,9.01"},
            {"form": "8-K", "filingDate": "2026-08-01", "items": "2.02,7.01"},
            {"form": "8-K", "filingDate": "2026-07-01", "items": "5.07"},
            {"form": "8-K", "filingDate": "2026-06-01", "items": "8.01"},
            {"form": "8-K", "filingDate": "2024-01-01", "items": "8.01"}]
    assert [r["filingDate"] for r in other_8ks(rows, "2025-01-01", 10)] == ["2026-09-01", "2026-06-01"]


def test_price_parsers():
    from app.collect.prices import parse_stooq, parse_yahoo

    y = json.dumps({"chart": {"result": [{"timestamp": [1764547200, 1764633600],
                    "indicators": {"quote": [{"close": [180.1, None]}], "adjclose": [{"adjclose": [179.9, 181.2]}]}}]}})
    assert parse_yahoo(y.encode()) == [("2025-12-01", 179.9), ("2025-12-02", 181.2)]
    st = b"Date,Open,High,Low,Close,Volume\n2025-12-01,1,2,0.5,179.5,100\n"
    assert parse_stooq(st) == [("2025-12-01", 179.5)]
    assert parse_stooq(b"No data") == []


def _seed_more(sec):
    def put(url, obj):
        data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        with gzip.open(sec._path(url), "wb") as f:
            f.write(data)

    sub = json.loads(gzip.open(sec._path(f"https://data.sec.gov/submissions/CIK{CIK}.json")).read())
    r = sub["filings"]["recent"]
    for acc, items, doc in ((ACC_701, "7.01,9.01", "tstx-8k3.htm"), (ACC_801, "8.01", "tstx-8k4.htm")):
        r["form"].append("8-K"); r["filingDate"].append("2026-09-10"); r["reportDate"].append("2026-09-10")
        r["accessionNumber"].append(acc); r["primaryDocument"].append(doc); r["items"].append(items)
        r["acceptanceDateTime"].append("")
    put(f"https://data.sec.gov/submissions/CIK{CIK}.json", sub)
    put(sec.archive_base(CIK, ACC_Q) + "/tstx-10q.htm", TENQ.encode())
    put(sec.archive_base(CIK, ACC_701) + "/index.json", {"directory": {"item": [{"name": "ex991.htm", "size": "900"}]}})
    put(sec.archive_base(CIK, ACC_701) + "/ex991.htm", INVESTOR_DAY.encode())
    put(sec.archive_base(CIK, ACC_801) + "/index.json", {"directory": {"item": [{"name": "ex991.htm", "size": "900"}]}})
    put(sec.archive_base(CIK, ACC_801) + "/ex991.htm", b"<p>TestCo announces a new board member.</p>")


@pytest.mark.skipif(not URL.startswith("postgres"), reason="TEST_DATABASE_URL not set")
def test_pipeline_periodic_other_8k_backfill_and_prices(tmp_path):
    import psycopg

    from app.collect import jobs as pipeline
    from app.collect import prices

    sec = SecClient(cache_dir=tmp_path, offline=True)
    _seed_cache(sec)
    _seed_more(sec)
    with psycopg.connect(URL, autocommit=True, prepare_threshold=None) as conn:
        try:
            _, res = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", log=lambda *_: None)
            r = res[0]
            assert not r.error, r.error
            assert (r.periodic_docs, r.other_8k_docs) == (1, 1)          # 10-Q 본문 1, 투자자의 날 1 (8.01 공지는 제외)
            with conn.cursor() as cur:
                cur.execute("""SELECT d.doc_role, s.section FROM raw_document d JOIN document_section s ON s.document_id = d.id
                               WHERE d.accession = %s AND s.section = 'mdna'""", (ACC_Q,))
                assert cur.fetchall() == [("primary", "mdna")]
                cur.execute("SELECT accession, is_earnings FROM filing WHERE cik=%s ORDER BY 1", (CIK,))
                assert [a for a, _ in cur.fetchall()] == [ACC_Q, ACC, ACC_701]

                # 구간 채우기: 003 이전 적재분처럼 구간을 지운 뒤 다시 실행하면 원문은 그대로, 구간만 채운다
                cur.execute("DELETE FROM document_section WHERE document_id IN (SELECT id FROM raw_document WHERE accession=%s)", (ACC,))
            _, res2 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", log=lambda *_: None)
            assert res2[0].documents_new == 0 and res2[0].sections > 0
            with conn.cursor() as cur:
                cur.execute("""SELECT count(*) FROM document_section s JOIN raw_document d ON d.id = s.document_id
                               WHERE d.accession = %s AND s.section = 'outlook'""", (ACC,))
                assert cur.fetchone()[0] == 1

            # 이미 저장된 원문의 내용이 달라져도 덮어쓰지 않는다 (B의 청크 위치 보호).
            # 모든 원문이 달라져도 회사 등급·서비스 상태는 내려가지 않는다 (R-019)
            with conn.cursor() as cur:
                cur.execute("SELECT guidance_grade, service_status FROM company WHERE cik=%s", (CIK,))
                grade0 = cur.fetchone()
                cur.execute("SELECT id, text FROM raw_document WHERE accession=%s ORDER BY id LIMIT 1", (ACC,))
                doc_id, text0 = cur.fetchone()
                cur.execute("""UPDATE raw_document SET sha256 = repeat('0', 64)
                               WHERE accession IN (SELECT accession FROM filing WHERE cik=%s)""", (CIK,))
            _, res3 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", log=lambda *_: None)
            assert res3[0].documents_changed >= 1 and res3[0].documents_new == 0
            assert res3[0].grade in ("A", "B")
            with conn.cursor() as cur:
                cur.execute("SELECT text, sha256 FROM raw_document WHERE id=%s", (doc_id,))
                assert cur.fetchone() == (text0, "0" * 64)
                cur.execute("SELECT guidance_grade, service_status FROM company WHERE cik=%s", (CIK,))
                assert cur.fetchone() == grade0 and grade0[0] in ("A", "B")

            # 주가: Yahoo 실패 → Stooq
            def fake(url):
                if "yahoo" in url:
                    return None
                return b"Date,Open,High,Low,Close,Volume\n2026-11-30,1,1,1,101.5,10\n2026-12-01,1,1,1,102.0,10\n"

            conn.execute("INSERT INTO ticker (ticker, cik, is_primary) VALUES ('TSTX', %s, TRUE) ON CONFLICT DO NOTHING", (CIK,))
            pjob, st = prices.run(conn, "all-loaded", fetch=fake, log=lambda *_: None, pause=0)
            with conn.cursor() as cur:
                cur.execute("SELECT date::text, close::float, source FROM price WHERE ticker='TSTX' ORDER BY date")
                assert cur.fetchall() == [("2026-11-30", 101.5, "stooq"), ("2026-12-01", 102.0, "stooq")]
        finally:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM price WHERE source = 'stooq' AND close IN (101.5, 102.0)")
                cur.execute("DELETE FROM company WHERE cik=%s", (CIK,))
                cur.execute("DELETE FROM job_run WHERE target IN ('TSTX', 'all-loaded')")
