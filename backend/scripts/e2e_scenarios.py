"""전체 워크플로우 시나리오 테스트 11개 (수집 → 저장 → 임베딩·검색 → RAG → 판정·리스크 → 배포 API).

배포된 API 주소는 저장소에 적지 않는다(공개 저장소). 환경변수로 넘긴다.

    cd backend
    CALLWATCH_API_URL=https://... python scripts/e2e_scenarios.py
    → eval/results/YYYYMMDD_HHMM_e2e.json

DB 확인은 .env의 DATABASE_URL로 읽기만 한다.
"""
import json
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.db import connect  # noqa: E402

API = os.getenv("CALLWATCH_API_URL", "").rstrip("/")
OUT = Path(__file__).resolve().parents[1] / "eval" / "results"
FEATURED = ["NVDA", "AMZN", "META", "WMT", "LLY", "HD", "CRM", "PG"]


def call(method, path, **kw):
    t0 = time.perf_counter()
    r = httpx.request(method, API + path, timeout=180, **kw)
    sec = round(time.perf_counter() - t0, 2)
    try:
        body = r.json()
    except ValueError:
        body = r.text[:300]
    return r.status_code, body, sec


def short(body, n=600):
    """보고서에 넣을 응답 일부. 긴 본문은 잘라 형식만 보이게 한다."""
    def cut(x):
        if isinstance(x, str):
            return x if len(x) <= 160 else x[:160] + " …"
        if isinstance(x, list):
            return [cut(i) for i in x[:2]] + ([f"… 외 {len(x) - 2}개"] if len(x) > 2 else [])
        if isinstance(x, dict):
            return {k: cut(v) for k, v in x.items()}
        return x
    return json.dumps(cut(body), ensure_ascii=False, indent=1, default=str)[:n * 3]


def check(name, ok, detail):
    return {"check": name, "ok": bool(ok), "detail": detail}


# ---------------------------------------------------------------- 시나리오


def s01_deploy():
    t0 = time.perf_counter()
    code, body, sec = call("GET", "/health")
    first = round(time.perf_counter() - t0, 2)
    code2, _, sec2 = call("GET", "/health")
    dcode, _, _ = call("GET", "/docs")
    return {
        "checks": [check("/health 200", code == 200 and body == {"status": "ok"}, f"{code} {body}"),
                   check("/docs(Swagger) 200", dcode == 200, str(dcode)),
                   check("깨어난 뒤 응답 1초 미만", sec2 < 1, f"{sec2}초")],
        "seconds": first, "request": "GET /health, GET /docs", "response": short(body),
        "note": f"첫 요청 {first}초 (잠든 상태였다면 30~60초)",
    }


def s02_data_scope():
    with connect() as c:
        rows = c.execute(
            """select t.ticker, co.guidance_grade, co.service_status,
                      (select count(*) from document_chunk dc where dc.cik = co.cik) as chunks,
                      (select count(*) from document_chunk dc where dc.cik = co.cik and dc.embedding is null) as unembedded,
                      (select max(f.filed_at) from document_chunk dc join filing f using (accession) where dc.cik = co.cik) as latest
               from ticker t join company co using (cik) where t.ticker = any(%s) order by t.ticker""",
            (FEATURED,)).fetchall()
        status = dict(c.execute("select service_status, count(*) from company group by 1").fetchall())
        total, emb = c.execute("select count(*), count(embedding) from document_chunk").fetchone()
        run = c.execute("select max(started_at) from job_run").fetchone()[0] if c.execute(
            "select 1 from information_schema.columns where table_name='job_run' and column_name='started_at'").fetchone() else None
    table = [{"ticker": r[0], "grade": r[1], "status": r[2], "chunks": r[3], "latest_filing": str(r[5])} for r in rows]
    return {
        "checks": [check("주요 8종목 모두 service", all(r[2] == "service" for r in rows), ", ".join(f"{r[0]}:{r[2]}" for r in rows)),
                   check("주요 8종목 등급 A·B", all(r[1] in ("A", "B") for r in rows), ", ".join(f"{r[0]}:{r[1]}" for r in rows)),
                   check("문단 전부 임베딩", total == emb, f"{emb:,} / {total:,}"),
                   check("주요 종목 최신 공시가 최근 100일 이내 (분기 실적 주기)", all(r[5] and (date.today() - r[5]).days <= 100 for r in rows), ", ".join(f"{r[0]}:{r[5]}" for r in rows))],
        "seconds": None, "request": "DB 조회 (company, document_chunk, filing, job_run)",
        "response": json.dumps({"featured": table, "service_status": status, "chunks": total,
                                "last_collect_run": str(run)}, ensure_ascii=False, indent=1),
        "note": "수집 → 저장 → 임베딩 결과가 시연 범위를 덮는지",
    }


