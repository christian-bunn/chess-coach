"""The courses' endpoints: a line learned, reviewed and put back, what's next, and what the daily plan is told."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.background import GameLibrary
from app.config import find_stockfish
from app.courses import courses
from app.main import app
from app.routes.courses import signals

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)


@pytest.fixture(scope="module")
def served():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(served, tmp_path):
    """The API with a student who hasn't done anything yet."""
    kept = served.app.state.library
    served.app.state.library = GameLibrary(tmp_path / "games")
    served.app.state.courses_dir = tmp_path / "courses"
    served.app.state.course_progress = {}
    served.app.state.activity = ActivityLog(tmp_path / "activity.jsonl")
    yield served
    served.app.state.library = kept


def test_the_library(client):
    listed = client.get("/api/courses").json()
    assert [c["id"] for c in listed] == [c.id for c in courses()]
    ponziani = listed[0]
    assert ponziani["position"] == ["e2e4", "e7e5", "g1f3", "b8c6", "c2c3"]
    assert ponziani["learned"] == 0 and ponziani["new"] == ponziani["total"]
    assert all(c["description"] and c["suits"] and c["plan"] and c["position"] for c in listed)


def test_a_course_in_full(client):
    found = client.get("/api/courses/ponziani").json()
    assert len(found["chapters"]) == len(found["intros"])
    line = found["lines"][0]
    assert line["title"] and line["closing"] and line["progress"] is None
    assert len(line["moves"]) == len(line["sans"]) == len(line["notes"]) == len(line["ideas"])
    assert client.get("/api/courses/nope").status_code == 404


def test_learning_and_reviewing_a_line(client, tmp_path):
    start = client.get("/api/courses/next").json()
    assert start["due"] == [] and start["next"]["kind"] == "start" and start["next"]["course"] == "ponziani"
    url = f"/api/courses/ponziani/lines/{start['next']['line']}"
    assert client.post(f"{url}/review", json={"mistakes": 0}).status_code == 409  # learn it first

    assert client.post(f"{url}/learn", json={"seconds": 61.2}).json()["summary"]["due"] == 1
    assert client.post(f"{url}/learn").status_code == 200  # again, which changes nothing
    waiting = client.get("/api/courses/next").json()
    assert waiting["next"] == waiting["due"][0] and waiting["next"]["kind"] == "review"

    reviewed = client.post(f"{url}/review", json={"mistakes": 1, "seconds": 20}).json()
    assert reviewed["counted"] and reviewed["line"]["streak"] == 0 and reviewed["summary"]["due"] == 0
    following = client.get("/api/courses/next").json()
    assert following["due"] == [] and following["next"]["kind"] == "learn" and following["next"]["line"] not in url

    log = [json.loads(line) for line in (tmp_path / "activity.jsonl").read_text().splitlines()]
    assert [(r["kind"], r["ok"], r["seconds"], r["detail"]["mode"]) for r in log] == [
        ("line", True, 61.2, "learn"), ("line", False, 20, "review"),
    ]
    assert client.delete(url).json()["summary"]["learned"] == 0
    assert client.delete(url).status_code == 404


def test_a_whole_course_put_back_to_new(client, tmp_path):
    url = "/api/courses/ponziani"
    assert client.delete(f"{url}/progress").status_code == 404  # nothing to put back
    for line in client.get(url).json()["lines"][:2]:
        client.post(f"{url}/lines/{line['id']}/learn")
    assert client.get(url).json()["summary"]["next_due"]
    assert client.delete(f"{url}/progress").json()["summary"]["learned"] == 0
    found = client.get(url).json()
    assert all(line["progress"] is None for line in found["lines"]) and found["summary"]["next_due"] is None
    assert len(list((tmp_path / "courses").glob("ponziani.json.reset-*"))) == 1
    assert client.delete("/api/courses/nope/progress").status_code == 404


def test_the_daily_plan_is_told(client):
    state = SimpleNamespace(courses_dir=client.app.state.courses_dir, course_progress={})
    told = signals(state)
    assert told["lines_due"] == ()
    new = told["new_line"]
    assert (new.course, new.left) == ("ponziani", len(courses()[0].lines)) and new.title == courses()[0].lines[0].title
    assert new.start and new.first  # nothing begun: which opening to learn is theirs to pick
    first = courses()[0].lines[0]
    state.course_progress["ponziani"].learn(first.id)
    told = signals(state)
    assert [(due.course, due.due) for due in told["lines_due"]] == [("ponziani", 1)]
    assert told["new_line"].title == courses()[0].lines[1].title  # the new line isn't the one that's due
    assert not told["new_line"].start and not told["new_line"].first
    # With every line of the courses begun learned, the next course is theirs to pick too.
    for line in courses()[0].lines:
        state.course_progress["ponziani"].learn(line.id)
    after = signals(state)["new_line"]
    assert after.start and not after.first and after.course == courses()[1].id


# 1.e4 e5 2.Nf3 Nc6 3.c3 Nf6 4.d3, where the course plays 4.d4
LEFT = ["e2e4", "e7e5", "g1f3", "b8c6", "c2c3", "g8f6", "d2d3"]


def test_where_a_game_left_the_course(client):
    found = client.post("/api/courses/check", json={"moves": LEFT, "color": "white"}).json()
    parting = found["parting"]
    assert (parting["who"], parting["ply"], parting["followed"], parting["played"]) == ("you", 6, 3, "d2d3")
    assert parting["expected"][0]["san"] == "d4" and parting["expected"][0]["why"]
    assert parting["lines"][0]["course"] == "ponziani" and not parting["begun"] and found["back"] is None
    nothing = client.post("/api/courses/check", json={"moves": ["b2b3"], "color": "white"}).json()
    assert nothing == {"parting": None, "back": None}
    assert client.post("/api/courses/check", json={"moves": ["e2e5"], "color": "white"}).status_code == 400


def test_a_game_played_here_brings_a_learned_line_back(client):
    line = courses()[0].lines[0].id
    url = f"/api/courses/ponziani/lines/{line}"
    client.post(f"{url}/learn")
    due = client.post(f"{url}/review", json={"mistakes": 0}).json()["line"]["due"]
    progress = client.app.state.course_progress["ponziani"]
    progress.lines[line].due = "2099-01-01T00:00:00+00:00"  # a long way off
    snapshot = {"plies": [{"uci": uci, "san": "", "grade": {"san": ""}} for uci in LEFT], "userColor": "white", "result": None}
    client.app.state.library.add_played(snapshot, opponent="Rosie", opponent_rating=800, mode="graded")

    # Without the review being opened: the next thing that asks about the courses finds it.
    signals(client.app.state)
    assert abs((datetime.fromisoformat(progress.lines[line].due) - datetime.fromisoformat(due)).total_seconds()) < 60
    assert progress.lines[line].lapses == 1  # tomorrow
    found = client.post("/api/courses/check", json={"moves": LEFT, "color": "white"}).json()
    assert found["back"] == progress.lines[line].due and found["parting"]["lines"][0]["line"] == line
    assert progress.lines[line].lapses == 1
    # Practised since: the game has nothing to do with when it's due any more.
    progress.lines[line].due = "2099-01-01T00:00:00+00:00"
    assert client.post("/api/courses/check", json={"moves": LEFT, "color": "white"}).json()["back"] is None
