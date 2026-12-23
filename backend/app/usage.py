"""Recording what each call to an external service used and roughly what it cost."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlmodel import Session

from .models import UsageRecord

log = logging.getLogger(__name__)

# US dollars per million tokens: (input, output). Estimates for display only; the
# provider's invoice is the real figure. Update these when prices change.
CLAUDE_PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-haiku-4-5": (1.0, 5.0),
}
CACHE_READ_FACTOR = 0.1
CACHE_WRITE_FACTOR = 1.25
WEB_SEARCH_USD = 0.01
# US dollars per minute of audio.
STT_PRICES = {"whisper-1": 0.006, "gpt-4o-transcribe": 0.006, "gpt-4o-mini-transcribe": 0.003}

_collector: ContextVar[list[UsageRecord] | None] = ContextVar("usage_collector", default=None)


def _price(prices: dict, model: str):
    # Longest match first, so "claude-opus-5-5" is not priced as "claude-opus-5".
    for name in sorted(prices, key=len, reverse=True):
        if model.startswith(name):
            return prices[name]
    return None


def claude_cost(
    model: str, input_tokens: int, output_tokens: int, cache_read: int, cache_write: int, web_searches: int
) -> float | None:
    """Estimated cost in US dollars, or None for a model with no known price."""
    price = _price(CLAUDE_PRICES, model)
    if price is None:
        return None
    input_price, output_price = price
    tokens = (
        input_tokens * input_price
        + cache_read * input_price * CACHE_READ_FACTOR
        + cache_write * input_price * CACHE_WRITE_FACTOR
        + output_tokens * output_price
    )
    return round(tokens / 1_000_000 + web_searches * WEB_SEARCH_USD, 6)


def stt_cost(model: str, audio_seconds: float) -> float | None:
    price = _price(STT_PRICES, model)
    return None if price is None else round(audio_seconds / 60 * price, 6)


def record(usage: UsageRecord) -> None:
    """Log one call's usage and hand it to the caller collecting usage, if any."""
    log.info(
        "usage kind=%s model=%s in=%d out=%d searches=%d audio=%.1fs cost=%s",
        usage.kind,
        usage.model,
        usage.input_tokens,
        usage.output_tokens,
        usage.web_searches,
        usage.audio_seconds,
        "unknown" if usage.cost_usd is None else f"${usage.cost_usd:.4f}",
    )
    collected = _collector.get()
    if collected is not None:
        collected.append(usage)


@contextmanager
def collect() -> Iterator[list[UsageRecord]]:
    """Gather the usage of every provider call made inside the block, in this thread."""
    records: list[UsageRecord] = []
    token = _collector.set(records)
    try:
        yield records
    finally:
        _collector.reset(token)


def save(
    db: Session, records: list[UsageRecord], *, session_id: int | None = None, article_id: int | None = None
):
    """Store collected usage, linked to the session or article it was spent on."""
    for usage in records:
        usage.session_id = session_id
        usage.article_id = article_id
        db.add(usage)
    db.commit()
    records.clear()
