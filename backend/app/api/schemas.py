"""API 응답 모양 (B 작성 12-10, D 소유 폴더. 화면에서 필요하면 D가 바꾼다. 바꿀 때는 COLLAB 3.3에 먼저)."""
from datetime import date

from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    id: int = Field(description="document_chunk.id")
    accession: str
    section: str = Field(description="outlook / results / quote / mdna / business / other")
    similarity: float = Field(description="1 - 코사인 거리. 클수록 질문과 가깝다")
    filed_at: date
    url: str | None = Field(description="SEC 원문 주소")
    text: str


class SearchResponse(BaseModel):
    ticker: str
    since: date | None = Field(description="이 날짜 이후 공시만 검색. null이면 전체")
    hits: list[SearchHit]
    service_status: str | None = Field(None, description="결과가 없을 때만: service / limited / excluded ...")
    reason: str | None = Field(None, description="결과가 없을 때만: 서비스 상태의 이유")


class AskRequest(BaseModel):
    question: str = Field(min_length=2, examples=["다음 분기 매출 가이던스는 얼마인가요?"])
    ticker: str = Field(examples=["NVDA"])
    all_dates: bool = Field(False, description="true면 기간 제한 없이 전체 공시 검색 (기본: 최근 6개월)")


class Source(BaseModel):
    n: int = Field(description="답변 속 [n] 번호")
    chunk_id: int
    accession: str
    filed_at: date
    section: str
    similarity: float
    url: str | None
    text: str


class AskResponse(BaseModel):
    question: str
    ticker: str
    answer: str = Field(description="근거 번호 [n]이 붙은 한국어 답변")
    sources: list[Source]
    cited: list[int] = Field(description="답변에 실제로 쓰인 근거 번호")
    model: str | None
    since: date | None


class Evidence(BaseModel):
    chunk_id: int
    ticker: str | None
    accession: str
    form: str
    filed_at: date
    section: str
    url: str | None
    text: str
