"""The API of guessing a game's moves, with the real engine."""

import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.background import GameLibrary
from app.config import find_stockfish
from app.guess import GuessStore
from app.imports import import_pgn
from app.main import app

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

# After 1.e4 e5 2.Nf3 Nc6 3.Bc4 h5 White's moves are guessed from 4.d3, and Black's from 3...h5.
PGN = """[White "A"]
[Black "B"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 h5 4. d3 h4 5. O-O h3 6. g3 d6 7. c3 a6 8. a4 a5 9. Be3 b6 1-0
"""
SET_UP = """[White "A"]
[Black "B"]
[SetUp "1"]
[FEN "3r2k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"]
[Result "1-0"]

1. Rxd8# 1-0
"""


@pytest.fixture(scope="module")
def running():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(running, tmp_path):
    """The app with games and scores of its own."""
    state = running.app.state
    kept = state.guess, state.library, state.activity
    state.guess, state.library = GuessStore(tmp_path / "guess.json"), GameLibrary(tmp_path / "games")
    state.activity = ActivityLog(tmp_path / "activity.jsonl")
    state.guesses.clear()
    yield running
    state.guess, state.library, state.activity = kept


def add(client, pgn=PGN):
    """A game brought in as PGN, not analysed yet. Returns its id."""
    found = import_pgn(pgn, color="white")
    client.app.state.library.add(found.games)
    return found.games[0].id


def test_nothing_to_begin_with(client):
    nothing = {"games": 0, "last": None}
    assert client.get("/api/guess").json() == {"best": [], "summary": nothing}
    assert client.get("/api/guess/summary").json() == nothing
    assert client.get("/api/guess/0123456789ab").status_code == 404
    assert client.post("/api/guess/nope/attempt", json={"ply": 0, "uci": "e2e4"}).status_code == 404


def test_a_game_that_was_brought_in(client):
    gid = add(client)
    found = client.get(f"/api/guess/{gid}").json()
    assert found["game"]["opponent"] == "B" and found["fen"] is None and len(found["moves"]) == 18
    assert found["asked"] == {"white": [6, 8, 10, 12, 14, 16], "black": [5, 7, 9, 11, 13, 15, 17]}
    assert found["best"] == {"white": None, "black": None} and found["points"]["same"] == 3 and found["handful"] == 5


def test_guesses(client):
    url = f"/api/guess/{add(client)}/attempt"

    def guess(ply, uci):
        return client.post(url, json={"ply": ply, "uci": uci})

    same = guess(6, "d2d3").json()
    assert (same["verdict"], same["points"], same["played"]) == ("same", 3, "4.d3")
    # A bishop for a pawn, with check, and nothing to follow.
    worse = guess(8, "c1h6").json()
    assert (worse["verdict"], worse["points"], worse["guess"]) == ("clear", 0, "5.Bh6")
    assert worse["reply"] in ("h8h6", "g8h6", "g7h6") and "bishop" in worse["text"][0]
    assert guess(8, "c1h6").json() == worse and len(client.app.state.guesses) == 2
    assert guess(8, "e2e4").status_code == 400 and guess(99, "e2e4").status_code == 400


def test_a_game_from_a_set_position(client):
    gid = add(client, SET_UP)
    found = client.get(f"/api/guess/{gid}").json()
    assert found["fen"].startswith("3r2k1") and found["asked"] == {"white": [0], "black": []}
    missed = client.post(f"/api/guess/{gid}/attempt", json={"ply": 0, "uci": "g2g3"}).json()
    assert missed["verdict"] == "clear" and missed["played"] == "1.Rxd8#" and missed["reply"] == "d8d1"
    # A short game that's finished counts, however few guesses it had.
    done = client.post(f"/api/guess/{gid}/result", json={"side": "white", "verdicts": ["clear"], "finished": True})
    assert done.json()["recorded"]


def test_the_result(client):
    gid = add(client)

    def finish(verdicts, finished=True, side="white"):
        return client.post(f"/api/guess/{gid}/result", json={
            "side": side, "verdicts": verdicts, "finished": finished, "seconds": 90})

    few = finish(["same"] * 4, finished=False).json()
    assert few == {"recorded": False, "beaten": False, "before": None, "best": None}
    assert client.app.state.activity.records() == []

    first = finish(["same", "same", "equal", "little", "clear", "better"]).json()
    assert first["recorded"] and first["beaten"] and first["before"] is None
    assert (first["best"]["score"], first["best"]["of"], first["best"]["finished"]) == (12, 18, True)
    [record] = client.app.state.activity.records()
    assert (record["kind"], record["ok"], record["seconds"]) == ("guess", None, 90)
    assert record["detail"] == {
        "game": gid, "side": "white", "score": 12, "of": 18, "guesses": 6, "same": 2, "better": 1, "equal": 1,
        "little": 1, "clear": 1, "finished": True,
    }
    stopped = finish(["equal"] * 5, finished=False).json()
    assert stopped["recorded"] and not stopped["beaten"] and stopped["best"]["score"] == 12

    assert finish(["same"] * 7).status_code == 400  # White has six
    assert finish(["good"]).status_code == 422
    last = client.get("/api/guess/summary").json()
    assert last["games"] == 1 and (last["last"]["score"], last["last"]["of"], last["last"]["opponent"]) == (10, 15, "B")
    assert client.get(f"/api/guess/{gid}").json()["best"]["white"]["score"] == 12
    client.app.state.library.remove(gid)
    assert client.get("/api/guess/summary").json()["last"]["opponent"] is None  # the score stays
