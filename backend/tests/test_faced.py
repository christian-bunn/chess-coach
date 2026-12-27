"""A bot that answers as the student's own opponents did: which games count, the draw, and what /api/bot-move says."""

import random
from collections import Counter

import chess
import pytest
from fastapi.testclient import TestClient

from app.background import GameLibrary
from app.bots import OPENINGS, PRACTICE, _opening_moves
from app.config import find_stockfish
from app.faced import Faced, _reached_after, games_to_follow, on_the_way, reply
from app.main import app
from app.openings import OwnGames
from tests.test_background import from_set_up, imported, pgn
from tests.test_grading import board_after

try:
    find_stockfish()
except RuntimeError:
    HAS_ENGINE = False
else:
    HAS_ENGINE = True

PONZIANI = ("e4", "e5", "Nf3", "Nc6", "c3")


def answers(*replies):
    """Games where the student played the Ponziani and met these third moves."""
    return [pgn(f"1. e4 e5 2. Nf3 Nc6 3. c3 {reply} 4. d4", n) for n, reply in enumerate(replies, start=1)]


def library_of(folder, *texts):
    library = GameLibrary(folder)
    library.add(imported(*texts))
    return library


def play_here(library, sans, side="white"):
    board, plies = chess.Board(), []
    for san in sans:
        plies.append({"uci": board.push_san(san).uci(), "san": san, "grade": None})
    library.add_played(
        {"plies": plies, "evals": [], "userColor": side, "result": "You win!"},
        opponent="Wren", opponent_rating=850, mode="graded",
    )


def ucis(sans):
    return [move.uci() for move in board_after(*sans).move_stack]


def test_the_reply_is_drawn_as_often_as_it_was_played(tmp_path):
    library, own, rng = library_of(tmp_path, *answers("Nf6", "Nf6", "Nf6", "d5")), OwnGames(), random.Random(1)
    board = board_after(*PONZIANI)
    drawn = Counter()
    for _ in range(400):
        move, source = reply(own, library, board, rng)
        drawn[board.san(move), source.games, source.of] += 1
    assert set(drawn) == {("Nf6", 3, 4), ("d5", 1, 4)}
    assert 260 < drawn["Nf6", 3, 4] < 340


def test_one_game_isnt_enough(tmp_path):
    library, own = library_of(tmp_path, *answers("Nf6")), OwnGames()
    board = board_after(*PONZIANI)
    assert reply(own, library, board) == (None, Faced(0, 1))
    library.add(imported(pgn("1. e4 e5 2. Nf3 Nc6 3. c3 d5", 9)))
    assert reply(own, library, board)[1] == Faced(1, 2)
    assert reply(own, library, board_after("a4")) == (None, Faced(0, 0))


def test_games_that_all_ended_here_have_no_reply(tmp_path):
    library = library_of(tmp_path, pgn("1. e4 e5 2. Nf3 Nc6 3. c3", 1), pgn("1. Nf3 Nc6 2. e4 e5 3. c3", 2))
    assert reply(OwnGames(), library, board_after(*PONZIANI)) == (None, Faced(0, 2))


def test_only_the_side_the_student_has_now(tmp_path):
    # As Black, the student meets 1. d4 twice; as White they opened 1. e4.
    as_black = [pgn("1. d4 d5 2. c4 e6", n).replace('[White "Me"]', '[White "Them"]').replace(f"Rival {n}", "Me") for n in (1, 2)]
    library, own = library_of(tmp_path, *as_black, *answers("Nf6", "d5")), OwnGames()
    move, source = reply(own, library, chess.Board())
    assert move.uci() == "d2d4" and source == Faced(2, 2)
    assert games_to_follow(library) == {"white": 2, "black": 2}


def test_another_move_order_and_a_set_up_position_are_looked_up_as_they_stand(tmp_path):
    library, own = library_of(tmp_path, *answers("Nf6", "Nf6")), OwnGames()
    another = board_after("Nf3", "Nc6", "c3", "e5", "e4")
    # The same position with 3. e4 played last.
    assert reply(own, library, another)[1] == Faced(2, 2)
    set_up = chess.Board(board_after(*PONZIANI).fen())
    assert reply(own, library, set_up)[1] == Faced(2, 2)


