"""종목·포트폴리오 API 테스트 (D).

    cd backend
    python -m pytest tests/api                                        # DB 없이 도는 테스트만
    TEST_DATABASE_URL=postgresql://... python -m pytest tests/api     # 마이그레이션이 적용된 테스트 DB 포함

DB 테스트는 한 트랜잭션 안에서 가짜 회사(CIK 000999999x, 티커 ZZT*)를 넣고 끝나면 되돌린다.
값은 출력 데이터 명세 v1.1의 예시를 따랐다: NVDA FY2027Q3 매출 $108.0B ±2% → 실적 $115.844B(+7.26%, 상회),
CRM FY2027 매출 상향 이력, HD FY2026(판정 0건 → 판정 대기), AAPL(제한 서비스).
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import date

import pytest

from app.api.routes import companies as co

URL = os.environ.get("TEST_DATABASE_URL", "")
needs_db = pytest.mark.skipif(not URL.startswith("postgres"), reason="TEST_DATABASE_URL not set")


# ------------------------------------------------------------------ DB 없이
def row(id, announced, low, high, point=None, status="pending", **kw):
    base = {"id": id, "metric": "revenue", "basis": "gaap", "segment": None, "period_label": "FY2027",
            "period_start": date(2026, 2, 1), "period_end": date(2027, 1, 31), "value_type": "range",
            "value_low": low, "value_high": high, "value_point": point, "unit": "USD", "quote": "q",
            "announced_at": announced, "source_accession": "a", "source_chunk_id": None, "source_url": None,
            "status": status, "surprise_pct": None, "distance_grade": None, "progress_pct": None,
            "evidence_chunk_ids": [], "judged_at": None, "rule_version": "v1",
            "actual_value": None, "actual_form": None, "actual_filed_at": None}
    return base | kw


def test_reaffirmed_and_raised_rows_become_one_group_with_history():
    rows = [row(3, date(2026, 8, 26), 46.1e9, 46.4e9), row(1, date(2026, 2, 25), 45.8e9, 46.2e9),
            row(2, date(2026, 5, 27), 45.9e9, 46.2e9),
            row(4, date(2026, 8, 26), 12, 12, metric="operating_margin", unit="%")]
    groups = co.group_guidance(rows)
    assert len(groups) == 2
    g = next(x for x in groups if x["metric"] == "revenue")
    assert g["guidance_id"] == 3 and (g["value_low"], g["value_high"]) == (46.1e9, 46.4e9)   # 가장 최근 발표값
    assert [h["change"] for h in g["history"]] == ["first", "up", "up"]
    assert g["metric_label"] == "매출" and g["direction"] == 1


def test_amount_and_growth_guidance_for_same_period_stay_separate():
    rows = [row(1, date(2026, 2, 25), 45.8e9, 46.2e9), row(2, date(2026, 5, 27), 45.9e9, 46.2e9),
            row(3, date(2026, 2, 25), 9, 10, value_type="growth", unit="%"),
            row(4, date(2026, 5, 27), 9, 10, value_type="growth", unit="%")]
    groups = co.group_guidance(rows)
    assert sorted((g["metric_label"], g["unit"], [h["change"] for h in g["history"]]) for g in groups) == [
        ("매출", "USD", ["first", "up"]), ("매출 성장률", "%", ["first", "maintain"])]


def test_change_labels():
    a = row(1, date(2026, 2, 24), 2.5, 4.5)
    assert co._change(a, row(2, date(2026, 5, 19), 2.5, 4.5)) == "maintain"
    assert co._change(a, row(2, date(2026, 5, 19), 2.0, 4.0)) == "down"
    assert co._change(a, row(2, date(2026, 5, 19), 3.0, 4.0)) == "changed"      # 가운데 값은 같고 범위만 좁아짐


def test_actual_value_in_guidance_units():
    usd = row(1, date(2026, 8, 26), 105.84e9, 110.16e9, 108e9, status="above", value_type="plus_minus",
              surprise_pct=7.26, actual_value=115.844e9)
    assert co._actual_value(usd) == 115.844e9
    growth = row(2, date(2026, 2, 24), 2.5, 4.5, status="below", value_type="growth", unit="%",
                 surprise_pct=-1.2, actual_value=159e9)      # actual 행은 매출 금액이라 그대로 쓰면 안 된다
    assert co._actual_value(growth) == pytest.approx(2.3)
    margin = row(3, date(2026, 2, 24), 40, 42, status="above", unit="%", surprise_pct=5.0, actual_value=None)
    assert co._actual_value(margin) == pytest.approx(43.05)
    assert co._actual_value(row(4, date(2026, 2, 24), 1, 2)) is None            # 대기


def test_pending_reason_follows_spec_wording():
    rows = [row(1, date(2026, 2, 24), 2.5, 4.5, metric="revenue", value_type="growth", unit="%", period_label="FY2026"),
            row(2, date(2026, 5, 19), 2.5, 4.5, metric="revenue", value_type="growth", unit="%", period_label="FY2026"),
            row(3, date(2026, 2, 24), 12, 13, metric="operating_margin", basis="unknown", unit="%",
                period_label="FY2026", status="reference"),
            row(4, date(2026, 2, 24), 13, 14, metric="operating_margin", basis="non_gaap", unit="%",
                period_label="FY2026", status="reference")]
    reason, counts = co.pending_reason(co.group_guidance(rows))
    assert counts == {"guidance": 3, "pending": 1, "reference": 2, "judged": 0}
    assert reason == ("판정 대기 — 판정 가능한 가이던스가 아직 없습니다. 가이던스 3건 중 1건은 실적 발표 대기"
                      "(FY2026 매출 성장률, 2027-01-31 종료 후 발표), 2건은 판정 제외 지표(영업이익률, 비GAAP 영업이익률)입니다.")
    assert co.pending_reason([])[0].startswith("판정 대기 — 적재된 가이던스가 아직 없습니다")


def test_risk_block_states():
    svc = {"service_status": "service", "service_reason": "r", "is_featured": True}
    score = {"as_of": date(2026, 12, 10), "credibility": 97.7, "hit_rate": 0.952, "n_judged": 21, "style": "accurate",
             "risk_likelihood": 1, "risk_impact": 1, "risk_grade": "low"}
    assert co.risk_block(svc, score, list)["risk_status"] == "graded"
    p = co.risk_block(svc, score | {"n_judged": 0, "risk_grade": None}, list)
    assert p["risk_status"] == "pending" and p["risk_grade"] is None and p["risk_reason"]
    assert co.risk_block(svc, None, list)["risk_status"] == "pending"
    nf = co.risk_block(svc | {"is_featured": False}, None, list)
    assert nf["risk_status"] == "not_covered" and nf["risk_reason"] == co.NOT_FEATURED_REASON
    lim = co.risk_block({"service_status": "limited", "service_reason": "숫자 가이던스 없음", "is_featured": False}, None, list)
    assert lim["risk_status"] == "not_covered" and lim["risk_reason"] == "숫자 가이던스 없음"


# ------------------------------------------------------------------ DB (롤백)
C_NV, C_HD, C_LIM, C_SVC, C_CRM = "0009999991", "0009999992", "0009999993", "0009999994", "0009999996"


def seed(cur):
    for cik, name, status, reason, feat, tk in (
            (C_NV, "Zztest Nvidia Corp", "service", "8-K 실적 발표에 숫자 가이던스 있음", True, "ZZTN"),
            (C_HD, "Zztest Home Depot", "service", "8-K 실적 발표에 숫자 가이던스 있음", True, "ZZTH"),
            (C_CRM, "Zztest Salesforce", "service", "8-K 실적 발표에 숫자 가이던스 있음", True, "ZZTC"),
            (C_LIM, "Zztest Apple Inc.", "limited", "8-K 실적 발표에 숫자 가이던스 없음", False, "ZZTL"),
            (C_SVC, "Other Zztest Service Co", "service", "8-K 실적 발표에 숫자 가이던스 있음", False, "ZZTS")):
        cur.execute("insert into company (cik, name, service_status, service_reason, guidance_grade, is_featured) "
                    "values (%s,%s,%s,%s,'A',%s)", (cik, name, status, reason, feat))
        cur.execute("insert into ticker (ticker, cik, exchange) values (%s,%s,'Nasdaq')", (tk, cik))

    def filing(cik, n, d):
        acc = f"{cik}-26-{n:06d}"
        cur.execute("insert into filing (accession, cik, form, filed_at, url, is_earnings) "
                    "values (%s,%s,'8-K',%s,%s,true)", (acc, cik, d, f"https://www.sec.gov/{acc}"))
        return acc

    def guide(cik, acc, d, metric, basis, label, ps, pe, vtype, lo, hi, pt, unit):
        cur.execute("""insert into guidance (cik, metric, basis, period_label, period_start, period_end, value_type,
                       value_low, value_high, value_point, unit, quote, source_accession, announced_at, extractor)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'quote',%s,%s,'rule:v1') returning id""",
                    (cik, metric, basis, label, ps, pe, vtype, lo, hi, pt, unit, acc, d))
        return cur.fetchone()[0]

    def verdict(gid, status, aid=None, grade=None, sur=None, prog=None):
        cur.execute("insert into verdict (guidance_id, actual_id, status, distance_grade, surprise_pct, progress_pct, "
                    "rule_version) values (%s,%s,%s,%s,%s,%s,'v1')", (gid, aid, status, grade, sur, prog))

    # NVDA형: 판정된 분기 매출 + 대기 + 참고
    a1, a2 = filing(C_NV, 1, "2026-08-26"), filing(C_NV, 2, "2026-11-17")
    cur.execute("""insert into actual (cik, metric, concept, period_start, period_end, fiscal_year, fiscal_period, value,
                   unit, accession, form, filed_at, is_first_reported)
                   values (%s,'revenue','Revenues','2026-07-27','2026-10-25',2027,'Q3',115844000000,'USD',%s,'10-Q',
                   '2026-12-09',true) returning id""", (C_NV, a2))
    aid = cur.fetchone()[0]
    for i, (ps, pe, fp, val) in enumerate((("2026-04-27", "2026-07-26", "Q2", 101e9), ("2026-01-26", "2026-04-26", "Q1", 88e9))):
        cur.execute("""insert into actual (cik, metric, concept, period_start, period_end, fiscal_year, fiscal_period,
                       value, unit, accession, form, filed_at, is_first_reported)
                       values (%s,'revenue','Revenues',%s,%s,2027,%s,%s,'USD',%s,'10-Q','2026-08-27',true)""",
                    (C_NV, ps, pe, fp, val, a1))
    # 10-Q의 '최근 12개월' 합계가 FY로 저장된 행(R-023): 분기 추이에 들어가면 안 된다
    cur.execute("""insert into actual (cik, metric, concept, period_start, period_end, fiscal_year, fiscal_period, value,
                   unit, accession, form, filed_at, is_first_reported)
                   values (%s,'revenue','Revenues','2025-10-27','2026-10-25',2027,'FY',380e9,'USD',%s,'10-Q',
                   '2026-12-09',true)""", (C_NV, a2))
    g = guide(C_NV, a1, "2026-08-26", "revenue", "unknown", "FY2027Q3", "2026-07-27", "2026-10-25", "plus_minus",
              105.84e9, 110.16e9, 108e9, "USD")
    verdict(g, "above", aid, 5, 7.26)
    g = guide(C_NV, a2, "2026-11-17", "revenue", "unknown", "FY2027Q4", "2026-10-26", "2027-01-24", "plus_minus",
              126.1e9, 133.9e9, 130e9, "USD")
    verdict(g, "pending")
    g = guide(C_NV, a1, "2026-08-26", "gross_margin", "non_gaap", "FY2027Q3", "2026-07-27", "2026-10-25", "plus_minus",
              73, 74, 73.5, "%")
    verdict(g, "reference")
    cur.execute("insert into score (cik, as_of, credibility, hit_rate, n_judged, style, risk_likelihood, risk_impact, "
                "risk_grade, rule_version) values (%s,'2026-12-10',97.7,0.952,21,'accurate',1,1,'low','v1')", (C_NV,))
    cur.execute("insert into score (cik, as_of, credibility, hit_rate, n_judged, style, risk_likelihood, risk_impact, "
                "risk_grade, rule_version) values (%s,'2026-12-01',50,0.5,2,null,3,3,'medium','v1')", (C_NV,))   # 예전 행
    # HD형: 같은 가이던스를 세 번 발표, 판정 0건
    for n, d in ((1, "2026-02-24"), (2, "2026-05-19"), (3, "2026-08-18")):
        acc = filing(C_HD, n, d)
        verdict(guide(C_HD, acc, d, "revenue", "unknown", "FY2026", "2026-02-02", "2027-01-31", "growth", 2.5, 4.5,
                      None, "%"), "pending")
        verdict(guide(C_HD, acc, d, "operating_margin", "unknown", "FY2026", "2026-02-02", "2027-01-31", "point",
                      None, None, 12.6, "%"), "reference")
        verdict(guide(C_HD, acc, d, "operating_margin", "non_gaap", "FY2026", "2026-02-02", "2027-01-31", "point",
                      None, None, 13.0, "%"), "reference")
    cur.execute("insert into score (cik, as_of, n_judged, rule_version) values (%s,'2026-12-10',0,'v1')", (C_HD,))
    # CRM형: 상향 이력
    for n, d, lo, hi in ((1, "2026-02-25", 45.8e9, 46.2e9), (2, "2026-05-27", 45.9e9, 46.2e9), (3, "2026-08-26", 46.1e9, 46.4e9)):
        verdict(guide(C_CRM, filing(C_CRM, n, d), d, "revenue", "gaap", "FY2027", "2026-02-01", "2027-01-31", "range",
                      lo, hi, None, "USD"), "pending", prog=74.5 if n == 3 else None)
    cur.execute("insert into score (cik, as_of, credibility, hit_rate, n_judged, style, risk_likelihood, risk_impact, "
                "risk_grade, rule_version) values (%s,'2026-12-10',58.3,0.25,4,'aggressive',3,4,'medium','v1')", (C_CRM,))


@pytest.fixture()
def cur():
    import psycopg

    with psycopg.connect(URL) as conn:      # autocommit off: 끝나면 모두 되돌린다
        with conn.cursor() as c:
            seed(c)
            yield c
        conn.rollback()


@pytest.fixture()
def client(cur, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api.main import app

    class NoCommit:         # 경로가 commit해도 테스트 트랜잭션은 끝나지 않게 한다
        cursor = cur.connection.cursor

        def commit(self):
            pass

    @contextmanager
    def shared(*args, **kwargs):    # 경로가 같은 트랜잭션(되돌릴 연결)을 쓰게 한다
        yield NoCommit()

    monkeypatch.setattr(co, "connect", shared)
    return TestClient(app)


@needs_db
def test_search_matches_ticker_and_name_and_orders_featured_first(cur):
    got = [r["ticker"] for r in co.search_tickers(cur, "zzt", 10)]
    assert set(got) == {"ZZTN", "ZZTH", "ZZTC", "ZZTL", "ZZTS"}
    assert got.index("ZZTL") > got.index("ZZTN") and got.index("ZZTS") > got.index("ZZTC")
    assert co.search_tickers(cur, "zztl", 10)[0]["service_status"] == "limited"
    assert [r["ticker"] for r in co.search_tickers(cur, "zztest ap", 10)] == ["ZZTL"]        # 회사명 앞부분
    assert "ZZTS" in [r["ticker"] for r in co.search_tickers(cur, "zztest ser", 10)]         # 회사명 속 단어
    assert co.search_tickers(cur, "zz%", 10) == [] and co.search_tickers(cur, "qqqzz", 10) == []


@needs_db
def test_company_report_route(client):
    r = client.get("/companies/zztn")
    assert r.status_code == 200
    body = r.json()
    assert body["company"]["ticker"] == "ZZTN" and body["company"]["is_featured"] is True
    assert body["risk"] | {"counts": None} == body["risk"] and body["risk"]["risk_status"] == "graded"
    assert (body["risk"]["credibility"], body["risk"]["risk_grade"], body["risk"]["as_of"]) == (97.7, "low", "2026-12-10")
    by = {(g["metric"], g["period_label"]): g for g in body["guidance"]}
    q3 = by[("revenue", "FY2027Q3")]
    assert q3["verdict"]["status"] == "above" and q3["verdict"]["surprise_pct"] == 7.26
    assert q3["verdict"]["actual_value"] == 115844000000 and q3["verdict"]["actual_form"] == "10-Q"
    assert q3["source_url"].startswith("https://www.sec.gov/") and q3["history"][0]["change"] == "first"
    assert by[("revenue", "FY2027Q4")]["verdict"]["status"] == "pending"
    assert by[("gross_margin", "FY2027Q3")]["verdict"]["status"] == "reference"
    assert client.get("/companies/nosuch").status_code == 404


@needs_db
def test_pending_company_has_reason_and_grouped_history(client):
    body = client.get("/companies/ZZTH").json()
    assert len(body["guidance"]) == 3                       # 9행 → 3묶음
    assert all([h["change"] for h in g["history"]] == ["first", "maintain", "maintain"] for g in body["guidance"])
    risk = body["risk"]
    assert risk["risk_status"] == "pending" and risk["risk_grade"] is None
    assert risk["counts"] == {"guidance": 3, "pending": 1, "reference": 2, "judged": 0}
    assert "FY2026 매출 성장률, 2027-01-31 종료 후 발표" in risk["risk_reason"] and "비GAAP 영업이익률" in risk["risk_reason"]
    crm = client.get("/companies/ZZTC").json()["guidance"][0]
    assert [h["change"] for h in crm["history"]] == ["first", "up", "up"]
    assert crm["value_low"] == 46.1e9 and crm["verdict"]["progress_pct"] == 74.5


@needs_db
def test_not_covered_companies_return_reason_without_guidance(client):
    lim = client.get("/companies/ZZTL").json()
    assert lim["guidance"] == [] and lim["risk"]["risk_status"] == "not_covered"
    assert lim["risk"]["risk_reason"] == "8-K 실적 발표에 숫자 가이던스 없음"
    svc = client.get("/companies/ZZTS").json()
    assert svc["risk"]["risk_status"] == "not_covered" and svc["risk"]["risk_reason"] == co.NOT_FEATURED_REASON


@needs_db
def test_portfolio_route(client):
    r = client.post("/portfolio", json={"tickers": ["zztn", "ZZTC", "ZZTH", "ZZTL", "ZZTS", "QQQZZ", "ZZTN"]})
    assert r.status_code == 200
    body = r.json()
    assert [h["ticker"] for h in body["holdings"]] == ["ZZTN", "ZZTC", "ZZTH", "ZZTL", "ZZTS", "QQQZZ"]   # 중복 제거, 순서 유지
    assert body["summary"] == {"high": 0, "medium": 1, "low": 1, "pending": 1, "not_covered": 3}
    assert body["as_of"] == "2026-12-10"
    missing = body["holdings"][-1]
    assert missing["found"] is False and missing["company"] is None and "목록에 없는" in missing["risk"]["risk_reason"]
    assert client.post("/portfolio", json={"tickers": []}).status_code == 422
    assert client.post("/portfolio", json={"tickers": ["A"] * 21}).status_code == 422


@needs_db
def test_actuals_route_returns_quarters_only_oldest_first(client):
    body = client.get("/companies/ZZTN/actuals?metric=revenue&n=8").json()
    assert [p["fiscal_period"] for p in body["points"]] == ["Q1", "Q2", "Q3"]      # 12개월 합계(FY) 행은 빠진다
    assert body["points"][-1]["value"] == 115844000000 and body["unit"] == "USD" and body["metric_label"] == "매출"
    assert client.get("/companies/ZZTN/actuals?metric=eps").json()["points"] == []
    assert client.get("/companies/NOSUCH/actuals").status_code == 404


@needs_db
def test_tickers_and_status_routes(client):
    assert client.get("/tickers?q=z").status_code == 422
    assert len(client.get("/tickers?q=zzt&limit=2").json()["results"]) == 2
    s = client.get("/status").json()
    assert s["status"] == "ok" and s["as_of"] >= "2026-12-10"


@needs_db
def test_each_user_has_a_separate_stored_portfolio(client):
    assert [u["id"] for u in client.get("/users").json()] == ["user1", "user2", "user3"]
    assert client.get("/users/user1/portfolio").json()["holdings"] == []
    r = client.put("/users/user1/portfolio", json={"tickers": ["zzth", "ZZTN", "QQQZZ", "zzth"]})
    assert r.status_code == 200
    assert [h["ticker"] for h in r.json()["holdings"]] == ["ZZTH", "ZZTN"]      # 담은 순서, 중복·없는 티커 제외
    assert r.json()["summary"] == {"high": 0, "medium": 0, "low": 1, "pending": 1, "not_covered": 0}
    client.put("/users/user2/portfolio", json={"tickers": ["ZZTL"]})
    assert [h["ticker"] for h in client.get("/users/user1/portfolio").json()["holdings"]] == ["ZZTH", "ZZTN"]
    assert [h["ticker"] for h in client.get("/users/user2/portfolio").json()["holdings"]] == ["ZZTL"]
    assert client.get("/users/user3/portfolio").json()["holdings"] == []
    client.put("/users/user1/portfolio", json={"tickers": ["ZZTN", "ZZTC", "ZZTH"]})                # 순서 바꿔 다시 저장
    assert [h["ticker"] for h in client.get("/users/user1/portfolio").json()["holdings"]] == ["ZZTN", "ZZTC", "ZZTH"]
    assert client.put("/users/user1/portfolio", json={"tickers": []}).json()["holdings"] == []
    assert [h["ticker"] for h in client.get("/users/user2/portfolio").json()["holdings"]] == ["ZZTL"]


@needs_db
def test_user_portfolio_rejects_unknown_user_and_bad_input(client):
    assert client.get("/users/user4/portfolio").status_code == 404
    assert client.put("/users/admin/portfolio", json={"tickers": ["ZZTN"]}).status_code == 404
    assert client.put("/users/user1/portfolio", json={"tickers": ["ZZTN; drop table"]}).status_code == 422
    assert client.put("/users/user1/portfolio", json={"tickers": ["A"] * 21}).status_code == 422
    assert client.get("/users/user1/portfolio").json()["holdings"] == []        # 거절된 요청은 아무것도 저장하지 않는다


@needs_db
def test_browse_all_tickers_alphabetically_in_pages(client):
    first = client.get("/tickers/all?start=zzt&limit=2").json()
    assert [r["ticker"] for r in first["results"]] == ["ZZTC", "ZZTH"] and first["next"] == "ZZTH"
    second = client.get(f"/tickers/all?start=zzt&after={first['next']}&limit=2").json()
    assert [r["ticker"] for r in second["results"]] == ["ZZTL", "ZZTN"] and second["next"] == "ZZTN"
    last = client.get("/tickers/all?start=zzt&after=ZZTN&limit=2").json()
    assert [r["ticker"] for r in last["results"]] == ["ZZTS"] and last["next"] is None
    everything = client.get("/tickers/all?limit=200").json()["results"]
    tickers = [r["ticker"].upper() for r in everything]
    assert tickers == sorted(tickers) and "service_status" in everything[0]
    assert client.get("/tickers/all?limit=500").status_code == 422
