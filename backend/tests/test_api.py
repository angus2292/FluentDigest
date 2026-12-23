from sqlmodel import Session, func, select

from app import db
from app.models import Article, Question
from app.schemas import ITEMS

AUDIO = ("take.webm", b"not really audio", "audio/webm;codecs=opus")


def _upload(client, session_id, item, audio=AUDIO):
    return client.post(f"/api/sessions/{session_id}/answers/{item}", files={"audio": audio})


def test_meta(client):
    meta = client.get("/api/meta").json()
    assert meta["fake_providers"] is True
    assert "science" in meta["categories"]


def test_full_session(client):
    created = client.post("/api/sessions", json={})
    assert created.status_code == 201
    session = created.json()
    assert len(session["questions"]) == 3
    assert [q["type"] for q in session["questions"]] == ["detail", "inference", "opinion"]
    # The answer key must not leak before evaluation.
    assert "expected_answer" not in created.text
    assert "key_points" not in created.text

    for item in ITEMS:
        response = _upload(client, session["id"], item)
        assert response.status_code == 200
        assert response.json()["transcript"]

    evaluation = client.post(f"/api/sessions/{session['id']}/evaluate").json()
    assert set(evaluation["summary"]["scores"]) == {"accuracy", "coverage", "concision", "own_words"}
    assert len(evaluation["questions"]) == 3
    assert set(evaluation["questions"][0]["scores"]) == {"accuracy", "completeness"}
    assert evaluation["questions"][0]["expected_answer"]
    assert evaluation["overall_score"] == 3.0
    assert "bike lanes" in evaluation["model_summary"]
    assert evaluation["summary"]["model_answer"] is None
    assert "shop revenue stayed the same" in evaluation["questions"][0]["model_answer"]
    assert "model_answer" not in created.text
    assert "model_summary" not in created.text

    detail = client.get(f"/api/sessions/{session['id']}").json()
    assert detail["status"] == "evaluated"
    assert detail["evaluation"] == evaluation

    listing = client.get("/api/sessions").json()
    assert [row["id"] for row in listing] == [session["id"]]
    assert listing[0]["overall_score"] == 3.0
    assert listing[0]["criterion_scores"] == {
        "accuracy": 3.0,
        "coverage": 3.0,
        "concision": 3.0,
        "own_words": 3.0,
        "completeness": 3.0,
    }

    unfinished = client.post("/api/sessions", json={}).json()
    listing = client.get("/api/sessions").json()
    assert next(r for r in listing if r["id"] == unfinished["id"])["criterion_scores"] is None


def test_detail_hides_answer_key_before_evaluation(client):
    session = client.post("/api/sessions", json={}).json()
    detail = client.get(f"/api/sessions/{session['id']}")
    assert detail.json()["evaluation"] is None
    assert "expected_answer" not in detail.text


def test_evaluate_requires_all_answers(client):
    session = client.post("/api/sessions", json={}).json()
    _upload(client, session["id"], "summary")
    response = client.post(f"/api/sessions/{session['id']}/evaluate")
    assert response.status_code == 409
    assert "1, 2, 3" in response.json()["detail"]


def test_rerecording_replaces_answer(client):
    session = client.post("/api/sessions", json={}).json()
    _upload(client, session["id"], "1")
    _upload(client, session["id"], "1")
    detail = client.get(f"/api/sessions/{session['id']}").json()
    assert [a["item"] for a in detail["answers"]] == ["1"]


def test_bad_uploads(client):
    session = client.post("/api/sessions", json={}).json()
    assert _upload(client, session["id"], "summary", ("a.webm", b"", "audio/webm")).status_code == 422
    assert _upload(client, session["id"], "4").status_code == 422
    assert _upload(client, 999, "1").status_code == 404


def test_category_rotation_and_validation(client):
    first = client.post("/api/sessions", json={}).json()
    second = client.post("/api/sessions", json={}).json()
    assert first["article"]["category"] != second["article"]["category"]
    assert client.post("/api/sessions", json={"category": "nonsense"}).status_code == 422
    chosen = client.post("/api/sessions", json={"category": "sport", "level": "hard"}).json()
    assert (chosen["article"]["category"], chosen["article"]["level"]) == ("sport", "hard")


