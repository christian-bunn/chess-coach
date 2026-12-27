"""Guess the move: what's asked, how a guess is judged and what's said about it, and the scores. No engine needed."""

import asyncio
import json
from datetime import UTC, datetime

import chess
import pytest

from app.engine import Line
from app.guess import Best, GuessStore, Result, compare, counted, judge, ready
from tests.test_solution import cp, mate
from tests.test_why_not import OPEN, Weighing

NOW = datetime(2026, 12, 21, 9, tzinfo=UTC)
# 1.e4 e5 2.Nf3 Nc6 3.Bc4 is book. 3...h5 isn't, nor is anything after it.
MOVES = "e2e4 e7e5 g1f3 b8c6 f1c4 h7h5 d2d3 h5h4".split()


# --- What's asked ------------------------------------------------------------------------------------------------


def test_the_opening_isnt_guessed():
    found = ready({"moves": MOVES, "snapshot": None})
    assert found.fen is None and found.asked == {"white": [6], "black": [5, 7]}


def test_a_book_move_the_engine_disliked_is_guessed():
    plies = [{"uci": uci, "grade": {"classification": "book"}} for uci in MOVES]
    plies[4]["grade"] = {"classification": "mistake"}
    assert ready({"moves": MOVES, "snapshot": {"plies": plies}}).asked["white"] == [4, 6]


def test_a_set_position_and_a_forced_move():
    # Black's king has one square to go to.
    fen = "7k/8/5K2/8/8/8/Q7/8 w - - 0 60"
    found = ready({"moves": ["a2a7", "h8g8", "a7g7"], "snapshot": {"fen": fen, "plies": []}})
    assert found.fen == fen and found.asked == {"white": [0, 2], "black": []}


def test_a_move_that_cant_be_played():
    with pytest.raises(ValueError):
        ready({"moves": ["e2e5"], "snapshot": None})


# --- The verdict -------------------------------------------------------------------------------------------------


def verdict(guess, played):
    return judge(Line(guess, (chess.Move.from_uci("a2a3"),)), Line(played, (chess.Move.from_uci("h2h3"),)))


@pytest.mark.parametrize(("guess", "played", "expected"), [
    (cp(20), cp(20), "equal"),
    (cp(0), cp(50), "equal"),  # 4.6% of the winning chances
    (cp(50), cp(0), "equal"),
    (cp(0), cp(60), "little"),  # 5.5%
    (cp(60), cp(0), "better"),
    (cp(0), cp(100), "little"),  # 9.1%
    (cp(0), cp(120), "clear"),  # 10.9%
    (cp(500), cp(900), "little"),  # winning all the same
    (cp(-900), cp(-500), "little"),  # lost already
    (cp(900), mate(2), "little"),  # a short checkmate let go
    (cp(900), mate(9), "equal"),  # and a long one, for a move that wins as surely
    (cp(300), mate(9), "clear"),
    (mate(5), mate(2), "equal"),
    (mate(2), mate(5), "equal"),
    (mate(2), cp(900), "better"),
    (mate(-2), mate(-6), "equal"),
    (mate(-2), cp(0), "clear"),
    (mate(-2), cp(-900), "little"),
    (cp(0), mate(-2), "better"),
])
def test_how_far_apart(guess, played, expected):
    assert verdict(guess, played) == expected


# --- The words ---------------------------------------------------------------------------------------------------


def ask(fen, guess, played, told=None):
    engine = Weighing(told or {})
    found = asyncio.run(compare(chess.Board(fen), chess.Move.from_uci(guess), chess.Move.from_uci(played), engine))
    return found, engine


def test_the_games_move_needs_no_engine():
    found, engine = ask(OPEN, "g1f3", "g1f3")
    assert (found.verdict, found.points, found.title, found.text) == ("same", 3, "That's the game's move", ())
    assert engine.asked == []


def test_clearly_worse_with_the_reply():
    found, engine = ask(OPEN, "d1h5", "g1f3", {"g1f3": (cp(20), "b8c6", "f1b5"), "d1h5": (cp(-900), "f6h5", "g1f3", "h5f4")})
    assert (found.verdict, found.points, found.reply) == ("clear", 0, "f6h5")
    assert (found.guess, found.played, found.title) == ("3.Qh5", "3.Nf3", "Clearly worse than the game's move")
    assert found.text == (
        "3.Qh5 puts the queen where 3...Nxh5 takes it for nothing.",
        "After 3.Nf3 the game is about level. After 3.Qh5 White is losing.",
    )
    assert engine.asked == [["d1h5", "g1f3"]]  # one comparison


def test_better_says_whats_wrong_with_the_games_move():
    found, _ = ask(OPEN, "g1f3", "d1h5", {"g1f3": (cp(20), "b8c6", "f1b5"), "d1h5": (cp(-900), "f6h5", "g1f3", "h5f4")})
    assert (found.verdict, found.points, found.reply) == ("better", 3, None)
    assert found.text[0] == "3.Qh5 puts the queen where 3...Nxh5 takes it for nothing."
    assert found.text[-1] == "After 3.Nf3 the game is about level. After 3.Qh5 White is losing."


