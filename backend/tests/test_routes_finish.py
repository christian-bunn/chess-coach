"""The API of the wins that got away, with the real engine."""

import chess
import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.background import GameLibrary
from app.config import find_stockfish
from app.finish import DrillStore
from app.main import app
from app.routes import finish as routes

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

# A rook and pawns against pawns: won, by about a rook.
WON = "6k1/5ppp/8/8/8/8/1P3PPP/R6K w - - 12 30"


@pytest.fixture(scope="module")
def running():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(running, tmp_path):
    """The app with games and drills of its own."""
    state = running.app.state
    kept = state.finish, state.library, state.activity
    state.finish, state.library = DrillStore(tmp_path / "finish.json"), GameLibrary(tmp_path / "games")
    state.activity = ActivityLog(tmp_path / "activity.jsonl")
    yield running
    state.finish, state.library, state.activity = kept


def add(client, fen, moves, chances, outcome="The game was a draw.", opponent="Cobbler"):
    """A game the student played, already analysed, with the given winning chances. Returns its id."""
    board, plies = chess.Board(fen), []
    color = "white" if board.turn else "black"
    for uci in moves:
        plies.append({"uci": uci, "san": board.san_and_push(chess.Move.from_uci(uci)), "grade": None})
    evals = [{"cp": 0, "mate": None, "white_win": c if color == "white" else 100 - c} for c in chances]
    snapshot = {"plies": plies, "evals": evals, "userColor": color, "result": outcome, "fen": fen}
    library = client.app.state.library
    gid = library.add_played(snapshot, opponent=opponent, opponent_rating=1000, mode="graded")
    library.finish(gid, snapshot, {"accuracy": 80.0, "opponent_accuracy": 80.0})
    game = library.get(gid)  # as if from a while ago, so that it's due
    library._save({**game, "played_at": "2026-01-01T09:00:00+00:00"})
    return gid


def the_drill(client):
    [drill] = client.get("/api/finish").json()["drills"]
    return drill


def test_nothing_to_begin_with(client):
    assert client.get("/api/finish").json() == {
        "drills": [], "summary": {"total": 0, "due": 0, "mastered": 0, "next_due": None}}
    assert routes.signals(client.app.state) == {"finish_due": 0}
    assert client.get("/api/finish/nope").status_code == 404


def test_from_the_game_to_the_list_and_the_plan(client):
    gid = add(client, "6k1/5pp1/7p/8/8/8/1P3PPP/R6K w - - 12 30", ["a1a7", "g8h7"], [85, 50, 50])
    assert routes.signals(client.app.state) == {"finish_due": 1}
    drill = the_drill(client)
    assert (drill["game"], drill["move"], drill["ply"], drill["goal"], drill["is_due"]) == (gid, 30, 0, "hold", True)
    found = client.get(f"/api/finish/{drill['id']}").json()
    assert found["against"]["name"] == "Cobbler" and (found["budget"], found["hold"], found["overwhelming"]) == (40, 5, 95)
    client.app.state.library.remove(gid)
    assert the_drill(client)["game"] is None  # the drill stays, without the link
    assert client.delete(f"/api/finish/{drill['id']}").json() == {"removed": True}
    assert client.delete(f"/api/finish/{drill['id']}").status_code == 404


def test_a_stranger_is_played_by_whoever_suits_the_student(client):
    add(client, "6k1/5pp1/7p/8/8/8/1P3PPP/R6K w - - 12 30", ["a1a7", "g8h7"], [85, 50, 50], opponent="Somebody")
    found = client.get(f"/api/finish/{the_drill(client)['id']}").json()
    assert found["bot"] is None
    assert found["against"]["id"] == client.app.state.play_rating.suggest().bot.id


def test_one_that_wasnt_won_after_all_comes_off_the_list(client):
    add(client, "6k1/5ppp/8/8/8/8/5PPP/6K1 w - - 0 30", ["g1f1", "g8f8"], [85, 50, 50])
    did = the_drill(client)["id"]
    gone = client.get(f"/api/finish/{did}")
    assert gone.status_code == 404 and "wasn't won after all" in gone.json()["detail"]
    assert client.get("/api/finish").json()["drills"] == []


