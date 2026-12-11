"""6단계 RAG: 검색한 문단만 근거로 Gemini Flash가 한국어 답변을 만든다.

흐름: 질문 → search()로 종목의 최근 6개월 공시에서 상위 5개 문단 → 번호·공시일을 붙여 프롬프트 → 답변
답변의 [1], [2]는 sources의 번호와 같다. 화면(D)은 번호를 눌러 원문 문단을 보여 주면 된다.

    cd backend
    python -m app.pipeline.rag NVDA "다음 분기 매출 가이던스는?"
    python -m app.pipeline.rag NVDA "작년 3분기 데이터센터 매출은?" --all-dates
"""
import argparse
import re
import time
from datetime import date, timedelta

from google import genai
from google.genai import errors, types

from app.core.config import env
from app.pipeline.search import TOP_K, search, service_info

GEN_MODEL = "gemini-3.8-flash"
SINCE_MONTHS = 6              # 결정 (12-10): 기본 검색 범위 최근 6개월. eval MRR 0.650 → 0.817
OUTLOOK_FIRST = 2             # 전망 질문이면 outlook 구간 상위 2개를 앞에 둔다. 가이던스 MRR 0.909 → 0.955
FORWARD = re.compile(r"가이던스|전망|예상|계획|outlook|guidance|expect|forecast|plan", re.I)
# 가이던스 대비 실적을 묻는 질문: 가이던스(outlook)와 실적(results)을 둘 다 자료에 넣어야 비교할 수 있다 (S11, 12-10)
VERIFY = re.compile(r"실제|실적|달성|비교|상회|하회|부합|미달|actual|beat|miss|versus|vs\.?", re.I)
RESULTS_FIRST = 2


def results_query(question: str) -> str:
    """실적 구간 검색용 질문: 지시문과 '가이던스와 … 비교' 표현을 빼고 '실적 결과'를 붙인다.
    비교 질문 그대로 검색하면 가이던스 문장과 표가 위로 와서 실제 실적 문장을 놓친다(AMZN 3분기, 12-10)."""
    q = re.split(r"[,.?]", question)[0]
    q = re.sub(r"가이던스(와|과)?\s*", "", q)
    q = re.sub(r"(을|를)?\s*비교해(서|\s*주세요)?", "", q)
    return q.strip() + " 실적 결과"
MAX_RETRIES = 4
BASE_WAIT = 2

_client = genai.Client(api_key=env("GEMINI_API_KEY"))

SYSTEM = """당신은 미국 상장사 SEC 공시를 읽고 투자자에게 설명하는 애널리스트입니다.
규칙:
1. 아래 [자료]에 있는 내용만 근거로 답합니다. 자료에 없는 사실, 추정, 일반 상식은 쓰지 않습니다.
2. 문장마다 근거 자료 번호를 [1], [2]처럼 붙입니다. 여러 자료면 [1][3]처럼 붙입니다.
3. 숫자, 단위, 기간(회계연도·분기)은 자료 표기 그대로 옮깁니다. 범위면 범위로, 'plus or minus'는 ±로 씁니다.
4. 자료마다 공시일이 다르면 최신 공시를 우선하고, 값이 바뀌었으면 언제 어떻게 바뀌었는지 함께 씁니다.
   '다음 분기', '올해'처럼 상대적인 기간은 가장 최신 공시가 제시한 기간으로 해석하고, 그 기간을 명시합니다.
5. 자료로 답할 수 없으면 "제공된 공시에서 확인할 수 없습니다."라고만 답합니다.
6. 한국어로 3~6문장, 핵심 숫자를 먼저 씁니다."""


def since_date(months: int | None) -> date | None:
    return date.today() - timedelta(days=30 * months) if months else None


def build_prompt(question: str, ticker: str, hits: list[dict]) -> str:
    blocks = [
        f"[{n}] 공시일 {h['filed_at']} | 공시 {h['accession']} | 구간 {h['section']}\n{h['text']}"
        for n, h in enumerate(hits, 1)
    ]
    return f"종목: {ticker.upper()}\n질문: {question}\n\n[자료]\n" + "\n\n".join(blocks)


