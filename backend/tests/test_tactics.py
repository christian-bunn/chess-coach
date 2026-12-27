"""The tactics trainer: the puzzle file, what's said about a puzzle, judging moves, the rating, and the record."""

import asyncio
import importlib.util
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import chess
import chess.engine
import pytest

from app.engine import Line
from app.tactics import (
    BETWEEN_REPEATS, COMES_BACK, DAILY, ENOUGH, GROUPS, PATTERNS, RUN_LENGTH, SETTLED, START_DEVIATION, TELLING, THEMES, Puzzle,
    PuzzleSet, Strength, TacticsStore, after_puzzle, example, expected, judge, load_puzzles, rested, run_kind, story,
)

spec = importlib.util.spec_from_file_location(
    "build_tactics", Path(__file__).resolve().parents[1] / "tools" / "build_tactics.py")
build = importlib.util.module_from_spec(spec)
sys.modules["build_tactics"] = build  # dataclasses look their module up by name
spec.loader.exec_module(build)


@pytest.fixture(scope="module")
def puzzles():
    return load_puzzles()


def pick(puzzles, tag=None, count=60, seed=1):
    pool = puzzles.all if tag is None else puzzles.by_theme[tag]
    return random.Random(seed).sample(pool, min(count, len(pool)))


# The file


def test_there_are_enough_puzzles_where_they_matter(puzzles):
    assert 28_000 <= len(puzzles.all) <= 33_000
    ratings = [p.rating for p in puzzles.all]
    assert sum(500 <= r < 1800 for r in ratings) > 0.8 * len(ratings)
    assert sum(r >= 2000 for r in ratings) > 1500
    for tag, theme in THEMES.items():
        easy = sum(p.rating < 1600 for p in puzzles.by_theme[tag])
        assert easy >= {"core": 350, "other": 100, "pattern": 120}[theme.weight], tag


def test_puzzles_are_playable_and_mates_are_mates(puzzles):
    for p in pick(puzzles, count=600):
        board = chess.Board(p.fen)
        assert board.is_valid()
        for uci in p.moves:
            assert not board.is_game_over()
            move = chess.Move.from_uci(uci)
            assert move in board.legal_moves
            board.push(move)
        length = [t for t in p.themes if t.startswith("mateIn")]
        assert board.is_checkmate() == bool(length)
        assert not length or length == [f"mateIn{p.answers}"]
        assert len(p.moves) % 2 == 0
        assert p.side == ("white" if p.board().turn else "black")


@pytest.mark.parametrize("tag", PATTERNS)
def test_every_pattern_looks_the_way_it_is_described(puzzles, tag):
    for p in pick(puzzles, tag):
        end = p.board()
        for move in p.line():
            end.push(move)
        assert build.fits_picture(tag, end), p.id


def test_mates_in_two_are_forced(puzzles):
    for p in pick(puzzles, "mateIn2", 25):
        assert build.forces_mate_in_2(p.board(), p.line()[0]), p.id


def test_the_builder_is_repeatable_and_drops_bad_rows(tmp_path):
    start = "3r2k1/5ppp/8/8/8/8/5PPP/4R1K1 b - - 0 1"
    good = "76,95,5000"  # rating deviation, popularity, plays
    rows = [
        "PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags",
        f"ok001,{start},d8d2 e1e8,850,{good},mate mateIn1 backRankMate,https://lichess.org/abcdefgh#3,",
        # The same game again, an illegal move, a "mate" that isn't, and one hardly anybody has played.
        f"same1,{start},d8d1 e1d1,850,{good},hangingPiece,https://lichess.org/abcdefgh/black#9,",
        f"bad01,{start},d8d2 e1a8,850,{good},fork,https://lichess.org/abcdefg1#3,",
        f"bad02,{start},d8d2 e1e7,850,{good},mate mateIn1,https://lichess.org/abcdefg2#3,",
        f"bad03,{start},d8d2 e1e8,850,76,95,10,mate mateIn1,https://lichess.org/abcdefg3#3,",
    ]
    first, second = (build.pick(build.shortlist(build.read(rows), 7), build.Checker(tmp_path / "cache.json")) for _ in range(2))
    assert first == second
    assert len(first) == 1 and first[0].id in ("ok001", "same1")
    build.write(first, tmp_path / "a.gz")
    build.write(first, tmp_path / "b.gz")
    assert (tmp_path / "a.gz").read_bytes() == (tmp_path / "b.gz").read_bytes()
    assert build.load_rows(tmp_path / "a.gz")[0].moves == first[0].moves


