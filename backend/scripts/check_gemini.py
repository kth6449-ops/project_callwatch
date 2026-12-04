"""Gemini API 키 연결 점검.

실행 (저장소 최상위 폴더에서):
    source ~/.venvs/callwatch/bin/activate
    python backend/scripts/check_gemini.py

.env의 GEMINI_API_KEY를 읽어 문장 3개를 임베딩하고,
벡터 차원과 문장 사이의 코사인 유사도를 출력한다.
"""

import math
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

MODEL = "gemini-embedding-001"
DIM = 768

SENTENCES = [
    "We expect fourth-quarter revenue between $27.5 billion and $28.5 billion.",
    "4분기 매출은 275억~285억 달러로 예상합니다.",
    "The company opened a new cafeteria at its headquarters.",
]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def main() -> None:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY가 없습니다. .env.example을 .env로 복사하고 키를 넣으세요.")

    client = genai.Client(api_key=key)
    result = client.models.embed_content(
        model=MODEL,
        contents=SENTENCES,
        config=types.EmbedContentConfig(
            task_type="RETRIEVAL_DOCUMENT",
            output_dimensionality=DIM,
        ),
    )
    vectors = [e.values for e in result.embeddings]

    print(f"모델 {MODEL}, 문장 {len(vectors)}개, 차원 {len(vectors[0])}")
    print(f"첫 벡터 앞 5개 값: {[round(v, 4) for v in vectors[0][:5]]}")
    print()
    print(f"영어 전망 ↔ 한국어 전망 : {cosine(vectors[0], vectors[1]):.3f}  (높아야 함)")
    print(f"영어 전망 ↔ 구내식당   : {cosine(vectors[0], vectors[2]):.3f}  (낮아야 함)")


if __name__ == "__main__":
    main()
