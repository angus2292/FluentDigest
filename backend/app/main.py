from contextlib import asynccontextmanager

from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlmodel import Session

from alembic import command

from .config import BACKEND_DIR, get_settings
from .db import get_engine
from .models import DEFAULT_USER_ID, User
from .pool import pool
from .providers.base import ProviderError
from .routers import sessions


def migrate() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")


def seed_default_user() -> None:
    with Session(get_engine()) as db:
        if db.get(User, DEFAULT_USER_ID) is None:
            db.add(User(id=DEFAULT_USER_ID, name="local"))
            db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    migrate()
    seed_default_user()
    settings = get_settings()
    # Fake articles are instant and identical, so pooling them would only add duplicates.
    pooling = not settings.fake_providers and settings.article_pool_size > 0
    if pooling:
        pool.start()
    yield
    if pooling:
        pool.stop()


def create_app() -> FastAPI:
    app = FastAPI(title="Oral summary practice", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(sessions.router, prefix="/api")

    @app.exception_handler(ProviderError)
    def provider_error(request: Request, exc: ProviderError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    return app


app = create_app()
