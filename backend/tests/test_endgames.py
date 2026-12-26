"""Endgame drills and checkmate patterns: the content, the judging and the reviews. (tools/check_endgames.py is
what checks the content with the engine; here it's only made sure that nothing has changed since.)"""

import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import chess
import chess.engine
import pytest

from app import endgames
from app.endgames import (
    EndgameStore, MatePosition, Result, choose_reply, get_drill, get_mate, get_start, judge, judge_mate, load_drills,
    load_mates, next_up, outcome, pick_start, reply_candidates, starts,
)
from app.engine import Analysis, Line
from app.puzzles import MASTERED_STREAK

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_endgames  # noqa: E402

DRILLS = load_drills()
MATES = load_mates()


def analysis(board, *lines, score=None):
    """What the engine might say: `lines` are (centipawns or "#3" for the side to move, moves in SAN)."""
    out = []
    for value, sans in lines:
        b = board.copy()
        pv = tuple(b.push_san(san) for san in sans.split())
        out.append(Line(_score(value), pv))
    return Analysis(board.turn, _score(score) if score is not None else out[0].score, tuple(out))


def _score(value):
    return chess.engine.Mate(int(value[1:])) if isinstance(value, str) else chess.engine.Cp(value)


def played(fen, *sans):
    board = chess.Board(fen)
    for san in sans:
        board.push_san(san)
    return board


# --- Content -----------------------------------------------------------------------------------------------------


def test_the_drills_and_patterns_are_complete():
    assert 25 <= len(DRILLS) <= 30 and len({d.id for d in DRILLS}) == len(DRILLS)
    assert len(MATES) >= 14 and len({p.id for p in MATES}) == len(MATES)
    for d in DRILLS:
        assert d.side in ("white", "black") and d.goal in ("win", "draw") and d.turns in ("sideways", "any")
        assert d.finish in (("mate", "convert") if d.goal == "win" else ("hold",))
        assert 2 <= len(d.steps) <= 4 and len(d.positions) >= 4 and d.idea and d.title


@pytest.mark.parametrize("drill", DRILLS, ids=lambda d: d.id)
def test_every_starting_position_can_be_played(drill):
    everything = starts(drill)
    assert len({s.fen for s in everything}) == len(everything) >= 2 * len(drill.positions) - 2
    for s in everything:
        board = chess.Board(s.fen)
        assert board.is_valid() and not board.is_game_over() and board.turn == drill.color, s
        assert get_start(drill, s.id) == s
        assert drill.turns == "sideways" or not board.pawns  # only a board with no pawns can be turned any way


def test_nothing_has_changed_since_the_engine_checked_it():
    checked = json.loads(check_endgames.CHECKED.read_text())
    for kind, items in (("drills", DRILLS), ("mates", MATES)):
        assert {i.id: check_endgames.fingerprint(i) for i in items} == {
            i: r["fingerprint"] for i, r in checked[kind].items()
        }, "Run tools/check_endgames.py"
    for d in DRILLS:
        took = [p["took"] for p in checked["drills"][d.id]["positions"]]
        assert all(p["end"].startswith("reached") for p in checked["drills"][d.id]["positions"])
        assert d.goal == "draw" or max(took) * check_endgames.GENEROUS <= d.budget


@pytest.mark.parametrize("pattern", MATES, ids=lambda p: p.id)
def test_every_mating_line_is_mate_and_shows_its_pattern(pattern):
    assert pattern.tag or 4 <= len(pattern.practice) <= 6
    for position in (pattern.example, *pattern.practice):
        board = chess.Board(position.fen)
        assert board.is_valid() and position.note
        for uci in position.moves:
            board.push(board.parse_uci(uci))
        if position.goal == "mate":
            assert len(position.moves) % 2 == 1 and check_endgames.shows(pattern.id, board), position.fen
        else:
            assert not any(check_endgames._mates(board, m) for m in board.legal_moves)


