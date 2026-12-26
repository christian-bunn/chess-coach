import random
from datetime import UTC, datetime, timedelta

import chess
import pytest

from app.storage import read_json, write_json
from app.vision import (
    DRILLS, LEVELS, Question, VisionStore, capturable, check, knight_distance, pool, question, questions,
    suggested_drill, undefended,
)

DRILL_IDS = [d.id for d in DRILLS]
EVERY = [(d, level) for d in DRILL_IDS for level in range(1, LEVELS + 1)]


def test_the_pool_is_legal_and_varied():
    positions = pool()
    assert len(positions) >= 300 and len(set(positions)) == len(positions)
    for epd in positions:
        board = chess.Board()
        assert board.set_epd(epd) == {}
        assert board.is_valid() and not board.is_game_over(), epd
    assert len({epd.split()[0] for epd in positions}) == len(positions)


@pytest.mark.parametrize(("drill", "level"), EVERY)
def test_the_same_seed_gives_the_same_question_and_its_answer_is_right(drill, level):
    for seed in range(25):
        q = question(drill, level, random.Random(seed))
        assert q == question(drill, level, random.Random(seed))
        assert q.answer and check(q, list(q.answer)).correct
        assert not check(q, []).correct


@pytest.mark.parametrize(("drill", "level"), EVERY)
def test_a_run_has_enough_different_questions(drill, level):
    run = questions(drill, level, random.Random(1), 30)
    assert len({(q.prompt, q.fen, q.side, q.target, q.avoid) for q in run}) == len(run) == 30


def test_naming_the_marked_square():
    for level in range(1, LEVELS + 1):
        for seed in range(20):
            q, tap = question("names", level, random.Random(seed)), question("squares", level, random.Random(seed))
            assert q.kind == "name" and q.answer == (q.target,) and q.target not in q.prompt
            assert (q.answer, q.side, q.labels) == (tap.answer, tap.side, tap.labels)
    q = Question("names", 2, "name", "", ("e4",), target="e4")
    assert check(q, ["e4"]).correct and check(q, ["d4"]).message == "It's e4."


def test_position_answers_worked_out_another_way():
    """The same answers, found square by square instead of from python-chess's move lists."""
    for level in range(1, LEVELS + 1):
        for seed in range(20):
            q = question("loose", level, random.Random(seed))
            board = chess.Board(q.fen)
            colors = [c for c in (True, False) if q.prompt.count("White or Black") or c != board.turn]
            expected = set()
            for square, piece in board.piece_map().items():
                if piece.color not in colors or piece.piece_type == chess.KING:
                    continue
                if piece.piece_type == chess.PAWN and "Not pawns" in q.prompt:
                    continue
                if not any(square in board.attacks(s) for s, p in board.piece_map().items() if p.color == piece.color):
                    expected.add(chess.square_name(square))
            assert set(q.answer) == expected

            q = question("checks", level, random.Random(seed))
            board = chess.Board(q.fen)
            expected = set()
            for move in list(board.legal_moves):
                board.push(move)
                if board.is_check():
                    expected.add(move.uci())
                board.pop()
            assert set(q.answer) == expected

            q = question("captures", level, random.Random(seed))
            board = chess.Board(q.fen)
            if "White or Black" not in q.prompt:
                assert set(q.answer) == {chess.square_name(m.to_square) for m in board.legal_moves if board.is_capture(m)}


def test_counts_are_given_only_at_the_easy_levels():
    for drill in ("loose", "checks", "captures"):
        q = question(drill, 1, random.Random(3))
        assert q.count == len(q.answer)
        assert question(drill, 4, random.Random(3)).count is None


def test_undefended_and_capturable():
    # Black's bishop on b4 is loose. The knight on f6 is guarded by the g7 pawn, and White's e5 pawn attacks it.
    board = chess.Board("4k3/6p1/5n2/4P3/1b6/2N5/8/4K3 w - - 0 1")
    assert undefended(board, chess.BLACK) == [chess.B4]
    assert set(undefended(board, chess.BLACK, pawns=True)) == {chess.B4, chess.G7}
    assert capturable(board, chess.BLACK) == [chess.F6]
    assert capturable(board, chess.WHITE) == [chess.C3]