def test_a_good_move_a_slip_and_checkmate(client):
    # Queen and king against a king in the corner, where one careless move is stalemate.
    fen = "7k/8/5K2/8/8/8/Q7/8 w - - 0 60"
    add(client, fen, ["a2a7", "h8g8"], [97, 50, 50])
    did = the_drill(client)["id"]
    url = f"/api/finish/{did}"
    assert the_drill(client)["goal"] == "mate"

    def move(uci, moves=()):
        return client.post(f"{url}/move", json={"moves": list(moves), "uci": uci, "bot": "cobbler"})

    good = move("a2a7").json()
    assert good["san"] == "Qa7" and good["verdict"]["status"] == "on_track" and good["reply"]["uci"] == "h8g8"
    assert good["verdict"]["held"] == 0  # only checkmate converts this one
    stuck = move("a2f7").json()  # g7, g8 and h7 are all covered, and it isn't check
    assert (stuck["verdict"]["status"], stuck["verdict"]["reason"], stuck["reply"]) == ("drawn", "stalemate", None)
    mate = move("a7g7", ["a2a7", "h8g8"]).json()
    assert (mate["verdict"]["status"], mate["verdict"]["reason"]) == ("reached", "mate")
    assert move("e2e4").status_code == 400
    assert move("h8g8", ["a2a7"]).status_code == 400  # not the student's move
    assert client.post(f"{url}/move", json={"moves": [], "uci": "a2a7", "bot": "nobody"}).status_code == 400

    hint = client.post(f"{url}/hint", json={"moves": ["a2a7", "h8g8"]}).json()
    assert chess.Move.from_uci(hint["uci"]) in chess.Board("6k1/Q7/5K2/8/8/8/8/8 w - - 2 61").legal_moves
    assert hint["piece"] in ("queen", "king")
    assert client.post(f"{url}/hint", json={"moves": ["a2a7", "h8g8", "a7g7"]}).status_code == 400

    done = client.post(f"{url}/result", json={"converted": True, "clean": True, "seconds": 95}).json()
    assert (done["streak"], done["wins"], done["is_due"]) == (1, 1, False)
    [record] = client.app.state.activity.records()
    assert (record["kind"], record["ok"], record["seconds"], record["detail"]) == ("finish", True, 95, {"drill": did})
    assert routes.signals(client.app.state) == {"finish_due": 0}


def test_a_piece_given_away_is_caught_with_the_reply(client):
    fen = "1b4k1/5pp1/7p/8/8/8/1P3PPP/RR5K w - - 0 30"
    add(client, fen, ["a1a7", "b8a7"], [88, 50, 50])
    did = the_drill(client)["id"]
    body = {"moves": [], "uci": "a1a7", "bot": "cobbler"}
    # Two rooks and a pawn down to one rook against a bishop: still winning or not is the engine's to say, and what it
    # says and the chances have to agree.
    verdict = client.post(f"/api/finish/{did}/move", json=body).json()["verdict"]
    assert verdict["status"] in ("on_track", "slipped")
    assert (verdict["chance"] <= 60) == (verdict["status"] == "slipped")


def test_holding_an_overwhelming_lead_converts_it(client):
    """Playing the engine's moves against a bot, from a rook up, gets there inside the budget."""
    add(client, WON.replace("5ppp", "5pp1"), ["a1a7", "g8h7"], [85, 50, 50])
    did, moves = the_drill(client)["id"], []
    url = f"/api/finish/{did}"
    for _ in range(40):
        uci = client.post(f"{url}/hint", json={"moves": moves}).json()["uci"]
        played = client.post(f"{url}/move", json={"moves": moves, "uci": uci, "bot": "cobbler"}).json()
        moves += [uci] + ([played["reply"]["uci"]] if played["reply"] else [])
        if played["verdict"]["status"] != "on_track":
            break
    assert played["verdict"]["status"] == "reached", played
    assert played["verdict"]["reason"] == "mate" or played["verdict"]["held"] == 5
