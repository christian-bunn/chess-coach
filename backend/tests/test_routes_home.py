"""Home's API: setup, the day's plan made from every feature, and Progress, whatever state the rest is in."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import routes
from app.activity import ActivityLog
from app.bots import PlayRating
from app.config import find_stockfish
from app.main import app
from app.profile import ProfileStore
from app.progress import MilestoneBook
from app.routes import home
from app.today import LinesDue, Opponent, Signals, Tactics, Theme, TodayStore, Vision

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

NOW = datetime(2026, 12, 21, 9, tzinfo=UTC)


@pytest.fixture(scope="module")
def running():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def student(running, tmp_path, monkeypatch):
    """The app on its own files and clock, with features that say what the test wants."""
    state = running.app.state
    kept = {name: getattr(state, name) for name in ("activity", "profile", "today", "milestones", "play_rating")}
    now = [NOW]
    state.activity = ActivityLog(tmp_path / "activity.jsonl", clock=lambda: now[0])
    state.profile = ProfileStore(tmp_path / "profile.json")
    state.today = TodayStore(tmp_path / "today.json", clock=lambda: now[0], tz=UTC)
    state.milestones = MilestoneBook(tmp_path / "milestones.json")
    state.play_rating = PlayRating(tmp_path / "play.json")
    signals = {"mistakes_due": 4, "tactics": Tactics(1000, (Theme("fork", 0.4),)), "vision": Vision("loose", "Loose"),
               "opponent": Opponent("rosie", "Rosie", 1000), "lines_due": (LinesDue("ponziani", "Ponziani", 2),)}
    history: dict[str, list] = {"tactics": [], "bots": []}

    def feature(name, **functions):
        return SimpleNamespace(__name__=f"app.routes.{name}", **functions)

    features = [
        feature("tactics", signals=lambda state: signals, rating_history=lambda state: history["tactics"]),
        feature("bots", rating_history=lambda state: history["bots"]),
        feature("core"),
    ]
    monkeypatch.setattr(routes, "FEATURES", features)
    monkeypatch.setattr(home, "_logged", set())
    yield SimpleNamespace(client=running, state=state, now=now, signals=signals, history=history, features=features,
                          feature=feature)
    for name, value in kept.items():
        setattr(state, name, value)


def get(student, path=""):
    answer = student.client.get(f"/api/home{path}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def post(student, path, body=None):
    answer = student.client.post(f"/api/home{path}", json=body or {})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_setup_comes_first_and_then_the_plan(student):
    first = get(student)
    assert first["plan"] is None and not first["profile"]["finished"]
    assert [level["id"] for level in first["setup"]["levels"]] == ["new", "some", "club"]
    assert student.client.post("/api/home/plan").status_code == 409
    after = post(student, "/profile", {"level": "some", "focus": "openings", "minutes": 30, "days": 4, "finished": True})
    assert after["setup"] is None and after["profile"]["focus"] == "openings"
    assert 3 <= after["plan"]["total"] <= 5 and after["plan"]["minutes"] <= 30
    assert (after["week"]["days_goal"], after["week"]["minutes_goal"]) == (4, 120)
    assert get(student) == after


def test_the_level_sets_where_the_playing_rating_starts(student):
    post(student, "/profile", {"level": "club", "finished": True})
    assert student.state.play_rating.rating == 1400
    post(student, "/profile", {"level": "new"})  # changed later, in Settings
    assert student.state.play_rating.rating == 1400


def test_skipping_setup(student):
    after = post(student, "/profile", {"finished": True})
    assert after["profile"]["minutes"] == 20 and after["plan"]["total"] >= 3
    assert student.state.play_rating.rating == PlayRating(student.state.play_rating.path).rating  # no answer, no change


def test_doing_things_shows_on_home(student):
    plan = post(student, "/profile", {"finished": True, "minutes": 30})["plan"]
    assert plan["tasks"][0]["id"] == "mistakes" and plan["next"] == "mistakes"
    for n in range(plan["tasks"][0]["amount"]):
        student.state.activity.add("mistake", ok=True, seconds=30, puzzle=str(n))
    student.signals["mistakes_due"] = 0
    after = get(student)
    assert after["plan"]["tasks"][0]["complete"] and after["plan"]["next"] != "mistakes"
    assert after["streak"]["current"] == 1 and after["week"]["days"] == 1
    student.state.activity.add("game", ok=True, result="win", side="white", opponent_rating=1000, mode="graded")
    assert {m["id"] for m in get(student)["milestones"]} == {"first-win", "beat-800", "beat-1000"}
    student.now[0] += timedelta(days=1)
    assert get(student)["milestones"] == []  # yesterday's news


def test_ratings_and_their_change(student):
    student.history["tactics"] = [{"at": (NOW - timedelta(days=n)).isoformat(), "rating": r}
                                  for n, r in ((50, 900), (40, 950), (3, 1000), (0, 1012.4))]
    ratings = get(student)["ratings"]
    assert ratings["tactics"] == {"rating": 1012, "change": pytest.approx(62.4)}
    assert ratings["playing"] == {"rating": None, "change": None}


def test_another_plan_and_a_changed_profile(student):
    plan = post(student, "/profile", {"finished": True, "minutes": 30})["plan"]
    other = post(student, "/plan")
    assert {t["id"] for t in other["tasks"]} != {t["id"] for t in plan["tasks"]}
    student.state.activity.add("game", ok=None, result="draw")
    after = post(student, "/profile", {"minutes": 10})["plan"]
    assert next(t for t in after["tasks"] if t["id"] == "game")["complete"]
    before = student.state.today.plan
    post(student, "/profile", {"days": 3})  # nothing to do with today
    assert student.state.today.plan is before


@pytest.mark.parametrize("body", [{"minutes": 17}, {"level": "master"}])
def test_answers_that_arent_choices(student, body):
    answer = student.client.post("/api/home/profile", json=body)
    assert answer.status_code == 400 and "isn't a choice" in answer.json()["detail"]
    assert student.client.post("/api/home/profile", json={"nickname": "x"}).status_code == 422
    assert get(student, "/profile")["profile"]["minutes"] == 20


def test_one_broken_feature_doesnt_take_home_with_it(student, caplog):
    def broken(state):
        raise RuntimeError("oh no")

    student.features.append(student.feature("courses", signals=broken))
    student.features.append(student.feature("lessons", signals=lambda state: {"lesson": None, "colour": "red"}))
    student.features[1] = student.feature("bots", rating_history=broken)
    student.state.puzzles, puzzles = None, student.state.puzzles
    try:
        assert post(student, "/profile", {"finished": True})["plan"]["total"] >= 3
        assert get(student, "/progress")["milestones"]
        get(student)
    finally:
        student.state.puzzles = puzzles
    said = [r.getMessage() for r in caplog.records if r.name == "app.routes.home"]
    assert len(said) == len(set(said))  # each said once, not on every visit
    for part in ("the courses signals", "the bots ratings", "the mistakes", "colour", "new_line"):
        assert any(part in line for line in said), part


def test_progress(student):
    log = student.state.activity
    log.add("tactic", ok=True, seconds=40, puzzle="p", mode="rated", rating=1010, themes=["fork"])
    log.add("game", ok=False, seconds=900, result="loss", accuracy=71.5, moves=30, mode="graded", side="white")
    found = get(student, "/progress")
    assert found["today"] == "2026-12-21" and found["calendar"][-1] == {"day": "2026-12-21", "count": 2, "minutes": 16}
    assert found["charts"]["accuracy"]["points"] == [{"day": "2026-12-21", "value": 71.5}]
    assert [k["kind"] for k in found["totals"]["week"]] == ["game", "tactic"]
    assert len(found["milestones"]) >= 20
    student.features.pop(0)  # no tactics module: the ratings in the log will do
    assert get(student, "/progress")["charts"]["tactics"]["latest"] == 1010


def test_the_real_features_all_give_fields_the_plan_knows(running):
    """Whatever is plugged in now: nothing fails, and nothing is misspelt."""
    state = running.app.state
    for name, feature in home._features().items():
        if hasattr(feature, "signals"):
            assert set(feature.signals(state)) <= set(Signals.__dataclass_fields__), name
        if hasattr(feature, "rating_history"):
            assert all({"at", "rating"} <= set(point) for point in feature.rating_history(state)), name
    assert isinstance(home.gather(state), Signals)


def test_a_copy_of_everything_to_download(student, tmp_path, monkeypatch):
    import io
    import zipfile

    from app import backup

    monkeypatch.setattr(student.state, "progress_dir", tmp_path)
    (tmp_path / "profile.json").write_text("{}")
    backup.daily(tmp_path, date(2026, 12, 20))
    listed = get(student, "/backups")
    assert [c["day"] for c in listed["copies"]] == ["2026-12-20"] and listed["folder"].endswith("backups")
    answer = student.client.get("/api/home/backup")
    assert answer.status_code == 200 and answer.headers["content-type"] == "application/zip"
    assert "chess-coach-progress-2026-12-21.zip" in answer.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
        assert archive.namelist() == ["profile.json"]


def test_home_has_the_last_game(student, monkeypatch):
    assert "last_game" in get(student)
    monkeypatch.setattr(student.state, "library", SimpleNamespace(list=lambda: [{"id": "abc", "opponent": "Rosie"}]))
    assert get(student)["last_game"] == {"id": "abc", "opponent": "Rosie"}
