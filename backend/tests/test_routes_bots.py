"""The bots' endpoints: choosing one, its moves, and what happens when a game ends."""

import chess
import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.bots import BOTS, PlayRating
from app.config import find_stockfish
from app.main import app
from app.routes import bots as routes
from app.today import Signals

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

PONZIANI = ["e2e4", "e7e5", "g1f3", "b8c6", "c2c3"]
SCHOLARS_MATE = ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"]
SIX_MOVES = "e4 e5 Nf3 Nc6 c3 Nf6 d4 Nxe4 d5 Ne7 Nxe5 Ng6"


class Library:
    def __init__(self):
        self.games = []

    def add_played(self, snapshot, *, opponent, opponent_rating, mode, seconds=None, time_control=None, clocks=None):
        self.games.append((snapshot, opponent, opponent_rating, mode, seconds))
        self.timing = time_control, clocks
        return f"library-{len(self.games)}"

    def list(self):
        return []


class Analyser:
    def __init__(self):
        self.woken = 0

    def wake(self):
        self.woken += 1


@pytest.fixture(scope="module")
def running():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(running, tmp_path):
    state = running.app.state
    before = state.play_rating, state.activity, state.library, state.analyser
    state.play_rating = PlayRating(tmp_path / "play.json")
    state.activity = ActivityLog(tmp_path / "activity.jsonl")
    state.library, state.analyser = Library(), Analyser()
    yield running
    state.play_rating, state.activity, state.library, state.analyser = before


def grade(color, classification, win_loss):
    return {"color": color, "classification": classification, "win_loss": win_loss}


def finished(moves, **changes):
    sides = ("white", "black")
    plies = [{"uci": uci, "san": "?", "grade": grade(sides[i % 2], "best", 0.0)} for i, uci in enumerate(moves)]
    return {
        "id": "game-0001", "bot": "wren", "side": "white", "mode": "graded", "result": "win", "seconds": 61.5,
        "snapshot": {"plies": plies, "evals": [None] * (len(plies) + 1), "userColor": "white", "result": "You win!"},
    } | changes


def ucis(sans):
    board = chess.Board()
    return [board.push_san(san).uci() for san in sans.split()]


def test_choosing_an_opponent(client):
    found = client.get("/api/bots").json()
    assert [bot["id"] for bot in found["bots"]] == [bot.id for bot in BOTS]
    assert found["bots"][0]["record"] == {"wins": 0, "losses": 0, "draws": 0}
    assert found["suggested"]["id"] in {bot.id for bot in BOTS} and found["suggested"]["reason"]
    assert found["rating"]["games"] == 0
    assert any(o["name"].startswith("Ponziani") for o in found["openings"])
    levels = client.get("/api/levels").json()
    assert all(level["elo"] and level["description"] and level["greeting"] for level in levels)


def test_a_bot_plays_the_opening_being_practised(client):
    line = PONZIANI[:3] + ["b8c6"]
    move = client.post("/api/bot-move", json={"moves": line[:3], "level": "bramble", "opening": line}).json()
    assert move["uci"] == "b8c6"
    assert client.post("/api/bot-move", json={"moves": [], "level": "nobody"}).status_code == 400


def test_a_bot_plays_on_until_a_position_has_really_come_up_three_times(client):
    shuffle = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    assert client.post("/api/bot-move", json={"moves": shuffle[:-1], "level": "pebble"}).status_code == 200
    assert client.post("/api/bot-move", json={"moves": shuffle, "level": "pebble"}).status_code == 409


def test_a_finished_game_is_recorded_once(client):
    state = client.app.state
    moves = ucis(SIX_MOVES)
    body = finished(moves)
    body["snapshot"]["plies"][2]["grade"] = grade("white", "blunder", 30.0)
    body["snapshot"]["plies"][3]["grade"] = grade("black", "blunder", 30.0)
    first = client.post("/api/bots/games", json=body).json()
    assert first["recorded"] and first["rated"] and first["after"] > first["before"] == 800
    assert state.analyser.woken == 1
    assert first["game"] == "library-1" and 50 < first["accuracy"] < 100

    [record] = state.activity.records()
    assert (record["kind"], record["ok"], record["seconds"]) == ("game", True, 61.5)
    assert record["detail"] == {
        "result": "win", "side": "white", "opponent": "Wren", "opponent_rating": 850, "accuracy": first["accuracy"],
        "mode": "graded", "opening": record["detail"]["opening"], "eco": "C44", "moves": 6, "blunders": 1,
    }  # and no "started_from": it's from the beginning
    assert record["detail"]["opening"].startswith("Ponziani")

    again = client.post("/api/bots/games", json=body).json()
    assert (again["before"], again["after"]) == (first["before"], first["after"])
    assert len(state.activity.records()) == len(state.library.games) == len(state.play_rating.games) == 1
    assert client.get("/api/bots").json()["bots"][3]["record"]["wins"] == 1


def test_a_timed_game_is_kept_with_its_clock(client):
    moves = ucis(SIX_MOVES)
    clocks = [None, None, *(300.0 - n for n in range(len(moves) - 2))]
    body = finished(moves, time_control="300+3", clocks=clocks)
    assert client.post("/api/bots/games", json=body).json()["game"] == "library-1"
    assert client.app.state.library.timing == ("300+3", clocks)
    for wrong in ({"time_control": "5 min"}, {"clocks": [-1.0]}):
        assert client.post("/api/bots/games", json=body | wrong).status_code == 422
    # A page from before games kept their clock sends neither.
    client.post("/api/bots/games", json=finished(moves, id="game-0002"))
    assert client.app.state.library.timing == (None, None)