# What's said


def test_every_theme_is_explained(puzzles):
    assert set(TELLING) == set(THEMES) and len(TELLING) == len(set(TELLING))
    for group in GROUPS:
        assert group.themes and group.about
        for theme in group.themes:
            assert theme.what.endswith(".") and theme.hint.endswith((".", "?")) and 2 <= len(theme.spot) <= 3
            shown = example(puzzles, theme.tag)
            assert shown is not None, theme.tag
            board, move = chess.Board(shown.fen), chess.Move.from_uci(shown.move)
            if shown.played:
                assert board.color_at(move.to_square) == (shown.side == "white")
            else:
                assert move in board.legal_moves
            for square in shown.squares:
                assert board.piece_at(chess.parse_square(square))


def test_stories_only_say_what_is_on_the_board(puzzles):
    for p in pick(puzzles, count=500, seed=3):
        told = story(p)
        assert told.text and told.idea and all(line.strip() and line[-1] in ".?" for line in told.text)
        assert told.theme in p.themes
        assert any(f"checkmate in {p.answers}" in line or "is checkmate" in line for line in told.text) == (
            f"mateIn{p.answers}" in p.themes)


def test_a_fork_is_named_with_its_targets(puzzles):
    found = [story(p) for p in pick(puzzles, "fork", 200)]
    named = [s for s in found if " forks the " in s.text[0]]
    assert len(named) > 100
    assert all(" on " in s.text[0] and " and the " in s.text[0] for s in named)


def test_what_was_won_is_counted_right():
    def won(fen, moves):
        return story(Puzzle("x", fen, tuple(moves.split()), 1000, ("endgame",))).text[-1]

    # Black's knight takes a pawn and White's bishop takes the knight.
    assert won("4k3/8/8/2n5/4P3/8/2B5/4K3 b - - 0 1", "c5e4 c2e4") == "All in all, you win a knight for a pawn."
    assert won("4k3/3q4/8/8/8/8/3R4/3RK3 b - - 0 1", "d7d2 d1d2") == "All in all, you win a queen for a rook."
    # Pieces swapped one for one don't count, and a promoted pawn isn't a lost one.
    assert won("4k3/8/8/2n5/4B3/8/2B5/4K3 b - - 0 1", "c5e4 c2e4") != "All in all, you win a knight for a bishop."
    assert won("8/P6k/8/8/8/8/8/K7 b - - 0 1", "h7h6 a7a8q") == "All in all, you win a new queen."


def test_a_hint_is_about_the_first_move(puzzles):
    for p in pick(puzzles, "enPassant", 60) + pick(puzzles, "quietMove", 60):
        told, board, first = story(p), p.board(), p.line()[0]
        if told.idea == THEMES["enPassant"].hint:
            assert board.is_en_passant(first)
        if told.idea == THEMES["quietMove"].hint:
            assert not board.is_capture(first) and not board.gives_check(first)


# Judging a move

# Either rook gives checkmate.
BACK_RANK = Puzzle("bbbbb", "6k1/p4ppp/8/8/8/8/5PPP/2R1R1K1 b - - 0 1", ("a7a6", "e1e8"), 800, ("mateIn1", "backRankMate"))
# White wins the queen; there are several ways to do nothing.
HANGING = Puzzle("hhhhh", "4k3/3q4/8/8/8/8/4PPPP/3RK3 b - - 0 1", ("d7d5", "d1d5"), 700, ("hangingPiece",))


def looking(**scores):
    """An engine that says what it's told, by move: a score and the reply."""
    calls = []

    async def look(board, depth, moves=None, time=0):
        calls.append(moves)
        return tuple(
            Line(score, (chess.Move.from_uci(uci), *(chess.Move.from_uci(r) for r in rest)))
            for uci, (score, *rest) in scores.items() if chess.Move.from_uci(uci) in moves
        )

    look.calls = calls
    return look


def judged(puzzle, uci, look, answer=0):
    return asyncio.run(judge(puzzle, answer, chess.Move.from_uci(uci), look))


def test_the_solution_and_any_checkmate_need_no_engine():
    look = looking()
    assert judged(BACK_RANK, "e1e8", look).result == "right"
    assert judged(BACK_RANK, "c1c8", look).result == "right"  # not the listed move, but checkmate all the same
    assert not look.calls


