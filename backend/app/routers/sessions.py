import logging
import shutil
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlmodel import Session, col, delete, select

from .. import articles, usage
from ..config import CATEGORIES, get_settings
from ..db import get_db
from ..models import (
    DEFAULT_USER_ID,
    Answer,
    Article,
    Level,
    PracticeSession,
    Question,
    SessionStatus,
    UsageRecord,
    utcnow,
)
from ..names import proper_names
from ..pool import pool
from ..providers import Providers, get_providers
from ..providers.base import (
    QUESTION_CRITERIA,
    SUMMARY_CRITERIA,
    EvaluationInput,
    GeneratedQuestion,
    ItemResult,
)
from ..providers.stt import transcription_prompt
from ..schemas import (
    ITEMS,
    AnswerOut,
    ArticleOut,
    EvaluationOut,
    Item,
    ItemEvaluation,
    Meta,
    QuestionOut,
    SessionCreate,
    SessionDetail,
    SessionListItem,
    SessionOut,
    UsageOut,
    UsageSummary,
    UsageTotals,
)

router = APIRouter()

Db = Annotated[Session, Depends(get_db)]
ProvidersDep = Annotated[Providers, Depends(get_providers)]

MAX_AUDIO_BYTES = 25 * 1024 * 1024

log = logging.getLogger(__name__)

# Learners retelling from memory rarely speak slower than this; a slower transcript
# probably lost words in recognition.
MIN_WORDS_PER_MINUTE = 40
MIN_SECONDS_TO_CHECK = 15


def _possibly_incomplete(transcript: str, seconds: float) -> bool:
    if not transcript or seconds < MIN_SECONDS_TO_CHECK:
        return False
    return len(transcript.split()) / (seconds / 60) < MIN_WORDS_PER_MINUTE


NO_SPEECH_ADVICE = (
    "No speech was detected in this recording, so it scores zero. Record an answer, even a short one."
)
_EXTENSIONS = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".mp4", "audio/wav": ".wav"}


def current_user_id() -> int:
    # Single local user for now; replace with real auth when hosted.
    return DEFAULT_USER_ID


UserId = Annotated[int, Depends(current_user_id)]


def _load(db: Session, session_id: int, user_id: int) -> tuple[PracticeSession, Article, list[Question]]:
    session = db.get(PracticeSession, session_id)
    if session is None or session.user_id != user_id:
        raise HTTPException(404, "Session not found")
    article = db.get(Article, session.article_id)
    questions = db.exec(
        select(Question).where(Question.article_id == article.id).order_by(col(Question.position))
    ).all()
    return session, article, list(questions)


def _session_out(session: PracticeSession, article: Article, questions: list[Question]) -> dict:
    return {
        "id": session.id,
        "status": session.status,
        "created_at": session.created_at,
        "article": ArticleOut.model_validate(article, from_attributes=True).model_copy(
            update={"names": proper_names(article.body)}
        ),
        "questions": [QuestionOut.model_validate(q, from_attributes=True) for q in questions],
    }


def _evaluation_out(
    session: PracticeSession, article: Article, questions: list[Question], answers: dict[str, Answer]
) -> EvaluationOut:
    def item(name: Item, expected: str | None, model: str | None = None) -> ItemEvaluation:
        answer = answers[name]
        return ItemEvaluation(
            item=name,
            transcript=answer.transcript,
            scores=answer.scores,
            advice=answer.advice,
            expected_answer=expected,
            model_answer=model or None,
        )

    return EvaluationOut(
        summary=item("summary", None),
        questions=[item(str(q.position), q.expected_answer, q.model_answer) for q in questions],
        key_points=article.key_points,
        model_summary=article.model_summary or None,
        overall_score=session.overall_score,
        overall_advice=session.overall_advice,
    )


def _clean_scores(result: ItemResult, criteria: tuple[str, ...]) -> dict[str, int]:
    missing = [c for c in criteria if c not in result.scores]
    if missing:
        raise HTTPException(502, f"Evaluator omitted scores: {missing}")
    return {c: min(5, max(0, int(result.scores[c]))) for c in criteria}


@router.get("/meta")
def meta() -> Meta:
    return Meta(categories=CATEGORIES, levels=list(Level), fake_providers=get_settings().fake_providers)


@router.get("/usage")
def usage_summary(db: Db) -> UsageSummary:
    """Totals per kind of call, and the most recent calls."""
    records = db.exec(select(UsageRecord).order_by(col(UsageRecord.created_at).desc())).all()
    by_kind: dict[str, UsageTotals] = {}
    for record in records:
        totals = by_kind.setdefault(record.kind, UsageTotals(kind=record.kind))
        totals.calls += 1
        totals.input_tokens += record.input_tokens
        totals.output_tokens += record.output_tokens
        totals.web_searches += record.web_searches
        totals.audio_seconds = round(totals.audio_seconds + record.audio_seconds, 1)
        totals.cost_usd = round(totals.cost_usd + (record.cost_usd or 0), 6)
    return UsageSummary(
        total_cost_usd=round(sum(t.cost_usd for t in by_kind.values()), 6),
        unpriced_calls=sum(1 for r in records if r.cost_usd is None),
        by_kind=list(by_kind.values()),
        recent=[UsageOut.model_validate(r, from_attributes=True) for r in records[:50]],
    )


