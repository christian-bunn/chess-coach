"""Safe or not: which moves are asked about, what the longer look keeps and drops, rounds and the schedule. No engine
needed."""

import asyncio
import json
import random
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import chess
import chess.engine
import pytest

from app.engine import Analysis, Line
from app.grading import grade_move
from app.safe import (
    FIRST_MOVES, LEARNED, MIN_EACH, PER_GAME, ROUND, STOCK, Question, SafeStore, examine, find, questions_in, risk,
    sound, unsafe,
)

NOW = datetime(2026, 12, 21, 9, tzinfo=UTC)
# White's knight can take on e5, where a pawn guards.
TAKES = "4k3/ppp2ppp/3p4/4p3/8/5N2/PPP2PPP/4K3 w - - 0 20"
# Here the same pawn can't take without uncovering the queen behind it.
SOUND = "3q4/ppp2pkp/3p2p1/4p3/8/5N2/PPP2PPP/3RK3 w - - 0 20"


def cp(n):
    return chess.engine.Cp(n)


def moves(text):
    return tuple(chess.Move.from_uci(u) for u in text.split())


def graded(fen, uci, before, after, best, reply):
    """The grade of `uci` when the engine gives the position `before` with the line `best`, and the student `after`
    once it's played, with the line `reply`."""
    board, move = chess.Board(fen), chess.Move.from_uci(uci)
    before = before if isinstance(before, chess.engine.Score) else cp(before)
    after = after if isinstance(after, chess.engine.Score) else cp(after)
    return board, grade_move(board, move, Analysis(board.turn, before, (Line(before, moves(best)),)),
                             Analysis(not board.turn, -after, (Line(-after, moves(reply)),)))


# --- Clear cases -------------------------------------------------------------------------------------------------


def test_a_piece_given_away_is_unsafe():
    board, grade = graded(TAKES, "f3e5", 0, -300, "e1e2", "d6e5 e1e2")
    truth = unsafe(board, grade)
    assert truth.text == "20.Nxe5 puts your knight on e5, and 20...dxe5 takes it."
    assert [m.uci() for m in truth.line] == ["f3e5", "d6e5"]  # nothing after it adds to that
    assert not sound(board, grade)


def test_what_goes_is_said_as_it_is_on_the_board():
    # 5...Na5 6.b4 Nc6 7.dxc6 bxc6: a knight for a pawn, and nothing the first reply takes.
    fen = "rnbqkb1r/pp2pp1p/2np2p1/3P4/8/P7/1P2PPPP/RNBQKBNR b KQkq - 0 5"
    board, grade = graded(fen, "c6a5", 0, -300, "c6e5", "b2b4 a5c6 d5c6 b7c6")
    truth = unsafe(board, grade)
    assert truth.text == "After 5...Na5, your opponent has 6.b4, and you lose a knight for a pawn."
    assert len(truth.line) == 5


def test_a_piece_that_came_later_isnt_said_to_be_the_one_that_moved():
    # The bishop is taken, and the queen that takes back is what falls on d4 in the end.
    fen = "3qk3/pp3p1p/6p1/2b5/3P4/4B3/PP3PPP/3QK3 b - - 0 10"
    board, grade = graded(fen, "c5d4", 0, -400, "d8e7", "d1d4 d8d4 e3d4 a7a6")
    truth = unsafe(board, grade)
    assert truth.text == "After 10...Bxd4, 11.Qxd4 wins your bishop on d4."
    assert len(truth.line) == 4  # to the end of the trades


def test_what_isnt_clear_is_neither():
    # A mistake that loses nothing on the board, and a small inaccuracy.
    for after in (-150, -60):
        board, grade = graded(TAKES, "e1d1", 0, after, "e1e2", "e8e7 d1e2")
        assert unsafe(board, grade) is None and not sound(board, grade)
    # Material goes, but the engine doesn't mind.
    board, grade = graded(TAKES, "f3e5", 0, -5, "e1e2", "d6e5 e1e2")
    assert unsafe(board, grade) is None and not sound(board, grade)
    # The best move would have lost as much.
    board, grade = graded(TAKES, "f3e5", -100, -400, "f3d4 e5d4 e1e2", "d6e5 e1e2")
    assert unsafe(board, grade) is None


