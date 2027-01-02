import json
import random
from datetime import UTC, datetime

import chess
import pytest

from app.lessons import (
    DATA, RULES, LessonStore, check, exchange, fingerprint, lesson, lesson_for_theme, lessons, line_kind, next_lesson, parse,
    public_step, rule_squares, solution,
)
from app.storage import read_json
from tools.check_lessons import problems, shown, text_problems

IDS = [i for part in json.loads((DATA / "order.json").read_text())["parts"] for i in part["lessons"]]
RESULTS = json.loads((DATA / "replies.json").read_text())


def raw(lid: str) -> dict:
    return json.loads((DATA / f"{lid}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------- the lessons


def test_every_lesson_file_is_in_the_order_once():
    extra = {"order", "replies", "positions", "engine-cache"}
    assert sorted(IDS) == sorted(p.stem for p in DATA.glob("*.json") if p.stem not in extra)
    assert [x.id for x in lessons()] == IDS and len(IDS) >= 18


@pytest.mark.parametrize("lid", IDS)
def test_a_lesson_is_sound(lid):
    """Everything that can be checked without the engine: positions, moves, claims, rules and the text."""
    assert raw(lid)["id"] == lid
    assert problems(raw(lid)) == []


@pytest.mark.parametrize("lid", IDS)
def test_the_engine_has_checked_this_version(lid):
    """Changed a lesson? Run tools/check_lessons.py from backend/ to check it with Stockfish."""
    assert RESULTS["checked"].get(lid) == fingerprint(DATA / f"{lid}.json")


def test_every_wrong_move_has_a_reply():
    for x in lessons():
        for i, step in enumerate(x.steps):
            board = chess.Board(step.fen)
            for n, turn in enumerate(step.turns):
                wrong = {m.uci() for m in board.legal_moves} - set(turn.accept)
                said = RESULTS["replies"][f"{x.id}/{i}/{n}"]
                assert set(said) == wrong
                assert all(text and (reply is None or len(reply) in (4, 5)) for reply, text in said.values())
                board.push_uci(turn.accept[0])
                if turn.reply:
                    board.push_uci(turn.reply)


def test_every_step_can_be_done_with_its_own_solution():
    for x in lessons():
        for i, step in enumerate(x.steps):
            if step.type == "move":
                moves = []
                for n in range(len(step.turns)):
                    moves.append(solution(x, i, n)[0])
                    result = check(x, i, moves)
                    assert result.correct and result.done == (n == len(step.turns) - 1)
                    assert (result.prompt is None) == result.done
            else:
                answer = int(solution(x, i)[0]) if step.type == "choice" else solution(x, i)
                result = check(x, i, answer)
                assert result.correct and result.done and (result.message or step.type == "read")


def test_the_page_never_gets_the_answer():
    for x in lessons():
        for step in x.steps:
            sent = public_step(step)
            assert not {"answer", "rule", "turns", "right"} & set(sent)
            assert sent["text"] and sent["side"] in ("white", "black")
            for option in sent.get("options", []):
                assert set(option) == {"text", "move"}


# ------------------------------------------------------------------------------------------ marking answers


def test_a_wrong_move_says_whats_wrong_with_it():
    forks = lesson("forks")
    index = next(i for i, s in enumerate(forks.steps) if s.type == "move" and len(s.turns) == 2)
    first = forks.steps[index].turns[0].accept[0]
    wrong = check(forks, index, ["e5f3"])
    assert not wrong.correct and not wrong.done and wrong.fen == forks.steps[index].fen and wrong.message
    on = check(forks, index, [first])
    assert on.correct and not on.done and len(on.played) == 2 and on.prompt and on.hint
    # Wrong at the second move: the position stays where it had got to.
    again = check(forks, index, [first, "e5f3"])
    assert not again.correct and again.fen == on.fen and again.played == on.played
    with pytest.raises(ValueError):
        check(forks, index, ["a1a8"])  # not legal
    with pytest.raises(ValueError):
        check(forks, index, ["e5f3", first])  # the first one wasn't right
    with pytest.raises(ValueError):
        check(forks, index, [])


def test_tapping_squares():
    lost = lesson("loose-pieces")
    index = next(i for i, s in enumerate(lost.steps) if s.rule == "undefended:black")
    answer = solution(lost, index)
    some = check(lost, index, answer[:1])
    assert not some.done and some.found == (answer[0],) and some.missed == 1 and "one more" in some.message
    extra = check(lost, index, [*answer, "f5"])
    assert not extra.correct and extra.extra == ("f5",) and "is guarded by the bishop on e6" in extra.message
    assert check(lost, index, answer[::-1]).correct


def test_every_rule_can_say_why_a_square_doesnt_fit():
    """Tap every square of the board at every `squares` step: always marked, and never with an empty reply."""
    used = set()
    for x in lessons():
        for i, step in enumerate(x.steps):
            if step.type == "squares":
                used.add(step.rule.split(":")[0])
                for square in chess.SQUARE_NAMES:
                    result = check(x, i, [square])
                    assert (result.extra == ()) == (square in step.answer) and result.message
    assert used <= set(RULES)


def test_bad_answers_are_refused():
    x = lesson("piece-values")
    choice = next(i for i, s in enumerate(x.steps) if s.type == "choice")
    for bad in (9, -1, "0"):
        with pytest.raises(ValueError):
            check(x, choice, bad)
    with pytest.raises(ValueError):
        check(x, 99, 0)


# ------------------------------------------------------------------------------------------ the chess in it


def test_exchange():
    # A knight takes a pawn that a pawn guards: 1 for 3. A pawn takes a guarded knight: 3 for 1.
    board = chess.Board("4k3/8/3p4/4p3/8/5N2/8/4K3 w - - 0 1")
    assert exchange(board, board.parse_san("Nxe5")) == -2
    board = chess.Board("4k3/8/3p4/4n3/3P4/8/8/4K3 w - - 0 1")
    assert exchange(board, board.parse_san("dxe5")) == 2
    # Nobody takes back when it costs more than it wins: the queen won't take a pawn that's guarded.
    board = chess.Board("3qk3/8/8/3p4/4P3/5B2/8/4K3 w - - 0 1")
    assert exchange(board, board.parse_san("exd5")) == 1


def test_rules():
    board = chess.Board("4k3/pp3ppp/8/3p4/8/2P1P3/PP3P1P/2R1K3 w - - 0 1")
    assert rule_squares("isolated:black", board) == ["d5"]
    assert rule_squares("isolated:white", board) == ["h2"]
    assert rule_squares("passed:black", board) == []
    assert rule_squares("passed:white", chess.Board("4k3/5p2/8/P7/8/8/5P2/4K3 w - - 0 1")) == ["a5"]
    fork = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    assert rule_squares("forks:b5", fork) == ["c7"]
    pin = chess.Board("4k3/8/2n5/1B6/8/8/8/4K3 b - - 0 1")
    assert rule_squares("pinned:black", pin) == ["c6"]


def test_the_checker_notices_mistakes():
    board = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3")
    assert text_problems("Black's knight on c6 guards the e5 pawn. After Nf6 White can play Ng5.", [board], chess.BLACK) == []
    assert text_problems("The bishop on c5 is loose.", [board], chess.BLACK)
    assert text_problems("White's knight on c6 is loose.", [board], chess.BLACK)
    assert text_problems("Now Qxf7# is mate.", [board], chess.BLACK)
    fork = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    assert shown("fork:e8,a8", fork, fork.parse_san("Nc7+")) and not shown("fork:e8,a8", fork, fork.parse_san("Nd6+"))

    data = raw("forks")
    data["steps"][1]["answer"] = ["d5"]
    assert problems(data)
    data = raw("piece-values")
    choice = next(s for s in data["steps"] if s["type"] == "choice")
    choice["answer"] = (choice["answer"] + 1) % len(choice["options"])
    assert problems(data)
    with pytest.raises(ValueError):
        parse({**raw("forks"), "steps": [{"type": "dance", "fen": chess.STARTING_FEN}]})
    data = raw("forks")
    data["steps"][0]["arrows"] = ["a1h8"]
    assert any("arrow a1h8" in p for p in problems(data))


def test_a_line_on_the_board_is_true():
    """What a step draws is checked on the board: a line is an attack, a guard, a move, a look along a line."""
    board = chess.Board("rnb1k2r/pp2qppp/1b2p3/3P4/P5n1/1N4P1/1P2PPBP/RNBQK2R w KQkq - 1 10")
    assert line_kind(board, "b6f2") == "attacks" and line_kind(board, "g4f2") == "attacks"
    assert line_kind(board, "e1f2") == "guards"
    assert line_kind(board, "e1g1") == "moves" and line_kind(board, "h2h4") == "moves"
    assert line_kind(board, "g2a8") == "through"  # past its own pawn on d5 and Black's on b7
    assert line_kind(board, "a4a8") == "heads"
    # An empty square, a knight that doesn't reach, a pawn going backwards, a rook on a diagonal.
    assert all(line_kind(board, arrow) is None for arrow in ("f3f2", "b1f2", "a4a2", "a1h8", "e1e1", "e1"))
    for x in lessons():
        for i, step in enumerate(x.steps):
            kinds = [line_kind(chess.Board(step.fen), arrow) for arrow in step.arrows]
            assert None not in kinds, f"{x.id} step {i}: {step.arrows}"
            assert len(step.arrows) <= 4, f"{x.id} step {i} draws too much to take in"


def test_a_line_never_gives_the_answer_away():
    for x in lessons():
        for i, step in enumerate(x.steps):
            drawn = {arrow[:4] for arrow in step.arrows}
            if step.type == "move":
                assert not drawn & {uci[:4] for uci in step.turns[0].accept}, f"{x.id} step {i}"
            if step.type == "squares":
                ends = {square for arrow in drawn for square in (arrow[:2], arrow[2:])}
                assert not ends & set(step.answer) and not set(step.marks) & set(step.answer), f"{x.id} step {i}"
            if step.type == "choice":
                assert not drawn & {o.move[:4] for o in step.options if o.move}, f"{x.id} step {i}"


# --------------------------------------------------------------------------------------------- progress


def test_progress_and_the_next_lesson(tmp_path):
    clock = lambda: datetime(2026, 12, 26, 12, tzinfo=UTC)  # noqa: E731
    store = LessonStore(tmp_path / "lessons.json", clock)
    first = next_lesson(store)
    assert first["id"] == IDS[0] and set(first) == {"id", "title", "why", "minutes"}
    store.at(IDS[0], 3)
    assert LessonStore(tmp_path / "lessons.json").progress(IDS[0]).step == 3
    done = store.finish(IDS[0], first_try=5)
    assert (done.step, done.runs, done.best, done.finished) == (0, 1, 5, "2026-12-26T12:00:00+00:00")
    assert store.finish(IDS[0], first_try=4).best == 5
    assert next_lesson(store)["id"] == IDS[1]
    summary = store.summary()
    assert summary[0]["progress"]["runs"] == 2 and summary[1]["progress"]["finished"] is None and len(summary) == len(IDS)
    assert read_json(tmp_path / "lessons.json", None)["version"] == 1
    for lid in IDS:
        store.finish(lid)
    assert next_lesson(store) is None
    with pytest.raises(ValueError):
        store.at(IDS[0], 99)
    with pytest.raises(ValueError):
        store.finish("nope")


def test_lessons_for_tactics_themes():
    assert lesson_for_theme("fork").id == "forks" and lesson_for_theme("nothing") is None


def test_random_answers_never_break_it():
    rng = random.Random(5)
    for x in lessons():
        for i, step in enumerate(x.steps):
            if step.type == "move":
                board = chess.Board(step.fen)
                for move in rng.sample(list(board.legal_moves), min(5, board.legal_moves.count())):
                    result = check(x, i, [move.uci()])
                    assert result.message and result.correct == (move.uci() in step.turns[0].accept)


@pytest.mark.parametrize("damaged", ["", "[]", '{"lessons": {"forks": 3}}'])
def test_a_damaged_file_is_set_aside(tmp_path, damaged):
    path = tmp_path / "lessons.json"
    path.write_text(damaged)
    assert next_lesson(LessonStore(path))["id"] == IDS[0]
    assert [p.read_text() for p in tmp_path.glob("lessons.json.damaged-*")] == [damaged]


def test_a_field_from_a_newer_version_is_ignored(tmp_path):
    path = tmp_path / "lessons.json"
    path.write_text('{"version": 2, "lessons": {"forks": {"step": 2, "stars": 3}}}')
    assert LessonStore(path).progress("forks").step == 2
