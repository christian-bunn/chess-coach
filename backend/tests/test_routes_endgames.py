"""The endgame and checkmate endpoints, with the real engine."""

import chess
import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.config import find_stockfish
from app.endgames import EndgameStore, exercises, get_mate, load_drills, load_mates
from app.main import app
from app.routes import endgames as routes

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
    server.app.state.endgames = EndgameStore(tmp_path / "endgames.json")
    server.app.state.activity = ActivityLog(tmp_path / "activity.jsonl")
    return server


def test_the_path_through_the_drills(client):
    found = client.get("/api/endgames").json()
    assert [d["id"] for g in found["groups"] for d in g["drills"]] == [d.id for d in load_drills()]
    assert found["next"]["kind"] == "endgame" and found["next"]["id"] == load_drills()[0].id
    assert found["summary"] == {"total": len(load_drills()), "tried": 0, "done": 0, "due": 0, "mastered": 0}
    assert client.get("/api/endgames/drills/nonsense").status_code == 404


def test_a_drill_starts_somewhere_new_and_can_be_reopened(client):
    drill = client.get("/api/endgames/drills/opposition").json()
    assert drill["steps"] and drill["progress"]["attempts"] == 0
    start = drill["start"]
    again = client.get("/api/endgames/drills/opposition", params={"start": start["id"]}).json()
    assert again["start"] == start
    client.post("/api/endgames/drills/opposition/result", json={"start": start["id"], "passed": True, "clean": True})
    for _ in range(5):
        other = client.get("/api/endgames/drills/opposition").json()["start"]
        assert other["id"].split(":")[0] != start["id"].split(":")[0]
    assert client.get("/api/endgames/drills/opposition", params={"start": "99"}).status_code == 404


def test_a_good_move_is_answered_and_a_slip_is_called_at_once(client):
    url = "/api/endgames/drills/opposition"
    good = client.post(f"{url}/move", json={"start": "0", "moves": [], "uci": "e3d3"}).json()
    assert good["san"] == "Kd3" and good["verdict"]["status"] == "on_track" and good["reply"]
    board = chess.Board(client.get(url, params={"start": "0"}).json()["start"]["fen"])
    board.push_uci("e3d3")
    assert chess.Move.from_uci(good["reply"]["uci"]) in board.legal_moves

    bad = client.post(f"{url}/move", json={"start": "0", "moves": [], "uci": "d2d4"}).json()
    assert bad["reply"] is None and bad["verdict"]["status"] == "slipped"
    assert bad["verdict"]["better"] == "Kd3" and bad["verdict"]["now"] == "draw"
    assert client.post(f"{url}/move", json={"start": "0", "moves": [], "uci": "e3e8"}).status_code == 400
    # A legal line, but it's the opponent's turn after it.
    after = client.post(f"{url}/move", json={"start": "0", "moves": ["e3d3"], "uci": "d5e5"})
    assert after.status_code == 400


def test_a_hint_and_a_whole_drill_played_through(client):
    url = "/api/endgames/drills/square-rule"
    moves = []
    for _ in range(10):
        hint = client.post(f"{url}/hint", json={"start": "3", "moves": moves}).json()
        assert hint["piece"] in ("pawn", "king")
        played = client.post(f"{url}/move", json={"start": "3", "moves": moves, "uci": hint["uci"]}).json()
        moves += [hint["uci"]] + ([played["reply"]["uci"]] if played["reply"] else [])
        if played["verdict"]["status"] != "on_track":
            break
    assert (played["verdict"]["status"], played["verdict"]["reason"]) == ("reached", "converted")
    done = client.post(f"{url}/result", json={"start": "3", "passed": True, "clean": False, "seconds": 48}).json()
    assert done["progress"]["wins"] == 1 and done["progress"]["streak"] == 0 and done["next"]["id"] == "two-rooks"
    (record,) = client.app.state.activity.records()
    assert (record["kind"], record["ok"], record["seconds"]) == ("endgame", True, 48)
    assert record["detail"] == {"drill": "square-rule", "group": "King and pawn"}


