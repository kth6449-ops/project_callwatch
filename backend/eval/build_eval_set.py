"""5단계 평가 세트 만들기: 질문 20개와 정답 문단 ID.

정답은 벡터 검색으로 고르지 않는다(검색 결과를 정답으로 삼으면 평가가 의미 없다).
질문마다 "답이 들어 있는 공시(accession)"와 "답 문구"를 사람이 정하고,
그 공시의 문단 중 답 문구를 포함한 것을 모두 정답으로 기록한다.
같은 공시에 보도자료와 발표자료가 함께 있어 같은 문장이 두 문단에 나오는 경우가 많다.

A가 문단을 다시 나누면 ID가 바뀌므로, 그때는 이 스크립트를 다시 실행한다.
12-10: 10-Q 문단을 넣은 뒤 같은 답을 담은 10-Q를 q06·q17 정답에 추가했다.

    cd backend
    python -m eval.build_eval_set          # eval/eval_set.jsonl 생성
"""
import json
from pathlib import Path

from app.core.db import connect

OUT = Path(__file__).with_name("eval_set.jsonl")

# (번호, 종목, 언어, 유형, 질문, 기대 답, [공시], [답 문구])
QUESTIONS = [
    ("q01", "NVDA", "ko", "guidance", "엔비디아의 2027 회계연도 4분기 매출 가이던스는 얼마인가요?",
     "$130.0B ±3%", ["0001045810-26-000088"], ["Revenue is expected to be $130.0 billion"]),
    ("q02", "NVDA", "en", "guidance", "What gross margin does NVIDIA expect for the third quarter of fiscal 2027?",
     "74.0% ±50bp", ["0001045810-26-000073"], ["74.0%, plus or minus 50 basis points"]),
    ("q03", "NVDA", "ko", "results", "엔비디아의 2027 회계연도 3분기 데이터센터 매출은 얼마였나요?",
     "$107.6B, 전년 대비 +110%", ["0001045810-26-000088"], ["Data Center revenue for the third quarter was a record $107.6 billion",
      "Data Center revenue of $107.6 billion", "Third-quarter revenue was $107.6 billion", "Data Center | $107.6"]),
    ("q04", "NVDA", "ko", "quote", "엔비디아 경영진은 Vera Rubin 출시 초기 반응을 어떻게 평가했나요?",
     "explosive start", ["0001045810-26-000088"], ["Vera Rubin is off to an explosive start"]),
    ("q05", "AMZN", "ko", "guidance", "아마존의 2026년 4분기 순매출 가이던스는?",
     "$240.0B~$247.0B", ["0001018724-26-000038"], ["between $240.0 billion and $247.0 billion"]),
    ("q06", "AMZN", "en", "results", "How much did AWS segment sales grow in Q3 2026?",
     "+39%, $46.0B", ["0001018724-26-000038", "0001018724-26-000040"], ["AWS segment sales increased 39%", "AWS net sales increased 39.3%", "over 39% year-over-year revenue growth",
      "AWS sales increased 39% in Q3 2026"]),
    ("q07", "AMZN", "ko", "quote", "앤디 재시는 AWS의 2027~2028년 매출 성장률을 어떻게 전망했나요?",
     "두 해 모두 40% 이상", ["0001018724-26-000038"], ["projected revenue growth rates of over 40%"]),
    ("q08", "META", "ko", "guidance", "메타의 2026년 4분기 매출 전망 범위는?",
     "$73B~$76B", ["0001628280-26-066700"], ["fourth quarter 2026 total revenue to be in the range of $73-76 billion"]),
    ("q09", "META", "ko", "guidance", "메타가 2026년 연간 비용 전망을 올린 이유는 무엇인가요?",
     "3분기 소송 관련 비용 $9.9B 반영", ["0001628280-26-066700"], ["$9.9 billion charge related to legal proceedings"]),
    ("q10", "META", "en", "strategy", "Does Meta plan to keep investing aggressively in AI next year?",
     "2027에도 공격적 투자 지속", ["0001628280-26-066700"], ["expect to continue investing aggressively"]),
    ("q11", "WMT", "ko", "guidance", "월마트의 2027 회계연도 조정 EPS 가이던스는 11월에 얼마로 바뀌었나요?",
     "$2.84~$2.89", ["0000104169-26-000168"], ["$2.84 to $2.89"]),
    ("q12", "WMT", "ko", "guidance", "월마트 3분기 매출 가이던스에 플립카트 빅 빌리언 데이즈가 어떤 영향을 주나요?",
     "3분기·4분기 시점 이동으로 성장률 100bp 이상 역풍", ["0000104169-26-000145"], ["Big Billion Days between Q3 and Q4"]),
    ("q13", "WMT", "en", "results", "How fast did Walmart U.S. eCommerce grow in Q3 FY27?",
     "+23%", ["0000104169-26-000168"], ["Walmart U.S. eCommerce grew 23%", "eCommerce sales increased 23%", "+3.6%; eCommerce +23%"]),
    ("q14", "LLY", "ko", "guidance", "일라이 릴리는 10월에 2026년 매출 가이던스를 얼마로 올렸나요?",
     "$91B~$92B", ["0000059478-26-000104"], ["$91 to $92 billion"]),
    ("q15", "LLY", "ko", "results", "일라이 릴리의 2026년 3분기 마운자로 매출은 얼마였나요?",
     "$10,723M, +65%", ["0000059478-26-000104"], ["Mounjaro | $ | 10,723", "worldwide Mounjaro revenue increased 65%"]),
    ("q16", "HD", "ko", "guidance", "홈디포의 2026 회계연도 동일점포 매출 성장 가이던스(11월 갱신)는?",
     "약 1.4%", ["0000354950-26-000184"], ["Comparable sales growth of approximately 1.4%"]),
    ("q17", "HD", "en", "results", "What were Home Depot's comparable sales in the third quarter of fiscal 2026?",
     "+2.2%", ["0000354950-26-000184", "0001628280-26-075287"],
     ["Comparable sales for the third quarter of fiscal 2026 increased 2.2%", "Comparable sales (% change) | 2.2",
      "comparable sales for the third quarter of fiscal 2026 increased 2.2%"]),
    ("q18", "CRM", "ko", "guidance", "세일즈포스가 8월에 올린 2027 회계연도 연간 매출 가이던스는?",
     "$46.1B~$46.4B", ["0001108524-26-000187"], ["$46.1 billion to $46.4 billion", "$46.1 - $46.4 billion"]),
    ("q19", "PG", "ko", "guidance", "P&G의 2027 회계연도 core EPS 전망 범위는?",
     "$6.89~$7.11 (중간값 $7.00)", ["0000080424-26-000250", "0000080424-26-000093"], ["$6.89 to $7.11"]),
    ("q20", "PG", "ko", "results", "P&G의 2027 회계연도 1분기 유기적 매출 성장률은?",
     "+4%", ["0000080424-26-000250"], ["Organic Sales +4.0%", "also increased four percent"]),
]


def find_relevant(conn, accessions, phrases):
    rows = conn.execute(
        "select id, accession, section, text from document_chunk where accession = any(%s) order by id",
        (accessions,),
    ).fetchall()
    return [(i, acc, sec) for i, acc, sec, text in rows if any(p in text for p in phrases)]


def main():
    missing = []
    with connect() as conn, OUT.open("w", encoding="utf-8") as f:
        for qid, ticker, lang, qtype, question, answer, accessions, phrases in QUESTIONS:
            hits = find_relevant(conn, accessions, phrases)
            if not hits:
                missing.append(qid)
            item = {
                "qid": qid, "ticker": ticker, "lang": lang, "type": qtype,
                "question": question, "answer": answer,
                "relevant_ids": [h[0] for h in hits],
                "relevant_sections": sorted({h[2] for h in hits}),
                "accessions": accessions, "phrases": phrases,
            }
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
            print(f"{qid} {ticker:<5} {lang} {qtype:<9} 정답 {len(hits)}개 {item['relevant_ids']}")
    print(f"\n{len(QUESTIONS)}개 → {OUT}")
    if missing:
        raise SystemExit(f"정답 문단을 찾지 못한 질문: {missing} (공시 번호나 문구 확인)")


if __name__ == "__main__":
    main()