def test_another_move_counts_when_it_is_as_good():
    cp, mate = chess.engine.Cp, chess.engine.Mate
    same = looking(d1d5=(cp(700),), h2h3=(cp(695),))
    assert judged(HANGING, "h2h3", same).result == "right"
    near = judged(HANGING, "h2h3", looking(d1d5=(cp(700),), h2h3=(cp(560),)))
    assert near.result == "close"
    slower = judged(HANGING, "h2h3", looking(d1d5=(mate(2),), h2h3=(mate(4),)))
    assert slower.result == "close" and "faster" in slower.text
    assert judged(HANGING, "h2h3", looking(d1d5=(mate(2),), h2h3=(mate(2),))).result == "right"
    # Being a rook up is no substitute for checkmate.
    assert judged(HANGING, "h2h3", looking(d1d5=(mate(2),), h2h3=(cp(600), "d5d1"))).result == "wrong"


def test_a_wrong_move_says_what_is_wrong_with_it():
    cp, mate = chess.engine.Cp, chess.engine.Mate
    taken = judged(HANGING, "d1d4", looking(d1d5=(cp(700),), d1d4=(cp(-900), "d5d4")))
    assert taken.result == "wrong" and "takes your rook" in taken.text and taken.reply == "d5d4"
    mated = judged(HANGING, "h2h3", looking(d1d5=(cp(700),), h2h3=(mate(-1), "d5d1")))
    assert "is checkmate" in mated.text
    assert judged(HANGING, "h2h3", looking()).result == "wrong"  # the engine had nothing to say


# The rating


def test_rating_moves_fast_then_settles():
    s = Strength(1000, START_DEVIATION)
    first = after_puzzle(s, 1000, 1).rating - 1000
    for i in range(40):
        s = after_puzzle(s, s.rating, i % 2)
    last = after_puzzle(s, s.rating, 1).rating - s.rating
    assert first > 80 and 3 < last < 20 and s.deviation < SETTLED
    assert after_puzzle(s, 1500, 1).rating - s.rating > last  # a harder one is worth more
    assert after_puzzle(s, s.rating, 0).rating < s.rating
    assert abs(after_puzzle(s, s.rating, 0.5).rating - s.rating) < 1  # a hint on an even puzzle changes little


def test_rating_finds_a_students_level():
    rng = random.Random(5)
    for true in (700, 1100, 1700):
        s = Strength(1000, START_DEVIATION)
        for _ in range(60):
            puzzle = s.rating - 50
            s = after_puzzle(s, puzzle, rng.random() < expected(true, puzzle))
        assert abs(s.rating - true) < 160, true


def test_time_off_makes_it_less_sure():
    s = Strength(1200, 55)
    assert rested(s, 0) == s
    assert 55 < rested(s, 30).deviation < 100
    assert rested(s, 10_000).deviation == START_DEVIATION


# The record


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 26, 2, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture
def store(tmp_path, puzzles):
    return TacticsStore(tmp_path / "tactics.json", puzzles, clock=Clock(), rng=random.Random(2))


def solve(store, count, solved=True, tags=(), mode="rated"):
    done = []
    for _ in range(count):
        shown = store.next(tags)
        done.append(shown.puzzle)
        store.record(shown.puzzle.id, mode, solved)
    return done


def test_puzzles_are_near_the_level_and_dont_repeat(store):
    done = solve(store, 40)
    assert len({p.id for p in done}) == 40
    assert store.rating > 1300
    assert abs(done[0].rating - 950) < 250
    assert len({p.about for p in done[:12]}) >= 4  # a mix
    assert max(p.answers for p in done[:3]) <= 3  # nothing long to begin with


def test_the_same_puzzle_waits_through_a_reload(store, puzzles):
    waiting = store.next().puzzle
    again = TacticsStore(store.path, puzzles, clock=store.clock)
    assert again.next().puzzle is waiting
    assert store.next(("fork",)).puzzle is not waiting
    store.record(waiting.id, "rated", False)
    assert TacticsStore(store.path, puzzles, clock=store.clock).next().puzzle is not waiting


