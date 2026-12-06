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
            job, res = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", log=lambda *_: None)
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
            job2, res2 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", log=lambda *_: None)
            assert (res2[0].documents_new, res2[0].documents_unchanged, res2[0].actual_rows) == (0, 1, 0)

            # resume: a company loaded in the last hours is skipped
            _, res3 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", skip_done=True, log=lambda *_: None)
            assert res3[0].skipped_done

            # light mode on a fresh load: the press release (grade A) is still stored
            with conn.cursor() as cur:
                cur.execute("DELETE FROM company WHERE cik=%s", (CIK,))
            _, res4 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", light=True, log=lambda *_: None)
            assert res4[0].documents_new == 1 and res4[0].sections == r.sections

            # size guard stops before loading
            _, res5 = pipeline.run(conn, sec, ["TSTX"], since="2026-01-01", max_db_mb=0.001, log=lambda *_: None)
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
