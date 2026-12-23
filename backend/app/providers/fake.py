"""Canned providers used when FAKE_PROVIDERS=1: no network, no keys, same output every time."""

from itertools import count

from ..models import QuestionType
from .base import (
    QUESTION_CRITERIA,
    SUMMARY_CRITERIA,
    EvaluationInput,
    EvaluationResult,
    GeneratedArticle,
    GeneratedQuestion,
    ItemResult,
    Story,
)

_ARTICLES = [
    GeneratedArticle(
        title="Bike lanes and the shops beside them",
        summary="Cities that replaced car lanes with bike lanes saw shop revenue hold or rise.",
        body=(
            "Over the past decade, several large cities have converted car lanes into "
            "protected bike lanes. Shop owners often opposed the plans, fearing that "
            "fewer parking spaces would mean fewer customers.\n\n"
            "Studies of the converted streets tell a different story. In most cases shop "
            "revenue stayed the same or rose slightly within two years. Cyclists and "
            "pedestrians spend less per visit than drivers, but they visit more often, "
            "and a calmer street encourages people to stay longer. "
            "Not everyone benefits equally. Businesses that sell bulky goods, such as "
            "furniture stores, reported fewer customers, and delivery drivers complained "
            "about longer routes. City planners now pair new bike lanes with loading "
            "zones to reduce these problems."
        ),
        key_points=[
            "Cities have converted car lanes into protected bike lanes despite shop owners' fears.",
            "Shop revenue on converted streets mostly stayed the same or rose within two years.",
            "Cyclists and pedestrians spend less per visit but visit more often.",
            "Sellers of bulky goods and delivery drivers were worse off, so planners add loading zones.",
        ],
        model_summary=(
            "Several big cities turned car lanes into bike lanes, and although shop owners were "
            "worried, most shops earned the same or a little more afterwards because cyclists "
            "and walkers come back more often. Shops selling large items and delivery drivers "
            "did lose out, so cities now add loading zones next to new bike lanes."
        ),
        questions=[
            GeneratedQuestion(
                type=QuestionType.detail,
                text="According to the article, what happened to shop revenue on the converted streets?",
                expected_answer="In most cases it stayed the same or rose slightly within two years.",
                model_answer="On most of the converted streets, shop revenue stayed the same or went up a little within two years.",
            ),
            GeneratedQuestion(
                type=QuestionType.inference,
                text="Why might a furniture store owner still oppose a new bike lane?",
                expected_answer=(
                    "Customers buying bulky goods need a car to carry them, so fewer parking "
                    "spaces mean fewer customers for that kind of shop."
                ),
                model_answer=(
                    "A furniture store sells large, heavy things, so its customers need to come by car "
                    "and park nearby. With fewer parking spaces, fewer of them would visit."
                ),
            ),
            GeneratedQuestion(
                type=QuestionType.opinion,
                text="Do you think your city should convert more car lanes into bike lanes? Give reasons from the article.",
                expected_answer=(
                    "Any position, supported by article points such as steady or higher shop "
                    "revenue, more frequent visits, or the costs to bulky-goods sellers and deliveries."
                ),
                model_answer=(
                    "Yes, I think it should. The article says most shops earned the same or more because "
                    "cyclists visit more often, and loading zones can solve the delivery problems."
                ),
            ),
        ],
    ),
    GeneratedArticle(
        title="Why some schools are starting later",
        summary="Later school start times gave teenagers more sleep and better attendance.",
        body=(
            "Teenagers' body clocks shift during puberty, making it hard for them to fall "
            "asleep before eleven at night. When school starts at eight, many get far less "
            "than the eight to ten hours of sleep that doctors recommend.\n\n"
            "Some school districts have responded by moving the first lesson to half past "
            "eight or later. Researchers who followed these schools found that students "
            "slept about half an hour more on school nights, attendance improved, and "
            "fewer students fell asleep in class. "
            "The change is not simple to make. Bus timetables must be redrawn, sports "
            "practice runs later into the evening, and parents who start work early "
            "struggle with the new schedule."
        ),
        key_points=[
            "Teenagers' body clocks make it hard to fall asleep early, so early starts cut their sleep.",
            "Some districts moved the first lesson to 8:30 or later.",
            "Students slept about half an hour more, attendance improved and fewer slept in class.",
            "The change causes practical problems with buses, sports and parents' work schedules.",
        ],
        model_summary=(
            "Teenagers naturally fall asleep late, so an early school start leaves them short of "
            "sleep. Schools that began lessons later found students slept more and attended "
            "better, but the change is hard to organise because of buses, sports and parents' jobs."
        ),
        questions=[
            GeneratedQuestion(
                type=QuestionType.detail,
                text="How much more did students sleep after the start time was moved?",
                expected_answer="About half an hour more on school nights.",
                model_answer="They slept about half an hour more on school nights.",
            ),
            GeneratedQuestion(
                type=QuestionType.inference,
                text="Why would simply telling teenagers to go to bed earlier probably not work?",
                expected_answer=(
                    "Their body clocks shift in puberty, so they cannot easily fall asleep "
                    "before about eleven regardless of when they go to bed."
                ),
                model_answer=(
                    "Because their body clocks change during puberty, they can't really fall asleep "
                    "before about eleven, so going to bed earlier wouldn't give them more sleep."
                ),
            ),
            GeneratedQuestion(
                type=QuestionType.opinion,
                text="Is a later start worth the practical problems it causes? Give reasons from the article.",
                expected_answer=(
                    "Any position, weighing more sleep and better attendance against bus "
                    "timetables, later sports practice and parents' work schedules."
                ),
                model_answer=(
                    "I think it is worth it. Students slept more and attended school more often, and "
                    "problems like bus timetables are difficult but can be worked out."
                ),
            ),
        ],
    ),
]


class FakeArticleProvider:
    def __init__(self) -> None:
        self._calls = count()

    def find_stories(self, category: str, avoid_titles: list[str], used_urls: list[str]) -> list[Story]:
        # One story with no source, so fake articles never collide on a URL.
        return [Story(headline="Canned story", notes="FACTS:\n- canned")]

    def write_article(self, story: Story, level: str) -> GeneratedArticle:
        return _ARTICLES[next(self._calls) % len(_ARTICLES)].model_copy(deep=True)


class FakeSTTProvider:
    def transcribe(self, audio: bytes, filename: str, content_type: str, prompt: str = "") -> str:
        return "This is a canned transcript from the fake speech-to-text provider."


class FakeEvaluator:
    def evaluate(self, data: EvaluationInput) -> EvaluationResult:
        return EvaluationResult(
            summary=ItemResult(
                scores=dict.fromkeys(SUMMARY_CRITERIA, 3),
                advice=(
                    "Canned advice: state the main point first, then one supporting detail.\n"
                    'Canned grammar note: "they find" should be "they found".'
                ),
            ),
            questions=[
                ItemResult(
                    scores=dict.fromkeys(QUESTION_CRITERIA, 3),
                    advice="Canned advice: answer the question directly before adding detail.",
                )
                for _ in data.questions
            ],
            overall_advice="Canned overall advice from the fake evaluator.",
        )
