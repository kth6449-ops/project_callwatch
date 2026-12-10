"""5단계 적중률 측정: 평가 세트의 질문으로 검색해 Hit@k와 MRR을 계산한다.

- Hit@k: 정답 문단이 상위 k개 안에 하나라도 있으면 1, 없으면 0. 질문 수로 평균.
- MRR:   처음 나온 정답의 순위 r에 대해 1/r (1위 1.0, 2위 0.5, 못 찾으면 0). 질문 수로 평균.

결과는 eval/results/에 저장해 검색 방식을 바꿀 때마다 비교한다.

    cd backend
    python -m app.pipeline.eval                          # 기본(k=5), 결과 저장
    python -m app.pipeline.eval --label outlook --sections outlook
    python -m app.pipeline.eval --k 10 --no-save
    python -m app.pipeline.eval --since-months 6 --label since6m
"""
import argparse
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from app.pipeline.embed import MODEL
from app.pipeline.search import TOP_K, search

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
EVAL_SET = EVAL_DIR / "eval_set.jsonl"
RESULTS = EVAL_DIR / "results"


def load_eval_set(path: Path = EVAL_SET) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def first_hit_rank(got_ids: list[int], relevant_ids: list[int]) -> int | None:
    """검색 결과에서 처음 나온 정답의 순위(1부터). 없으면 None."""
    relevant = set(relevant_ids)
    for rank, chunk_id in enumerate(got_ids, 1):
        if chunk_id in relevant:
            return rank
    return None


def score(ranks: list[int | None]) -> dict:
    n = len(ranks)
    return {
        "n": n,
        "hit": round(sum(r is not None for r in ranks) / n, 3) if n else 0.0,
        "mrr": round(sum(1 / r for r in ranks if r) / n, 3) if n else 0.0,
    }


def run(k: int = TOP_K, sections: list[str] | None = None, since: date | None = None) -> dict:
    items = load_eval_set()
    rows = []
    for it in items:
        hits = search(it["question"], it["ticker"], k=k, sections=sections, since=since)
        got = [h["id"] for h in hits]
        rank = first_hit_rank(got, it["relevant_ids"])
        rows.append({
            "qid": it["qid"], "ticker": it["ticker"], "lang": it["lang"], "type": it["type"],
            "rank": rank, "got": got,
            "top1_similarity": round(hits[0]["similarity"], 3) if hits else None,
        })
        print(f"{it['qid']} {it['ticker']:<5} {it['lang']} {it['type']:<9} "
              f"{'순위 ' + str(rank) if rank else '못 찾음':<6} {it['question'][:40]}")

    groups = defaultdict(list)
    for r in rows:
        groups[f"type={r['type']}"].append(r["rank"])
        groups[f"lang={r['lang']}"].append(r["rank"])
    return {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "embed_model": MODEL, "k": k, "sections": sections, "since": since.isoformat() if since else None,
        "overall": score([r["rank"] for r in rows]),
        "by_group": {g: score(rs) for g, rs in sorted(groups.items())},
        "questions": rows,
    }


def print_summary(result: dict) -> None:
    k, o = result["k"], result["overall"]
    print(f"\n전체 {o['n']}문항  Hit@{k} {o['hit']:.2f}  MRR {o['mrr']:.3f}")
    for g, s in result["by_group"].items():
        print(f"  {g:<16} {s['n']:>2}문항  Hit@{k} {s['hit']:.2f}  MRR {s['mrr']:.3f}")
    missed = [q["qid"] for q in result["questions"] if q["rank"] is None]
    if missed:
        print(f"  못 찾은 질문: {', '.join(missed)}")


def main():
    p = argparse.ArgumentParser(description="검색 적중률 측정 (Hit@k, MRR)")
    p.add_argument("--k", type=int, default=TOP_K, help="상위 몇 개까지 볼지")
    p.add_argument("--sections", nargs="+", help="검색할 구간만 (예: outlook results)")
    p.add_argument("--since-months", type=int, help="최근 N개월 공시만 검색 (최신 공시 우선)")
    p.add_argument("--label", default="baseline", help="결과 파일 이름에 붙일 이름")
    p.add_argument("--no-save", action="store_true", help="결과 파일을 저장하지 않음")
    args = p.parse_args()

    since = date.today() - timedelta(days=30 * args.since_months) if args.since_months else None
    result = run(k=args.k, sections=args.sections, since=since)
    result["label"] = args.label
    print_summary(result)

    if not args.no_save:
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"{datetime.now():%Y%m%d_%H%M}_{args.label}.json"
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n저장: {out.relative_to(EVAL_DIR.parent)}")


if __name__ == "__main__":
    main()
