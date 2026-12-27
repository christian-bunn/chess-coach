"""The API of the puzzles from the student's own mistakes: what counts as solving one, and the game it's from."""

from dataclasses import replace

import chess
import pytest
from fastapi.testclient import TestClient

from app.background import GameLibrary
from app.config import find_stockfish
from app.imports import import_pgn
from app.main import app
from app.puzzles import PuzzleStore
from app.routes import mistakes

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

FOUND = ["e2e4", "d7d5"]


@pytest.fixture(scope="module")
def running():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(running, tmp_path):
    """The app with puzzles and games of its own, and one puzzle: 1.e4 d5, where White played 2.Qg4."""
    state = running.app.state
    kept = state.puzzles, state.library
    state.puzzles, state.library = PuzzleStore(tmp_path / "puzzles.json"), GameLibrary(tmp_path / "games")
    yield running
    state.puzzles, state.library = kept


@pytest.fixture
def pid(client):
    return client.app.state.puzzles.add(
        "position", moves=FOUND, color="white", played="d1g4", played_san="Qg4", best="e4d5", best_san="exd5",
        grade="blunder", comment=None, opening=None,
    ).id


def add_game(client, moves, day, me="White"):
    """Bring in a game of the student's, and return its id."""
    sides = {"White": "Rival", "Black": "Rival", me: "Me"}
    text = f'[White "{sides["White"]}"]\n[Black "{sides["Black"]}"]\n[UTCDate "2026.11.{day:02d}"]\n[Result "0-1"]\n\n{moves} 0-1\n'
    [game] = import_pgn(text, me=["me"]).games
    client.app.state.library.add([game])
    return game.id


@pytest.mark.parametrize(("grade", "uci", "correct", "close"), [
    ("best", "b1c3", True, False),
    ("excellent", "b1c3", True, False),
    ("good", "b1c3", False, True),
    ("good", "e4d5", True, False),  # the puzzle's own solution, whatever a second look makes of it
    ("inaccuracy", "b1c3", False, False),
])
def test_a_good_move_is_neither_a_solve_nor_a_miss(client, pid, monkeypatch, grade, uci, correct, close):
    real = mistakes.grade_played

    async def graded(*args):
        return replace(await real(*args), classification=grade)

    monkeypatch.setattr(mistakes, "grade_played", graded)
    tried = client.post(f"/api/puzzles/{pid}/attempt", json={"uci": uci}).json()
    assert (tried["correct"], tried["close"]) == (correct, close)


def test_the_game_a_puzzle_is_from(client, pid):
    assert client.get(f"/api/puzzles/{pid}/game").status_code == 404
    add_game(client, "1. e4 e5 2. Qg4 Nf6", 5)  # another position
    add_game(client, "1. e4 d5 2. Qg4 Bxg4", 6, me="Black")  # the other side
    assert client.get(f"/api/puzzles/{pid}/game").status_code == 404
    # The move may have been taken back, so a game that only reached the position will do...
    taken_back = add_game(client, "1. e4 d5 2. exd5 Qxd5", 4)
    assert client.get(f"/api/puzzles/{pid}/game").json() == {"id": taken_back, "move": 3}
    # ...but not if there's one where it was played, even an older one.
    played = add_game(client, "1. e4 d5 2. Qg4 Bxg4", 3)
    assert client.get(f"/api/puzzles/{pid}/game").json() == {"id": played, "move": 3}
    assert client.get("/api/puzzles/nope/game").status_code == 404


def played_from(client, fen, moves):
    plies = [{"uci": uci, "san": "", "grade": None} for uci in moves]
    return client.app.state.library.add_played(
        {"plies": plies, "evals": [], "userColor": "white", "result": None, "fen": fen},
        opponent="Rosie", opponent_rating=1000, mode="coached",
    )


def test_a_mistake_from_a_set_position(client):
    fen = "6k1/5ppp/8/8/8/8/5PPP/R5K1 b - - 0 23"
    body = {"moves": ["g8h8", "a1a2"], "fen": fen}  # missing mate in one
    saved = client.post("/api/puzzles", json=body).json()
    assert saved["saved"]
    pid = saved["id"]
    puzzle = client.get(f"/api/puzzles/{pid}").json()
    assert (puzzle["fen"], puzzle["moves"], puzzle["color"], puzzle["best"]) == (fen, ["g8h8"], "white", "a1a8")
    assert puzzle["comment"] == "You missed checkmate in one!"

    right = client.post(f"/api/puzzles/{pid}/attempt", json={"uci": "a1a8"}).json()
    assert right["correct"] and right["grade"]["delivers_mate"]
    assert not client.post(f"/api/puzzles/{pid}/attempt", json={"uci": "a1a3"}).json()["correct"]
    assert client.post(f"/api/puzzles/{pid}/attempt", json={"uci": "e2e4"}).status_code == 400
    assert client.get(f"/api/puzzles/{pid}/why").json()["steps"][0]["san"] == "24.Ra8#"
    asked = {"moves": puzzle["moves"], "fen": fen, "student_color": "white", "level": 3}
    assert client.post("/api/hint", json=asked).json()["move"] == "a1a8"

    assert client.get(f"/api/puzzles/{pid}/game").status_code == 404
    played_from(client, fen.replace("5PPP", "6PP"), ["g8h8", "a1a2"])  # the same moves from somewhere else
    played_from(client, fen, ["h7h6", "a1a2"])  # and other moves from here
    assert client.get(f"/api/puzzles/{pid}/game").status_code == 404
    gid = played_from(client, fen, ["g8h8", "a1a2"])
    assert client.get(f"/api/puzzles/{pid}/game").json() == {"id": gid, "move": 2}


def test_the_first_move_from_a_set_position(client):
    body = {"moves": ["a1a2"], "fen": "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"}
    pid = client.post("/api/puzzles", json=body).json()["id"]
    assert client.get(f"/api/puzzles/{pid}").json()["moves"] == []
    assert client.post(f"/api/puzzles/{pid}/attempt", json={"uci": "a1a8"}).json()["correct"]


def test_the_same_position_from_two_starts_is_one_puzzle(client):
    first = client.post("/api/puzzles", json={"moves": ["e2e4", "d7d5", "d1g4"], "fen": chess.STARTING_FEN}).json()
    assert client.get(f"/api/puzzles/{first['id']}").json()["fen"] is None  # the normal start, written out
    board = chess.Board()
    for uci in FOUND:
        board.push_uci(uci)
    assert client.post("/api/puzzles", json={"moves": ["d1g4"], "fen": board.fen()}).json() == first
    [puzzle] = client.get("/api/puzzles/all").json()
    assert puzzle["moves"] == FOUND and puzzle["lapses"] == 1


def test_an_impossible_position_is_refused(client):
    body = {"moves": ["e2e4"], "fen": "8/8/8/8/8/8/4P3/8 w - - 0 1"}
    assert client.post("/api/puzzles", json=body).status_code == 400


def test_a_game_from_a_set_position_isnt_it(client, pid):
    # The same moves, but White starts without a queen's knight.
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/R1BQKBNR w KQkq - 0 1"
    played_from(client, fen, [*FOUND, "d1g4"])
    assert client.get(f"/api/puzzles/{pid}/game").status_code == 404