def test_only_new_rated_puzzles_move_the_rating(store):
    assert not store.rated and store.summary().rating is None
    fork = solve(store, 1, tags=("fork",), mode="theme")[0]
    assert "fork" in fork.themes and not store.rated
    run = store.run("sprint")[0]
    assert store.record(run.id, "sprint", False).change is None
    first = store.next().puzzle
    recorded = store.record(first.id, "rated", True)
    assert recorded.change > 0 and store.rated and store.history()[-1][1] == recorded.rating
    assert store.record(first.id, "rated", False).change is None  # it had been seen
    assert store.today() == (4, 2)


def test_a_hint_is_half_and_comes_back(store):
    puzzle = store.next().puzzle
    whole = after_puzzle(Strength(1000, START_DEVIATION), puzzle.rating, 1).rating
    recorded = store.record(puzzle.id, "rated", True, hinted=True)
    assert recorded.rating < whole and recorded.back_in == COMES_BACK[0]
    assert store.today() == (1, 0)


def test_only_first_tries_count_as_solved_today(store):
    missed = solve(store, 1, solved=False)[0]
    right = solve(store, 1)[0]
    assert store.today() == (2, 1)
    store.record(missed.id, "theme", True)
    store.record(right.id, "theme", True)
    assert store.today() == (4, 1)
    store.clock.now += timedelta(days=1)
    store.record(missed.id, "rated", True)  # another day, and still not a first try
    assert store.today() == (1, 0)


def test_misses_come_back_later_and_then_leave(store):
    missed = solve(store, 1, solved=False)[0]
    assert store.missed() == []
    store.record(missed.id, "theme", True)  # straight away doesn't count as having learned it
    assert missed.id in store.data["again"]
    solve(store, BETWEEN_REPEATS)
    for days in COMES_BACK:
        store.clock.now += timedelta(days=days)
        assert store.missed() == [missed]
        shown = store.next()
        assert shown.puzzle is missed and shown.again
        before = store.rating
        assert store.record(missed.id, "rated", True).change is None
        assert store.rating == before
        solve(store, BETWEEN_REPEATS)
    store.clock.now += timedelta(days=60)
    assert store.missed() == [] and store.data["again"] == {}


def test_themes_have_a_strength_once_there_is_enough_to_go_on(store):
    solve(store, 25)
    solve(store, ENOUGH - 1, solved=False, tags=("trappedPiece",), mode="theme")
    seen = store.theme("trappedPiece")
    if seen.done < ENOUGH:
        assert seen.success is None and not seen.weak
    solve(store, ENOUGH, solved=False, tags=("trappedPiece",), mode="theme")
    weak = store.theme("trappedPiece")
    assert weak.weak and weak.success < 0.5 and weak.rating < store.rating
    assert weak.tag in [r.tag for r in store.weak_themes()]
    assert all(r.done >= ENOUGH and r.tag not in ("opening", "middlegame", "endgame") for r in store.weak_themes(99))


def test_a_warm_up_is_easier_and_a_set_can_mix_themes(store):
    warm = solve(store, 15, tags=("mix",), mode="theme")
    assert sum(p.rating for p in warm) / 15 < 900
    both = solve(store, 20, tags=("fork", "pin"), mode="theme")
    assert all({"fork", "pin"} & set(p.themes) for p in both)
    assert any("fork" not in p.themes for p in both) and any("pin" not in p.themes for p in both)


def test_harder_and_easier_puzzles(store):
    averages = {}
    for level in ("easier", "normal", "harder"):
        found = []
        for _ in range(12):
            found.append(store.next(level=level).puzzle)
            store.data["current"].clear()
            store.data["seen"][found[-1].id] = "2026-01-01"
        averages[level] = sum(p.rating for p in found) / len(found)
    assert abs(averages["normal"] - 950) < 80
    assert averages["easier"] < averages["normal"] - 200 and averages["harder"] > averages["normal"] + 200


def test_each_level_has_its_own_puzzle_waiting(store):
    normal, harder = store.next().puzzle, store.next(level="harder").puzzle
    assert normal is not harder
    assert store.next().puzzle is normal and store.next(level="harder").puzzle is harder
    assert store.data["current"]["rated"] == normal.id  # where older files have it


def test_the_puzzle_of_the_day_stays_for_the_day(store):
    first = store.daily()
    assert DAILY[0] <= first.rating <= DAILY[1] and not store.answered_today(first.id)
    store.record(first.id, "theme", True)
    solve(store, 3)
    assert store.daily() is first and store.answered_today(first.id)
    days = set()
    for _ in range(10):
        store.clock.now += timedelta(days=1)
        days.add(store.daily().id)
        assert not store.answered_today(store.daily().id)
    assert len(days) >= 9


