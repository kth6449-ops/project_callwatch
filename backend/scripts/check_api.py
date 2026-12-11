"""종목·포트폴리오 API를 실제 DB 데이터로 점검한다 (읽기 전용, DB를 바꾸지 않는다).

실행 (저장소 최상위 폴더에서):
    python backend/scripts/check_api.py            # 주요 종목 전체 + AAPL + 없는 티커
    python backend/scripts/check_api.py NVDA HD    # 고른 종목만

.env의 DATABASE_URL로 접속해 서버를 띄우지 않고 API가 쓰는 함수를 그대로 부른다.
  1. 종목 검색 (nv, apple)
  2. 종목마다 서비스 상태, 리스크 상태·등급, 가이던스 묶음 수와 판정 분포, 분기 매출 수
  3. 화면에 어색하게 나올 수 있는 행 (이름 없는 지표, 낯선 단위, 값 없는 판정 등)
  4. 포트폴리오 요약

'확인 필요'가 0건이면 화면(web/)을 연결해도 표시가 깨지지 않는다.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.routes import companies as co  # noqa: E402
from app.core.db import connect  # noqa: E402

KNOWN_UNITS = {"USD", "%", "USD/share"}
PERIOD = re.compile(r"^FY\d{4}(Q[1-4])?$")
JUDGED = ("above", "within", "below")


def problems(ticker: str, groups: list[dict]) -> list[str]:
    out = []
    for g in groups:
        tag = f"{ticker} {g['period_label']} {g['metric']}({g['basis']}) id={g['guidance_id']}"
        v = g["verdict"]
        if g["metric_label"].replace(" 성장률", "") == g["metric"]:
            out.append(f"{tag}: 한국어 지표 이름이 없음 → companies.METRIC_KO에 추가")
        if g["unit"] not in KNOWN_UNITS:
            out.append(f"{tag}: 낯선 단위 {g['unit']!r}")
        if not PERIOD.match(g["period_label"]):
            out.append(f"{tag}: 기간 표기가 FY2027Q3 형식이 아님")
        if g["value_low"] is None and g["value_high"] is None and g["value_point"] is None:
            out.append(f"{tag}: 목표치가 비어 있음 (value_type={g['value_type']})")
        if v["status"] in JUDGED and v["actual_value"] is None:
            out.append(f"{tag}: 판정({v['status']})은 있는데 실적 값을 만들 수 없음")
        if v["status"] in JUDGED and v["surprise_pct"] is None:
            out.append(f"{tag}: 판정({v['status']})은 있는데 차이(surprise_pct)가 없음")
        if g["source_chunk_id"] is None:
            out.append(f"{tag}: 근거 문단 연결 없음 (화면에서 '원문' 대신 SEC 링크)")
        if any(h["change"] == "changed" for h in g["history"]):
            out.append(f"{tag}: 발표 이력에 '범위 변경'이 있음 (가운데 값은 같고 범위만 다름, 참고)")
    return out


def main(argv: list[str]) -> int:
    with connect() as conn, conn.cursor() as cur:
        print("1. 종목 검색")
        for q in ("nv", "apple"):
            hits = co.search_tickers(cur, q, 5)
            print(f"   '{q}': " + ", ".join(f"{h['ticker']}({h['service_status']})" for h in hits) or "결과 없음")

        if argv:
            tickers = [t.upper() for t in argv]
        else:
            # 한 회사에 티커가 여럿이면(META·METAM) 짧은 것 하나만
            cur.execute("select distinct on (cik) ticker from v_ticker_search where is_featured "
                        "order by cik, length(ticker), ticker")
            tickers = sorted(r[0] for r in cur.fetchall()) + ["AAPL", "QQQ"]

        print("\n2. 종목 리포트")
        issues: list[str] = []
        total_rows = total_groups = 0
        for t in tickers:
            c = co.get_ticker(cur, t)
            if c is None:
                print(f"   {t:6} 목록에 없음 (화면: 검색 결과 없음 / 포트폴리오에서는 서비스 외)")
                continue
            covered = c["service_status"] == "service" and c["is_featured"]
            groups = co.load_guidance(cur, c["cik"]) if covered else []
            score = co.latest_scores(cur, [c["cik"]]).get(c["cik"]) if covered else None
            risk = co.risk_block(c, score, lambda: groups)
            dist = Counter(g["verdict"]["status"] for g in groups)
            cur.execute("select count(*) from actual where cik = %s and metric = 'revenue' and is_first_reported "
                        "and duration_days between 80 and 100", (c["cik"],))
            n_rev = cur.fetchone()[0]
            cur.execute("select count(*), count(*) filter (where v.status in ('above', 'within', 'below')) "
                        "from guidance g left join verdict v on v.guidance_id = g.id and v.is_current where g.cik = %s",
                        (c["cik"],))
            n_rows, n_judged_rows = cur.fetchone()
            total_rows += n_rows
            total_groups += len(groups)
            grade = risk["risk_grade"] or risk["risk_status"]
            print(f"   {t:6} {c['service_status']:8} 리스크 {grade:11} 신뢰도 {risk['credibility'] or '-':>5} "
                  f"가이던스 {len(groups):3}묶음 "
                  f"(상회 {dist['above']} 부합 {dist['within']} 하회 {dist['below']} 대기 {dist['pending']} 참고 {dist['reference']}) "
                  f"이력 있는 묶음 {sum(len(g['history']) > 1 for g in groups)} · 분기 매출 {n_rev}행")
            if covered:
                print(f"          원본 {n_rows}행(판정된 행 {n_judged_rows}, score.n_judged {risk['n_judged']}) → {len(groups)}묶음"
                      f"(판정된 묶음 {dist['above'] + dist['within'] + dist['below']})")
            if risk["risk_status"] != "graded":
                print(f"          사유: {risk['risk_reason']}")
            issues += problems(t, groups)

        print(f"   합계: 원본 {total_rows}행 → {total_groups}묶음 (명세 v1.1 기준 191행, 서로 다른 가이던스 167건)")

        print(f"\n3. 확인 필요 {len(issues)}건")
        for line in issues[:60]:
            print("   - " + line)
        if len(issues) > 60:
            print(f"   … 외 {len(issues) - 60}건")

        print("\n4. 포트폴리오 요약")
        found = [t for t in tickers if co.get_ticker(cur, t)]
        scores = co.latest_scores(cur, [co.get_ticker(cur, t)["cik"] for t in found])
        summary = Counter()
        for t in found:
            c = co.get_ticker(cur, t)
            r = co.risk_block(c, scores.get(c["cik"]), lambda c=c: co.load_guidance(cur, c["cik"]))
            summary[r["risk_grade"] if r["risk_status"] == "graded" else r["risk_status"]] += 1
        print("   " + ", ".join(f"{k} {v}" for k, v in sorted(summary.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