def test_a_pattern_isnt_mistaken_for_another():
    def final(pattern):
        board = chess.Board(pattern.example.fen)
        for uci in pattern.example.moves:
            board.push_uci(uci)
        return board

    # Scholar's mate is a support mate too, and a dovetail always is: the queen is guarded beside the king.
    also = {"scholars": {"support"}, "dovetail": {"support"}}
    for p in MATES:
        shown = {q.id for q in MATES if check_endgames.shows(q.id, final(p))}
        assert shown == {p.id} | also.get(p.id, set()), p.id


def test_a_drill_doesnt_start_from_the_position_it_just_did():
    drill = get_drill("rook")
    recent, seen = [], set()
    rng = random.Random(1)
    for _ in range(60):
        start = pick_start(drill, recent, rng)
        base = start.id.split(":")[0]
        assert base not in [r.split(":")[0] for r in recent[-3:]]
        recent.append(start.id)
        seen.add(base)
    assert seen == {str(i) for i in range(len(drill.positions))}


# --- Judging -----------------------------------------------------------------------------------------------------


def test_a_win_on_track_and_checkmate():
    drill = get_drill("queen")
    fen = "6k1/8/6K1/8/8/8/1Q6/8 w - - 0 1"
    board = played(fen, "Qc3")
    v = judge(drill, board, analysis(board, ("#-1", "Kf8")))
    assert (v.status, v.now, v.moves_made, v.moves_left) == ("on_track", "win", 1, drill.budget - 1)
    board = played(fen, "Qg7#")
    v = judge(drill, board, Analysis(board.turn, chess.engine.Mate(0), ()))
    assert (v.status, v.reason, v.message) == ("reached", "mate", "Checkmate, in 1 move.")


def test_stalemate_lets_a_win_slip_and_names_a_better_move():
    drill = get_drill("queen")
    fen = "7k/8/6K1/8/8/8/5Q2/8 w - - 0 1"
    start = chess.Board(fen)
    before = analysis(start, ("#1", "Qf8#"))
    board = played(fen, "Qf7")
    v = judge(drill, board, Analysis(board.turn, chess.engine.Cp(0), ()), before)
    assert (v.status, v.reason, v.now, v.better) == ("slipped", "stalemate", "draw", "Qf8#")
    assert "stalemate" in v.message


def test_losing_the_winning_piece_is_said_with_the_reply_that_takes_it():
    drill = get_drill("rook")
    board = played("8/8/8/3k4/8/8/7R/K7 w - - 0 1", "Rh4")
    assert judge(drill, board, analysis(board, (-600, "Ke5"))).status == "on_track"
    board = played("8/8/8/3k4/8/8/7R/K7 w - - 0 1", "Re2", "Kd4", "Re3")
    v = judge(drill, board, analysis(board, (0, "Kxe3")))
    assert (v.status, v.reason, v.reply, v.line) == ("slipped", "engine", "Kxe3", ("Kxe3",))
    assert v.message == "2.Re3 lets the win slip: after 2...Kxe3 your rook is gone, and it's a draw."


def test_a_skewer_is_said_as_the_piece_it_wins():
    drill = get_drill("philidor")
    board = played("4k3/7R/r7/3KP3/8/8/8/8 b - - 0 1", "Ra8")
    v = judge(drill, board, analysis(board, (900, "Rh8+ Ke7 Rxa8")))
    assert v.message == "1...Ra8 loses: after 2.Rh8+ you lose your rook, and they're winning."


def test_playing_on_after_a_slip_doesnt_blame_the_next_move():
    drill = get_drill("opposition")
    fen = "8/8/8/3k4/8/4K3/3P4/8 w - - 0 1"
    start = chess.Board(fen)
    wrong = played(fen, "d4")
    v = judge(drill, wrong, analysis(wrong, (0, "Kd6")), analysis(start, (600, "Kd3")))
    assert v.status == "slipped" and v.better == "Kd3" and v.message.startswith("1.d4 lets the win slip")
    before = played(fen, "d4", "Kd6")
    later = played(fen, "d4", "Kd6", "Ke4")
    v = judge(drill, later, analysis(later, (0, "Ke6")), analysis(before, (0, "Ke4")))
    assert (v.status, v.reason, v.better) == ("slipped", "already", None)