@pytest.mark.parametrize("mode", ["survival", "sprint"])
def test_a_run_climbs(store, mode):
    run = store.run(mode)
    ratings = [p.rating for p in run]
    assert len({p.id for p in run}) == RUN_LENGTH and ratings == sorted(ratings)
    assert ratings[0] < 550 and ratings[-1] > 2200
    if mode == "sprint":
        assert max(p.answers for p in run) == 2


@pytest.mark.parametrize("mode", ["survival", "sprint"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_run_is_a_mix_and_not_one_checkmate_after_another(tmp_path, puzzles, mode, seed):
    """Most of the easiest puzzles end in checkmate, and that's where a run begins."""
    run = TacticsStore(tmp_path / "tactics.json", puzzles, clock=Clock(), rng=random.Random(seed)).run(mode)
    kinds = [run_kind(p) for p in run[:30]]
    assert 8 <= kinds.count("mate") <= 12  # about one in three
    assert len(set(kinds)) >= 6
    for a, b, c in zip(kinds, kinds[1:], kinds[2:]):
        assert not a == b == c  # nothing three times running
    if mode == "sprint":
        assert all(p.answers == 1 for p in run[:8] if run_kind(p) == "mate")


def test_what_a_puzzle_counts_as_in_a_run(puzzles):
    assert {run_kind(p) for p in puzzles.by_theme["backRankMate"][:50]} == {"mate"}
    assert run_kind(next(p for p in puzzles.by_theme["fork"] if not any("ate" in t for t in p.themes))) == "fork"


def test_puzzles_met_in_another_feature_are_passed_over(store):
    """Is there a tactic shows a puzzle's solution, so it shouldn't then come up as a new one."""
    met = {p.id for p in store.puzzles.near(store.start(), 400)}
    store.met_elsewhere = lambda: met
    assert not {store.next().puzzle.id for _ in range(1)} & met
    assert not {p.id for p in store.run("survival")[:20]} & met


def test_best_scores(store):
    assert store.finish_run("survival", 12)
    assert not store.finish_run("survival", 12)
    assert store.finish_run("survival", 15, 200)
    assert store.finish_run("sprint", 3)
    found = store.summary()
    assert (found.best_survival, found.best_sprint) == (15, 3)


@pytest.mark.parametrize("damaged", ["", "[]", '{"seen": null}', '{"runs": {}}'])
def test_a_damaged_file_is_set_aside(tmp_path, puzzles, damaged):
    path = tmp_path / "tactics.json"
    path.write_text(damaged)
    store = TacticsStore(path, puzzles, clock=Clock())
    assert store.next() is not None and store.best("sprint") is None and not store.rated
    assert [p.read_text() for p in tmp_path.glob("tactics.json.damaged-*")] == [damaged]


def test_the_record_survives_a_restart(store, puzzles):
    solve(store, 5)
    store.finish_run("sprint", 7)
    again = TacticsStore(store.path, puzzles, clock=store.clock)
    assert again.rating == store.rating and again.history() == store.history() and again.best("sprint") == 7
    assert json.loads(store.path.read_text())["version"] == 1


def test_old_history_is_thinned_to_a_point_a_day(store):
    start = store.clock.now - timedelta(days=500)
    store.data["history"] = [[(start + timedelta(hours=i)).isoformat(), 1000 + i % 9] for i in range(3700)]
    solve(store, 1)
    history = store.history()
    assert len(history) < 3100 and history == sorted(history)


def test_practice_for_other_features(puzzles):
    found = puzzles.practice("smotheredMate", 600, 1400, count=5, rng=random.Random(1))
    assert len(found) == 5 and all("smotheredMate" in p.themes and 600 <= p.rating <= 1400 for p in found)
    assert puzzles.practice("noSuchTheme") == []
    left = puzzles.practice("smotheredMate", 600, 1400, count=9999, skip={found[0].id})
    assert found[0] not in left


def test_a_set_with_every_puzzle_done_still_has_one(tmp_path):
    few = PuzzleSet([BACK_RANK, HANGING])
    store = TacticsStore(tmp_path / "t.json", few, clock=Clock(), rng=random.Random(1))
    solve(store, 5)
    assert store.next() is not None
    assert TacticsStore(tmp_path / "u.json", PuzzleSet([]), clock=Clock()).next() is None
