"""Choosing a category and obtaining an article for a new session."""

import logging
import threading
from collections import defaultdict
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from . import usage
from .config import CATEGORIES, get_settings
from .models import Article, Level, PracticeSession, Question, StoredStory, utcnow
from .providers import Providers
from .providers.base import ProviderError, SourceRejected, Story

log = logging.getLogger(__name__)

MAX_SOURCE_ATTEMPTS = 3
# Stored stories older than this are news no longer, and are dropped unused.
STORY_MAX_AGE = timedelta(days=30)

# One generation per category at a time. A request and the background pool working on
# the same category would otherwise search at the same moment and pick the same story.
_category_locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)


def category_order(db: Session, user_id: int) -> list[str]:
    """Categories in the order to practise next: never-used first, then least recently used."""
    rows = db.exec(
        select(Article.category, PracticeSession.created_at)
        .join(PracticeSession, col(PracticeSession.article_id) == col(Article.id))
        .where(PracticeSession.user_id == user_id)
        .order_by(col(PracticeSession.created_at))
    ).all()
    last_used = {category: created_at for category, created_at in rows}
    unused = [c for c in CATEGORIES if c not in last_used]
    return unused + sorted(last_used, key=lambda c: last_used[c])


def pick_category(db: Session, user_id: int) -> str:
    return category_order(db, user_id)[0]


def _next_story(db: Session, providers: Providers, category: str, rejected: list[str]) -> StoredStory:
    """A stored story for this category, or a fresh search that stores several."""
    db.exec(delete(StoredStory).where(col(StoredStory.created_at) < utcnow() - STORY_MAX_AGE))
    db.commit()
    stored = db.exec(
        select(StoredStory).where(StoredStory.category == category).order_by(col(StoredStory.created_at))
    ).first()
    if stored is not None:
        return stored

    settings = get_settings()
    # Avoid stories already written up, and ones stored for any category.
    avoid_titles = list(
        db.exec(
            select(Article.title).order_by(col(Article.created_at).desc()).limit(settings.avoid_recent_titles)
        ).all()
    ) + list(db.exec(select(StoredStory.headline)).all())
    used_urls = [
        url
        for url in [
            *db.exec(select(Article.source_url)).all(),
            *db.exec(select(StoredStory.source_url)).all(),
        ]
        if url
    ] + rejected

    found: list[Story] = providers.articles.find_stories(category, avoid_titles, used_urls)
    stories = [StoredStory(category=category, **story.model_dump()) for story in found]
    for story in stories:
        db.add(story)
    db.commit()
    log.info("Stored %d stories for %s from one search", len(stories), category)
    return stories[0]


def generate_article(db: Session, providers: Providers, category: str, level: Level) -> Article:
    """Write one article with its questions and store it, unused.

    The article comes from a stored story when there is one, which skips the costly web
    search; otherwise one search finds several stories and the rest are stored for later.
    Writing takes a while, so another article may claim the same source meanwhile; when
    that happens, or the provider picks a used source, try again with it excluded.
    """
    rejected: list[str] = []
    with _category_locks[category]:
        for attempt in range(1, MAX_SOURCE_ATTEMPTS + 1):
            with usage.collect() as spent:
                try:
                    story = _next_story(db, providers, category, rejected)
                    generated = providers.articles.write_article(
                        Story(source_url=story.source_url, headline=story.headline, notes=story.notes), level
                    )
                except SourceRejected as error:
                    # A failed attempt still cost money, so its usage is kept, unlinked.
                    db.rollback()
                    usage.save(db, spent)
                    log.info("Article attempt %d rejected: %s", attempt, error)
                    if error.url:
                        rejected.append(error.url)
                    continue
                except Exception:
                    db.rollback()
                    usage.save(db, spent)
                    raise

            article = Article(
                category=category,
                level=level,
                title=generated.title,
                summary=generated.summary,
                body=generated.body,
                source_url=generated.source_url,
                key_points=generated.key_points,
                model_summary=generated.model_summary,
            )
            try:
                # The story is used up once it becomes an article.
                db.delete(story)
                db.flush()
                db.add(article)
                db.flush()
                for position, question in enumerate(generated.questions, start=1):
                    db.add(
                        Question(
                            article_id=article.id,
                            position=position,
                            type=question.type,
                            text=question.text,
                            expected_answer=question.expected_answer,
                            model_answer=question.model_answer,
                        )
                    )
                db.commit()
            except IntegrityError:
                # Another article took this source while this one was being written.
                db.rollback()
                db.exec(delete(StoredStory).where(StoredStory.id == story.id))
                db.commit()
                usage.save(db, spent)
                log.info(
                    "Article attempt %d lost its source to another article: %s", attempt, generated.source_url
                )
                if generated.source_url:
                    rejected.append(generated.source_url)
                continue
            usage.save(db, spent, article_id=article.id)
            db.refresh(article)
            return article
    raise ProviderError(
        "Could not find an unused source for a new article. Try again, or pick another topic."
    )


def _ready_article(db: Session, category: str, level: Level) -> Article | None:
    return db.exec(
        select(Article)
        .where(col(Article.used_at).is_(None), Article.category == category, Article.level == level)
        .order_by(col(Article.created_at))
    ).first()


def acquire_article(db: Session, providers: Providers, category: str, level: Level) -> Article:
    """Take a ready article from the pool, or generate one now if none matches."""
    article = _ready_article(db, category, level)
    if article is None:
        with _category_locks[category]:
            # The pool may have finished an article for this category while we waited.
            article = _ready_article(db, category, level) or generate_article(db, providers, category, level)
    article.used_at = utcnow()
    db.add(article)
    db.commit()
    db.refresh(article)
    return article
