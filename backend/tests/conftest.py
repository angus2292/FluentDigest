import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import get_settings
from app.providers import get_providers


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_PROVIDERS", "1")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_providers.cache_clear()
    db.set_engine(None)

    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client

    db.set_engine(None)
    get_settings.cache_clear()
    get_providers.cache_clear()