def _counts() -> tuple[int, int]:
    with Session(db.get_engine()) as session:
        return (
            session.exec(select(func.count()).select_from(Article)).one(),
            session.exec(select(func.count()).select_from(Question)).one(),
        )


def _finished_session(client):
    session = client.post("/api/sessions", json={}).json()
    for item in ITEMS:
        _upload(client, session["id"], item)
    client.post(f"/api/sessions/{session['id']}/evaluate")
    return session


def test_delete_one_session(client, tmp_path):
    keep = _finished_session(client)
    gone = _finished_session(client)
    audio = tmp_path / "audio" / str(gone["id"])
    assert audio.is_dir()

    assert client.delete(f"/api/sessions/{gone['id']}").status_code == 204
    assert not audio.exists()
    assert client.get(f"/api/sessions/{gone['id']}").status_code == 404
    assert [row["id"] for row in client.get("/api/sessions").json()] == [keep["id"]]
    assert client.get(f"/api/sessions/{keep['id']}").json()["evaluation"] is not None
    assert client.delete("/api/sessions/999").status_code == 404
    # The deleted session's article and questions go too; the other session's stay.
    assert _counts() == (1, 3)


def test_delete_all_sessions(client, tmp_path):
    first = _finished_session(client)
    client.post("/api/sessions", json={})

    assert client.delete("/api/sessions").status_code == 204
    assert client.get("/api/sessions").json() == []
    assert _counts() == (0, 0)
    assert not (tmp_path / "audio" / str(first["id"])).exists()
    # A new session still starts after everything is deleted.
    assert client.post("/api/sessions", json={}).status_code == 201


def test_silent_answer_scores_zero(client, monkeypatch):
    from app.providers import get_providers

    session = client.post("/api/sessions", json={}).json()
    for item in ("summary", "1", "2"):
        _upload(client, session["id"], item)
    monkeypatch.setattr(get_providers().stt, "transcribe", lambda *args, **kwargs: "  ")
    silent = _upload(client, session["id"], "3")
    assert silent.status_code == 200
    assert silent.json()["transcript"] == ""

    evaluation = client.post(f"/api/sessions/{session['id']}/evaluate").json()
    assert evaluation["questions"][2]["scores"] == {"accuracy": 0, "completeness": 0}
    assert "No speech" in evaluation["questions"][2]["advice"]
    assert evaluation["questions"][0]["scores"] == {"accuracy": 3, "completeness": 3}
    # 4 summary criteria and 2 questions at 3, one question at 0: 24 points over 10 criteria.
    assert evaluation["overall_score"] == 2.4


def test_older_article_without_model_summary(client):
    session = _finished_session(client)
    with Session(db.get_engine()) as database:
        article = database.exec(select(Article)).one()
        article.model_summary = ""
        database.add(article)
        database.commit()
    detail = client.get(f"/api/sessions/{session['id']}").json()
    assert detail["evaluation"]["model_summary"] is None
    assert detail["evaluation"]["key_points"]


def test_short_transcript_for_long_recording_is_flagged(client):
    session = client.post("/api/sessions", json={}).json()
    url = f"/api/sessions/{session['id']}/answers/summary"
    # The fake transcript has 11 words: fine for 10 seconds, far too few for a minute.
    for seconds, flagged in ((10, False), (60, True)):
        response = client.post(
            url,
            files={"audio": ("a.webm", b"fake-audio", "audio/webm")},
            data={"seconds": str(seconds)},
        )
        assert response.json()["possibly_incomplete"] is flagged


def test_session_lists_article_names(client):
    session = client.post("/api/sessions", json={}).json()
    assert isinstance(session["article"]["names"], list)


def test_transcription_prompt_keeps_fillers_and_adds_names():
    from app.providers.stt import VERBATIM_PROMPT, transcription_prompt

    assert transcription_prompt([]) == VERBATIM_PROMPT
    assert transcription_prompt(["Kyoto University", "Lagos"]).endswith("Kyoto University, Lagos.")


def test_answer_audio_is_served_back(client):
    session = client.post("/api/sessions", json={}).json()
    url = f"/api/sessions/{session['id']}/answers/summary/audio"
    assert client.get(url).status_code == 404
    _upload(client, session["id"], "summary")
    response = client.get(url)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/webm")
    assert response.content == AUDIO[1]
    assert client.get(f"/api/sessions/{session['id'] + 999}/answers/summary/audio").status_code == 404
