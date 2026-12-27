"""Fundamentals and board vision over HTTP (see test_lessons.py and test_vision.py for the logic)."""

from inspect import iscoroutinefunction

import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog, local_day
from app.config import find_stockfish
from app.lessons import LessonStore, lessons
from app.main import app
from app.routes.lessons import router, signals
from app.today import Signals
from app.vision import DRILLS, VisionStore

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)


@pytest.fixture(scope="module")
def server():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(server, tmp_path):
    state = server.app.state
    state.lessons = LessonStore(tmp_path / "lessons.json")
    state.vision = VisionStore(tmp_path / "vision.json")
    state.activity = ActivityLog(tmp_path / "activity.jsonl")
    return server


def test_going_through_a_lesson(client):
    path = client.get("/api/lessons").json()
    assert path["next"] == path["lessons"][0]["id"] == lessons()[0].id and len(path["lessons"]) == len(lessons())

    lesson = client.get("/api/lessons/forks").json()
    assert lesson["theme"] == "fork" and lesson["after"]["id"] == "pins" and lesson["progress"]["step"] == 0
    assert "answer" not in str(lesson["steps"])
    for i, step in enumerate(lesson["steps"]):
        url, done, moves = f"/api/lessons/forks/steps/{i}", False, []
        while not done:
            answer = client.get(f"{url}/solution", params={"turn": len(moves)}).json()
            moves = [*moves, answer[0]] if step["type"] == "move" else answer
            result = client.get(f"{url}/check", params={"answer": moves}).json()
            assert result["correct"], result
            done = result["done"]
        assert client.post("/api/lessons/forks/place", json={"step": i}).json()["step"] == i
    done = client.post("/api/lessons/forks/finish", json={"first_try": 6, "seconds": 190}).json()
    assert done["finished"] and done["best"] == 6 and done["step"] == 0
    [record] = client.app.state.activity.records()
    assert (record["kind"], record["ok"], record["seconds"], record["detail"]) == ("lesson", True, 190, {"lesson": "forks"})


def test_wrong_and_impossible_answers(client):
    lesson = client.get("/api/lessons/forks").json()
    i = next(i for i, s in enumerate(lesson["steps"]) if s["type"] == "move")
    wrong = client.get(f"/api/lessons/forks/steps/{i}/check", params={"answer": "a2a3"}).json()
    assert not wrong["correct"] and wrong["message"] and wrong["fen"] == lesson["steps"][i]["fen"]
    for url, status in (
        ("/api/lessons/nope", 404),
        (f"/api/lessons/forks/steps/{i}/check?answer=a1a8", 400),
        (f"/api/lessons/forks/steps/{i}/check", 400),
        ("/api/lessons/forks/steps/99/check?answer=e4", 400),
        ("/api/lessons/forks/steps/99/solution", 404),
        ("/api/lessons/vision/nope/questions?level=1", 404),
        ("/api/lessons/vision/loose/questions?level=9", 422),
    ):
        assert client.get(url).status_code == status, url
    assert client.post("/api/lessons/forks/place", json={"step": 40}).status_code == 400


def test_a_vision_run(client):
    page = client.get("/api/lessons/vision").json()
    assert [d["id"] for d in page["drills"]] == [d.id for d in DRILLS] and page["next"] == DRILLS[0].id
    questions = client.get("/api/lessons/vision/loose/questions", params={"level": 2, "n": 12, "seed": 3}).json()
    assert len(questions) == 12
    assert questions == client.get("/api/lessons/vision/loose/questions", params={"level": 2, "n": 12, "seed": 3}).json()
    for q in questions:
        # Every other piece has something to say for itself.
        assert q["notes"] and not set(q["notes"]) & set(q["answer"]) and all(q["notes"].values())
    result = client.post("/api/lessons/vision/loose/runs", json={"level": 1, "right": 9, "wrong": 1, "seconds": 118}).json()
    assert (result["score"], result["new_best"], result["next_level"]) == (8, True, 2)
    [record] = client.app.state.activity.records()
    assert (record["kind"], record["seconds"], record["detail"]) == ("vision", 118, {"drill": "loose", "level": 1, "score": 8})
    assert client.get("/api/lessons/vision").json()["drills"][0]["level"] == 2


def test_a_run_of_following_moves(client):
    drill = next(d for d in client.get("/api/lessons/vision").json()["drills"] if d["id"] == "follow")
    assert drill["questions"] == 8 and drill["history"] == []
    questions = client.get("/api/lessons/vision/follow/questions", params={"level": 4, "n": 12, "seed": 5}).json()
    assert len(questions) == 12
    for q in questions:
        assert 6 <= len(q["line"]) == len(q["notation"]) <= 7 and q["fen"] and q["told"]
        if q["kind"] == "squares":
            assert len(q["notes"]) == 64 - len(q["answer"])
    result = client.post("/api/lessons/vision/follow/runs", json={"level": 1, "right": 7, "wrong": 1, "seconds": 171.4}).json()
    assert (result["score"], result["next_level"]) == (6, 2)
    [record] = client.app.state.activity.records()
    assert (record["kind"], record["detail"]) == ("vision", {"drill": "follow", "level": 1, "score": 6})
    # The timed drills have no line, and no number of questions.
    q = client.get("/api/lessons/vision/loose/questions", params={"level": 1, "n": 1}).json()[0]
    assert q["line"] == q["notation"] == [] and q["told"] == ""


def test_the_last_runs_of_a_vision_drill(client):
    log = client.app.state.activity
    log.add("vision", drill="loose", score=3)  # from before the level was logged
    for level, right in ((1, 5), (2, 7)):
        client.post("/api/lessons/vision/loose/runs", json={"level": level, "right": right, "wrong": 0})
    drills = {d["id"]: d["history"] for d in client.get("/api/lessons/vision").json()["drills"]}
    assert [(run["level"], run["score"]) for run in drills["loose"]] == [(1, 5), (2, 7)]
    assert drills["loose"][0]["day"] == local_day(log.records()[-1]["at"]).isoformat() and drills["knight"] == []


def test_saves_happen_one_at_a_time():
    """Everything that writes runs on the event loop. A plain `def` would run in a thread, beside another one."""
    saves = [r for r in router.routes if "POST" in r.methods]
    assert len(saves) == 3 and all(iscoroutinefunction(r.endpoint) for r in saves)


def test_what_the_daily_plan_hears(client):
    state = client.app.state
    said = Signals(**signals(state))
    assert said.lesson.id == lessons()[0].id and said.lesson.minutes and said.vision.id == DRILLS[0].id
    for lesson in lessons():
        state.lessons.finish(lesson.id)
    assert signals(state)["lesson"] is None