def test_coached_games_are_kept_but_dont_move_the_rating(client):
    found = client.post("/api/bots/games", json=finished(ucis(SIX_MOVES), mode="coached", result="draw")).json()
    assert found["recorded"] and not found["rated"] and found["after"] == found["before"]
    assert client.app.state.activity.records()[0]["ok"] is None
    assert routes.rating_history(client.app.state) == []


def test_the_threats_a_coached_game_asked_about(client):
    moves = ucis(SIX_MOVES)
    records = client.app.state.activity.records
    client.post("/api/bots/games", json=finished(moves, mode="coached", threats_asked=7, threats_spotted=5))
    assert (records()[0]["detail"]["threats"], records()[0]["detail"]["threats_spotted"]) == (7, 5)
    # A page that miscounts doesn't lose the game, and one that asked nothing (or is older) leaves nothing behind.
    client.post("/api/bots/games", json=finished(moves, id="game-0002", threats_asked=1, threats_spotted=2))
    assert records()[1]["detail"]["threats_spotted"] == 1
    client.post("/api/bots/games", json=finished(moves, id="game-0003"))
    assert "threats" not in records()[2]["detail"] and "threats_spotted" not in records()[2]["detail"]


def test_a_game_that_followed_the_students_opponents_says_so(client):
    moves = ucis(SIX_MOVES)
    records = client.app.state.activity.records
    first = client.post("/api/bots/games", json=finished(moves, faced=True)).json()
    assert first["rated"] and records()[0]["detail"]["faced"] is True
    for n, older in enumerate(({"faced": False}, {}), start=2):
        client.post("/api/bots/games", json=finished(moves, id=f"game-000{n}", **older))
        assert "faced" not in records()[-1]["detail"]


def test_only_the_students_own_moves_count_after_a_set_position(client):
    moves = ucis(SIX_MOVES) + ["d1d4", "d8e7"]
    body = finished(moves, set_plies=4, started_from="Scotch Game")
    body["snapshot"]["plies"][0]["grade"] = grade("white", "blunder", 60.0)
    found = client.post("/api/bots/games", json=body).json()
    assert found["recorded"] and not found["rated"] and found["accuracy"] == 100
    detail = client.app.state.activity.records()[0]["detail"]
    assert detail["blunders"] == 0 and detail["started_from"] == "Scotch Game"
    assert len(client.app.state.library.games) == 1


def test_a_game_from_a_set_up_position_is_kept_and_nothing_more(client):
    state = client.app.state
    fen = "4k3/8/8/8/8/8/8/3QK3 b - - 0 23"
    body = finished(["e8e7", "d1d5", "e7f6", "e1e2", "f6e7", "e2e3", "e7f6", "e3e4", "f6e7", "e4e5"])
    body["snapshot"]["fen"] = fen
    found = client.post("/api/bots/games", json=body | {"started_from": "position you set up"}).json()
    assert found["recorded"] and not found["rated"] and found["game"] == "library-1"
    assert state.library.games[0][0]["fen"] == fen
    [record] = state.activity.records()
    assert record["seconds"] == 61.5 and record["detail"]["set_position"] and record["detail"]["opening"] is None
    assert client.get("/api/bots").json()["bots"][3]["record"]["wins"] == 0 and routes.rating_history(state) == []
    # The moves have to be possible from there, and the position in a game.
    assert client.post("/api/bots/games", json=finished(["e2e4"], snapshot=body["snapshot"] | {"fen": None})).status_code == 400
    assert client.post("/api/bots/games", json=body | {"snapshot": body["snapshot"] | {"fen": "junk"}}).status_code == 400
    # The normal position written out is a normal game.
    body = finished(ucis(SIX_MOVES), id="game-0002")
    body["snapshot"]["fen"] = chess.STARTING_FEN
    assert client.post("/api/bots/games", json=body).json()["rated"] and state.library.games[1][0]["fen"] is None


def test_a_bot_plays_from_a_set_up_position(client):
    fen = "4k3/8/8/8/8/8/8/3QK3 b - - 0 23"
    move = client.post("/api/bot-move", json={"moves": [], "level": "wren", "fen": fen}).json()
    assert move["color"] == "black" and move["uci"].startswith("e8")


def test_a_couple_of_moves_isnt_a_game_unless_its_checkmate(client):
    assert not client.post("/api/bots/games", json=finished(PONZIANI, result="loss")).json()["recorded"]
    assert client.app.state.activity.records() == [] and client.app.state.play_rating.games == []
    assert client.post("/api/bots/games", json=finished(SCHOLARS_MATE)).json()["recorded"]


def test_a_library_that_fails_doesnt_lose_the_result(client):
    client.app.state.library.add_played = None
    found = client.post("/api/bots/games", json=finished(ucis(SIX_MOVES))).json()
    assert found["recorded"] and found["game"] is None


def test_bad_games_are_refused(client):
    assert client.post("/api/bots/games", json=finished(["e2e5"])).status_code == 400
    assert client.post("/api/bots/games", json=finished(PONZIANI, bot="nobody")).status_code == 400


def test_what_home_and_progress_read(client):
    state = client.app.state
    opponent = Signals(**routes.signals(state)).opponent
    assert opponent.name and opponent.rating and opponent.why
    assert opponent.mode == "graded"  # so that the first games set a rating
    client.post("/api/bots/games", json=finished(ucis(SIX_MOVES)))
    [point] = routes.rating_history(state)
    assert point["rating"] == state.play_rating.rating and point["at"]


def test_starting_level(client):
    assert client.app.state.play_rating.start_at(1100)
    assert client.get("/api/bots").json()["suggested"]["id"] == "ember"
