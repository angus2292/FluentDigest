from types import SimpleNamespace

import pytest

from app.names import proper_names
from app.providers.base import SourceRejected
from app.providers.claude import (
    ClaudeArticleProvider,
    _ArticleDraft,
    _draft_problems,
    _QuestionDraft,
    _searched_urls,
)

QUESTION = _QuestionDraft(text="q", expected_answer="a", model_answer="m")
FACTS = "\n".join(f"- fact number {i} has several words in it" for i in range(6))


def _draft(body: str, points: int = 4, summary_words: int = 75) -> _ArticleDraft:
    return _ArticleDraft(
        title="t",
        one_line_summary="s",
        body=body,
        key_points=["p"] * points,
        model_summary=" ".join(["word"] * summary_words),
        detail_question=QUESTION,
        inference_question=QUESTION,
        opinion_question=QUESTION,
    )


def test_draft_shape_checks():
    paragraph = " ".join(["word"] * 50)
    two = f"{paragraph}\n\n{paragraph}"
    # About 100 words in two paragraphs is right at every level.
    for level in ("easy", "medium", "hard"):
        assert _draft_problems(_draft(two), level) == []
    assert len(_draft_problems(_draft(paragraph), "medium")) == 2  # one paragraph, too short
    assert len(_draft_problems(_draft(f"{two}\n\n{paragraph}"), "hard")) == 2  # three, too long
    long_paragraph = " ".join(["word"] * 90)
    assert len(_draft_problems(_draft(f"{long_paragraph}\n\n{long_paragraph}"), "medium")) == 1  # too long
    assert len(_draft_problems(_draft(two, points=3), "medium")) == 1  # too few key points
    assert len(_draft_problems(_draft(two, summary_words=30), "medium")) == 1  # summary too short


def _search_message(text: str, urls: list[str], stop_reason: str = "end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[
            SimpleNamespace(
                type="web_search_tool_result", content=[SimpleNamespace(url=url) for url in urls]
            ),
            SimpleNamespace(type="text", text=text),
        ],
    )


def test_proper_names_are_counted_as_distinct_runs():
    text = (
        "Researchers at Kyoto University tested a robot. The team at Kyoto University said "
        "it helps Google's engineers. In May, the robot visited Lagos.\n\nAI tools I use helped."
    )
    assert proper_names(text) == ["Kyoto University", "Google", "Lagos"]


def test_proper_names_handle_titles_connectors_and_possessives():
    text = (
        "The team was led by Dr. Carina van den Hoven. It worked with Egypt's Supreme "
        "Council of Antiquities near the city of Luxor."
    )
    assert proper_names(text) == ["Carina van den Hoven", "Egypt", "Supreme Council of Antiquities", "Luxor"]


def test_draft_with_too_many_names_is_rejected():
    names = "Alice, Bob, Carol, Dave and Erin"
    sentence = f"The study by {names} found a clear result in the data."
    paragraph = " ".join([sentence] * 4)
    problems = _draft_problems(_draft(f"{paragraph}\n\n{paragraph}"), "medium")
    assert len(problems) == 1 and "5 proper names" in problems[0]


def test_search_errors_yield_no_urls():
    message = SimpleNamespace(
        content=[SimpleNamespace(type="web_search_tool_result", content=SimpleNamespace(error_code="x"))]
    )
    assert _searched_urls(message) == set()


@pytest.fixture
def provider(monkeypatch):
    provider = ClaudeArticleProvider("test-key", "claude-opus-5-5")
    replies = []
    monkeypatch.setattr(provider, "_call", lambda method, kind, **kwargs: replies.pop(0))
    return provider, replies


def _story(url: str, headline: str = "h") -> str:
    return f"SOURCE_URL: {url}\nHEADLINE: {headline}\nFACTS:\n{FACTS}\n"


def test_research_returns_several_stories(provider):
    provider, replies = provider
    urls = ["https://a.example/one", "https://b.example/two", "https://c.example/three"]
    replies.append(_search_message("", urls[:2], stop_reason="pause_turn"))
    replies.append(_search_message("\n".join(_story(u, f"story {i}") for i, u in enumerate(urls)), urls[2:]))
    stories = provider.find_stories("science", [], [])
    assert [s.source_url for s in stories] == urls
    assert [s.headline for s in stories] == ["story 0", "story 1", "story 2"]
    assert stories[0].notes.startswith("FACTS:\n- fact number 0")


def test_research_drops_invented_reused_and_repeated_sources(provider):
    provider, replies = provider
    reply = "\n".join(
        [
            _story("https://a.example/real"),
            _story("https://invented.example/"),  # not in the search results
            _story("https://a.example/used"),  # already used
            _story("https://a.example/real"),  # the same story twice
        ]
    )
    replies.append(_search_message(reply, ["https://a.example/real", "https://a.example/used"]))
    stories = provider.find_stories("science", [], ["https://a.example/used"])
    assert [s.source_url for s in stories] == ["https://a.example/real"]


def test_research_with_no_usable_story_is_retryable(provider):
    provider, replies = provider
    replies.append(_search_message(_story("https://invented.example/"), ["https://a.example/real"]))
    with pytest.raises(SourceRejected, match="no usable notes"):
        provider.find_stories("science", [], [])
    replies.append(_search_message("I could not find a suitable story.", []))
    with pytest.raises(SourceRejected, match="no usable notes"):
        provider.find_stories("science", [], [])


def test_research_tolerates_markdown_labels_and_trailing_punctuation(provider):
    provider, replies = provider
    notes = f"**SOURCE_URL:** https://a.example/story.\n**HEADLINE:** h\n**FACTS:**\n{FACTS}"
    replies.append(_search_message(notes, ["https://a.example/story"]))
    assert provider.find_stories("science", [], [])[0].source_url == "https://a.example/story"