def generate(prompt: str, model: str = GEN_MODEL) -> str:
    for attempt in range(MAX_RETRIES):
        try:
            res = _client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=SYSTEM, temperature=0.1),
            )
            return (res.text or "").strip()
        except errors.APIError as e:
            if e.code not in (429, 500, 503):
                raise
            wait = BASE_WAIT * 2 ** attempt
            print(f"  생성 재시도 {attempt + 1}/{MAX_RETRIES} ({e.code}), {wait}초 대기")
            time.sleep(wait)
    raise RuntimeError(f"답변 생성 실패: {MAX_RETRIES}회 재시도")


def cited_numbers(text: str, n_sources: int) -> list[int]:
    """답변에 실제로 쓰인 근거 번호 (자료 범위 밖 번호는 버린다)."""
    found = {int(x) for x in re.findall(r"\[(\d+)\]", text)}
    return sorted(n for n in found if 1 <= n <= n_sources)


def retrieve(question: str, ticker: str, k: int, sections: list[str] | None, since: date | None) -> list[dict]:
    """전망을 묻는 질문이면 outlook 구간 상위 OUTLOOK_FIRST개를 앞에 두고 전체 구간 결과로 채운다.
    outlook만 보면 경영진 발언 속 전망(quote)을 놓치고, 전체만 보면 실적 표가 가이던스를 밀어낸다.
    가이던스와 실적을 비교하는 질문이면 results 구간 상위 RESULTS_FIRST개도 앞에 둔다."""
    hits = search(question, ticker, k=k, sections=sections, since=since)
    if sections or not FORWARD.search(question):
        return hits
    first = search(question, ticker, k=OUTLOOK_FIRST, sections=["outlook"], since=since)
    if VERIFY.search(question):        # 가이던스 대비 실적: 실적 구간 상위도 앞에 둔다
        first += search(results_query(question), ticker, k=RESULTS_FIRST, sections=["results"], since=since)
    merged, seen = [], set()
    for h in first + hits:
        if h["id"] not in seen:
            seen.add(h["id"])
            merged.append(h)
    return merged[:k]


def answer(question: str, ticker: str, k: int = TOP_K, since_months: int | None = SINCE_MONTHS,
           sections: list[str] | None = None) -> dict:
    """질문에 대한 답변과 근거. D의 API는 이 dict를 그대로 응답으로 쓸 수 있다."""
    since = since_date(since_months)
    hits = retrieve(question, ticker, k=k, sections=sections, since=since)

    if not hits:
        info = service_info(ticker)
        status, reason = info if info else ("unknown", "종목 정보 없음")
        msg = f"{ticker.upper()}의 검색 가능한 공시가 없습니다. (서비스 상태: {status}, 이유: {reason})"
        if since:
            msg += f" 검색 범위: {since} 이후 공시. 기간을 넓혀 다시 시도할 수 있습니다."
        return {"question": question, "ticker": ticker.upper(), "answer": msg, "sources": [],
                "cited": [], "model": None, "since": since.isoformat() if since else None}

    text = generate(build_prompt(question, ticker, hits))
    sources = [
        {"n": n, "chunk_id": h["id"], "accession": h["accession"], "filed_at": h["filed_at"].isoformat(),
         "section": h["section"], "similarity": round(h["similarity"], 3), "text": h["text"],
         "url": h["url"]}
        for n, h in enumerate(hits, 1)
    ]
    return {"question": question, "ticker": ticker.upper(), "answer": text, "sources": sources,
            "cited": cited_numbers(text, len(sources)), "model": GEN_MODEL,
            "since": since.isoformat() if since else None}


def main():
    p = argparse.ArgumentParser(description="공시 근거 질의응답")
    p.add_argument("ticker")
    p.add_argument("question")
    p.add_argument("--all-dates", action="store_true", help="기간 제한 없이 전체 공시 검색")
    p.add_argument("--sections", nargs="+", help="검색할 구간만 (예: outlook)")
    args = p.parse_args()

    r = answer(args.question, args.ticker, since_months=None if args.all_dates else SINCE_MONTHS,
               sections=args.sections)
    print(f"\n질문: {r['question']} ({r['ticker']}, 범위: {r['since'] or '전체'} 이후)\n")
    print(r["answer"])
    if r["sources"]:
        print("\n근거")
        for s in r["sources"]:
            mark = "*" if s["n"] in r["cited"] else " "
            print(f" {mark}[{s['n']}] {s['filed_at']} {s['section']:<8} {s['accession']}  {s['similarity']:.3f}")
            print(f"      {s['text'][:120].replace(chr(10), ' ')}")
        print("\n* 답변에 인용된 근거")


if __name__ == "__main__":
    main()
