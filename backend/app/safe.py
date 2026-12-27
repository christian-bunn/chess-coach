"""Safe or not: moves from the student's own games, shown before they're played. Is this one sound, or does it lose
something?

Only clear cases are asked. An unsafe move cost a good share of the winning chances, and the engine's reply wins at
least two pawns' worth or gives checkmate; a safe one lost next to nothing and no material. Everything between (a small
inaccuracy, a pawn, a sacrifice that pays in some other way) is left out, because there "safe" would be an opinion.
The safe ones are those that look risky on the board, or the question would answer itself.

Games are gone over quickly in the background, so every question gets a longer look before it's asked, and one that the
longer look doesn't bear out is dropped. The questions, their schedule and the rounds are kept in progress/safe.json,
with the games that have been looked at.
"""

from __future__ import annotations

import logging
import random
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING, Any, Protocol

import chess

from .engine import Analysis, Line
from .facts import PIECE_NAMES, why_bad
from .grading import (
    EXCELLENT_MAX_LOSS, INACCURACY_MAX_LOSS, MATERIAL_HORIZON, PIECE_VALUES, MoveGrade, grade_move,
    material_balance, material_change, numbered_san, win_percent,
)
from .insights import UNDECIDED, _grade, _line, _why_lost, exchange_gain, motif
from .puzzles import INTERVALS, due_after, puzzle_id
from .storage import fill, iso, opened, write_json
from .why_not import _traded

if TYPE_CHECKING:
    from .background import GameLibrary

log = logging.getLogger(__name__)

# An unsafe move costs at least this much of the winning chances (a mistake or worse) and this much material (pawns), or
# allows checkmate in this many moves. A longer mate isn't something to see before moving.
COSTS = INACCURACY_MAX_LOSS
LEAST_LOSS = 2
MATE_AT_ONCE = 3
# A safe one costs less than this.
NEXT_TO_NOTHING = EXCELLENT_MAX_LOSS
# How many moves of a game, by either side, go by before anything is asked about it. For both sorts, or a position from
# the start of a game would give its answer away.
FIRST_MOVES = 8
# At most this many of each sort from one game.
PER_GAME = 3
# Games are left for later while there are this many of each sort that haven't been asked, and when one sort is scarce,
# no more than FULL of the other are kept.
STOCK, FULL = 30, 100
ROUND = 10
# A round needs at least this many of each sort: with fewer, the answers could be guessed.
MIN_EACH = 3
# How many of each sort a round takes from those that were answered wrong and are due, before new ones.
COMING_BACK = 2
# Right this many times after a wrong answer, when it was due, and it's done with.
LEARNED = 2
# The longer look before a question is asked: further than a game's review goes.
LONGER_DEPTH, LONGER_TIME = 22, 2.0
# If taking a piece turns out this much better for the opponent than their best reply was said to be, the engine isn't
# sure of itself.
DISAGREES = 5.0


class Engine(Protocol):
    """What's needed of engine.EngineService."""

    async def analyse(self, board: chess.Board) -> Analysis: ...
    async def weigh(
        self, board: chess.Board, moves: Sequence[chess.Move] | None = None, depth: int = ..., time: float = ...
    ) -> tuple[Line, ...]: ...


# --- Which moves are clear cases ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Truth:
    """What there is to say about a move once it's been answered."""

    safe: bool
    text: str
    line: tuple[chess.Move, ...]  # the move, and what shows it: the reply and what follows, as far as it matters


def _until(
    board: chess.Board, line: tuple[chess.Move, ...], change: int, side: chess.Color, least: int
) -> tuple[chess.Move, ...]:
    """The start of `line`, up to where `side` has gained `change` (lost it, if it's below 0) with no exchange still
    going on. At least `least` moves of it."""
    b, start = board.copy(stack=False), material_balance(board, side)
    for i, move in enumerate(line[:MATERIAL_HORIZON], start=1):
        b.push(move)
        so_far = material_balance(b, side) - start
        there = so_far <= change if change < 0 else so_far >= change
        if i >= least and there and not (i < len(line) and b.is_capture(line[i])):
            return line[:i]
    return line[:MATERIAL_HORIZON]