def test_how_quickly_a_drill_was_won(client):
    url = "/api/endgames/drills/two-rooks/result"
    def result(**more):
        return client.post(url, json={"start": "0", "passed": True, "clean": True, **more}).json()

    first = result(moves=9)
    assert first["quickest"] and first["progress"]["best_moves"] == 9
    slower = result(moves=11)
    assert not slower["quickest"] and slower["progress"]["best_moves"] == 9
    assert result(moves=6, clean=False)["progress"]["best_moves"] == 9  # with help, it doesn't count
    assert not result()["quickest"]
    held = client.post("/api/endgames/drills/catch-pawn/result",
                       json={"start": "0", "passed": True, "clean": True, "moves": 12}).json()
    assert held["progress"]["best_moves"] is None and not held["quickest"]


def test_the_mate_the_engine_saw_from_the_start(client):
    url = "/api/endgames/drills/two-rooks"
    hint = client.post(f"{url}/hint", json={"start": "0", "moves": []}).json()
    first = client.post(f"{url}/move", json={"start": "0", "moves": [], "uci": hint["uci"]}).json()
    assert first["mate_in"] > 0
    line = [hint["uci"], first["reply"]["uci"]]
    hint = client.post(f"{url}/hint", json={"start": "0", "moves": line}).json()
    assert client.post(f"{url}/move", json={"start": "0", "moves": line, "uci": hint["uci"]}).json()["mate_in"] is None


def test_a_drawing_drill_can_be_held(client):
    url = "/api/endgames/drills/catch-pawn"
    fen = client.get(url, params={"start": "0"}).json()["start"]["fen"]
    assert chess.Board(fen).turn == chess.BLACK
    first = client.post(f"{url}/move", json={"start": "0", "moves": [], "uci": "h6g6"}).json()
    assert first["verdict"]["status"] == "on_track" and first["verdict"]["now"] == "draw" and first["reply"]
    lost = client.post(f"{url}/move", json={"start": "0", "moves": [], "uci": "h6h5"}).json()
    assert (lost["verdict"]["status"], lost["verdict"]["now"]) == ("slipped", "loss")


def test_the_patterns_and_their_mates(client):
    found = client.get("/api/endgames/mates").json()
    assert [p["id"] for p in found["patterns"]] == [p.id for p in load_mates()]
    assert all(chess.Board(p["fen"]).is_checkmate() for p in found["patterns"])
    detail = client.get("/api/endgames/mates/smothered").json()
    assert detail["tag"] == "smotheredMate" and len(detail["exercises"]) == 2
    assert [x["side"] for x in detail["exercises"]] == ["white", "black"]
    assert client.get("/api/endgames/mates/nonsense").status_code == 404


def test_every_exercise_is_solved_by_its_own_line(client):
    for pattern in load_mates():
        for i, x in enumerate(exercises(pattern)):
            url = f"/api/endgames/mates/{pattern.id}"
            moves = []
            while True:
                hint = client.post(f"{url}/hint", json={"position": i, "moves": moves}).json()
                played = client.post(f"{url}/move", json={"position": i, "moves": moves, "uci": hint["uci"]}).json()
                if played["status"] != "on_track":
                    break
                moves += [hint["uci"], played["reply"]["uci"]]
            assert played["status"] == "solved" and played["note"], (pattern.id, i)
            assert len(moves) // 2 + 1 == x.mate_in


def test_a_wrong_try_shows_the_answer_to_it(client):
    position = get_mate("scholars").practice[1]  # stop the mate on f7
    assert position.goal == "stop"
    url = "/api/endgames/mates/scholars/move"
    wrong = client.post(url, json={"position": 2, "moves": [], "uci": "a7a6"}).json()
    assert wrong["status"] == "wrong" and wrong["answer"]["san"] == "Qxf7#"
    other = client.post(url, json={"position": 2, "moves": [], "uci": "d8e7"}).json()
    assert other["status"] == "solved"  # not the move in the notes, but it stops it too


def test_finishing_a_pattern_is_recorded(client):
    done = client.post("/api/endgames/mates/ladder/result", json={"clean": True, "seconds": 90}).json()
    assert done["progress"]["streak"] == 1 and done["next"]["id"] == "back-rank"
    (record,) = client.app.state.activity.records()
    assert (record["kind"], record["ok"], record["detail"]) == ("mate", True, {"drill": "ladder", "pattern": "ladder"})


def test_what_home_is_told(client):
    drill = routes.signals(client.app.state)["drill"]
    assert (drill.kind, drill.id, drill.due) == ("endgame", load_drills()[0].id, False) and drill.why
