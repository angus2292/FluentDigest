from dataclasses import dataclass
from functools import lru_cache

from ..config import get_settings
from .base import ArticleProvider, Evaluator, STTProvider
from .fake import FakeArticleProvider, FakeEvaluator, FakeSTTProvider


@dataclass
class Providers:
    articles: ArticleProvider
    stt: STTProvider
    evaluator: Evaluator


@lru_cache
def get_providers() -> Providers:
    settings = get_settings()
    if settings.fake_providers:
        return Providers(FakeArticleProvider(), FakeSTTProvider(), FakeEvaluator())
    # Imported here so fake mode never needs these services configured.
    from .claude import ClaudeArticleProvider, ClaudeEvaluator
    from .stt import OpenAICompatibleSTT

    return Providers(
        ClaudeArticleProvider(settings.anthropic_api_key, settings.anthropic_model),
        OpenAICompatibleSTT(settings.stt_api_key, settings.stt_base_url, settings.stt_model),
        ClaudeEvaluator(settings.anthropic_api_key, settings.anthropic_model),
    )
