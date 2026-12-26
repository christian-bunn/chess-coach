"""The tactics endpoints: the pages' data, solving a puzzle, checking a move with the engine, runs, and what other
features read."""

import random

import chess
import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.config import find_stockfish
from app.main import app
from app.routes import tactics as routes
from app.tactics import ENOUGH, THEMES, TacticsStore, load_puzzles
from app.today import Tactics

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
    state.activity = ActivityLog(tmp_path / "activity.jsonl")
    state.tactics = TacticsStore(tmp_path / "tactics.json", load_puzzles(), rng=random.Random(1))
    return server


def answer(client, puzzle, solved=True, mode="rated", **more):
    response = client.post(f"/api/tactics/puzzles/{puzzle['id']}/result",
                           json={"mode": mode, "solved": solved, "seconds": 12.34, **more})
    assert response.status_code == 200, response.text
    return response.json()


def test_overview_to_begin_with(client):
    found = client.get("/api/tactics").json()
    assert found["rated"] is False and found["history"] == [] and found["weak"] == [] and found["missed"] == 0
    assert found["runs"] == {"survival": {"best": None, "played": 0}, "sprint": {"best": None, "played": 0}}
    assert {t["tag"] for g in found["groups"] for t in g["themes"]} == set(THEMES)


def test_solving_rated_puzzles(client):
    first = client.get("/api/tactics/next").json()
    assert first["story"] and first["idea"] and not first["again"] and first["themes"][0]["name"]
    assert client.get("/api/tactics/next").json()["id"] == first["id"]  # a reload
    got = answer(client, first)
    assert got["change"] > 0 and got["back_in"] is None and got["next"]["id"] != first["id"]
    assert client.get("/api/tactics/next").json()["id"] == got["next"]["id"]
    missed = answer(client, got["next"], solved=False)
    assert missed["change"] < 0 and missed["back_in"] == 1

    records = client.app.state.activity.records()
    assert [(r["kind"], r["ok"], r["seconds"]) for r in records] == [("tactic", True, 12.3), ("tactic", False, 12.3)]
    detail = records[0]["detail"]
    assert detail == {"puzzle": first["id"], "puzzle_rating": first["rating"], "mode": "rated", "rating": got["rating"],
                      "themes": detail["themes"]}
    assert set(detail["themes"]) == {t["tag"] for t in first["themes"]}
    found = client.get("/api/tactics").json()
    assert found["rated"] and len(found["history"]) == 2 and found["today"] == {"done": 2, "solved": 1}


def test_theme_practice(client):
    page = client.get("/api/tactics/themes/fork").json()
    assert page["name"] == "Forks" and page["spot"] and page["example"]["squares"] and page["rating"] is None
    puzzle = client.get("/api/tactics/next", params={"theme": ["fork"]}).json()
    assert "fork" in [t["tag"] for t in puzzle["themes"]]
    got = answer(client, puzzle, mode="theme", theme=["fork"])
    assert got["change"] is None and "fork" in [t["tag"] for t in got["next"]["themes"]]
    record = client.app.state.activity.records()[0]
    assert record["detail"]["mode"] == "theme" and "rating" not in record["detail"]
    assert client.get("/api/tactics/next", params={"theme": ["mix"]}).status_code == 200
    assert client.get("/api/tactics/next", params={"theme": ["nonsense"]}).status_code == 404
    assert client.get("/api/tactics/themes/nonsense").status_code == 404


def test_checking_a_move_with_the_engine(client):
    puzzles = load_puzzles()
    puzzle = next(p for p in puzzles.by_theme["hangingPiece"] if p.rating > 700 and p.answers == 1)
    board, wanted = puzzle.board(), puzzle.line()[0]
    right = client.post(f"/api/tactics/puzzles/{puzzle.id}/check", json={"answer": 0, "uci": wanted.uci()}).json()
    assert right["result"] == "right"
    results = []
    for move in list(board.legal_moves)[:6]:
        if move != wanted:
            found = client.post(f"/api/tactics/puzzles/{puzzle.id}/check", json={"answer": 0, "uci": move.uci()}).json()
            results.append(found["result"])
            assert found["text"]
    assert results.count("wrong") >= 3
    assert client.post(f"/api/tactics/puzzles/{puzzle.id}/check", json={"answer": 0, "uci": "a1a1"}).status_code == 400
    assert client.post(f"/api/tactics/puzzles/{puzzle.id}/check", json={"answer": 5, "uci": wanted.uci()}).status_code == 400
    assert client.post("/api/tactics/puzzles/nope/check", json={"answer": 0, "uci": "e2e4"}).status_code == 404


