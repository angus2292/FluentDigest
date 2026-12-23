"""Background pool of ready articles, so starting a session does not wait on web search."""

import logging
import threading

from sqlmodel import Session, col, func, select

from .articles import category_order, generate_article
from .config import get_settings
from .db import get_engine
from .models import DEFAULT_USER_ID, Article, Level
from .providers import get_providers

log = logging.getLogger(__name__)

POOL_LEVEL = Level.medium
RETRY_SECONDS = 60


class ArticlePool:
    def __init__(self) -> None:
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="article-pool", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def refill(self) -> None:
        """Called after a session takes an article."""
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                while not self._stop.is_set() and self.fill_one():
                    pass
                delay = None
            except Exception:
                log.exception("Article pool refill failed; retrying in %ss", RETRY_SECONDS)
                delay = RETRY_SECONDS
            self._wake.wait(delay)

    def fill_one(self) -> bool:
        """Generate one article if the pool is below its target. Returns whether it did."""
        with Session(get_engine()) as db:
            ready = db.exec(
                select(Article.category).where(col(Article.used_at).is_(None), Article.level == POOL_LEVEL)
            ).all()
            if len(ready) >= get_settings().article_pool_size:
                return False
            # Prepare the categories "Surprise me" will pick next, skipping ones already waiting.
            candidates = [c for c in category_order(db, DEFAULT_USER_ID) if c not in ready]
            category = (candidates or category_order(db, DEFAULT_USER_ID))[0]
            article = generate_article(db, get_providers(), category, POOL_LEVEL)
            log.info("Pooled article %s: %s (%s)", article.id, article.title, category)
            return True


def ready_count(db: Session) -> int:
    return db.exec(select(func.count()).select_from(Article).where(col(Article.used_at).is_(None))).one()


pool = ArticlePool()