@router.post("/sessions", status_code=201)
def create_session(body: SessionCreate, db: Db, providers: ProvidersDep, user_id: UserId) -> SessionOut:
    if body.category is not None and body.category not in CATEGORIES:
        raise HTTPException(422, f"Unknown category: {body.category}")
    category = body.category or articles.pick_category(db, user_id)
    level = body.level or Level.medium

    article = articles.acquire_article(db, providers, category, level)
    pool.refill()
    session = PracticeSession(user_id=user_id, article_id=article.id)
    db.add(session)
    db.commit()
    db.refresh(session)
    return SessionOut(**_session_out(*_load(db, session.id, user_id)))


@router.get("/sessions")
def list_sessions(db: Db, user_id: UserId) -> list[SessionListItem]:
    rows = db.exec(
        select(PracticeSession, Article)
        .join(Article, col(Article.id) == col(PracticeSession.article_id))
        .where(PracticeSession.user_id == user_id)
        .order_by(col(PracticeSession.created_at).desc())
    ).all()
    by_session: dict[int, dict[str, list[int]]] = {}
    answers = db.exec(
        select(Answer)
        .join(PracticeSession, col(PracticeSession.id) == col(Answer.session_id))
        .where(PracticeSession.user_id == user_id, col(Answer.scores).is_not(None))
    ).all()
    for answer in answers:
        criteria = by_session.setdefault(answer.session_id, {})
        for criterion, score in (answer.scores or {}).items():
            criteria.setdefault(criterion, []).append(score)

    def criterion_scores(session_id: int) -> dict[str, float] | None:
        if session_id not in by_session:
            return None
        return {c: round(sum(v) / len(v), 2) for c, v in by_session[session_id].items()}

    return [
        SessionListItem(
            id=session.id,
            status=session.status,
            created_at=session.created_at,
            title=article.title,
            category=article.category,
            level=article.level,
            overall_score=session.overall_score,
            criterion_scores=criterion_scores(session.id),
        )
        for session, article in rows
    ]


@router.get("/sessions/{session_id}")
def get_session(session_id: int, db: Db, user_id: UserId) -> SessionDetail:
    session, article, questions = _load(db, session_id, user_id)
    answers = {a.item: a for a in db.exec(select(Answer).where(Answer.session_id == session_id)).all()}
    evaluation = None
    if session.status == SessionStatus.evaluated:
        evaluation = _evaluation_out(session, article, questions, answers)
    return SessionDetail(
        **_session_out(session, article, questions),
        answers=[
            AnswerOut(item=item, transcript=answers[item].transcript) for item in ITEMS if item in answers
        ],
        evaluation=evaluation,
    )


def _delete_sessions(db: Session, session_ids: list[int]) -> None:
    """Remove sessions with their answers, recordings and articles.

    Articles still waiting in the pool belong to no session and are left alone.
    """
    article_ids = db.exec(
        select(PracticeSession.article_id).where(col(PracticeSession.id).in_(session_ids))
    ).all()
    db.exec(delete(Answer).where(col(Answer.session_id).in_(session_ids)))
    db.exec(delete(PracticeSession).where(col(PracticeSession.id).in_(session_ids)))
    still_used = select(PracticeSession.article_id)
    orphaned = col(Article.id).in_(article_ids) & col(Article.id).not_in(still_used)
    db.exec(delete(Question).where(col(Question.article_id).in_(select(Article.id).where(orphaned))))
    db.exec(delete(Article).where(orphaned))
    db.commit()
    for session_id in session_ids:
        shutil.rmtree(get_settings().data_dir / "audio" / str(session_id), ignore_errors=True)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: int, db: Db, user_id: UserId) -> None:
    _load(db, session_id, user_id)
    _delete_sessions(db, [session_id])


@router.delete("/sessions", status_code=204)
def delete_all_sessions(db: Db, user_id: UserId) -> None:
    ids = db.exec(select(PracticeSession.id).where(PracticeSession.user_id == user_id)).all()
    _delete_sessions(db, list(ids))