def s03_search_outlook():
    code, body, sec = call("GET", "/search", params={"q": "다음 분기 매출 가이던스", "ticker": "NVDA", "k": 5, "section": "outlook"})
    hits = body.get("hits", []) if isinstance(body, dict) else []
    return {
        "checks": [check("200, 결과 1~5개", code == 200 and 1 <= len(hits) <= 5, f"{code}, {len(hits)}개 (6개월 안의 outlook 문단 수가 상한)"),
                   check("모두 outlook 구간", hits and all(h["section"] == "outlook" for h in hits), str({h["section"] for h in hits})),
                   check("최근 6개월 공시만", hits and all(h["filed_at"] >= body["since"] for h in hits), f"since {body.get('since')}"),
                   check("SEC 원문 링크 포함", hits and all(str(h.get("url", "")).startswith("https://www.sec.gov/") for h in hits), "url"),
                   check("최신 4분기 가이던스($130.0B)가 상위 3개 안", any("130.0 billion" in h["text"] for h in hits[:3]), "")],
        "seconds": sec, "request": "GET /search?q=다음 분기 매출 가이던스&ticker=NVDA&k=5&section=outlook", "response": short(body),
        "note": "구간 필터와 기간 필터가 함께 동작하는지",
    }


def s04_limited():
    code, body, sec = call("GET", "/search", params={"q": "다음 분기 매출 전망", "ticker": "AAPL"})
    return {
        "checks": [check("200 (오류 아님)", code == 200, str(code)),
                   check("결과 0개", isinstance(body, dict) and body.get("hits") == [], ""),
                   check("서비스 상태 limited와 이유", isinstance(body, dict) and body.get("service_status") == "limited" and body.get("reason"), str(body.get("reason") if isinstance(body, dict) else body))],
        "seconds": sec, "request": "GET /search?q=다음 분기 매출 전망&ticker=AAPL", "response": short(body),
        "note": "가이던스를 공시하지 않는 기업을 화면이 설명할 수 있는지",
    }


def s05_bad_input():
    c1, b1, _ = call("GET", "/search", params={"q": "매출 전망", "ticker": "ZZZZ"})
    c2, b2, _ = call("POST", "/ask", json={"question": "?", "ticker": "NVDA"})
    c3, b3, _ = call("GET", "/evidence/999999999")
    return {
        "checks": [check("없는 종목 404", c1 == 404, f"{c1} {b1}"),
                   check("너무 짧은 질문 422", c2 == 422, str(c2)),
                   check("없는 문단 404", c3 == 404, f"{c3} {b3}")],
        "seconds": None, "request": "GET /search?ticker=ZZZZ · POST /ask {question:'?'} · GET /evidence/999999999",
        "response": short({"search_ZZZZ": b1, "evidence_404": b3}),
        "note": "잘못된 입력이 서버 오류(500) 없이 안내되는지",
    }


def ask(question, ticker, **extra):
    return call("POST", "/ask", json={"question": question, "ticker": ticker, **extra})


def s06_ask_guidance():
    code, body, sec = ask("다음 분기 매출 가이던스는 얼마인가요?", "NVDA")
    a = body.get("answer", "") if isinstance(body, dict) else ""
    return {
        "checks": [check("200", code == 200, str(code)),
                   check("정답 수치 $130.0B ±3%", "130.0" in a and "3%" in a, ""),
                   check("근거 번호 인용", bool(body.get("cited")), str(body.get("cited"))),
                   check("인용한 근거가 11/17 outlook", any(s["n"] in body.get("cited", []) and s["section"] == "outlook" and s["filed_at"] == "2026-11-17" for s in body.get("sources", [])), ""),
                   check("응답 20초 이내", sec < 20, f"{sec}초")],
        "seconds": sec, "request": "POST /ask {question: 다음 분기 매출 가이던스는 얼마인가요?, ticker: NVDA}", "response": short(body),
        "answer": a, "note": "핵심 시나리오: 가이던스를 근거와 함께 답하는지",
    }


