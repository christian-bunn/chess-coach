"""Is there a tactic: which positions will do, what counts as nothing there and as a sound move, and the record. No
engine needed: a stand-in says what each position is worth."""

import asyncio
import json
import random
from datetime import UTC, datetime

import chess
import chess.engine
import pytest

from app.engine import Analysis, Line
from app.grading import material_balance
from app.spot import (
    AHEAD, DEEP_ENOUGH, EASIER, NEAR, ROUND, SpotStore, Unsure, fits, nothing_there, position, real_game, show, sound,
)
from app.tactics import SPREAD, Puzzle, TacticsStore, load_puzzles, settled

NOW = datetime(2026, 12, 27, 9, tzinfo=UTC)
# 1.e4 e5 2.Nf3 Nc6 3.Bc4, and Black goes wrong with 3...Nd4, say.
CALM = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"
CALM_PUZZLE = Puzzle("calm1", CALM, ("c6d4", "f3e5", "d8g5", "e5f7"), 1000, ("opening",))


def line(moves, cp=0, mate=None):
    score = chess.engine.Cp(cp) if mate is None else chess.engine.Mate(mate)
    return Line(score, tuple(chess.Move.from_uci(m) for m in moves.split()))


class Stand:
    """An engine that says what it's told. `lines` and `after` are from the mover's point of view."""

    def __init__(self, lines, after=(), depth=18, quick=None, again=()):
        self.lines, self.after, self.depth, self.again = tuple(lines), tuple(after), depth, tuple(again)
        self.quick = self.lines if quick is None else tuple(quick)
        self.analysed = 0

    async def look(self, board, depth, moves=None, time=0.0):
        return self.quick if moves is None else self.again

    async def analyse(self, board):
        self.analysed += 1
        found = self.after if board.move_stack else self.lines
        return Analysis(board.turn, found[0].score, found, self.depth)


THREE = [line("g8f6 d2d3", 10), line("f8c5 c2c3", 0), line("f8e7 e1g1", -20)]


def check(engine):
    return asyncio.run(nothing_there(CALM_PUZZLE, engine))


# Which positions


def test_both_sorts_are_chosen_by_the_same_looks():
    puzzles = load_puzzles()
    for puzzle in random.Random(2).sample(puzzles.all, 500):
        for quiet in (True, False):
            if not fits(puzzle, quiet):
                continue
            board = position(puzzle, quiet)
            assert not board.is_check() and material_balance(board, board.turn) == 0
            assert board.halfmove_clock == 0 and not board.move_stack
            assert quiet or settled(puzzle)
            assert board.turn == ((puzzle.side == "white") != quiet)


def test_a_quiet_position():
    assert check(Stand(THREE)) == tuple(THREE)


@pytest.mark.parametrize("lines", [
    THREE[:2],  # not three moves to choose from
    [line("g8f6 d2d3", 60), *THREE[1:]],  # one stands out
    [line("g8f6 d2d3", 400), line("f8c5 c2c3", 395), line("f8e7 e1g1", 390)],  # winning already
    [line("g8f6 d2d3", mate=5), *THREE[1:]],
    [line("g8f6 d2d3 f6e4 d3d4 e4f6", 10), *THREE[1:]],  # wins a pawn
    [line("c6d4 f3e5", 10), *THREE[1:]],  # the puzzle's own mistake
])
def test_not_a_quiet_one(lines):
    assert check(Stand(lines, quick=THREE)) is None


def test_an_exchange_that_comes_out_level_is_nothing_won():
    traded = line("g8f6 d2d3 f6e4 d3e4", -5)  # a knight for a pawn, and never ahead when it's quiet
    assert check(Stand([THREE[0], traded, THREE[2]])) is not None
    assert AHEAD >= 6


def test_the_quick_look_saves_the_long_one():
    engine = Stand(THREE, quick=[line("g8f6 d2d3", 300), *THREE[1:]])
    assert check(engine) is None and engine.analysed == 0


def test_an_engine_that_got_nowhere_says_nothing():
    with pytest.raises(Unsure):
        check(Stand(THREE, depth=DEEP_ENOUGH - 1))


# A sound move


def judged(uci, after, again=()):
    board = position(CALM_PUZZLE, quiet=True)
    return asyncio.run(sound(board, chess.Move.from_uci(uci), Stand(THREE, after, again=again)))


def test_sound_moves():
    assert judged("f8c5", [line("c2c3", 0)]).ok
    assert judged("d7d6", [line("d2d3", 30)]).ok  # not one of the three, and it costs next to nothing


def test_a_move_that_costs_something():
    found = judged("d7d6", [line("d2d3", 200)])
    assert not found.ok and found.reply == "d2d3"
    assert found.text == "The engine's answer is 4.d3. Your winning chances go from 51% to 32%."


def test_a_piece_lost_and_a_mate():
    traded = judged("c6d4", [line("f3d4 e5d4 d2d3", 300)])
    assert not traded.ok and "lose your" not in traded.text  # a knight for a knight
    gone = judged("d8g5", [line("f3g5 g8f6", 900)])
    assert gone.text.startswith("After 4.Nxg5 you lose your queen.")
    assert judged("g8e7", [line("f3g5", mate=1)]).text.endswith("is checkmate.")
    assert judged("g8e7", [line("f3g5", mate=3)]).text == "After 4.Ng5 they can force checkmate in 3."


