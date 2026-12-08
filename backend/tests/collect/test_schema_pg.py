"""Schema checks against a real PostgreSQL + pgvector (skipped without TEST_DATABASE_URL).

    TEST_DATABASE_URL=postgresql://... python -m pytest backend/tests/test_schema_pg.py -q

The test DB must already have migrations applied (python -m app.migrate).
Every test runs inside a transaction that is rolled back, so the DB stays empty.
Sample values follow NVIDIA FY27 Q1 (revenue guidance $78.0B ±2%, actual $81.615B);
accession numbers are made up for the test.
"""
from __future__ import annotations

import os
import random

import pytest

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL.startswith("postgres"), reason="TEST_DATABASE_URL not set")

CIK = "0009999995"                       # 가짜 CIK: 실데이터가 있는 DB에서도 충돌하지 않게
ACC_GUIDE = "0009999995-26-000001"
ACC_ACTUAL = "0009999995-26-000002"


@pytest.fixture()
def cur():
    import psycopg

    with psycopg.connect(URL) as conn:  # autocommit off: everything rolls back
        with conn.cursor() as c:
            yield c
        conn.rollback()


def seed(cur):
    cur.execute("INSERT INTO company (cik, name, filer_type, fiscal_year_end, service_status, guidance_grade) "
                "VALUES (%s, 'NVIDIA Corp', 'domestic', '0126', 'service', 'A')", (CIK,))
    cur.execute("INSERT INTO ticker (ticker, cik, exchange) VALUES ('TSTN', %s, 'Nasdaq')", (CIK,))
    for acc, d, items in ((ACC_GUIDE, "2026-02-25", ["2.02", "9.01"]), (ACC_ACTUAL, "2026-05-20", ["2.02", "9.01"])):
        cur.execute("INSERT INTO filing (accession, cik, form, items, filed_at, url, is_earnings) "
                    "VALUES (%s, %s, '8-K', %s, %s, 'https://www.sec.gov/x', TRUE)", (acc, CIK, items, d))
    cur.execute("INSERT INTO raw_document (accession, name, doc_role, url, sha256, text) "
                "VALUES (%s, 'q4fy26cfocommentary.htm', 'cfo_commentary', 'https://www.sec.gov/y', %s, "
                "'Outlook ... Revenue is expected to be $78.0 billion, plus or minus 2%%.') RETURNING id",
                (ACC_GUIDE, "a" * 64))
    return cur.fetchone()[0]


def test_ticker_search_view(cur):
    seed(cur)
    cur.execute("SELECT name, service_status, guidance_grade FROM v_ticker_search WHERE ticker = 'TSTN'")
    assert cur.fetchone() == ("NVIDIA Corp", "service", "A")


def test_accession_is_unique_and_checked(cur):
    seed(cur)
    import psycopg

    with pytest.raises(psycopg.errors.UniqueViolation):
        cur.execute("INSERT INTO filing (accession, cik, form, filed_at, url) VALUES (%s, %s, '8-K', '2026-01-01', 'u')",
                    (ACC_GUIDE, CIK))


def test_bad_accession_format_rejected(cur):
    seed(cur)
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation):
        cur.execute("INSERT INTO filing (accession, cik, form, filed_at, url) VALUES ('000104581026000003', %s, '8-K', '2026-01-01', 'u')",
                    (CIK,))


