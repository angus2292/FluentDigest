from sqlmodel import Session

from app import db
from app.pool import ArticlePool, ready_count


def test_pool_fills_to_target_and_sessions_draw_from_it(client, monkeypatch):
    monkeypatch.setenv("ARTICLE_POOL_SIZE", "2")
    from app.config import get_settings

    get_settings.cache_clear()
    pool = ArticlePool()

    assert pool.fill_one() is True
    assert pool.fill_one() is True
    assert pool.fill_one() is False
    with Session(db.get_engine()) as session:
        assert ready_count(session) == 2

    # "Surprise me" takes a pooled article instead of generating a new one.
    created = client.post("/api/sessions", json={}).json()
    assert created["article"]["category"] == "science"
    with Session(db.get_engine()) as session:
        assert ready_count(session) == 1

    # The pool refills with a category that is not already waiting.
    assert pool.fill_one() is True
    with Session(db.get_engine()) as session:
        assert ready_count(session) == 2


def test_deleting_history_keeps_pooled_articles(client):
    pool = ArticlePool()
    pool.fill_one()
    client.post("/api/sessions", json={"category": "sport"})
    with Session(db.get_engine()) as session:
        assert ready_count(session) == 1

    assert client.delete("/api/sessions").status_code == 204
    with Session(db.get_engine()) as session:
        assert ready_count(session) == 1