def unsafe(board: chess.Board, grade: MoveGrade) -> Truth | None:
    """What the graded move on `board` loses, if it's a clear case: the engine's reply wins material or mates, and the
    best move would have avoided it."""
    if grade.classification in ("forced", "book") or grade.win_loss < COSTS:
        return None
    mate = grade.allows_mate_in
    if mate is not None and mate > MATE_AT_ONCE:
        return None
    if mate is None and (grade.material_change > -LEAST_LOSS
                         or grade.best_material_change - grade.material_change < LEAST_LOSS):
        return None
    move = chess.Move.from_uci(grade.uci)
    after = board.copy(stack=False)
    after.push(move)
    reply = _line(after, grade.refutation)
    reason = why_bad(board, move, grade, reply)
    if reason is not None and reason.kind == "hung" and reason.piece != PIECE_NAMES[after.piece_type_at(move.to_square)]:
        reason = None  # what falls there came later, so it isn't the piece this move put there
    why = _why_lost(board, after, grade, reply, reason)
    if why is None:
        return None
    line = (move, *reply)
    if mate:
        return Truth(False, why.text, line[: 2 * mate])
    shown, text = _until(board, line, grade.material_change, board.turn, 2), why.text
    if why.kind == "allowed_tactic" and why.theme is None:
        # Said as it goes on the board: a knight for a pawn, which only adds up to two pawns.
        traded = _traded(board, shown, board.turn)
        if traded is None or not traded[0]:
            return None
        lost, won = traded
        text = (f"After {numbered_san(board, move)}, your opponent has {numbered_san(after, reply[0])}, and you lose {lost}"
                f"{f' for {won}' if won else ''}.")
    return Truth(False, text, shown)


def sound(board: chess.Board, grade: MoveGrade) -> bool:
    """Whether the engine has nothing against the graded move on `board`, in a game that was still open."""
    if grade.classification in ("forced", "book") or grade.delivers_mate or grade.allows_mate_in is not None:
        return False
    if grade.win_loss >= NEXT_TO_NOTHING or grade.material_change < 0:
        return False
    if not UNDECIDED[0] <= grade.win_before <= UNDECIDED[1]:  # nothing costs much in a decided game
        return False
    after = board.copy(stack=False)
    after.push(chess.Move.from_uci(grade.uci))
    return not after.is_game_over()


def _takeable(after: chess.Board, square: chess.Square) -> list[chess.Move]:
    return list(after.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))


def _hanging(after: chess.Board) -> list[chess.Square]:
    """Where the side that just moved has something that looks as if it could simply be won, counting only the captures
    on its own square."""
    pieces = chess.SquareSet(after.occupied_co[not after.turn] & ~after.kings)
    return [s for s in pieces if exchange_gain(after, s) >= 1]


def risk(board: chess.Board, move: chess.Move) -> int:
    """How risky a move looks, going by the board alone. 0 if there's nothing to wonder about. (That a queen could take
    a guarded pawn is nothing.)"""
    after = board.copy(stack=False)
    after.push(move)
    worth = PIECE_VALUES.get(after.piece_type_at(move.to_square), 0)  # a king can't be taken
    cheaply = any(PIECE_VALUES.get(after.piece_type_at(c.from_square), 100) <= worth for c in _takeable(after, move.to_square))
    return 2 * cheaply + 2 * bool(_hanging(after)) + board.is_capture(move)


# --- Finding them ------------------------------------------------------------------------------------------------


@dataclass
class Question:
    id: str
    fen: str  # the student is to move
    color: str  # the student's side, "white" or "black"
    uci: str  # the move they played
    san: str
    safe: bool
    game: str  # the library's id for the game it's from
    ply: int  # how many moves of the game had been played, by either side
    created: str  # ISO times, UTC
    before: str | None = None  # the opponent's move just before it (UCI)
    opponent: str | None = None
    played_at: str | None = None
    checked: bool = False  # it has had its longer look, and `text` and `line` are from that
    text: str = ""
    line: list[str] = field(default_factory=list)  # UCI, starting with the move itself
    asked: int = 0
    wrong: int = 0
    last_asked: str | None = None
    due: str | None = None  # when one that was answered wrong comes back; None for the others
    streak: int = 0  # right this many times in a row since, when it was due