def test_checkmate_allowed_counts_when_its_near():
    fen = "6k1/5ppp/8/8/8/8/r4PPP/3R2K1 w - - 0 30"
    board, grade = graded(fen, "d1d7", 0, chess.engine.Mate(-1), "h2h3", "a2a1 d7d1 a1d1")
    truth = unsafe(board, grade)
    assert truth.text == "30.Rd7 lets your opponent checkmate you with 30...Ra1+." and len(truth.line) == 2
    board, grade = graded(fen, "d1d7", 0, chess.engine.Mate(-4), "h2h3", "a2a1 d7d1 a1d1")
    assert unsafe(board, grade) is None and not sound(board, grade)


def test_sound_needs_an_open_game():
    for win, expected in ((0, True), (900, False), (-900, False)):
        board, grade = graded(TAKES, "f3d4", win, win, "f3d4 e8e7", "e8e7 e1e2")
        assert sound(board, grade) is expected


def test_risk_goes_by_the_board():
    board = chess.Board(TAKES)
    assert risk(board, chess.Move.from_uci("e1e2")) == 0
    assert risk(board, chess.Move.from_uci("f3d4")) == 4  # it can be taken, and it seems to hang
    assert risk(board, chess.Move.from_uci("f3e5")) == 5
    # A queen could take a guarded pawn, but nobody would wonder.
    guarded = chess.Board("6k1/5ppp/8/8/8/8/3Q1PPP/6K1 b - - 0 20")
    assert risk(guarded, chess.Move.from_uci("h7h6")) == 0


# --- From a game -------------------------------------------------------------------------------------------------


def ply(board, uci, before=0, after=0, best=None, reply=None):
    """A move of a game with its grade, played on `board`."""
    move = chess.Move.from_uci(uci)
    them = board.copy()
    them.push(move)
    reply = reply or next(m.uci() for m in them.legal_moves if not them.is_capture(m))
    _, grade = graded(board.fen(), uci, before, after, best or uci, reply)
    data = {"uci": uci, "san": board.san(move), "grade": asdict(grade)}
    board.push(move)
    return data


def game(gid="0123456789ab", fen=TAKES, played="f3e5", safe=False, color="white", **more):
    board = chess.Board(fen)
    one = ply(board, played, 0, 0 if safe else -300, played if safe else "e1e2", None if safe else "d6e5 e1e2")
    return {"id": gid, "color": color, "opponent": "Rival", "played_at": "2026-12-01T09:00:00+00:00",
            "snapshot": {"plies": [one], "evals": [], "userColor": color, "result": None, "fen": fen}, **more}


class Library:
    def __init__(self, *games):
        self.games = {g["id"]: g for g in games}
        self.read = []

    def list(self):
        return [{"id": gid, "status": g.get("status", "done")} for gid, g in self.games.items()]

    def get(self, gid):
        self.read.append(gid)
        return self.games[gid]


@pytest.fixture
def store(tmp_path):
    now = [NOW]
    s = SafeStore(tmp_path / "safe.json", clock=lambda: now[0], rng=random.Random(3))
    s.now = now
    return s


def test_both_sorts_come_from_a_game():
    [(board, at, safe)] = questions_in(game())
    assert (board.fen(), at, safe) == (TAKES, 0, False)
    [(_, _, safe)] = questions_in(game(played="f3d4", safe=True))
    assert safe
    assert questions_in(game(played="e1e2", safe=True)) == []  # nothing about it looks risky
    assert questions_in(game(color="black")) == []  # the opponent's move


def test_the_start_of_a_game_and_taking_back_are_left_out():
    """Fool around with the knights: every move is "safe" to the engine, and some can be taken."""
    board, plies = chess.Board(), []
    for uci in "e2e4 e7e5 g1f3 b8c6 f3e5 c6e5 d2d4 e5g6 d4d5 g6e5 d1d4 f8d6 d4e5 d6e5".split():
        plies.append(ply(board, uci))
    snapshot = {"plies": plies, "evals": [], "userColor": "white", "result": None}
    white = questions_in({"color": "white", "snapshot": snapshot})
    assert all(at >= FIRST_MOVES for _, at, _ in white) and 12 in [at for _, at, _ in white]
    black = questions_in({"color": "black", "snapshot": snapshot})
    assert 13 not in [at for _, at, _ in black]  # 7...Bxe5 only takes back
    assert len(white) <= PER_GAME and len(black) <= PER_GAME


