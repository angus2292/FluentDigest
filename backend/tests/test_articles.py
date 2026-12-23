import pytest
from sqlmodel import Session, select

from app import db
from app.articles import generate_article
from app.models import Article, Level, StoredStory
from app.providers import Providers
from app.providers.base import ProviderError, SourceRejected, Story
from app.providers.fake import FakeArticleProvider, FakeEvaluator, FakeSTTProvider


class ScriptedArticles:
    """Each search returns the next scripted list of source URLs, or raises a scripted error."""

    def __init__(self, searches, on_write=None):
        self.searches = list(searches)
        self.search_calls: list[list[str]] = []
        self.written: list[str | None] = []
        self.on_write = on_write

    def find_stories(self, category, avoid_titles, used_urls):
        self.search_calls.append(list(used_urls))
        step = self.searches.pop(0)
        if isinstance(step, Exception):
            raise step
        return [Story(source_url=url, headline=f"story at {url}", notes="FACTS:\n- f") for url in step]

    def write_article(self, story, level):
        self.written.append(story.source_url)
        if self.on_write:
            self.on_write(story.source_url)
        article = FakeArticleProvider().write_article(story, level)
        article.source_url = story.source_url
        return article


def _providers(articles) -> Providers:
    return Providers(articles, FakeSTTProvider(), FakeEvaluator())


def _urls(session: Session) -> list[str]:
    return sorted(session.exec(select(Article.source_url)).all())


def test_one_search_serves_several_articles(client):
    articles = ScriptedArticles(
        [["https://news.example/1", "https://news.example/2", "https://news.example/3"]]
    )
    with Session(db.get_engine()) as session:
        for _ in range(3):
            generate_article(session, _providers(articles), "science", Level.medium)
        assert len(articles.search_calls) == 1
        assert articles.written == [
            "https://news.example/1",
            "https://news.example/2",
            "https://news.example/3",
        ]
        assert session.exec(select(StoredStory)).all() == []


def test_stored_stories_belong_to_their_category(client):
    articles = ScriptedArticles(
        [["https://news.example/s1", "https://news.example/s2"], ["https://news.example/h1"]]
    )
    with Session(db.get_engine()) as session:
        generate_article(session, _providers(articles), "science", Level.easy)
        generate_article(session, _providers(articles), "history", Level.easy)
        assert len(articles.search_calls) == 2
        assert [s.category for s in session.exec(select(StoredStory)).all()] == ["science"]
        # Sources already stored are not offered to the next search.
        assert "https://news.example/s2" in articles.search_calls[1]


def test_old_stories_expire(client):
    from datetime import timedelta

    from app.models import utcnow

    articles = ScriptedArticles([["https://news.example/fresh"]])
    with Session(db.get_engine()) as session:
        session.add(
            StoredStory(
                category="science",
                source_url="https://news.example/stale",
                headline="old",
                notes="FACTS:\n- f",
                created_at=utcnow() - timedelta(days=45),
            )
        )
        session.commit()
        article = generate_article(session, _providers(articles), "science", Level.medium)
        assert article.source_url == "https://news.example/fresh"


def test_retries_when_another_article_takes_the_source_first(client):
    """The source is free when writing starts but taken by the time the article is stored."""
    taken = "https://news.example/story"

    def claim_source(url):
        if url == taken:
            with Session(db.get_engine()) as other:
                other.add(
                    Article(
                        category="history",
                        level="easy",
                        title="t",
                        summary="s",
                        body="b",
                        source_url=taken,
                        key_points=["k"],
                    )
                )
                other.commit()

    articles = ScriptedArticles([[taken], ["https://news.example/other"]], on_write=claim_source)
    with Session(db.get_engine()) as session:
        article = generate_article(session, _providers(articles), "science", Level.easy)
        assert article.source_url == "https://news.example/other"
        assert _urls(session) == ["https://news.example/other", taken]
        assert session.exec(select(StoredStory)).all() == []
    # The second search was told to avoid the source that was lost.
    assert taken in articles.search_calls[1]


def test_retries_when_the_provider_rejects_its_source(client):
    articles = ScriptedArticles(
        [SourceRejected("reused", "https://news.example/used"), ["https://news.example/fresh"]]
    )
    with Session(db.get_engine()) as session:
        article = generate_article(session, _providers(articles), "science", Level.medium)
        assert article.source_url == "https://news.example/fresh"
    assert "https://news.example/used" in articles.search_calls[1]


def test_gives_up_with_a_clear_error_after_repeated_rejections(client):
    articles = ScriptedArticles([SourceRejected("bad source")] * 3)
    with Session(db.get_engine()) as session, pytest.raises(ProviderError, match="unused source"):
        generate_article(session, _providers(articles), "science", Level.medium)
    assert len(articles.search_calls) == 3