def test_only_games_against_people_count(tmp_path):
    library = library_of(
        tmp_path, *answers("Nf6"), from_set_up(),
        pgn("1. e4 e5 2. Nf3 Nc6 3. c3 d5", 2).replace("Rival 2", "Wren"),  # copied out of this app, and pasted back
        pgn("1. e4 e5 2. Nf3 Nc6 3. c3 f5", 3).replace("Rival 3", "lichess AI level 3"),
    )
    for _ in range(2):
        play_here(library, [*PONZIANI, "Bc5", "d4"])
    assert len(library.list()) >= 5
    assert games_to_follow(library) == {"white": 1, "black": 0}
    assert reply(OwnGames(), library, board_after(*PONZIANI)) == (None, Faced(0, 1))


def test_an_opening_to_practise_is_steered_into_first():
    line = _opening_moves("ponziani")  # ... 3. c3 Nf6 4. d4
    assert on_the_way(board_after("e4"), line) and on_the_way(board_after("e4", "e5", "Nf3"), line)
    assert not on_the_way(board_after(*PONZIANI), line)  # there: how to answer it is up to the games
    assert not on_the_way(board_after("d4"), line)  # the student has gone another way
    assert not on_the_way(board_after("e4"), None)
    assert not on_the_way(chess.Board(board_after("e4").fen()), line)
    # The Queen's Gambit is there at 2. c4. Being declined is only one answer to it.
    assert _reached_after(_opening_moves("queens-gambit")) == 3
    assert _reached_after(("a2a4", "a7a5")) == 2  # not a line of theirs: all of it
    for key in {*PRACTICE["white"], *PRACTICE["black"]}:
        assert 0 < _reached_after(_opening_moves(key)) <= len(OPENINGS[key][1].split())


@pytest.fixture
def client(tmp_path):
    if not HAS_ENGINE:
        pytest.skip("Stockfish is not installed")
    with TestClient(app) as running:
        kept, running.app.state.library = running.app.state.library, GameLibrary(tmp_path)
        yield running
        running.app.state.library = kept


def bot_move(client, sans, **asked):
    found = client.post("/api/bot-move", json={"moves": ucis(sans), "level": "wren", **asked})
    assert found.status_code == 200, found.text
    return found.json()


def test_the_bot_answers_as_they_did(client):
    # 3... h5 isn't something a bot would find for itself.
    client.app.state.library.add(imported(*answers("h5", "h5")))
    move = bot_move(client, PONZIANI, faced=True)
    assert move["san"] == "h5" and move["faced"] == {"games": 2, "of": 2}
    assert move["color"] == "black" and move["ply"] == 6 and move["classification"]  # graded like any other
    # From a set-up position too.
    fen = board_after(*PONZIANI).fen()
    assert client.post("/api/bot-move", json={"moves": [], "fen": fen, "level": "wren", "faced": True}).json()["san"] == "h5"
    # The games have run out: its own move, and it says so.
    own = bot_move(client, ["d4"], faced=True)
    assert own["uci"] and own["faced"] == {"games": 0, "of": 0}
    # Not asked to, it's silent about them.
    assert bot_move(client, PONZIANI)["faced"] is None


def test_on_the_way_to_an_opening_it_steers(client):
    client.app.state.library.add(imported(pgn("1. e4 c5 2. Nf3 d6", 8), pgn("1. e4 c5 2. Nf3 d6", 9), *answers("h5", "h5")))
    line = list(_opening_moves("ponziani"))
    move = bot_move(client, ["e4"], faced=True, opening=line)
    assert move["san"] == "e5" and move["faced"] is None
    assert bot_move(client, PONZIANI, faced=True, opening=line)["san"] == "h5"


def test_choosing_an_opponent_says_how_many_games_there_are(client):
    assert client.get("/api/bots").json()["faced"] == {"white": 0, "black": 0}
    client.app.state.library.add(imported(*answers("Nf6", "d5")))
    assert client.get("/api/bots").json()["faced"] == {"white": 2, "black": 0}