def test_why_the_solution_works(client):
    puzzle = load_puzzles().get("AFYtT")  # a rook takes with check, then gives checkmate
    found = client.get(f"/api/tactics/puzzles/{puzzle.id}/why").json()
    steps = found["steps"]
    assert [step["uci"] for step in steps] == list(puzzle.moves)
    assert [step["mine"] for step in steps] == [False, True, False, True]
    assert steps[1]["text"].startswith("Takes the rook on b8") and steps[1]["squares"] == ["b8"]
    assert steps[2]["text"] == "The only legal move." and steps[3]["text"].startswith("Checkmate.")
    assert found["result"] is None  # it ends in checkmate, and the story says so
    # What's wrong with taking back the knight, in the engine's own line: every move of it is legal.
    aside = steps[1]["aside"]
    assert aside["text"].startswith("Taking back with 37.Rxf7 looks natural, but ") and aside["at"] == 1
    board = chess.Board(puzzle.fen)
    for uci in [*puzzle.moves[: aside["at"]], *aside["moves"]]:
        board.push_uci(uci)
    # Asked again, it's the same answer, and it isn't worked out again.
    kept = client.app.state.tactics_explained[puzzle.id]
    assert client.get(f"/api/tactics/puzzles/{puzzle.id}/why").json() == found
    assert client.app.state.tactics_explained[puzzle.id] is kept
    assert client.get("/api/tactics/puzzles/nope/why").status_code == 404


def test_trying_a_missed_puzzle_again_is_marked_in_the_log(client):
    puzzle = client.get("/api/tactics/next").json()
    answer(client, puzzle, solved=False)
    answer(client, puzzle, mode="theme")
    first, second = client.app.state.activity.records()
    assert not first["ok"] and "again" not in first["detail"]
    assert second["ok"] and second["detail"]["again"] is True


def test_a_run(client):
    run = client.post("/api/tactics/runs/survival/start").json()
    assert run["best"] is None and run["puzzles"][0]["rating"] < run["puzzles"][-1]["rating"]
    assert answer(client, run["puzzles"][0], mode="survival", more=False)["next"] is None
    done = client.post("/api/tactics/runs/survival/finish", json={"score": 14, "seconds": 200}).json()
    assert done == {"best": None, "record": True, "recent": [14]}
    again = client.post("/api/tactics/runs/survival/finish", json={"score": 9}).json()
    assert again == {"best": 14, "record": False, "recent": [14, 9]}
    records = client.app.state.activity.records(["run"])
    assert [r["detail"] for r in records] == [{"mode": "survival", "score": 14}, {"mode": "survival", "score": 9}]
    assert client.get("/api/tactics").json()["runs"]["survival"] == {"best": 14, "played": 2}
    assert client.post("/api/tactics/runs/marathon/start").status_code == 422


def test_going_over_missed_ones(client):
    ids = [p.id for p in load_puzzles().all[100:103]]
    found = client.get("/api/tactics/puzzles", params={"id": [*ids, "nope"]}).json()
    assert [p["id"] for p in found] == ids
    assert client.get("/api/tactics/missed").json() == []


def test_what_home_and_progress_read(client):
    state = client.app.state
    assert routes.signals(state) == {"tactics": Tactics(rating=None, weak_themes=())}
    assert routes.rating_history(state) == []
    store = state.tactics
    for solved in [True] * 20 + [False] * (ENOUGH + 4):
        tags = () if solved else ("fork",)
        store.record(store.next(tags).puzzle.id, "rated" if solved else "theme", solved)
    found = routes.signals(state)["tactics"]
    assert found.rating == store.rating
    assert "fork" in [t.theme for t in found.weak_themes] and all(0 <= t.success <= 1 for t in found.weak_themes)
    history = routes.rating_history(state)
    assert len(history) == 20 and history[-1]["rating"] == store.rating and set(history[0]) == {"at", "rating"}
