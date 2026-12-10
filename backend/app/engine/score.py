"""C-3 신뢰도·리스크 등급: 종목별 판정(verdict)을 묶어 score 테이블에 넣는다 (C 소유, rule_version v1).

계산 (12-10, 계획서 회복안대로 C-2 수정 이력 없이 단순화)
- 판정된 가이던스(상회·부합·하회)만 센다. 비용 지표(영업비용 등)는 방향을 뒤집는다: 덜 쓰면 좋은 쪽
  설비투자처럼 방향이 중립인 지표는 범위 안일 때만 적중
- hit_rate      : 적중(부합 + 좋은 쪽으로 벗어남) / 판정 수
- credibility   : 0~100. 가이던스마다 적중 1점, 근접 미달(5% 이내) 0.5점, 큰 미달 0점을 매기고
                  지표 중요도(매출·EPS 1.5)와 최근성(1년 지날 때마다 절반)으로 가중 평균
- style         : 부합이 절반 이상이면 accurate, 좋은 쪽 이탈이 나쁜 쪽의 2배 이상이면 conservative,
                  나쁜 쪽이 더 많으면 aggressive, 그 밖은 mixed. 판정이 3건 미만이면 비움
- risk_likelihood (1~5): 최근 1년 미달 비율 60% + 진행 중인 연간 가이던스의 진행률 부족 비율 40%
- risk_impact     (1~5): 미달 폭 평균(2%·5%·10% 경계) + 매출·EPS 미달이면 1 가산
- risk_grade      : 발생가능성 × 영향도 ≤ 6 low, ≤ 12 medium, 그 위 high

실행 (backend 폴더):
    python -m app.engine.score --featured --report ../score_report.md
포트폴리오 점수는 portfolio_score(cur, owner)를 API(D)에서 부른다.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .metrics import DIRECTION

RULE_VERSION = "v1"
WEIGHT = {"revenue": 1.5, "eps": 1.5}
GRADE_KO = {"low": "낮음", "medium": "보통", "high": "높음"}
STYLE_KO = {"accurate": "정확", "conservative": "보수적", "aggressive": "공격적", "mixed": "혼재"}


@dataclass
class Item:
    metric: str
    status: str
    distance_grade: int | None
    surprise_pct: float | None
    progress_pct: float | None
    period_label: str
    period_end: date
    announced_at: date
    reported_quarters: int = 0


@dataclass
class Score:
    cik: str
    as_of: date
    credibility: float | None
    hit_rate: float | None
    n_judged: int
    style: str | None
    risk_likelihood: int | None
    risk_impact: int | None
    risk_grade: str | None
    detail: dict = field(default_factory=dict)


def outcome(it: Item) -> str:
    """'hit' / 'near_miss' / 'miss' (판정된 것만)."""
    d = DIRECTION.get(it.metric, 1)
    if it.status == "within":
        return "hit"
    good = (it.status == "above" and d > 0) or (it.status == "below" and d < 0)
    if good:
        return "hit"
    return "near_miss" if it.distance_grade in (2, 4) else "miss"


def favorable_outside(it: Item) -> bool | None:
    d = DIRECTION.get(it.metric, 1)
    if it.status == "within" or d == 0:
        return None
    return (it.status == "above") == (d > 0)


def compute(cik: str, items: list[Item], as_of: date) -> Score:
    judged = [i for i in items if i.status in ("above", "within", "below")]
    n = len(judged)
    if not n:
        return Score(cik, as_of, None, None, 0, None, None, None, None, {"pending": len(items)})

    pts = {"hit": 1.0, "near_miss": 0.5, "miss": 0.0}
    num = den = 0.0
    for i in judged:
        age = max(0.0, (as_of - i.period_end).days / 365)
        w = WEIGHT.get(i.metric, 1.0) * 0.5 ** age
        num += w * pts[outcome(i)]
        den += w
    credibility = round(num / den * 100, 1)
    hits = sum(outcome(i) == "hit" for i in judged)
    hit_rate = round(hits / n, 3)

    within = sum(i.status == "within" for i in judged)
    fav = sum(favorable_outside(i) is True for i in judged)
    unf = sum(favorable_outside(i) is False for i in judged)
    style = None
    if n >= 3:
        if within / n >= 0.5:
            style = "accurate"
        elif fav >= 2 * max(unf, 1) and fav > 0:
            style = "conservative"
        elif unf > fav:
            style = "aggressive"
        else:
            style = "mixed"

    recent = [i for i in judged if (as_of - i.period_end).days <= 400] or judged
    miss_rate = sum(outcome(i) != "hit" for i in recent) / len(recent)
    pend = [i for i in items if i.status == "pending" and i.progress_pct is not None and i.reported_quarters]
    short = [i for i in pend if i.progress_pct < 0.97 * i.reported_quarters / 4 * 100]
    short_rate = len(short) / len(pend) if pend else 0.0
    likelihood = 1 + round(4 * min(1.0, 0.6 * miss_rate + 0.4 * short_rate))

    misses = [i for i in recent if outcome(i) != "hit" and i.surprise_pct is not None]
    if not misses:
        impact = 1
    else:
        gap = sum(abs(i.surprise_pct) for i in misses) / len(misses)
        impact = 2 if gap < 2 else 3 if gap < 5 else 4 if gap < 10 else 5
        if any(i.metric in ("revenue", "eps") for i in misses):
            impact = min(5, impact + 1)
    p = likelihood * impact
    grade = "low" if p <= 6 else "medium" if p <= 12 else "high"
    return Score(cik, as_of, credibility, hit_rate, n, style, likelihood, impact, grade,
                 {"hits": hits, "near_or_miss": n - hits, "within": within, "favorable_outside": fav,
                  "unfavorable_outside": unf, "recent": len(recent), "pending_fy": len(pend), "shortfall": len(short)})


def load(cur, cik: str) -> list[Item]:
    cur.execute("""SELECT g.metric, v.status, v.distance_grade, v.surprise_pct::float, v.progress_pct::float,
                          g.period_label, g.period_end, g.announced_at
                   FROM verdict v JOIN guidance g ON g.id = v.guidance_id
                   WHERE g.cik = %s AND v.is_current AND g.status = 'active'""", (cik,))
    items = [Item(*r) for r in cur.fetchall()]
    # 진행률 비교용: 연간 가이던스 기간에 이미 보고된 분기 수
    for it in items:
        if it.status == "pending" and it.progress_pct is not None:
            cur.execute("""SELECT count(DISTINCT fiscal_period) FROM actual
                           WHERE cik = %s AND metric = %s AND fiscal_year = %s AND is_first_reported
                             AND fiscal_period IN ('Q1','Q2','Q3','Q4')""",
                        (cik, it.metric, int(it.period_label[2:6])))
            it.reported_quarters = cur.fetchone()[0]
    return items


def write(cur, s: Score) -> None:
    cur.execute("""INSERT INTO score (cik, as_of, credibility, hit_rate, n_judged, style, risk_likelihood,
                                      risk_impact, risk_grade, rule_version)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (cik, as_of) DO UPDATE SET credibility = EXCLUDED.credibility,
                       hit_rate = EXCLUDED.hit_rate, n_judged = EXCLUDED.n_judged, style = EXCLUDED.style,
                       risk_likelihood = EXCLUDED.risk_likelihood, risk_impact = EXCLUDED.risk_impact,
                       risk_grade = EXCLUDED.risk_grade, rule_version = EXCLUDED.rule_version""",
                (s.cik, s.as_of, s.credibility, s.hit_rate, s.n_judged, s.style, s.risk_likelihood,
                 s.risk_impact, s.risk_grade, RULE_VERSION))


def portfolio_score(cur, owner: str) -> dict:
    """보유 종목 비중으로 가중한 포트폴리오 점수 (D API용). 점수 없는 종목(서비스 외 등)은 따로 센다.
    비중: weight가 있으면 weight, 없으면 shares x 최근 종가, 둘 다 없으면 동일 비중."""
    cur.execute("""
        WITH h AS (
            SELECT ph.ticker, t.cik, ph.weight::float AS weight, ph.shares::float AS shares,
                   (SELECT p.close::float FROM price p WHERE p.ticker = ph.ticker ORDER BY p.date DESC LIMIT 1) AS px
            FROM portfolio_holding ph LEFT JOIN ticker t ON t.ticker = ph.ticker
            WHERE ph.owner = %s),
        s AS (SELECT DISTINCT ON (cik) * FROM score ORDER BY cik, as_of DESC)
        SELECT h.ticker, h.weight, h.shares, h.px, s.credibility::float, s.risk_likelihood, s.risk_impact, s.risk_grade
        FROM h LEFT JOIN s ON s.cik = h.cik""", (owner,))
    rows = cur.fetchall()
    if not rows:
        return {"owner": owner, "holdings": 0}
    raw = []
    for tk, w, sh, px, cred, lk, im, gr in rows:
        base = w if w is not None else (sh * px if sh is not None and px is not None else None)
        raw.append([tk, base, cred, lk, im, gr])
    if any(r[1] is None for r in raw):
        for r in raw:
            r[1] = 1.0
    tot = sum(r[1] for r in raw) or 1.0
    scored = [r for r in raw if r[2] is not None]
    cov = sum(r[1] for r in scored) / tot
    sw = sum(r[1] for r in scored) or 1.0
    cred = sum(r[1] * r[2] for r in scored) / sw if scored else None
    risk = sum(r[1] * r[3] * r[4] for r in scored if r[3] and r[4]) / sw if scored else None
    grade = None if risk is None else ("low" if risk <= 6 else "medium" if risk <= 12 else "high")
    return {"owner": owner, "holdings": len(raw), "coverage": round(cov, 3),
            "credibility": None if cred is None else round(cred, 1),
            "risk_score": None if risk is None else round(risk, 1), "risk_grade": grade,
            "by_holding": [{"ticker": r[0], "weight": round(r[1] / tot, 4), "credibility": r[2],
                            "risk_grade": r[5]} for r in raw]}


def report(path: Path, rows: list[tuple[str, Score]], as_of: date) -> None:
    lines = [f"# 종목별 신뢰도·리스크 (rule {RULE_VERSION}, 기준일 {as_of})", "",
             "| 종목 | 판정 수 | 적중률 | 신뢰도 | 성향 | 발생가능성 | 영향도 | 등급 | 근거 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for tk, s in sorted(rows, key=lambda r: -(r[1].credibility or -1)):
        d = s.detail
        why = (f"적중 {d.get('hits', 0)} · 미달 {d.get('near_or_miss', 0)} · 부합 {d.get('within', 0)} · "
               f"좋은쪽 이탈 {d.get('favorable_outside', 0)} · 나쁜쪽 이탈 {d.get('unfavorable_outside', 0)} · "
               f"진행 중 연간 {d.get('pending_fy', 0)}(부족 {d.get('shortfall', 0)})")
        lines.append(f"| {tk} | {s.n_judged} | {'' if s.hit_rate is None else f'{s.hit_rate:.0%}'} | "
                     f"{'' if s.credibility is None else s.credibility} | {STYLE_KO.get(s.style, '')} | "
                     f"{s.risk_likelihood or ''} | {s.risk_impact or ''} | {GRADE_KO.get(s.risk_grade, '')} | {why} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="C-3 신뢰도·리스크 등급")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--featured", action="store_true")
    g.add_argument("--tickers", nargs="+")
    g.add_argument("--all-service", action="store_true")
    ap.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path)
    a = ap.parse_args(argv)

    from app.core.db import DatabaseUrlMissing, connect
    from .load_guidance import targets
    try:
        conn = connect(autocommit=False)
    except DatabaseUrlMissing as e:
        print(e)
        return 2
    out = []
    with conn, conn.cursor() as cur:
        for i, (cik, ticker, _name) in enumerate(targets(cur, a.featured, a.tickers, a.all_service), 1):
            s = compute(cik, load(cur, cik), a.as_of)
            out.append((ticker, s))
            if not a.dry_run:
                write(cur, s)
                conn.commit()
            print(f"[{i}] {ticker:6} 판정 {s.n_judged:3}  적중률 {'' if s.hit_rate is None else f'{s.hit_rate:.0%}':>4}  "
                  f"신뢰도 {'' if s.credibility is None else s.credibility:>5}  성향 {STYLE_KO.get(s.style, '-'):3}  "
                  f"리스크 {s.risk_likelihood or '-'}x{s.risk_impact or '-'} {GRADE_KO.get(s.risk_grade, '-')}")
        if a.dry_run:
            conn.rollback()
    if a.report:
        report(a.report, out, a.as_of)
        print("검토표:", a.report.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