def questions_in(game: dict[str, Any]) -> list[tuple[chess.Board, int, bool]]:
    """The clear cases among the student's moves in an analysed game: the position, how many moves had been played,
    and whether the move was safe. The costliest of the unsafe ones, and the riskiest-looking of the safe."""
    snapshot, side = game["snapshot"], game["color"]
    set_up = snapshot.get("fen")
    board = chess.Board(set_up) if set_up else chess.Board()
    bad: list[tuple[float, chess.Board, int]] = []
    good: list[tuple[float, chess.Board, int]] = []
    last = None
    for i, played in enumerate(snapshot["plies"]):
        move, data = chess.Move.from_uci(played["uci"]), played.get("grade")
        if data and data["color"] == side and (set_up or i >= FIRST_MOVES):
            grade = _grade(data)
            taking_back = last is not None and board.is_capture(move) and move.to_square == last.to_square
            if unsafe(board, grade):
                bad.append((grade.win_loss, board.copy(stack=False), i))
            elif not taking_back and sound(board, grade) and (looks := risk(board, move)):
                good.append((looks, board.copy(stack=False), i))
        board.push(move)
        last = move
    return [(b, i, safe) for found, safe in ((bad, False), (good, True))
            for _, b, i in sorted(found, key=lambda f: -f[0])[:PER_GAME]]


def find(library: GameLibrary, store: SafeStore, most: int | None = None) -> int:
    """Look through the analysed games that haven't been looked at, the latest first, and keep the questions in them. At
    most `most` games at a time. Returns how many were added. Coached games count too: a move is safe or it isn't,
    whoever helped."""
    added = read = 0
    for summary in library.list():
        if store.stocked() or most is not None and read >= most:
            break
        gid = summary["id"]
        if summary["status"] != "done" or store.has_seen(gid):
            continue
        read += 1
        game = library.get(gid)
        if game is None:  # its file is gone or damaged
            continue
        try:
            found = questions_in(game)
            added += store.look(game, found)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError, AssertionError):  # it won't read any better next time
            log.warning("Can't look for questions in game %s; leaving it out", gid)
            store.look(game, [])
    if read:
        store.save()
    return added


# --- The longer look ---------------------------------------------------------------------------------------------


async def examine(question: Question, engine: Engine) -> Truth | None:
    """What a longer look says about a question. None if it isn't the clear case it seemed."""
    board, move = chess.Board(question.fen), chess.Move.from_uci(question.uci)
    after = board.copy(stack=False)
    after.push(move)
    usual = await engine.analyse(board)
    if usual.best is None or after.is_game_over():
        return None
    # The move and the best one in the same search, so that they compare fairly.
    lines = await engine.weigh(board, [usual.best.move, move], depth=LONGER_DEPTH, time=LONGER_TIME)
    mine = next((line for line in lines if line.move == move), None)
    if mine is None:
        return None
    reply = mine.pv[1:]
    if not reply:  # the engine can stop short in its line
        best = (await engine.analyse(after)).best
        reply = best.pv if best else ()
    if not reply:
        return None
    before = Analysis(board.turn, lines[0].score, lines)
    grade = grade_move(board, move, before, Analysis(after.turn, -mine.score, (Line(-mine.score, reply),)))
    if not question.safe:
        return unsafe(board, grade)
    if not sound(board, grade):
        return None
    return await _nothing_against(board, move, grade, engine)


async def _nothing_against(board: chess.Board, move: chess.Move, grade: MoveGrade, engine: Engine) -> Truth | None:
    """What to say about a safe move, with what happens if the opponent takes what seems to be on offer. None if taking
    something does win material: then "safe" isn't the whole truth."""
    after = board.copy(stack=False)
    after.push(move)
    said = f"The engine finds nothing against {numbered_san(board, move)}."
    here = _takeable(after, move.to_square)
    captures = here + [c for s in _hanging(after) if s != move.to_square for c in _takeable(after, s)]
    if not captures:
        return Truth(True, said, (move,))
    lines = await engine.weigh(after, captures)
    for line in lines:
        mate = line.score.mate()
        if mate is not None and mate < 0:  # taking it gets them mated
            continue
        better = win_percent(line.score) - (100 - grade.win_after)
        if better > DISAGREES or material_change(board, (move, *line.pv), board.turn) < 0:
            return None
    # The piece that moved is the one to ask about; the best way of taking it, for the opponent.
    taking = next((line for line in lines if line.move in here), lines[0] if lines else None)
    if taking is None or len(taking.pv) < 2:
        return Truth(True, said, (move,))
    text, shown = _if_taken(board, move, taking)
    return Truth(True, f"{said} {text}", shown)