@router.post("/sessions/{session_id}/answers/{item}")
def upload_answer(
    session_id: int,
    item: Item,
    audio: UploadFile,
    db: Db,
    providers: ProvidersDep,
    user_id: UserId,
    seconds: Annotated[float, Form(ge=0)] = 0,
) -> AnswerOut:
    session, article, _ = _load(db, session_id, user_id)
    if session.status == SessionStatus.evaluated:
        raise HTTPException(409, "Session is already evaluated")

    data = audio.file.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(422, "Audio file is empty")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio file is too large")

    # Browsers send e.g. "audio/webm;codecs=opus".
    content_type = (audio.content_type or "audio/webm").split(";")[0].strip()
    extension = _EXTENSIONS.get(content_type, ".webm")
    # A silent recording is kept with an empty transcript; it scores zero when evaluated.
    transcript = providers.stt.transcribe(
        data, f"{item}{extension}", content_type, prompt=transcription_prompt(proper_names(article.body))
    ).strip()
    incomplete = _possibly_incomplete(transcript, seconds)
    if incomplete:
        log.warning(
            "Transcript may be incomplete: session=%s item=%s %d words in %.0fs",
            session_id,
            item,
            len(transcript.split()),
            seconds,
        )
    settings = get_settings()
    if not settings.fake_providers:
        # Speech-to-text is billed by audio length, which only the browser knows.
        spent = UsageRecord(
            kind="transcribe",
            model=settings.stt_model,
            audio_seconds=seconds,
            cost_usd=usage.stt_cost(settings.stt_model, seconds),
        )
        usage.record(spent)
        usage.save(db, [spent], session_id=session_id)

    directory: Path = get_settings().data_dir / "audio" / str(session_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{item}{extension}"
    path.write_bytes(data)

    answer = db.exec(select(Answer).where(Answer.session_id == session_id, Answer.item == item)).first()
    if answer is None:
        answer = Answer(session_id=session_id, item=item, audio_path=str(path), transcript=transcript)
    else:
        answer.audio_path, answer.transcript, answer.created_at = str(path), transcript, utcnow()
    db.add(answer)
    db.commit()
    return AnswerOut(item=item, transcript=transcript, possibly_incomplete=incomplete)


@router.get(
    "/sessions/{session_id}/answers/{item}/audio",
    response_class=FileResponse,
    responses={200: {"content": {"audio/webm": {}}, "description": "The recording as uploaded."}},
)
def get_answer_audio(session_id: int, item: Item, db: Db, user_id: UserId) -> FileResponse:
    """The learner's recording, so feedback can play it next to its transcript."""
    _load(db, session_id, user_id)
    answer = db.exec(select(Answer).where(Answer.session_id == session_id, Answer.item == item)).first()
    path = Path(answer.audio_path) if answer and answer.audio_path else None
    if path is None or not path.is_file():
        raise HTTPException(404, "Recording not found")
    media_type = next((t for t, ext in _EXTENSIONS.items() if ext == path.suffix), "application/octet-stream")
    # Range requests let the browser seek and let Safari play it at all.
    return FileResponse(path, media_type=media_type)


@router.post("/sessions/{session_id}/evaluate")
def evaluate_session(session_id: int, db: Db, providers: ProvidersDep, user_id: UserId) -> EvaluationOut:
    session, article, questions = _load(db, session_id, user_id)
    answers = {a.item: a for a in db.exec(select(Answer).where(Answer.session_id == session_id)).all()}
    if session.status == SessionStatus.evaluated:
        return _evaluation_out(session, article, questions, answers)

    missing = [item for item in ITEMS if item not in answers]
    if missing:
        raise HTTPException(409, f"Missing answers: {', '.join(missing)}")

    with usage.collect() as spent:
        try:
            result = providers.evaluator.evaluate(
                EvaluationInput(
                    article_body=article.body,
                    key_points=article.key_points,
                    questions=[
                        GeneratedQuestion(
                            type=q.type,
                            text=q.text,
                            expected_answer=q.expected_answer,
                            model_answer=q.model_answer,
                        )
                        for q in questions
                    ],
                    model_summary=article.model_summary,
                    summary_transcript=answers["summary"].transcript,
                    question_transcripts=[answers[str(q.position)].transcript for q in questions],
                )
            )
        finally:
            usage.save(db, spent, session_id=session_id)

    graded = [("summary", result.summary, SUMMARY_CRITERIA)] + [
        (str(q.position), r, QUESTION_CRITERIA) for q, r in zip(questions, result.questions, strict=True)
    ]
    all_scores: list[int] = []
    for item, item_result, criteria in graded:
        answer = answers[item]
        if answer.transcript:
            answer.scores = _clean_scores(item_result, criteria)
            answer.advice = item_result.advice
        else:
            # Nothing was said, so this does not depend on the evaluator's judgement.
            answer.scores = dict.fromkeys(criteria, 0)
            answer.advice = NO_SPEECH_ADVICE
        all_scores.extend(answer.scores.values())
        db.add(answer)

    session.overall_score = round(sum(all_scores) / len(all_scores), 2)
    session.overall_advice = result.overall_advice
    session.status = SessionStatus.evaluated
    session.evaluated_at = utcnow()
    db.add(session)
    db.commit()
    return _evaluation_out(session, article, questions, answers)
