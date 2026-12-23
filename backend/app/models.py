from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import JSON, Column, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

DEFAULT_USER_ID = 1


def utcnow() -> datetime:
    return datetime.now(UTC)


class Level(StrEnum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class QuestionType(StrEnum):
    detail = "detail"
    inference = "inference"
    opinion = "opinion"


class SessionStatus(StrEnum):
    in_progress = "in_progress"
    evaluated = "evaluated"


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    created_at: datetime = Field(default_factory=utcnow)


class Article(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    category: str = Field(index=True)
    level: str = Field(index=True)
    title: str
    summary: str
    body: str = Field(sa_column=Column(Text, nullable=False))
    source_url: str | None = Field(default=None, unique=True)
    key_points: list[str] = Field(sa_column=Column(JSON, nullable=False))
    # A summary as a fluent speaker would say it; empty for articles made before this existed.
    model_summary: str = Field(default="", sa_column=Column(Text, nullable=False, server_default=""))
    created_at: datetime = Field(default_factory=utcnow)
    # Null while the article waits in the pool; set when a session takes it.
    used_at: datetime | None = Field(default=None, index=True)


class Question(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("article_id", "position"),)

    id: int | None = Field(default=None, primary_key=True)
    article_id: int = Field(foreign_key="article.id", index=True)
    position: int
    type: str
    text: str = Field(sa_column=Column(Text, nullable=False))
    expected_answer: str = Field(sa_column=Column(Text, nullable=False))
    # The answer as a fluent speaker would say it; empty for questions made before this existed.
    model_answer: str = Field(default="", sa_column=Column(Text, nullable=False, server_default=""))


class PracticeSession(SQLModel, table=True):
    __tablename__ = "practice_session"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    article_id: int = Field(foreign_key="article.id")
    status: str = Field(default=SessionStatus.in_progress)
    overall_score: float | None = None
    overall_advice: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=utcnow)
    evaluated_at: datetime | None = None


class Answer(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("session_id", "item"),)

    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="practice_session.id", index=True)
    # "summary", "1", "2" or "3"
    item: str
    audio_path: str
    transcript: str = Field(sa_column=Column(Text, nullable=False))
    scores: dict[str, int] | None = Field(default=None, sa_column=Column(JSON))
    advice: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=utcnow)


class UsageRecord(SQLModel, table=True):
    """One call to an external service: what it used and an estimate of its cost."""

    __tablename__ = "usage_record"

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=utcnow, index=True)
    # "research", "write", "evaluate" or "transcribe"
    kind: str = Field(index=True)
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0
    audio_seconds: float = 0
    # Null when the model has no known price.
    cost_usd: float | None = None
    # Plain ids, not foreign keys: the record outlives a deleted session or article.
    session_id: int | None = Field(default=None, index=True)
    article_id: int | None = Field(default=None, index=True)


class StoredStory(SQLModel, table=True):
    """Research notes waiting to be written into an article, so a search can serve several."""

    __tablename__ = "story"

    id: int | None = Field(default=None, primary_key=True)
    category: str = Field(index=True)
    source_url: str | None = Field(default=None, unique=True)
    headline: str
    notes: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, index=True)