def test_each_game_is_read_once(store):
    library = Library(game(), game("b" * 12), game("c" * 12, played="f3d4", safe=True), game("d" * 12, status="waiting"))
    library.games["e" * 12] = {"id": "e" * 12, "snapshot": None, "color": "white"}  # nothing that can be read
    assert find(library, store) == 2  # the same move in the same position is one question
    assert find(library, SafeStore(store.path)) == 0
    assert library.read == ["0123456789ab", "b" * 12, "c" * 12, "e" * 12]
    [q] = [q for q in store._questions.values() if not q.safe]
    assert (q.uci, q.san, q.opponent, q.checked, q.before) == ("f3e5", "Nxe5", "Rival", False, None)
    assert find(Library(*(game(c * 12) for c in "123")), store, most=2) == 0 and store.has_seen("2" * 12)
    assert not store.has_seen("3" * 12)


# --- The longer look ---------------------------------------------------------------------------------------------


class Engine:
    """Answers from a script: `says` is the student's (best score, best line, score after the move, its line), and
    `captures` the opponent's lines for taking something."""

    def __init__(self, best, line, after, played, captures=()):
        self.best, self.after = Line(cp(best), moves(line)), Line(cp(after), moves(played))
        self.captures = tuple(Line(score, moves(text)) for score, text in captures)

    async def analyse(self, board):
        return Analysis(board.turn, self.best.score, (self.best,))

    async def weigh(self, board, wanted=None, depth=0, time=0):
        if board.turn == chess.WHITE:
            return (self.best,) if self.best.move == self.after.move else (self.best, self.after)
        assert {line.move for line in self.captures} <= set(wanted)
        return self.captures


def question(fen=TAKES, uci="f3e5", safe=False, qid="q", **more):
    board = chess.Board(fen)
    return Question(id=qid, fen=fen, color="white", uci=uci, san=board.san(chess.Move.from_uci(uci)), safe=safe,
                    game=more.pop("game", "0123456789ab"), ply=38, created="2026-12-01T09:00:00+00:00", **more)


def looked(q, *args, **more):
    return asyncio.run(examine(q, Engine(*args, **more)))


def test_the_longer_look_agrees_or_not():
    assert looked(question(), 0, "e1e2", -300, "f3e5 d6e5 e1e2").text.endswith("20...dxe5 takes it.")
    assert looked(question(), 0, "e1e2", -20, "f3e5 d6e5 e1e2") is None
    assert looked(question(uci="f3d4", safe=True), 0, "e1e2", -300, "f3d4 e5d4 e1e2") is None


def test_a_safe_move_and_what_happens_if_its_taken():
    q, line = question(SOUND, "f3e5", True), "f3e5 d8e8 e5f3"
    truth = looked(q, 20, line, 20, line, captures=[(cp(-600), "d6e5 d1d8 h7h5")])
    assert truth.safe and [m.uci() for m in truth.line] == ["f3e5", "d6e5", "d1d8"]
    assert truth.text == ("The engine finds nothing against 20.Nxe5. If 20...dxe5, the engine answers 21.Rxd8, and you win "
                          "the material back.")
    # Taking wins a piece after all, or is much better for them than it should be: not a question.
    assert looked(q, 20, line, 20, line, captures=[(cp(0), "d6e5 d1d2 h7h5")]) is None
    assert looked(q, 20, line, 20, line, captures=[(cp(150), "d6e5 d1d8 h7h5")]) is None


def test_mate_and_taking_back():
    fen = "6k1/5ppp/8/3p4/8/2N5/5PPP/3RR1K1 w - - 0 30"
    q = question(fen, "c3d5", True)
    truth = looked(q, 20, "c3d5 g7g6", 20, "c3d5 g7g6")
    assert truth.text == "The engine finds nothing against 30.Nxd5." and len(truth.line) == 1  # nothing can take it
    fen = "3r2k1/5ppp/8/3p4/8/2N5/5PPP/3RR1K1 w - - 0 30"
    truth = looked(question(fen, "c3d5", True), 20, "c3d5 g7g6", 20, "c3d5 g7g6",
                   captures=[(chess.engine.Mate(-1), "d8d5 e1e8")])
    assert truth.text.endswith("If 30...Rxd5, 31.Re8# is checkmate.") and len(truth.line) == 3
    truth = looked(question(fen, "c3d5", True), 20, "c3d5 g7g6", 20, "c3d5 g7g6", captures=[(cp(-300), "d8d5 d1d5 g7g6")])
    assert truth.text.endswith("If 30...Rxd5, you take back with 31.Rxd5.")