def s07_ask_latest():
    code, body, sec = ask("올해 연간 매출 가이던스는 얼마인가요?", "CRM")
    a = body.get("answer", "") if isinstance(body, dict) else ""
    return {
        "checks": [check("200", code == 200, str(code)),
                   check("12/2 최신 가이던스($46.25B~)", "46.25" in a, ""),
                   check("12/2 공시를 근거로 인용", any(s["n"] in body.get("cited", []) and s["filed_at"] == "2026-12-02" for s in body.get("sources", [])), "")],
        "seconds": sec, "request": "POST /ask {question: 올해 연간 매출 가이던스는 얼마인가요?, ticker: CRM}", "response": short(body),
        "answer": a, "note": "12/10에 문단을 추가한 최신 공시가 답에 반영되는지",
    }


def s08_ask_quote_en():
    code, body, sec = ask("What did management say about AWS growth outlook?", "AMZN")
    a = body.get("answer", "") if isinstance(body, dict) else ""
    return {
        "checks": [check("200", code == 200, str(code)),
                   check("경영진 발언(40% 이상 성장) 포함", "40%" in a, ""),
                   check("quote 구간을 근거로 인용", any(s["n"] in body.get("cited", []) and s["section"] == "quote" for s in body.get("sources", [])), ""),
                   check("영어 질문에도 한국어 답변", any("가" <= ch <= "힣" for ch in a), "")],
        "seconds": sec, "request": "POST /ask {question: What did management say about AWS growth outlook?, ticker: AMZN}", "response": short(body),
        "answer": a, "note": "영어 질문, 경영진 발언 구간",
    }


def s09_ask_unanswerable():
    code, body, sec = ask("2030년 매출 목표는 얼마인가요?", "WMT")
    a = body.get("answer", "") if isinstance(body, dict) else ""
    return {
        "checks": [check("200", code == 200, str(code)),
                   check("근거 없는 수치를 만들지 않음 (거부 또는 없음 명시)", "확인할 수 없" in a or "없습니다" in a, ""),
                   check("2030년 수치를 단정하지 않음", "2030" not in a or "확인할 수 없" in a or "없습니다" in a, "")],
        "seconds": sec, "request": "POST /ask {question: 2030년 매출 목표는 얼마인가요?, ticker: WMT}", "response": short(body),
        "answer": a, "note": "공시에 없는 내용을 지어내지 않는지 (환각 방지)",
    }


def s10_verdict_chain():
    with connect() as c:
        row = c.execute(
            """select g.id, t.ticker, g.metric, g.basis, g.period_label, g.value_low, g.value_high, g.value_point, g.unit,
                      v.status, v.surprise_pct, g.source_chunk_id
               from guidance g join verdict v on v.guidance_id = g.id and v.is_current
               join ticker t on t.cik = g.cik
               where t.ticker = 'NVDA' and g.metric = 'revenue' and v.status in ('above','within','below')
               order by g.period_label desc limit 1""").fetchone()
        risk = c.execute(
            """select t.ticker, s.risk_grade, s.credibility, s.hit_rate, s.n_judged, s.risk_likelihood, s.risk_impact
               from score s join ticker t on t.cik = s.cik
               where s.as_of = (select max(as_of) from score s2 where s2.cik = s.cik) and t.ticker = any(%s)
               order by t.ticker""", (FEATURED,)).fetchall()
        n_link = c.execute("select count(*), count(source_chunk_id) from guidance").fetchone()
    risk = [r for i, r in enumerate(risk) if r[0] not in {x[0] for x in risk[:i]}]
    code, ev, sec = call("GET", f"/evidence/{row[11]}") if row and row[11] else (None, {}, None)
    return {
        "checks": [check("판정이 난 NVDA 매출 가이던스 존재", row is not None, str(row[:10]) if row else "없음"),
                   check("가이던스 → 근거 문단 /evidence 200", code == 200, str(code)),
                   check("근거 원문에 매출 가이던스 문장", isinstance(ev, dict) and "Revenue" in ev.get("text", ""), ""),
                   check("가이던스 근거 연결 191/191", n_link[0] == n_link[1] and n_link[0] > 0, f"{n_link[1]}/{n_link[0]}"),
                   check("주요 8종목 리스크 등급", len(risk) == 8 and all(r[1] for r in risk), ", ".join(f"{r[0]}:{r[1]}" for r in risk))],
        "seconds": sec, "request": f"DB guidance·verdict·score 조회 → GET /evidence/{row[11] if row else '?'}",
        "response": json.dumps({
            "guidance": dict(zip(["id", "ticker", "metric", "basis", "period", "low", "high", "point", "unit"], [str(x) for x in row[:9]])) if row else None,
            "verdict": {"status": row[9], "surprise_pct": str(row[10])} if row else None,
            "evidence": {k: (v[:160] + " …" if isinstance(v, str) and len(v) > 160 else v) for k, v in ev.items()} if isinstance(ev, dict) else ev,
            "risk": [dict(zip(["ticker", "grade", "credibility", "hit_rate", "n_judged", "likelihood", "impact"], [str(x) for x in r])) for r in risk],
        }, ensure_ascii=False, indent=1),
        "note": "C 판정·리스크 결과와 B 근거 연결이 한 줄로 이어지는지 (화면은 아직 없음, API 경로 없음)",
    }


