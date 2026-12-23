from collections.abc import Iterator

from sqlalchemy import Engine
from sqlmodel import Session, create_engine

from .config import get_settings

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.database_url
        connect_args = {}
        if url.startswith("sqlite"):
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            connect_args = {"check_same_thread": False}
        # pool_pre_ping replaces connections a database server has dropped.
        _engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
    return _engine


def set_engine(engine: Engine | None) -> None:
    global _engine
    _engine = engine


def get_db() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