def test_queening_safely_is_enough():
    drill = get_drill("square-rule")
    fen = "8/1P4k1/8/8/8/8/8/K7 w - - 0 1"
    board = played(fen, "b8=Q")
    v = judge(drill, board, analysis(board, (-8000, "Kf6")))
    assert (v.status, v.reason) == ("reached", "converted")
    # But not if the new queen is simply taken.
    board = played("2k5/1P6/8/8/8/8/8/K7 w - - 0 1", "b8=Q+")
    assert judge(drill, board, analysis(board, (0, "Kxb8"))).status == "slipped"


def test_a_mating_drill_isnt_over_until_its_mate():
    drill = get_drill("queen-up")
    board = played("8/5P1k/8/8/8/8/1Q6/K7 w - - 0 1", "f8=Q")
    assert judge(drill, board, analysis(board, ("#-1", "Kg6"))).status == "on_track"


def test_the_budget_runs_out():
    drill = get_drill("rook")
    board = chess.Board("8/8/8/4k3/8/8/8/R3K3 w - - 0 1")
    # Round and round without repeating a position three times: the rook wanders along the first row and back.
    path = ["Kd2 Kd4", "Ke2 Ke4", "Kd2 Kd4"]
    for pair in path:
        for san in pair.split():
            board.push_san(san)
    small = endgames.Drill(**{**drill.__dict__, "budget": 4})
    assert judge(small, board, analysis(board, (600, "Ra4+"))).status == "on_track"
    board.push_san("Ra4+")
    v = judge(small, board, analysis(board, (-600, "Ke5")))
    assert (v.status, v.moves_left, v.now) == ("out_of_moves", 0, "win")


def test_playing_on_past_the_budget_still_gets_there():
    drill = endgames.Drill(**{**get_drill("square-rule").__dict__, "budget": 1})
    fen = "8/1P4k1/8/8/8/8/8/K7 w - - 0 1"
    board = played(fen, "Kb2")
    assert judge(drill, board, analysis(board, (-8000, "Kf6"))).status == "out_of_moves"
    board = played(fen, "Kb2", "Kf6", "b8=Q")
    assert judge(drill, board, analysis(board, (-8000, "Ke6"))).status == "reached"


def test_a_draw_is_held_long_enough_or_ends_by_rule():
    drill = get_drill("opposition-draw")
    fen = "3k4/8/3PK3/8/8/8/8/8 b - - 0 1"
    board = played(fen, "Ke8")
    v = judge(drill, board, analysis(board, (0, "d7+")))
    assert (v.status, v.now) == ("on_track", "draw")
    board = played(fen, "Ke8", "d7+", "Kd8", "Kd6")
    v = judge(drill, board, Analysis(board.turn, chess.engine.Cp(0), ()))
    assert (v.status, v.reason) == ("reached", "stalemate")
    board = played(fen, "Kc8")
    v = judge(drill, board, analysis(board, ("#12", "Ke7")))
    assert v.status == "slipped" and v.message == "1...Kc8 loses: after 2.Ke7 it's mate in 12."
    held = endgames.Drill(**{**drill.__dict__, "budget": 1})
    board = played(fen, "Ke8")
    assert judge(held, board, analysis(board, (0, "d7+"))).reason == "held"


def test_taking_the_last_pawn_draws_at_once():
    drill = get_drill("catch-pawn")
    board = played("8/8/8/8/8/3k4/3P4/6K1 b - - 0 1", "Kxd2")
    v = judge(drill, board, Analysis(board.turn, chess.engine.Cp(0), ()))
    assert (v.status, v.reason) == ("reached", "bare")