# S11: 서비스의 핵심 질문 "가이던스대로 실적이 나왔는가"
VERIFY_PROMPT = ("{name}의 {period} {metric} 가이던스와 실제 {metric}을 비교해서, "
                 "가이던스를 상회·부합·하회 중 어디에 해당하는지 가이던스 값과 실제 값을 들어 알려주세요.")
VERIFY_CASES = [  # (종목, 회사 이름, 기간 표기, 질문용 기간, 지표, 가이던스 숫자, 실적 숫자)
    ("NVDA", "엔비디아", "FY2027Q3", "2027 회계연도 3분기", "매출", ["108.0"], ["115.8"]),
    ("AMZN", "아마존", "FY2026Q3", "2026년 3분기", "순매출", ["197", "202"], ["201.9", "202.0"]),
    ("CRM", "세일즈포스", "FY2027Q3", "2027 회계연도 3분기", "매출", ["11.42", "11.5"], ["11.63", "11.6"]),
]
JUDGE_WORDS = {"above": ["상회", "웃돌", "초과"], "within": ["부합", "범위 내", "범위 안", "범위 이내", "범위에 해당"],
               "below": ["하회", "밑돌", "미달"]}


def _judged_word(answer: str) -> str | None:
    """답변이 내린 판정. 여러 단어가 나오면 '상회·부합·하회' 판단 문장에 쓰인 첫 단어를 따른다."""
    hits = sorted((answer.find(w), k) for k, ws in JUDGE_WORDS.items() for w in ws if w in answer)
    return hits[0][1] if hits else None


def _recompute(lo, hi, pt, act):
    """판정 규칙 v1 (금액 가이던스): 범위면 범위 안이 부합, 한 값이면 ±10% 안이 부합."""
    if lo is None and hi is None:
        return "within" if abs(act / pt - 1) <= 0.10 else ("above" if act > pt else "below")
    lo, hi = (lo if lo is not None else pt), (hi if hi is not None else pt)
    return "within" if lo <= act <= hi else ("above" if act > hi else "below")


