from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent

CATEGORIES = [
    "science",
    "technology",
    "health",
    "environment",
    "business",
    "history",
    "culture",
    "society",
    "sport",
    "space",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_DIR / ".env", extra="ignore")

    fake_providers: bool = True

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"

    stt_api_key: str = ""
    stt_base_url: str = "https://api.openai.com/v1"
    stt_model: str = "gpt-4o-mini-transcribe"

    database_url: str = f"sqlite:///{BACKEND_DIR / 'data' / 'oral.db'}"
    data_dir: Path = BACKEND_DIR / "data"

    article_pool_size: int = 5
    avoid_recent_titles: int = 20
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