def test_the_line_between_a_win_and_a_draw():
    board = chess.Board("4k3/7R/r7/3KP3/8/8/8/8 b - - 0 1")
    for score, expected in ((-130, "draw"), (-199, "draw"), (-200, "loss"), (250, "win")):
        assert outcome(board, analysis(board, (score, "Kd8")), chess.BLACK) == expected


# --- The opponent's reply ----------------------------------------------------------------------------------------


def test_in_a_win_the_opponent_plays_the_engines_best():
    drill = get_drill("rook")
    board = played("8/8/8/4k3/8/8/8/R3K3 w - - 0 1", "Kd2")
    a = analysis(board, (-600, "Kd4"), (-650, "Ke4"))
    assert reply_candidates(drill, board, a) == [] and choose_reply(drill, board, a) == board.parse_san("Kd4")


def test_in_a_draw_the_opponent_plays_the_move_that_tests_it():
    drill = get_drill("opposition-draw")
    board = played("8/8/2k5/8/3PK3/8/8/8 b - - 0 1", "Kd6")
    a = analysis(board, (0, "Kd3"), (0, "Ke3"), (0, "Kf4"))
    candidates = reply_candidates(drill, board, a)
    assert board.parse_san("d5") in candidates and candidates[0] == board.parse_san("Kd3")
    after = {}
    for m in candidates:
        b = board.copy()
        b.push(m)
        replies = [b.san(x) for x in b.legal_moves][:2]
        tests = b.peek() == board.parse_san("d5")
        after[m] = analysis(b, (0, replies[0]), (-900 if tests else 0, replies[1]))
    assert choose_reply(drill, board, a, after) == board.parse_san("d5")


# --- Checkmate patterns ------------------------------------------------------------------------------------------


def test_a_mating_line_is_followed_and_solved():
    position = get_mate("ladder").example
    board = chess.Board(position.fen)
    board.push_uci("b5b7")
    v = judge_mate(position, board)
    assert (v.status, v.reply) == ("on_track", "f7e8")
    board.push_uci(v.reply)
    board.push_uci("a6a8")
    assert judge_mate(position, board).status == "solved"


def test_another_way_that_mates_as_fast_is_right_too():
    position = MatePosition("8/5k2/R7/1R6/8/8/8/6K1 w - - 0 1", ("b5b7", "f7e8", "a6a8"), "mate", "")
    board = played(position.fen, "Ra7+")
    v = judge_mate(position, board, analysis(board, ("#-1", "Kf6")))
    assert (v.status, v.reply) == ("on_track", "f7f6")
    assert judge_mate(position, board, analysis(board, ("#-2", "Kf6"))).status == "wrong"
    assert judge_mate(position, board).status == "wrong"


def test_stopping_a_mate():
    position = next(p for p in get_mate("scholars").practice if p.goal == "stop")
    for san, score, expected in (("g6", 0, "solved"), ("Qe7", 20, "solved"), ("a6", "#1", "wrong")):
        board = played(position.fen, san)
        reply = "Qxf7#" if san == "a6" else "Qf3"
        assert judge_mate(position, board, analysis(board, (score, reply))).status == expected


# --- Reviews -----------------------------------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = datetime(2026, 10, 23, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def days(self, n):
        self.now += timedelta(days=n)


def test_clean_runs_spread_out_and_a_failure_comes_back_the_next_day(tmp_path):
    clock = Clock()
    store = EndgameStore(tmp_path / "endgames.json", clock)
    gaps, early = [], timedelta(hours=6)  # they come back this much before the full day is up
    for _ in range(MASTERED_STREAK):
        r = store.record("endgame", "rook", passed=True, clean=True, start="1:h")
        gaps.append(datetime.fromisoformat(r.due) - clock.now + early)
        clock.now = datetime.fromisoformat(r.due)
    assert gaps == [timedelta(days=n) for n in (3, 7, 14, 30)] and store.summary()["endgame"]["mastered"] == 1
    r = store.record("endgame", "rook", passed=True, clean=False)
    assert (r.streak, r.attempts, r.wins, r.clean) == (0, 5, 5, 4)
    assert datetime.fromisoformat(r.due) - clock.now == timedelta(days=1) - early


