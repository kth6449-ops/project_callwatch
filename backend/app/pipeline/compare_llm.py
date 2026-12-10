"""7단계 LLM 비교: 같은 질문·같은 근거 문단으로 생성 모델만 바꿔 RAG 답변을 비교한다.

검색은 질문마다 한 번만 하고(rag.retrieve, 최근 6개월) 모든 모델에 같은 자료를 준다.
그래서 점수 차이는 생성 모델의 차이다.

지표 (질문 20개, eval/eval_set.jsonl)
- 정답률: 답변에 정답의 핵심 수치·표현(KEY_FACTS)이 모두 들어 있는 비율
- 근거 정확도: 답변이 인용한 [n] 중 하나라도 정답 문단인 비율 (자료에 정답이 있었던 질문만)
- 인용 형식: [n] 근거 번호를 하나 이상 단 비율
- 답변 거부: "확인할 수 없습니다"로 답한 비율
- 응답 시간(초), 답변 길이(자)

    cd backend
    python -m app.pipeline.compare_llm                         # 기본 3개 모델
    python -m app.pipeline.compare_llm --models gemini-3.8-flash gemini-3.5-flash-lite
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from app.pipeline.eval import EVAL_DIR, load_eval_set
from app.pipeline.rag import SINCE_MONTHS, TOP_K, build_prompt, cited_numbers, generate, retrieve, since_date

MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]
REFUSAL = "확인할 수 없습니다"

# 질문별 핵심 사실: 바깥 리스트의 묶음이 모두 있어야 정답, 묶음 안은 그중 하나만 있으면 된다
KEY_FACTS = {
    "q01": [["130.0", "130"], ["3%", "3 %"]],
    "q02": [["74.0", "74%"], ["50"]],
    "q03": [["107.6"]],
    "q04": [["explosive", "폭발"]],
    "q05": [["240"], ["247"]],
    "q06": [["39"]],
    "q07": [["40"]],
    "q08": [["73"], ["76"]],
    "q09": [["9.9"], ["소송", "legal", "법적"]],
    "q10": [["aggressive", "공격"]],
    "q11": [["2.84"], ["2.89"]],
    "q12": [["100"]],
    "q13": [["23"]],
    "q14": [["91"], ["92"]],
    "q15": [["10.7", "10,723"]],
    "q16": [["1.4"]],
    "q17": [["2.2"]],
    "q18": [["46.1"], ["46.4"]],
    "q19": [["6.89"], ["7.11"]],
    "q20": [["4%", "4.0%", "4 %", "4퍼센트", "four percent"]],
}


def has_facts(text: str, groups: list[list[str]]) -> bool:
    low = text.lower()
    return all(any(alt.lower() in low for alt in group) for group in groups)


def run(models: list[str]) -> dict:
    items = load_eval_set()
    since = since_date(SINCE_MONTHS)
    rows = []
    for it in items:
        hits = retrieve(it["question"], it["ticker"], k=TOP_K, sections=None, since=since)
        prompt = build_prompt(it["question"], it["ticker"], hits)
        ids = [h["id"] for h in hits]
        gold_in_context = any(i in it["relevant_ids"] for i in ids)
        for model in models:
            t0 = time.perf_counter()
            try:
                text = generate(prompt, model=model)
                error = None
            except Exception as e:                       # 한 모델이 실패해도 비교는 계속
                text, error = "", f"{type(e).__name__}: {e}"[:200]
            sec = round(time.perf_counter() - t0, 2)
            cited = cited_numbers(text, len(hits))
            rows.append({
                "qid": it["qid"], "type": it["type"], "lang": it["lang"], "model": model,
                "question": it["question"], "expected": it["answer"],
                "answer": text, "error": error, "seconds": sec, "chars": len(text),
                "correct": has_facts(text, KEY_FACTS[it["qid"]]),
                "refused": REFUSAL in text,
                "has_citation": bool(cited),
                "gold_in_context": gold_in_context,
                "cited_gold": any(ids[n - 1] in it["relevant_ids"] for n in cited),
            })
            mark = "O" if rows[-1]["correct"] else ("거부" if rows[-1]["refused"] else "X")
            print(f"{it['qid']} {model:<24} {mark:<3} {sec:>5.1f}초  {text[:50].replace(chr(10), ' ')}")
            time.sleep(1)                                 # 무료 등급 분당 요청 한도 여유
    return {"run_at": datetime.now().isoformat(timespec="seconds"), "since": since.isoformat(),
            "models": models, "summary": summarize(rows, models), "rows": rows}


def summarize(rows: list[dict], models: list[str]) -> dict:
    out = {}
    for m in models:
        r = [x for x in rows if x["model"] == m]
        ok = [x for x in r if not x["error"]]
        ctx = [x for x in ok if x["gold_in_context"]]
        secs = sorted(x["seconds"] for x in ok) or [0]
        out[m] = {
            "n": len(r), "errors": len(r) - len(ok),
            "accuracy": round(sum(x["correct"] for x in r) / len(r), 3),
            "accuracy_when_gold_in_context": round(sum(x["correct"] for x in ctx) / len(ctx), 3) if ctx else None,
            "cited_gold": round(sum(x["cited_gold"] for x in ctx) / len(ctx), 3) if ctx else None,
            "citation_rate": round(sum(x["has_citation"] for x in ok) / len(ok), 3) if ok else 0,
            "refusal_rate": round(sum(x["refused"] for x in ok) / len(ok), 3) if ok else 0,
            "avg_seconds": round(sum(secs) / len(secs), 2),
            "p50_seconds": secs[len(secs) // 2],
            "avg_chars": round(sum(x["chars"] for x in ok) / len(ok)) if ok else 0,
        }
    return out


def main():
    p = argparse.ArgumentParser(description="RAG 생성 모델 비교")
    p.add_argument("--models", nargs="+", default=MODELS)
    args = p.parse_args()
    result = run(args.models)
    print("\n모델                      정답률  근거정확  인용형식  거부  평균초  평균길이")
    for m, s in result["summary"].items():
        print(f"{m:<24} {s['accuracy']:>6.2f} {s['cited_gold'] or 0:>8.2f} {s['citation_rate']:>8.2f} "
              f"{s['refusal_rate']:>5.2f} {s['avg_seconds']:>6.1f} {s['avg_chars']:>8}  (오류 {s['errors']})")
    out = EVAL_DIR / "results" / f"{datetime.now():%Y%m%d_%H%M}_llm_compare.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\n저장: {out.relative_to(EVAL_DIR.parent)}")


if __name__ == "__main__":
    main()