def test_wrong_answers_say_why():
    q = Question("loose", 1, "squares", "", ("b4",), fen="4k3/6p1/5n2/4P3/1b6/2N5/8/4K3 w - - 0 1")
    assert check(q, ["f6"]).message == "The knight on f6 is guarded by the pawn on g7."
    assert check(q, []).message == "You missed the bishop on b4."
    verdict = check(q, ["b4", "f6"])
    assert (verdict.correct, verdict.found, verdict.extra) == (False, ("b4",), ("f6",))
    q = Question("checks", 1, "moves", "", ("a1a8",), fen="6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
    assert check(q, ["a1a7"]).message == "Ra7 isn't check."
    assert check(q, []).message == "You missed Ra8#."


def test_knight_routes():
    assert knight_distance(chess.A1, chess.B2) == 4
    assert knight_distance(chess.G1, chess.F3) == 1
    assert knight_distance(chess.A1, chess.H8) == 6
    assert knight_distance(chess.A1, chess.C5, avoid=[chess.B3, chess.C2]) is None
    q = Question("knight", 3, "route", "", ("g1", "f3", "e5", "f7"), start="g1", target="f7", moves=3)
    assert check(q, ["f3", "g5", "f7"]).correct and check(q, ["g1", "f3", "e5", "f7"]).correct
    assert check(q, ["f3", "f7"]).message == "A knight can't go from f3 to f7."
    assert "it can be done in 3" in check(q, ["f3", "e1", "f3", "e5", "f7"]).message
    assert check(q, ["f3"]).message == "That stops on f3, not f7."


def test_knight_levels_get_longer():
    shortest = [min(question("knight", level, random.Random(s)).moves for s in range(40)) for level in range(1, 6)]
    assert shortest == [1, 2, 3, 3, 3]
    q = question("knight", 5, random.Random(4))
    assert q.avoid and not set(q.avoid) & set(q.answer)


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 26, 12, tzinfo=UTC)

    def __call__(self):
        return self.now


def test_scores_and_levels(tmp_path):
    clock = Clock()
    store = VisionStore(tmp_path / "vision.json", clock)
    first = store.record("knight", 1, right=6, wrong=2)
    assert (first.score, first.best, first.new_best, first.next_level) == (4, 4, True, 1)
    assert store.record("knight", 1, right=3, wrong=0).new_best is False
    up = store.record("knight", 1, right=11, wrong=1)
    assert (up.score, up.next_level, up.new_best) == (10, 2, True)
    down = store.record("knight", 2, right=2, wrong=4)
    assert (down.score, down.next_level, down.new_best) == (0, 1, False)
    # An easier level than your own doesn't change it, whatever the score.
    store.record("knight", 1, right=12, wrong=0)
    assert store.record("knight", 1, right=0, wrong=9).next_level == 2

    again = VisionStore(tmp_path / "vision.json", clock)
    assert again.progress("knight").level == 2 and again.progress("knight").best["1"] == 12
    assert again.progress("knight").runs == 6
    assert read_json(tmp_path / "vision.json", None)["version"] == 1

    with pytest.raises(ValueError):
        store.record("nope", 1, 1, 0)
    with pytest.raises(ValueError):
        store.record("knight", 9, 1, 0)


def test_the_top_and_bottom_levels_hold(tmp_path):
    store = VisionStore(tmp_path / "vision.json")
    assert store.record("loose", 1, right=0, wrong=8).next_level == 1
    for level in range(1, LEVELS + 1):
        result = store.record("loose", level, right=9, wrong=0)
    assert result.next_level == LEVELS and "top level" in result.message


def test_the_suggested_drill(tmp_path):
    clock = Clock()
    store = VisionStore(tmp_path / "vision.json", clock)
    assert suggested_drill(store)["id"] == DRILL_IDS[0]
    for drill in DRILL_IDS:
        assert suggested_drill(store)["id"] == drill
        store.record(drill, 1, right=1, wrong=0)
        clock.now += timedelta(days=1)
    suggestion = suggested_drill(store)
    assert suggestion["id"] == DRILL_IDS[0] and set(suggestion) == {"id", "title", "why", "minutes", "level"}


@pytest.mark.parametrize("damaged", ["", "[]", '{"drills": {"knight": 3}}'])
def test_a_damaged_file_is_set_aside(tmp_path, damaged):
    path = tmp_path / "vision.json"
    path.write_text(damaged)
    assert VisionStore(path).progress("knight").runs == 0
    assert [p.read_text() for p in tmp_path.glob("vision.json.damaged-*")] == [damaged]


def test_what_a_newer_version_wrote_is_left_alone(tmp_path):
    path = tmp_path / "vision.json"
    newer = {"level": 3, "medals": 2}
    write_json(path, {"version": 2, "drills": {"telepathy": newer, "knight": {"level": 2, "medals": 1}}})
    store = VisionStore(path)
    assert store.progress("knight").level == 2
    assert [d["id"] for d in store.summary()] == DRILL_IDS
    store.record("knight", 2, right=1, wrong=0)
    assert read_json(path, None)["drills"]["telepathy"] == newer