def test_as_good_and_a_little_worse():
    level, _ = ask(OPEN, "f1c4", "g1f3", {"g1f3": (cp(20), "b8c6", "f1b5"), "f1c4": (cp(10), "b8c6", "g1f3")})
    assert (level.verdict, level.points) == ("equal", 2)
    assert level.text == ("There's nothing between 3.Bc4 and the game's 3.Nf3.", "Either way, the game is about level.")
    little, _ = ask(OPEN, "a2a3", "g1f3", {"g1f3": (cp(40), "b8c6", "f1b5"), "a2a3": (cp(-30), "b8c6", "g1f3")})
    assert (little.verdict, little.points, little.title) == ("little", 1, "A little worse than the game's move")
    assert little.text[-1] == "The game is about level after either, but 3.a3 gives a little away."
    assert little.text[0].startswith("The engine answers 3.a3 with 3...Nc6.")


BACK_RANK = "3r2k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"


def test_checkmate_on_either_side_of_it():
    missed, _ = ask(BACK_RANK, "d1a1", "d1d8", {"d1d8": (mate(1),), "d1a1": (mate(-2), "d8d1", "a1d1")})
    assert missed.verdict == "clear" and missed.reply == "d8d1"
    assert missed.text == ("1.Ra1 runs into 1...Rd1+, and it's checkmate in 2.", "The game's 1.Rxd8# is checkmate.")
    found, engine = ask(BACK_RANK, "d1d8", "d1a1")
    assert found.verdict == "better" and found.text[0].startswith("1.Rxd8# is checkmate. ") and engine.asked == []


def test_a_checkmate_let_go_and_one_that_takes_longer():
    # Two rooks up, with checkmate on a8.
    fen = "6k1/5ppp/8/8/8/8/1R3PPP/R5K1 w - - 0 1"
    slow, _ = ask(fen, "h2h3", "a1a8", {"a1a8": (mate(1),), "h2h3": (cp(1000), "h7h6", "a1a8")})
    assert (slow.verdict, slow.title) == ("little", "That still wins, but it lets a checkmate go")
    assert slow.text == ("The game's 1.Ra8# is checkmate.",) and slow.reply is None
    later, _ = ask(fen, "h2h3", "g2g3", {"g2g3": (mate(2), "h7h6", "a1a8"), "h2h3": (mate(3), "h7h6", "a1a8")})
    assert (later.verdict, later.title) == ("equal", "That wins too")
    assert later.text == ("1.h3 forces checkmate in 3 moves. The game's 1.g3 does in 2 moves.",)


def test_stalemate():
    fen = "7k/8/5K2/8/8/8/Q7/8 w - - 0 60"
    found, _ = ask(fen, "a2f7", "a2a7", {"a2a7": (mate(2), "h8g8", "a7g7"), "a2f7": (cp(0),)})
    assert found.verdict == "clear" and found.reply is None
    assert found.text[0].startswith("That's stalemate") and found.text[1].endswith("forces checkmate in 2 moves.")


# --- The scores --------------------------------------------------------------------------------------------------


@pytest.fixture
def store(tmp_path):
    return GuessStore(tmp_path / "guess.json", clock=lambda: NOW)


def test_counting_up():
    done = counted(["same", "better", "equal", "equal", "little", "clear"])
    assert (done.guesses, done.score, done.most, done.finished) == (6, 11, 18, True)
    assert counted([]).score == 0


def test_the_best_is_kept(store):
    assert store.summary() == {"games": 0, "last": None}
    assert store.record("a", "white", Result(same=5, clear=5))
    assert not store.record("a", "white", Result(same=4, finished=False))  # every one right, but only four
    assert store.best("a", "white").score == 15 and store.best("a", "white").times == 2
    assert store.record("a", "white", Result(same=6, clear=4))
    assert store.record("a", "black", Result(equal=5))
    again = GuessStore(store.path)
    assert again.best("a", "white") == Best("a", "white", 18, 30, 6, 0, 0, 0, 4, True, "2026-12-21T09:00:00+00:00", 3)
    assert again.summary() == store.summary() == {"games": 1, "last": {
        "game": "a", "side": "black", "score": 10, "of": 15, "finished": True, "at": "2026-12-21T09:00:00+00:00"}}


def test_a_file_from_a_newer_version_and_a_damaged_one(store):
    store.record("a", "white", Result(same=5))
    kept = json.loads(store.path.read_text())
    assert kept["version"] == 1
    kept["best"][0]["later"] = kept["more"] = "something"
    store.path.write_text(json.dumps(kept))
    assert GuessStore(store.path).best("a", "white").score == 15
    for damaged in ("{", "[]", '{"best": [{}]}', '{"last": 3}'):
        store.path.write_text(damaged)
        assert GuessStore(store.path).all() == []
    assert list(store.path.parent.glob("guess.json.damaged-*"))