# --- Rounds and the schedule -------------------------------------------------------------------------------------


def fill(store, unsafe, safe):
    for n in range(unsafe + safe):
        kind = "u" if n < unsafe else "s"
        q = question(safe=kind == "s", qid=f"{kind}{n}", game=f"g{n % 4}", played_at=f"2026-12-{n % 4 + 1:02}")
        q.checked = True
        store._questions[q.id] = q


def test_a_round_is_about_half_of_each_in_no_order(store):
    fill(store, 20, 20)
    rounds = ["".join(i[0] for i in store.choose()) for _ in range(40)]
    assert {len(r) for r in rounds} == {ROUND} and {r.count("u") for r in rounds} == {4, 5, 6}
    assert len(set(rounds)) > 30
    assert len(set(store.choose())) == ROUND


@pytest.mark.parametrize("bad, good, size", [(MIN_EACH - 1, 50, 0), (3, 3, 6), (3, 50, 7), (50, 4, 9), (5, 5, 10)])
def test_fewer_make_a_shorter_round(store, bad, good, size):
    fill(store, bad, good)
    assert len(store.choose()) == size and store.summary()["enough"] == (size > 0)


def test_new_ones_first_and_wrong_ones_come_back(store):
    fill(store, 12, 12)
    first = store.choose()
    for qid in first:
        store.answer(qid, right=qid != first[0])
    assert not set(first) & set(store.choose())
    assert store.get(first[0]).due is not None and store.summary()["due"] == 0
    store.now[0] += timedelta(days=1)
    assert store.summary()["due"] == 1 and first[0] in store.choose()
    # Right as often as it takes, when it's due, and it's done with.
    for _ in range(LEARNED):
        assert store.is_due(store.get(first[0]))
        store.answer(first[0], right=True)
        assert not store.is_due(store.get(first[0]))
        store.now[0] += timedelta(days=10)
    assert store.get(first[0]).due is None


def test_right_before_its_due_changes_nothing(store):
    fill(store, 3, 3)
    due = store.answer("u0", right=False).due
    assert store.answer("u0", right=True).due == due and store.get("u0").streak == 0


def test_one_that_was_just_wrong_is_the_last_resort(store):
    fill(store, 4, 4)
    store.answer("u0", right=False)
    for n in (1, 2, 3):
        store.now[0] += timedelta(minutes=1)
        store.answer(f"u{n}", right=True)
    assert [q.id for q in store._in_turn(False)] == ["u1", "u2", "u3", "u0"]
    assert store.another(False, ["u1", "u2"]).id == "u3" and store.another(False, ["u0", "u1", "u2", "u3"]) is None


def test_the_tally_is_kept(store):
    fill(store, 3, 3)
    done = store.finish({"u0": False, "u1": True, "s3": True, "s4": False, "s5": True, "gone": True}, 61.5)
    assert (done.right, done.of, done.caught, done.unsafe, done.trusted, done.safe) == (3, 5, 1, 2, 2, 3)
    assert store.finish({"gone": True}) is None
    store.save()
    again = SafeStore(store.path)
    assert again.summary() == store.summary() and again.summary()["last"]["right"] == 3 and len(again.rounds()) == 1


def test_enough_in_stock(store):
    fill(store, STOCK, STOCK - 1)
    assert not store.stocked()
    fill(store, STOCK, STOCK)
    library = Library(game())
    assert store.stocked() and find(library, store) == 0 and library.read == []


def test_the_file_grows_and_can_be_damaged(store, tmp_path):
    fill(store, 1, 1)
    store.save()
    data = json.loads(store.path.read_text())
    assert data["version"] == 1
    data["questions"][0]["later"] = 1
    for name in ("streak", "due", "text", "line"):
        del data["questions"][0][name]
    store.path.write_text(json.dumps(data))
    assert SafeStore(store.path).get("u0").line == []
    store.path.write_text('{"questions": [{"id"')
    assert SafeStore(store.path).summary()["ready"] == 0 and list(tmp_path.glob("safe.json.damaged-*"))
