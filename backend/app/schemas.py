from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel

from .models import Level, QuestionType, SessionStatus

# SQLite returns naive datetimes; mark them as UTC so clients parse them correctly.
UtcDatetime = Annotated[datetime, AfterValidator(lambda d: d if d.tzinfo else d.replace(tzinfo=UTC))]

Item = Literal["summary", "1", "2", "3"]
ITEMS: tuple[Item, ...] = ("summary", "1", "2", "3")


class Meta(BaseModel):
    categories: list[str]
    levels: list[Level]
    fake_providers: bool


class SessionCreate(BaseModel):
    category: str | None = None
    level: Level | None = None


class ArticleOut(BaseModel):
    title: str
    body: str
    category: str
    level: Level
    source_url: str | None
    # Proper names in the body, shown as a memory aid while answering.
    names: list[str] = []


class QuestionOut(BaseModel):
    position: int
    type: QuestionType
    # Sent so the browser can read it aloud; the answer screen never renders it.
    text: str


class AnswerOut(BaseModel):
    item: Item
    transcript: str
    # Set on upload when the transcript is much shorter than the recording suggests.
    possibly_incomplete: bool = False


class ItemEvaluation(BaseModel):
    item: Item
    transcript: str
    scores: dict[str, int]
    advice: str
    # What a good answer contains; null for the summary, which uses key_points.
    expected_answer: str | None = None
    # A demonstration answer in natural speech; null for the summary and for older questions.
    model_answer: str | None = None


class EvaluationOut(BaseModel):
    summary: ItemEvaluation
    questions: list[ItemEvaluation]
    key_points: list[str]
    # Null for older articles, which only have key points.
    model_summary: str | None
    overall_score: float
    overall_advice: str


class SessionOut(BaseModel):
    id: int
    status: SessionStatus
    created_at: UtcDatetime
    article: ArticleOut
    questions: list[QuestionOut]


class SessionDetail(SessionOut):
    answers: list[AnswerOut]
    evaluation: EvaluationOut | None


class SessionListItem(BaseModel):
    id: int
    status: SessionStatus
    created_at: UtcDatetime
    title: str
    category: str
    level: Level
    overall_score: float | None
    # Mean score per criterion across the session's answers; null until evaluated.
    criterion_scores: dict[str, float] | None


class UsageOut(BaseModel):
    created_at: UtcDatetime
    kind: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    web_searches: int
    audio_seconds: float
    cost_usd: float | None
    session_id: int | None
    article_id: int | None


class UsageTotals(BaseModel):
    kind: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    web_searches: int = 0
    audio_seconds: float = 0
    cost_usd: float = 0


class UsageSummary(BaseModel):
    # Estimated from list prices; the providers' invoices are the real figures.
    total_cost_usd: float
    # Calls whose model has no known price and so are missing from the total.
    unpriced_calls: int
    by_kind: list[UsageTotals]
    recent: list[UsageOut]
