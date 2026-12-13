"""API 응답 모양 (B 작성 12-10, D 소유 폴더. 화면에서 필요하면 D가 바꾼다. 바꿀 때는 COLLAB 3.3에 먼저)."""
from datetime import date, datetime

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


# ---------------------------------------------------------------- 종목·포트폴리오 (D, 12-12. COLLAB 3.4)
class TickerInfo(BaseModel):
    ticker: str
    exchange: str | None
    cik: str
    name: str
    service_status: str = Field(description="service / limited / pending / excluded")
    service_reason: str | None
    guidance_grade: str | None = Field(description="A / B / N / X / null(미조사)")
    is_featured: bool = Field(description="판정·리스크가 있는 주요 종목")


class TickerSearchResponse(BaseModel):
    q: str
    results: list[TickerInfo]


class TickerBrowseResponse(BaseModel):
    results: list[TickerInfo]
    next: str | None = Field(description="다음 쪽을 받을 때 after에 넣는 티커. 마지막 쪽이면 null")


class Risk(BaseModel):
    risk_status: str = Field(description="graded 등급 산정 / pending 판정 대기 / not_covered 서비스 외")
    risk_grade: str | None = Field(None, description="low / medium / high. graded일 때만")
    risk_reason: str | None = Field(None, description="등급이 없을 때의 사유 문구")
    as_of: date | None = None
    credibility: float | None = None
    hit_rate: float | None = None
    n_judged: int | None = None
    style: str | None = Field(None, description="accurate / conservative / aggressive / mixed")
    risk_likelihood: int | None = None
    risk_impact: int | None = None
    counts: dict[str, int] | None = Field(None, description="판정 대기일 때: guidance, pending, reference, judged")


class GuidanceHistory(BaseModel):
    guidance_id: int
    announced_at: date
    value_low: float | None
    value_high: float | None
    value_point: float | None
    source_chunk_id: int | None
    change: str = Field(description="first 최초 / maintain 유지 / up 상향 / down 하향 / changed 범위 변경")


class VerdictOut(BaseModel):
    status: str = Field(description="above / within / below / pending / reference")
    surprise_pct: float | None = Field(description="가운데 값 대비 %. 성장률 가이던스는 %p")
    distance_grade: int | None
    progress_pct: float | None
    evidence_chunk_ids: list[int]
    judged_at: datetime | None
    actual_value: float | None = Field(description="판정에 쓰인 실적 값 (가이던스와 같은 단위)")
    actual_form: str | None
    actual_filed_at: date | None


class GuidanceGroup(BaseModel):
    guidance_id: int = Field(description="가장 최근 발표 행의 id")
    metric: str
    metric_label: str
    direction: int = Field(description="1 클수록 좋음 / -1 작을수록 좋음(비용) / 0 중립")
    basis: str
    segment: str | None
    period_label: str
    period_start: date | None
    period_end: date | None
    value_type: str
    value_low: float | None
    value_high: float | None
    value_point: float | None
    unit: str | None
    quote: str
    announced_at: date
    source_accession: str
    source_chunk_id: int | None
    source_url: str | None
    history: list[GuidanceHistory]
    verdict: VerdictOut


class CompanyReport(BaseModel):
    company: TickerInfo
    risk: Risk
    guidance: list[GuidanceGroup]


class PortfolioRequest(BaseModel):
    tickers: list[str] = Field(min_length=1, max_length=20, examples=[["NVDA", "META", "HD", "AAPL"]])


class UserInfo(BaseModel):
    id: str = Field(description="user1 / user2 / user3")
    name: str


class UserPortfolioRequest(BaseModel):
    tickers: list[str] = Field(max_length=20, examples=[["NVDA", "META", "HD"]])


class Holding(BaseModel):
    ticker: str
    found: bool = Field(description="false면 종목 목록에 없는 티커")
    company: TickerInfo | None = None
    risk: Risk


class PortfolioResponse(BaseModel):
    as_of: date | None
    holdings: list[Holding]
    summary: dict[str, int] = Field(description="high, medium, low, pending, not_covered 종목 수")


class ActualPoint(BaseModel):
    fiscal_year: int | None
    fiscal_period: str | None
    period_end: date
    value: float
    unit: str


class ActualSeries(BaseModel):
    ticker: str
    metric: str
    metric_label: str
    unit: str | None
    points: list[ActualPoint]


class ServiceStatus(BaseModel):
    status: str
    as_of: date | None = Field(description="판정·점수 기준일 (score.as_of 최신)")
    last_collected_at: datetime | None
