
import time

from google import genai
from google.genai import errors, types

from app.core.config import env       # #4 병합 전이면: import os 후 os.getenv 사용

MODEL = "gemini-embedding-001"
DIM = 768
BATCH_SIZE = 100      # 결정 1
MAX_RETRIES = 5     # 결정 2
BASE_WAIT = 2       # 결정 2 (초)

_client = genai.Client(api_key=env("GEMINI_API_KEY"))

def _embed_batch(batch: list[str], task: str) -> list[list[float]]:
    for attempt in range(MAX_RETRIES):
        try:
            result = _client.models.embed_content(
                model=MODEL,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type=task,
                    output_dimensionality=DIM,
                ),
            )
            return [e.values for e in result.embeddings]
        except errors.APIError as e:
            if e.code not in (429, 500, 503):   # 다시 보내도 소용없는 에러
                raise
            wait = BASE_WAIT * 2 ** attempt                           # 결정 2: 몇 초 쉴지 (attempt 활용)
            print(f"  {e.code} 에러, {wait}초 후 재시도 ({attempt + 1}/{MAX_RETRIES})")
            time.sleep(wait)
    raise RuntimeError(f"{MAX_RETRIES}번 시도 후에도 실패")

def embed_texts(texts: list[str], task: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start : start + BATCH_SIZE]
        vectors.extend(_embed_batch(batch, task))
    return vectors

if __name__ == "__main__":
    vecs = embed_texts(["Revenue guidance raised.", "매출 전망 상향", "New cafeteria opened."])
    print(len(vecs), [len(v) for v in vecs])          # 기대: 3 [768, 768, 768]

    many = [f"sentence {i}" for i in range(250)]
    print(len(embed_texts(many)))                      # 기대: 250 (요청 3번)
    print(embed_texts([]))                             # 기대: []