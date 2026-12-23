from types import SimpleNamespace

from sqlmodel import Session, select

from app import db, usage
from app.articles import generate_article
from app.models import Level, UsageRecord
from app.providers import Providers, get_providers
from app.providers.base import SourceRejected, Story
from app.providers.claude import _ClaudeProvider
from app.providers.fake import FakeArticleProvider, FakeEvaluator, FakeSTTProvider
from app.schemas import ITEMS


def test_claude_cost_uses_the_most_specific_price():
    # 1M input and 1M output on Opus 5.5 is $4 + $20; two web searches add $0.02.
    assert usage.claude_cost("claude-opus-5-5", 1_000_000, 1_000_000, 0, 0, 2) == 24.02
    assert usage.claude_cost("claude-opus-5", 1_000_000, 0, 0, 0, 0) == 5.0
    assert usage.claude_cost("claude-sonnet-5-5", 500_000, 100_000, 0, 0, 0) == 2.0
    assert usage.claude_cost("some-future-model", 1, 1, 0, 0, 0) is None
    assert usage.stt_cost("whisper-1", 90) == 0.009
    assert usage.stt_cost("other-stt", 90) is None


def test_claude_call_records_tokens_searches_and_the_answering_model():
    message = SimpleNamespace(
        model="claude-opus-4-8",
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=200,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=None,
            server_tool_use=SimpleNamespace(web_search_requests=3),
        ),
    )
    with usage.collect() as spent:
        _ClaudeProvider._record("research", message)
    (record,) = spent
    assert (record.kind, record.model, record.input_tokens, record.output_tokens) == (
        "research",
        "claude-opus-4-8",
        1000,
        200,
    )
    assert record.web_searches == 3
    # $5 and $25 per million tokens, plus three searches.
    assert record.cost_usd == round(1000 * 5 / 1e6 + 200 * 25 / 1e6 + 0.03, 6)


class SpendingArticles:
    """Records usage like the real provider; the first search fails."""

    def __init__(self):
        self.searches = 0

    def find_stories(self, category, avoid_titles, used_urls):
        self.searches += 1
        usage.record(UsageRecord(kind="research", model="m", input_tokens=10 * self.searches, cost_usd=0.5))
        if self.searches == 1:
            raise SourceRejected("bad source")
        return [Story(source_url=f"https://news.example/{i}", headline="h", notes="n") for i in range(2)]

    def write_article(self, story, level):
        usage.record(UsageRecord(kind="write", model="m", output_tokens=7, cost_usd=0.25))
        article = FakeArticleProvider().write_article(story, level)
        article.source_url = story.source_url
        return article


def test_article_usage_is_saved_including_failed_attempts(client):
    providers = Providers(SpendingArticles(), FakeSTTProvider(), FakeEvaluator())
    with Session(db.get_engine()) as session:
        article = generate_article(session, providers, "science", Level.medium)
        records = session.exec(select(UsageRecord).order_by(UsageRecord.id)).all()
        assert [(r.kind, r.input_tokens, r.article_id) for r in records] == [
            ("research", 10, None),
            ("research", 20, article.id),
            ("write", 0, article.id),
        ]
        # The second article comes from the stored story: writing only, no search.
        second = generate_article(session, providers, "science", Level.medium)
        assert providers.articles.searches == 2
        last = session.exec(select(UsageRecord).order_by(UsageRecord.id.desc())).first()
        assert (last.kind, last.article_id) == ("write", second.id)

    summary = client.get("/api/usage").json()
    assert summary["total_cost_usd"] == 1.5
    assert {t["kind"]: t["calls"] for t in summary["by_kind"]} == {"research": 2, "write": 2}


def test_transcription_and_evaluation_usage_is_linked_to_the_session(client, monkeypatch):
    from app.config import get_settings

    session = client.post("/api/sessions", json={}).json()
    # Fake mode records nothing, so pretend the real services are on for the uploads.
    monkeypatch.setattr(get_settings(), "fake_providers", False)
    # Pin the model so the expected cost does not depend on the local .env.
    monkeypatch.setattr(get_settings(), "stt_model", "whisper-1")
    for item in ITEMS:
        client.post(
            f"/api/sessions/{session['id']}/answers/{item}",
            files={"audio": ("a.webm", b"audio", "audio/webm")},
            data={"seconds": "30"},
        )

    def evaluate(data):
        usage.record(UsageRecord(kind="evaluate", model="m", input_tokens=5, cost_usd=0.1))
        return FakeEvaluator().evaluate(data)

    monkeypatch.setattr(get_providers().evaluator, "evaluate", evaluate)
    client.post(f"/api/sessions/{session['id']}/evaluate")

    summary = client.get("/api/usage").json()
    by_kind = {t["kind"]: t for t in summary["by_kind"]}
    assert by_kind["transcribe"]["calls"] == 4
    assert by_kind["transcribe"]["audio_seconds"] == 120
    # Four 30-second clips at $0.006 a minute.
    assert by_kind["transcribe"]["cost_usd"] == 0.012
    assert by_kind["evaluate"]["calls"] == 1
    assert all(r["session_id"] == session["id"] for r in summary["recent"])

    # Deleting the session keeps its usage history.
    client.delete(f"/api/sessions/{session['id']}")
    assert len(client.get("/api/usage").json()["recent"]) == 5