def _if_taken(board: chess.Board, move: chess.Move, taking: Line) -> tuple[str, tuple[chess.Move, ...]]:
    """What the engine's line does about a capture, and as much of it as shows that."""
    side, line = board.turn, (move, *taking.pv)
    b = board.copy(stack=False)
    b.push(move)
    start = material_balance(board, side)
    capture, answer = taking.pv[:2]
    taken = numbered_san(b, capture)
    b.push(capture)
    down = material_balance(b, side) < start
    reply = numbered_san(b, answer)
    mate = taking.score.mate()
    if mate is not None and mate < 0:
        shown = line[: 1 + 2 * -mate]
        if mate == -1:
            return f"If {taken}, {reply} is checkmate.", shown
        return f"If {taken}, you can force checkmate in {-mate}, starting with {reply}.", shown
    # Back to level, where the line gets there; three moves are always worth showing.
    shown = _until(board, line, 0, side, 3)
    if b.is_capture(answer) and answer.to_square == capture.to_square:
        return f"If {taken}, you take back with {reply}.", shown
    found = motif(b, taking.pv[1:])
    if found and not found.theme.startswith(("mate", "backRank")):
        return f"If {taken}, {reply} {found.text}.", _until(board, line, 0, side, 5)
    text = f"If {taken}, the engine answers {reply}"
    return text + (", and you win the material back." if down else "."), shown


# --- Keeping them ------------------------------------------------------------------------------------------------


@dataclass
class Round:
    at: str  # ISO, UTC: when it was finished
    right: int
    of: int
    caught: int  # unsafe moves the student caught, of this many
    unsafe: int
    trusted: int  # safe moves they trusted, of this many
    safe: int
    seconds: float | None = None