def test_guidance_to_verdict_flow(cur):
    doc_id = seed(cur)
    cur.execute("""INSERT INTO guidance (cik, metric, basis, period_label, period_start, period_end, value_type,
                   value_low, value_high, value_point, unit, quote, source_accession, source_document_id,
                   announced_at, extractor)
                   VALUES (%s, 'revenue', 'gaap', 'Q1 FY2027', '2026-01-26', '2026-04-26', 'plus_minus',
                   76.44e9, 79.56e9, 78.0e9, 'USD', 'Revenue is expected to be $78.0 billion, plus or minus 2%%.',
                   %s, %s, '2026-02-25', 'rule') RETURNING id""", (CIK, ACC_GUIDE, doc_id))
    gid = cur.fetchone()[0]
    cur.execute("""INSERT INTO actual (cik, metric, concept, period_start, period_end, fiscal_year, fiscal_period,
                   value, unit, accession, form, filed_at, is_first_reported)
                   VALUES (%s, 'revenue', 'us-gaap:Revenues', '2026-01-26', '2026-04-26', 2027, 'Q1',
                   81615000000, 'USD', %s, '10-Q', '2026-05-27', TRUE) RETURNING id, duration_days""",
                (CIK, ACC_ACTUAL))
    aid, days = cur.fetchone()
    assert days == 90
    cur.execute("INSERT INTO verdict (guidance_id, actual_id, status, distance_grade, surprise_pct, rule_version) "
                "VALUES (%s, %s, 'above', 4, 2.58, 'v1')", (gid, aid))
    # a re-judgement: old row must be retired before a new current row is allowed
    import psycopg

    with pytest.raises(psycopg.errors.UniqueViolation):
        with cur.connection.transaction():
            cur.execute("INSERT INTO verdict (guidance_id, actual_id, status, rule_version) VALUES (%s, %s, 'above', 'v2')",
                        (gid, aid))
    cur.execute("UPDATE verdict SET is_current = FALSE WHERE guidance_id = %s", (gid,))
    cur.execute("INSERT INTO verdict (guidance_id, actual_id, status, rule_version) VALUES (%s, %s, 'above', 'v2')", (gid, aid))
    cur.execute("SELECT count(*), count(*) FILTER (WHERE is_current) FROM verdict WHERE guidance_id = %s", (gid,))
    assert cur.fetchone() == (2, 1)


def test_actual_dedupes_null_period_start(cur):
    seed(cur)
    import psycopg

    sql = ("INSERT INTO actual (cik, metric, concept, period_start, period_end, value, unit, accession, filed_at) "
           "VALUES (%s, 'cash', 'us-gaap:Cash', NULL, '2026-04-26', 1, 'USD', %s, '2026-05-27')")
    cur.execute(sql, (CIK, ACC_ACTUAL))
    with pytest.raises(psycopg.errors.UniqueViolation):
        cur.execute(sql, (CIK, ACC_ACTUAL))


def test_vector_search_filters_by_company(cur):
    doc_id = seed(cur)
    rnd = random.Random(7)
    vecs = [[rnd.uniform(-1, 1) for _ in range(768)] for _ in range(20)]
    for i, v in enumerate(vecs):
        cur.execute("INSERT INTO document_chunk (document_id, cik, accession, section, chunk_index, char_start, char_end, "
                    "text, embedding, embed_model) VALUES (%s, %s, %s, 'outlook', %s, 0, 10, %s, %s::vector, 'gemini-embedding-001')",
                    (doc_id, CIK, ACC_GUIDE, i, f"chunk {i}", str(v)))
    cur.execute("SELECT chunk_index FROM document_chunk WHERE cik = %s ORDER BY embedding <=> %s::vector LIMIT 3",
                (CIK, str(vecs[5])))
    assert cur.fetchone()[0] == 5


def test_wrong_embedding_dimension_rejected(cur):
    doc_id = seed(cur)
    import psycopg

    with pytest.raises(psycopg.errors.DataException):
        cur.execute("INSERT INTO document_chunk (document_id, cik, accession, chunk_index, char_start, char_end, text, embedding) "
                    "VALUES (%s, %s, %s, 0, 0, 1, 't', %s::vector)", (doc_id, CIK, ACC_GUIDE, str([0.1] * 384)))


def test_job_run_records(cur):
    cur.execute("INSERT INTO job_run (kind, target, trigger) VALUES ('ingest', 'featured', 'schedule') RETURNING id")
    jid = cur.fetchone()[0]
    cur.execute("UPDATE job_run SET status = 'success', n_new_filings = 3, finished_at = now() WHERE id = %s", (jid,))
    cur.execute("SELECT status, n_new_filings FROM job_run WHERE id = %s", (jid,))
    assert cur.fetchone() == ("success", 3)


def test_document_section_bounds_checked(cur):
    """003: A가 넘기는 구간은 시작 < 끝 이어야 하고, 같은 문서·시작 위치는 한 번만."""
    import psycopg

    doc_id = seed(cur)
    cur.execute("INSERT INTO document_section (document_id, section, char_start, char_end) VALUES (%s, 'outlook', 0, 5)",
                (doc_id,))
    with pytest.raises(psycopg.errors.CheckViolation):
        cur.execute("SAVEPOINT s")
        cur.execute("INSERT INTO document_section (document_id, section, char_start, char_end) "
                    "VALUES (%s, 'outlook', 9, 9)", (doc_id,))
    cur.execute("ROLLBACK TO SAVEPOINT s")