def test_extra_practice_doesnt_move_the_schedule_on(tmp_path):
    clock = Clock()
    store = EndgameStore(tmp_path / "endgames.json", clock)
    due = store.record("endgame", "queen", passed=False, clean=False).due
    r = store.record("endgame", "queen", passed=True, clean=True)
    assert (r.due, r.streak, r.wins, r.clean) == (due, 0, 1, 1)


def test_results_are_kept_on_disk(tmp_path):
    clock = Clock()
    path = tmp_path / "endgames.json"
    store = EndgameStore(path, clock)
    store.record("endgame", "queen", passed=True, clean=True, start="2:v")
    store.record("mate", "ladder", passed=True, clean=True)
    again = EndgameStore(path, clock)
    assert again.get("endgame", "queen").recent == ["2:v"] and again.get("mate", "ladder").wins == 1
    assert again.get("mate", "hook") == Result() and set(again.results("mate")) == {"ladder"}


@pytest.mark.parametrize("damaged", ["", "[]", '{"mate": {"hook": 3}}'])
def test_a_damaged_file_is_set_aside(tmp_path, damaged):
    path = tmp_path / "endgames.json"
    path.write_text(damaged)
    assert EndgameStore(path).results("mate") == {}
    assert [p.read_text() for p in tmp_path.glob("endgames.json.damaged-*")] == [damaged]


def test_a_field_from_a_newer_version_is_ignored(tmp_path):
    path = tmp_path / "endgames.json"
    path.write_text('{"version": 2, "endgame": {"queen": {"attempts": 2, "stars": 3}}}')
    assert EndgameStore(path).get("endgame", "queen").attempts == 2


def test_the_quickest_win_and_what_counts_as_done(tmp_path):
    path = tmp_path / "endgames.json"
    path.write_text('{"version": 1, "endgame": {"queen": {"attempts": 2, "wins": 1}}}')  # from before it was kept
    store = EndgameStore(path)
    assert store.get("endgame", "queen").best_moves is None
    store.record("endgame", "queen", passed=True, clean=True, moves=12)
    store.record("endgame", "queen", passed=True, clean=True, moves=15)
    store.record("endgame", "queen", passed=True, clean=False, moves=4)
    store.record("endgame", "rook", passed=False, clean=False, moves=40)
    again = EndgameStore(path)
    assert again.get("endgame", "queen").best_moves == 12 and again.get("endgame", "rook").best_moves is None
    counts = again.summary()["endgame"]
    assert (counts["tried"], counts["done"]) == (2, 1)


def test_what_to_do_next(tmp_path):
    clock = Clock()
    store = EndgameStore(tmp_path / "endgames.json", clock)
    first = store.next()
    assert (first.kind, first.id, first.due) == ("endgame", DRILLS[0].id, False)
    store.record("endgame", DRILLS[0].id, passed=False, clean=False)
    assert (store.next().kind, store.next().id) == ("mate", MATES[0].id)  # the two keep pace
    store.record("mate", MATES[0].id, passed=True, clean=True)
    assert store.next().id == DRILLS[1].id
    clock.days(1)
    due = store.next()
    assert (due.id, due.due) == (DRILLS[0].id, True) and "again" in due.why or "another go" in due.why


def test_the_stretch_drill_waits_and_then_everything_is_done():
    now = datetime(2026, 10, 23, 12, 0, tzinfo=UTC)
    later = Result(due="2027-01-01T00:00:00+00:00", streak=3)
    mates = {p.id: later for p in MATES}
    stretch = [d.id for d in DRILLS if d.stretch]
    assert stretch
    some = {d.id: later for d in DRILLS if not d.stretch}
    assert next_up(some, mates, now).id == stretch[0]
    assert next_up({d.id: later for d in DRILLS}, mates, now) is None