def test_a_close_call_is_looked_at_side_by_side():
    after = [line("d2d3", 55)]  # a little over what's allowed
    assert not judged("d7d6", after).ok
    assert judged("d7d6", after, again=[line("g8f6", 10), line("d7d6", -20)]).ok
    assert not judged("d7d6", after, again=[line("g8f6", 10), line("d7d6", -90)]).ok


def test_what_happened_in_the_real_game():
    assert real_game(CALM_PUZZLE) == "In the real game Black played 3...Nd4, which allowed 4.Nxe5."
    assert real_game(CALM_PUZZLE, "c6d4") == "Black played the same move in the real game. It allowed 4.Nxe5."


# The record


@pytest.fixture
def tactics(tmp_path):
    return TacticsStore(tmp_path / "tactics.json", load_puzzles(), rng=random.Random(1), clock=lambda: NOW)


@pytest.fixture
def store(tmp_path, tactics):
    return SpotStore(tmp_path / "spot.json", lambda: tactics, clock=lambda: NOW, rng=random.Random(3))


def again(store, tactics):
    return SpotStore(store.path, lambda: tactics, clock=lambda: NOW, rng=random.Random(3))


def some(store, quiet, count):
    found = store.candidates(quiet, store._tactics().rating - EASIER)
    return [next(found) for _ in range(count)]


def begun(store, quiet=6, tactics=4):
    calm = some(store, True, quiet)
    for puzzle in calm:
        board = position(puzzle, quiet=True)
        store.checked(puzzle, [Line(chess.engine.Cp(15), (move,)) for move in list(board.legal_moves)[:3]])
    ids = [p.id for p in calm]
    sharp = [p.id for p in store.candidates(False, 900, ids)][:tactics]
    return store.begin(ids, sharp)


def test_candidates_are_near_the_level_and_new(store, tactics):
    known = some(store, False, 1)[0]
    tactics.data["seen"][known.id] = "2026-12-01"
    for quiet in (True, False):
        for puzzle in some(store, quiet, 20):
            assert puzzle.id != known.id and abs(puzzle.rating - (tactics.rating - EASIER)) < 3 * SPREAD


def test_a_round_from_beginning_to_end(store, tactics):
    kept = json.dumps(tactics.data)
    assert store.summary() == {"rounds": 0, "last": None, "answered": None, "of": ROUND}
    going = begun(store)
    assert len(going["positions"]) == ROUND and sum(p["quiet"] for p in going["positions"]) == 6
    order = [p["quiet"] for p in going["positions"]]
    assert order not in (sorted(order), sorted(order, reverse=True))
    assert not store.data["quiet"] and store.spares() == 0  # used up
    # Every tactic is spotted, one of them with the wrong move; one quiet one is a false alarm.
    wrong_move = false_alarm = True
    for i, place in enumerate(going["positions"]):
        assert store.summary()["answered"] == i
        if place["quiet"]:
            store.answer(said=false_alarm, right=not false_alarm, seconds=5, text="x")
            false_alarm = False
        else:
            store.say(True, 2)
            store = again(store, tactics)  # the server is started again in the middle
            assert store.round["said"] is True
            store.answer(said=True, right=not wrong_move, seconds=3, move="a2a3")
            wrong_move = False
    [last] = store.history()
    assert {k: last[k] for k in ("right", "of", "tactics", "spotted", "found", "false_alarms", "seconds")} == {
        "right": 8, "of": 10, "tactics": 4, "spotted": 4, "found": 3, "false_alarms": 1, "seconds": 50}
    assert store.summary() == {"rounds": 1, "last": last, "answered": None, "of": ROUND}
    assert json.dumps(tactics.data) == kept  # only read
    # None of them comes up again.
    used = {p["puzzle"] for p in going["positions"]}
    assert not used & {p.id for quiet in (True, False) for p in some(store, quiet, 60)}


def test_checks_are_kept(store, tactics):
    good, bad = some(store, True, 2)
    lines = [Line(chess.engine.Cp(15), (move,)) for move in list(position(good, True).legal_moves)[:3]]
    store.checked(good, lines)
    store.checked(bad, None)
    store = again(store, tactics)
    assert store.spare(good.rating) == good.id and store.spares() == 1
    assert store.spare(good.rating, [good.id]) is None and store.spare(good.rating + NEAR + 1) is None
    assert not {good.id, bad.id} & {p.id for p in some(store, True, 60)}
    [first, *_] = show(position(good, True), store.data["quiet"][good.id])
    # White's point of view, whoever is to move.
    assert first["eval"]["cp"] == (15 if position(good, True).turn else -15) and first["pv"] == [first["san"]]


def test_an_older_or_newer_file_and_a_broken_one(store, tactics):
    begun(store)
    data = json.loads(store.path.read_text())
    del data["not_quiet"]
    data["later"] = 1
    data["rounds"] = [{"at": "2026-12-01T09:00:00+00:00", "right": 7, "of": 10}]
    store.path.write_text(json.dumps(data))
    opened = again(store, tactics)
    assert opened.going and opened.summary()["last"]["right"] == 7
    opened.save()
    assert json.loads(store.path.read_text())["later"] == 1
    # A round that can't be used is lost by itself.
    data["round"]["positions"][0]["puzzle"] = "gone"
    store.path.write_text(json.dumps(data))
    assert not again(store, tactics).going and again(store, tactics).summary()["rounds"] == 1
    store.path.write_text('{"rounds": 3}')
    assert again(store, tactics).summary()["rounds"] == 0
    store.path.write_text("{")
    assert again(store, tactics).summary()["rounds"] == 0