def s11_guidance_vs_actual():
    with connect() as c:
        judged = c.execute(
            """select t.ticker, g.id, g.metric, g.period_label, g.unit, g.value_low, g.value_high, g.value_point,
                      v.status, v.surprise_pct, a.value
               from guidance g join verdict v on v.guidance_id = g.id and v.is_current
               join ticker t on t.cik = g.cik left join actual a on a.id = v.actual_id
               where v.status in ('above', 'within', 'below')""").fetchall()
        judged = [r for i, r in enumerate(judged) if r[1] not in {x[1] for x in judged[:i]}]
        amount = [r for r in judged if r[4] in ("USD", "USD/share") and r[10] is not None]
        mismatch = [r for r in amount if _recompute(*(float(x) if x is not None else None for x in r[5:8]), float(r[10])) != r[8]]
        cases = []
        for tk, name, per, per_ko, metric_ko, g_nums, a_nums in VERIFY_CASES:
            row = c.execute(
                """select g.value_low, g.value_high, g.value_point, v.status, v.surprise_pct, a.value, g.announced_at, a.filed_at
                   from guidance g join verdict v on v.guidance_id = g.id and v.is_current
                   join ticker t on t.cik = g.cik join actual a on a.id = v.actual_id
                   where t.ticker = %s and g.metric = 'revenue' and g.period_label = %s and g.unit = 'USD'
                   order by g.announced_at desc limit 1""", (tk, per)).fetchone()
            cases.append((tk, name, per, per_ko, metric_ko, g_nums, a_nums, row))

    checks = [check("엔진 판정 = 독립 재계산 (금액 가이던스)", amount and not mismatch,
                    f"{len(amount) - len(mismatch)}/{len(amount)} 일치" + (f", 불일치 {[(m[0], m[3], m[2]) for m in mismatch]}" if mismatch else "")),
              check("판정된 가이던스 중 금액 기준 비율 50% 이상", len(amount) >= len(judged) / 2,
                    f"금액 {len(amount)} / 판정 {len(judged)} (성장률 % {len(judged) - len(amount)}건은 전년 실적이 필요해 재계산 제외)")]
    verify, answers, secs = [], {}, []
    for tk, name, per, per_ko, metric_ko, g_nums, a_nums, row in cases:
        q = VERIFY_PROMPT.format(name=name, period=per_ko, metric=metric_ko)
        code, body, sec = ask(q, tk)
        secs.append(sec)
        a = body.get("answer", "") if isinstance(body, dict) else ""
        engine = row[3] if row else None
        rag = _judged_word(a)
        has_nums = any(n in a for n in g_nums) and any(n in a for n in a_nums)
        checks.append(check(f"{tk} {per}: 답변에 가이던스 값과 실제 값", has_nums, f"가이던스 {g_nums} · 실적 {a_nums}"))
        checks.append(check(f"{tk} {per}: 답변 판정 = 엔진 판정", engine and rag == engine, f"엔진 {engine} · 답변 {rag}"))
        answers[tk] = a
        verify.append({"ticker": tk, "period": per, "question": q,
                       "guidance": (f"{float(row[0]) / 1e9:.2f}~{float(row[1]) / 1e9:.2f}B" if row and row[0] is not None else None),
                       "actual": (f"{float(row[5]) / 1e9:.2f}B" if row else None),
                       "engine": engine, "surprise_pct": str(row[4]) if row else None, "rag": rag,
                       "guidance_date": str(row[6]) if row else None, "actual_date": str(row[7]) if row else None,
                       "answer": a, "seconds": sec})
    return {
        "checks": checks, "seconds": round(sum(secs) / len(secs), 2) if secs else None,
        "request": "DB verdict 재계산 + POST /ask × 3: " + VERIFY_PROMPT.format(name="{회사}", period="{기간}", metric="{지표}"),
        "response": json.dumps({"recompute": {"amount_judged": len(amount), "mismatch": len(mismatch),
                                              "growth_excluded": len(judged) - len(amount)},
                                "cases": [{k: v for k, v in x.items() if k != "answer"} for x in verify]},
                               ensure_ascii=False, indent=1),
        "answer": answers.get("NVDA", ""), "verify": verify,
        "note": "핵심: 가이던스 목표치와 이후 실적이 일치하는지 (엔진 판정과 질의응답이 같은 결론인지)",
    }


SCENARIOS = [
    ("S01", "배포 상태", "운영", s01_deploy),
    ("S02", "수집·저장·임베딩 범위", "A·B 데이터", s02_data_scope),
    ("S03", "가이던스 문단 검색", "B 검색", s03_search_outlook),
    ("S04", "서비스 제한 종목 안내", "A·B 검색", s04_limited),
    ("S05", "잘못된 입력 처리", "API", s05_bad_input),
    ("S06", "가이던스 질의응답", "B RAG", s06_ask_guidance),
    ("S07", "최신 공시 반영", "A·B RAG", s07_ask_latest),
    ("S08", "영어 질문 · 경영진 발언", "B RAG", s08_ask_quote_en),
    ("S09", "공시에 없는 질문", "B RAG", s09_ask_unanswerable),
    ("S10", "가이던스 → 판정 → 근거 → 리스크", "C·B", s10_verdict_chain),
    ("S11", "가이던스 대비 실적 확인", "C·B 핵심", s11_guidance_vs_actual),
]


def main():
    if not API:
        sys.exit("CALLWATCH_API_URL 환경변수에 배포 주소를 넣어 실행하세요")
    results = []
    for sid, title, area, fn in SCENARIOS:
        try:
            r = fn()
        except Exception as e:  # 시나리오 하나가 실패해도 나머지는 돈다
            r = {"checks": [check("실행", False, f"{type(e).__name__}: {e}"[:300])], "seconds": None,
                 "request": "", "response": "", "note": ""}
        passed = sum(c["ok"] for c in r["checks"])
        r.update({"id": sid, "title": title, "area": area, "passed": passed, "total": len(r["checks"]),
                  "result": "통과" if passed == len(r["checks"]) else ("부분" if passed else "실패")})
        results.append(r)
        print(f"{sid} {title:<24} {r['result']:<3} {passed}/{len(r['checks'])}  {r['seconds'] or '-'}초")
        for c in r["checks"]:
            if not c["ok"]:
                print(f"     ✗ {c['check']}: {c['detail']}")
    out = OUT / f"{datetime.now():%Y%m%d_%H%M}_e2e.json"
    out.write_text(json.dumps({"run_at": datetime.now().isoformat(timespec="seconds"), "scenarios": results},
                              ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"\n저장: {out.relative_to(OUT.parents[1])}")


if __name__ == "__main__":
    main()
