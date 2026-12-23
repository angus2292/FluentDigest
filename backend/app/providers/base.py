from typing import Protocol

from pydantic import BaseModel, Field

from ..models import QuestionType

SUMMARY_CRITERIA = ("accuracy", "coverage", "concision", "own_words")
QUESTION_CRITERIA = ("accuracy", "completeness")


class ProviderError(Exception):
    """An external service failed or returned something unusable."""


class SourceRejected(ProviderError):
    """The provider chose a source that cannot be used; worth trying again with it excluded."""

    def __init__(self, message: str, url: str | None = None) -> None:
        super().__init__(message)
        self.url = url


class GeneratedQuestion(BaseModel):
    type: QuestionType
    text: str
    expected_answer: str
    model_answer: str = ""


class Story(BaseModel):
    """Research notes for one news story, enough to write an article from."""

    source_url: str | None = None
    headline: str
    notes: str


class GeneratedArticle(BaseModel):
    title: str
    summary: str
    body: str
    source_url: str | None = None
    key_points: list[str] = Field(min_length=3, max_length=5)
    model_summary: str = ""
    questions: list[GeneratedQuestion] = Field(min_length=3, max_length=3)


class ItemResult(BaseModel):
    scores: dict[str, int]
    advice: str


class EvaluationResult(BaseModel):
    summary: ItemResult
    questions: list[ItemResult] = Field(min_length=3, max_length=3)
    overall_advice: str


class EvaluationInput(BaseModel):
    article_body: str
    key_points: list[str]
    questions: list[GeneratedQuestion]
    # The demonstration shown to the learner, so advice can refer to it.
    model_summary: str = ""
    summary_transcript: str
    question_transcripts: list[str]


class ArticleProvider(Protocol):
    def find_stories(self, category: str, avoid_titles: list[str], used_urls: list[str]) -> list[Story]:
        """Search for several different stories at once; each can become an article later."""
        ...

    def write_article(self, story: Story, level: str) -> GeneratedArticle: ...


class STTProvider(Protocol):
    def transcribe(self, audio: bytes, filename: str, content_type: str, prompt: str = "") -> str:
        """Transcribe English speech. The prompt is text the speech is assumed to follow:
        it steers spelling and style (keeping fillers), and is not an instruction."""
        ...


class Evaluator(Protocol):
    def evaluate(self, data: EvaluationInput) -> EvaluationResult: ...