class SafeStore:
    """The questions, their schedule and the rounds, in one file. Looking for new ones happens in a thread, so it has a
    lock."""

    def __init__(self, path: Path, clock=lambda: datetime.now(UTC), rng: random.Random | None = None):
        self.path = path
        self.clock = clock
        self.rng = rng or random.Random()
        self._lock = RLock()
        self._questions, self._seen, self._rounds = opened(path, {}, lambda data: (
            {q["id"]: fill(Question, q) for q in data.get("questions", [])},
            dict.fromkeys(data.get("seen", [])),
            [fill(Round, r) for r in data.get("rounds", [])],
        ))

    def save(self) -> None:
        with self._lock:
            write_json(self.path, {
                "version": 1, "seen": list(self._seen), "rounds": [asdict(r) for r in self._rounds],
                "questions": [asdict(q) for q in self._questions.values()],
            })

    # ---- putting them in

    def has_seen(self, gid: str) -> bool:
        return gid in self._seen

    def _unasked(self, safe: bool) -> int:
        with self._lock:
            return sum(q.safe == safe and q.asked == 0 for q in self._questions.values())

    def stocked(self) -> bool:
        """Whether there's enough of both sorts for now."""
        return min(self._unasked(True), self._unasked(False)) >= STOCK

    def look(self, game: dict[str, Any], found: list[tuple[chess.Board, int, bool]]) -> int:
        """Note that a game has been looked at, and keep what questions_in() found. Returns how many are new: the same
        move in the same position is one question. (It's for find() to save.)"""
        added = 0
        with self._lock:
            self._seen[game["id"]] = None
            plies = game["snapshot"]["plies"] if found else []
            for board, ply, safe in found:
                uci = plies[ply]["uci"]
                qid = puzzle_id(f"{board.epd()} {uci}")
                if qid in self._questions or self._unasked(safe) >= FULL:
                    continue
                self._questions[qid] = Question(
                    id=qid, fen=board.fen(), color=game["color"], uci=uci, san=plies[ply]["san"], safe=safe,
                    game=game["id"], ply=ply, created=iso(self.clock()), before=plies[ply - 1]["uci"] if ply else None,
                    opponent=game["opponent"], played_at=game["played_at"],
                )
                added += 1
        return added

    def settle(self, qid: str, truth: Truth | None) -> None:
        """Keep what the longer look said, so that it isn't taken twice, or drop the question."""
        with self._lock:
            question = self._questions.get(qid)
            if question is None:
                return
            if truth is None or truth.safe != question.safe:
                del self._questions[qid]
            else:
                question.checked, question.text = True, truth.text
                question.line = [m.uci() for m in truth.line]
            self.save()

    # ---- choosing them

    def get(self, qid: str) -> Question | None:
        return self._questions.get(qid)

    def is_due(self, question: Question) -> bool:
        return question.due is not None and question.due <= iso(self.clock())

    def _in_turn(self, safe: bool, without: Iterable[str] = ()) -> list[Question]:
        """The questions of one sort, in the order to ask them: a few that were answered wrong and are due, then the
        ones not seen before (from the latest games, and a different game each time as far as possible), then the rest,
        the one asked longest ago first."""
        out = set(without)
        mine = [q for q in self._questions.values() if q.safe == safe and q.id not in out]
        due = sorted((q for q in mine if self.is_due(q)), key=lambda q: q.due)
        new = sorted((q for q in mine if q.asked == 0), key=lambda q: q.played_at or "", reverse=True)
        turn, seen = Counter(), []
        for q in new:  # the first of every game, then the second of every game, and so on
            seen.append((turn[q.game], q))
            turn[q.game] += 1
        new = [q for _, q in sorted(seen, key=lambda s: s[0])]
        # One that was answered wrong a moment ago is the last resort: it should come back when it's due.
        rest = sorted((q for q in mine if q.asked and not self.is_due(q)), key=lambda q: (q.due is not None, q.last_asked or ""))
        return due[:COMING_BACK] + new + due[COMING_BACK:] + rest

    def choose(self) -> list[str]:
        """The ids for a round, about half of each sort in no order that could be predicted. Nothing if there are too
        few to make one."""
        with self._lock:
            bad, good = self._in_turn(False), self._in_turn(True)
            fewest = min(len(bad), len(good))
            if fewest < MIN_EACH:
                return []
            size = min(ROUND, 2 * fewest + 1, len(bad) + len(good))
            half = size // 2
            # Not always the same split, or the last ones could be worked out from the others.
            caught = self.rng.choice([n for n in (half - 1, half, half + 1) if n <= len(bad) and size - n <= len(good)])
            chosen = [q.id for q in bad[:caught] + good[: size - caught]]
            self.rng.shuffle(chosen)
            return chosen

    def another(self, safe: bool, without: Iterable[str]) -> Question | None:
        """One to take the place of a question that was dropped."""
        with self._lock:
            return next(iter(self._in_turn(safe, without)), None)

    # ---- the student's answers

    def answer(self, qid: str, right: bool) -> Question | None:
        with self._lock:
            question = self._questions.get(qid)
            if question is None:
                return None
            due = self.is_due(question)
            question.asked += 1
            question.last_asked = iso(self.clock())
            if not right:
                question.wrong += 1
                question.streak, question.due = 0, due_after(self.clock(), INTERVALS[0])
            elif due:
                question.streak += 1
                question.due = None if question.streak >= LEARNED else due_after(self.clock(), INTERVALS[question.streak])
            self.save()
            return question

    def finish(self, answers: dict[str, bool], seconds: float | None = None) -> Round | None:
        """Keep the tally of a finished round: what was answered (True for "safe") to which question."""
        with self._lock:
            asked = [(self._questions[qid].safe, said) for qid, said in answers.items() if qid in self._questions]
            if not asked:
                return None
            done = Round(
                at=iso(self.clock()), right=sum(safe == said for safe, said in asked), of=len(asked),
                caught=sum(not safe and not said for safe, said in asked), unsafe=sum(not safe for safe, _ in asked),
                trusted=sum(safe and said for safe, said in asked), safe=sum(safe for safe, _ in asked), seconds=seconds,
            )
            self._rounds.append(done)
            self.save()
            return done

    def rounds(self) -> list[Round]:
        """Every finished round, oldest first."""
        return list(self._rounds)

    def summary(self) -> dict[str, Any]:
        """For a card, and for the daily plan: `ready`, how many moves are waiting to be asked (new, or answered wrong
        and due again), `due`, how many of those are coming back, `enough`, whether there are enough of both sorts for a
        round, `rounds`, how many have been finished, and `last`, the latest of them."""
        with self._lock:
            sorts = Counter(q.safe for q in self._questions.values())
            due = sum(self.is_due(q) for q in self._questions.values())
            return {
                "ready": due + self._unasked(True) + self._unasked(False), "due": due,
                "enough": min(sorts[True], sorts[False]) >= MIN_EACH, "rounds": len(self._rounds),
                "last": asdict(self._rounds[-1]) if self._rounds else None,
            }
