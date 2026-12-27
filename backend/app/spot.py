"""Is there a tactic: positions that may hold a tactic or may not, since a real game doesn't say which.

Both sorts come from the tactics trainer's puzzles. One with a tactic is a puzzle as it's always shown, after the
opponent's mistake. A quiet one is another puzzle a move earlier, before the mistake, seen from the side that went on to
make it: a position from a real game that somebody got wrong. It's only used once the engine has found nothing there: its
best moves are about as good as each other, and none of them wins anything.

The student mustn't be able to tell the sorts apart by the look of them. So the same rules are used for choosing both:
nobody in check, and material level. (Without that second rule counting the pieces would give nearly every one away: in
a puzzle the side to move is behind or level, and a move earlier the side to move is ahead or level.)

The round being played and the tallies of the finished ones are in progress/spot.json. The tactics trainer's own record is
only read: nothing here changes a rating, or when a puzzle comes back.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import chess
import chess.engine

from .endgames import _piece_lost
from .engine import Analysis, Line
from .grading import (
    GOOD_MAX_LOSS, LINE_LENGTH, PIECE_VALUES, Eval, material_balance, material_change, numbered_san, san_line, win_percent,
)
from .storage import iso, opened, write_json
from .tactics import LONGEST, SPREAD, Puzzle, TacticsStore, settled

ROUND = 10
# How many of them hold a tactic. Not always half, or the last few could be worked out by counting.
TACTICS = (4, 5, 5, 6)
# Both sorts are aimed this far under the student's tactics rating: deciding is the hard part.
EASIER = 100
FEWEST_MOVES = 5  # legal moves, so that there's something to choose from
NEAREST = (400, 4000)  # how many puzzles near the level to choose from, and how many if none of those will do

# Nothing there: the third best move is within this much of the best (in winning chances, 0-100), so there are at least
# three moves that would count as sound.
SAME = GOOD_MAX_LOSS
# And neither side is winning already, where a pawn more or less hardly shows in the chances.
UNDECIDED = (30.0, 70.0)
# None of those moves is ahead in material at a quiet moment in this many half-moves.
AHEAD = 10
# An analysis that didn't get this far (a busy computer) can't say that there's nothing there.
DEEP_ENOUGH = 14
# A quick look comes first, since it turns most of them down in a fraction of the time. It's less strict: it's less sure.
QUICK_DEPTH = 10
QUICK_TIME = 0.3
QUICK_SAME = 8.0
QUICK_UNDECIDED = (25.0, 75.0)
# Quiet positions kept ready for the next round, and how far from the level one may be.
SPARE = 8
NEAR = 250
# A move that seems to cost a little too much, by less than this, is compared with the best one again, side by side.
CLOSE = 3.0


class Engines(Protocol):
    """What's needed of EngineService."""

    async def analyse(self, board: chess.Board) -> Analysis: ...
    async def look(self, board: chess.Board, depth: int, moves: Sequence[chess.Move] | None = None,
                   time: float = ...) -> tuple[Line, ...]: ...


# --- Positions ---------------------------------------------------------------------------------------------------


def position(puzzle: Puzzle, quiet: bool) -> chess.Board:
    """The board as the student sees it: with the puzzle's tactic there, or a move earlier. The count towards the
    fifty-move draw is left out, since it would say whether a pawn or a capture was just played."""
    board = chess.Board(puzzle.fen) if quiet else puzzle.board().copy(stack=False)
    board.halfmove_clock = 0
    return board


def fits(puzzle: Puzzle, quiet: bool) -> bool:
    """Whether it will do, as far as the board shows. One with a tactic also has to end in checkmate or with something
    won, so that there's no arguing about whether it was one."""
    board = position(puzzle, quiet)
    return (
        not board.is_check() and material_balance(board, board.turn) == 0 and board.legal_moves.count() >= FEWEST_MOVES
        and (quiet or settled(puzzle))
    )


def _wins(board: chess.Board, line: Sequence[chess.Move]) -> bool:
    """Whether the side to move is ahead of where it began at any moment of the line when no exchange is going on."""
    b, side = board.copy(stack=False), board.turn
    start = material_balance(b, side)
    for i, move in enumerate(line[:AHEAD]):
        b.push(move)
        if (i + 1 >= len(line) or not b.is_capture(line[i + 1])) and material_balance(b, side) > start:
            return True
    return False


def _nothing_in(board: chess.Board, lines: Sequence[Line], same: float, undecided: tuple[float, float]) -> bool:
    if len(lines) < 3 or any(line.score.is_mate() for line in lines[:3]):
        return False
    chances = [win_percent(line.score) for line in lines[:3]]
    return (
        undecided[0] <= chances[0] <= undecided[1] and chances[0] - chances[2] < same
        and not any(_wins(board, line.pv) for line in lines[:3])
    )


class Unsure(Exception):
    """The engine didn't get far enough to say."""


async def nothing_there(puzzle: Puzzle, engines: Engines) -> tuple[Line, ...] | None:
    """The engine's best moves in the position before the puzzle's mistake, if there's nothing special in it. None if
    there is, or if the mistake looks like one of the best moves: the puzzle and the engine don't agree about it then."""
    board = position(puzzle, quiet=True)
    if not _nothing_in(board, await engines.look(board, QUICK_DEPTH, time=QUICK_TIME), QUICK_SAME, QUICK_UNDECIDED):
        return None
    found = await engines.analyse(board)
    if found.depth is None or found.depth < DEEP_ENOUGH:
        raise Unsure
    lines = found.lines[:3]
    if not _nothing_in(board, lines, SAME, UNDECIDED) or any(line.move.uci() == puzzle.moves[0] for line in lines):
        return None
    return lines


# --- A sound move ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sound:
    ok: bool
    text: str
    reply: str | None = None  # after a move that isn't, the engine's answer (UCI)


async def sound(board: chess.Board, move: chess.Move, engines: Engines) -> Sound:
    """Whether `move` gives nothing away in a quiet position: it costs less than SAME of the winning chances."""
    after = board.copy()
    after.push(move)
    before, then = await engines.analyse(board), await engines.analyse(after)
    best, listed = before.best, before.line_for(move)
    was, now = win_percent(before.score), win_percent(listed.score if listed else -then.score)
    if SAME <= was - now < SAME + CLOSE and best is not None and best.move != move:
        # The two numbers come from different searches, so a small difference may be nothing.
        lines = {line.move: line for line in await engines.look(board, QUICK_DEPTH + 6, [best.move, move], time=1.5)}
        if best.move in lines and move in lines:
            was, now = win_percent(lines[best.move].score), win_percent(lines[move].score)
    if was - now < SAME:
        return Sound(True, "There was nothing special here, and your move is about as good as the engine's best.")
    return _costs(board, after, move, then, was, now)


def _costs(board: chess.Board, after: chess.Board, move: chess.Move, then: Analysis, was: float, now: float) -> Sound:
    drop = f"Your winning chances go from {was:.0f}% to {now:.0f}%."
    if then.best is None:
        return Sound(False, f"{numbered_san(board, move)} ends the game. {drop}")
    line, side = then.best.pv, board.turn
    answer, mate = numbered_san(after, line[0]), then.score.mate()
    if mate is not None and mate > 0:
        text = f"{answer.rstrip('#')} is checkmate." if mate == 1 else f"After {answer} they can force checkmate in {mate}."
        return Sound(False, text, line[0].uci())
    # Only what the move really costs: a piece that's taken back after taking one isn't lost.
    cost = material_change(board, (move, *line), side)
    lost = _piece_lost(after, line, side) if cost <= -PIECE_VALUES[chess.KNIGHT] else None
    text = f"After {answer} you lose your {chess.piece_name(lost)}." if lost else f"The engine's answer is {answer}."
    return Sound(False, f"{text} {drop}", line[0].uci())


def real_game(puzzle: Puzzle, played: str | None = None) -> str:
    """What was played from a quiet position in the game it's from. `played`: the student's own move (UCI)."""
    board = chess.Board(puzzle.fen)
    mistake = chess.Move.from_uci(puzzle.moves[0])
    who, san = "White" if board.turn else "Black", numbered_san(board, mistake)
    board.push(mistake)
    answer = numbered_san(board, chess.Move.from_uci(puzzle.moves[1]))
    if played == puzzle.moves[0]:
        return f"{who} played the same move in the real game. It allowed {answer}."
    return f"In the real game {who} played {san}, which allowed {answer}."


# --- The record --------------------------------------------------------------------------------------------------


def keep(board: chess.Board, lines: Sequence[Line]) -> list[dict[str, Any]]:
    """The engine's lines as they're stored: White's centipawns, and the moves."""
    return [
        {"cp": chess.engine.PovScore(line.score, board.turn).white().score(),
         "moves": [m.uci() for m in line.pv[:LINE_LENGTH]]}
        for line in lines
    ]


def show(board: chess.Board, lines: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stored lines as the page draws them."""
    shown = []
    for line in lines:
        moves = tuple(chess.Move.from_uci(uci) for uci in line["moves"])
        sans = san_line(board, moves)
        shown.append({
            "uci": line["moves"][0], "san": sans[0], "eval": vars(Eval.from_white_score(chess.engine.Cp(line["cp"]))),
            "pv": sans, "moves": line["moves"],
        })
    return shown


def tally(round_: dict[str, Any]) -> dict[str, int]:
    """right: positions got right. tactics: how many held one; spotted: of those, how many the student said held one;
    found: and played the right move in. false_alarms: quiet ones they said held one."""
    pairs = list(zip(round_["positions"], round_["results"], strict=False))
    tactics = [r for p, r in pairs if not p["quiet"]]
    return {
        "right": sum(r["right"] for _, r in pairs), "of": len(pairs), "tactics": len(tactics),
        "spotted": sum(r["said"] for r in tactics), "found": sum(r["right"] for r in tactics),
        "false_alarms": sum(r["said"] for p, r in pairs if p["quiet"]),
    }


class SpotStore:
    """The round being played (or the last one), the tallies of the finished ones, and what's been used."""

    def __init__(self, path: Path, tactics: Callable[[], TacticsStore], clock=lambda: datetime.now(UTC),
                 rng: random.Random | None = None):
        self.path, self._tactics, self.clock, self.rng = path, tactics, clock, rng or random.Random()
        empty: dict[str, Any] = {
            "version": 1,
            # {"id", "at", "positions": [{"puzzle", "quiet", "lines"}], "said": the answer to the one on the board, if
            # its move is still to come, "results": [{"said", "right", "move", "reply", "text"}], "seconds", "done"}
            "round": None,
            "rounds": [],  # {"at", "seconds", and what tally() gives}, oldest first
            "seen": [],  # every puzzle used, as either sort
            "quiet": {},  # checked, with nothing there, and not used yet: puzzle: the engine's lines
            "not_quiet": [],  # checked, and there was something
        }

        def whole(stored: dict[str, Any]) -> dict[str, Any]:
            data = {**empty, **stored}
            for key, value in empty.items():
                if value is not None and not isinstance(data[key], type(value)):
                    raise ValueError(f"{key!r} isn't what it should be")
            if not all(isinstance(r, dict) and {"at", "right", "of"} <= r.keys() for r in data["rounds"]):
                raise ValueError("a round isn't what it should be")
            data["seen"], data["not_quiet"] = dict.fromkeys(data["seen"]), dict.fromkeys(data["not_quiet"])
            return data

        self.data = opened(path, {}, whole)
        if not self._usable(self.data["round"]):  # only that round is lost, not the ones before it
            self.data["round"] = None

    def save(self) -> None:
        write_json(self.path, {**self.data, "seen": list(self.data["seen"]), "not_quiet": list(self.data["not_quiet"])})

    def puzzle(self, pid: str) -> Puzzle | None:
        return self._tactics().puzzles.get(pid)

    def _usable(self, round_: Any) -> bool:
        try:
            return (
                isinstance(round_["id"], str) and isinstance(round_["done"], bool) and round_["said"] in (None, True, False)
                and round_["seconds"] >= 0
                and all(self.puzzle(p["puzzle"]) and isinstance(p["quiet"], bool) and isinstance(p["lines"], list)
                        for p in round_["positions"])
                and all({"said", "right", "move", "reply", "text"} <= r.keys() for r in round_["results"])
                and round_["done"] == (len(round_["results"]) >= len(round_["positions"]))
            )
        except (TypeError, KeyError, AttributeError):
            return False

    # Choosing

    def level(self) -> float:
        """The rating to look for a puzzle near: drawn the same way for both sorts."""
        return self.rng.gauss(self._tactics().rating - EASIER, SPREAD)

    def _used(self) -> set[str]:
        """Puzzles to leave alone: used here, or known to the student from the tactics trainer, or waiting there."""
        kept = self._tactics()
        daily = kept.daily()
        return {*self.data["seen"], *kept.data["seen"], *kept.data["current"].values(), *([daily.id] if daily else [])}

    def candidates(self, quiet: bool, level: float, taken: Sequence[str] = ()) -> Iterator[Puzzle]:
        """Puzzles near the level, in no order, that will do as far as the board shows."""
        skip = {*self._used(), *taken}
        if quiet:
            skip |= {*self.data["not_quiet"], *self.data["quiet"]}
        most = next((n for below, n in LONGEST if level < below), 99)
        for count in NEAREST:
            pool = self._tactics().puzzles.near(level, count, skip=skip, most_answers=most)
            self.rng.shuffle(pool)
            for puzzle in pool:
                skip.add(puzzle.id)
                if fits(puzzle, quiet):
                    yield puzzle

    def spare(self, level: float, taken: Sequence[str] = ()) -> str | None:
        """A quiet position that's been checked already, if there's one near the level."""
        used = {*self._used(), *taken}
        ready = [p for pid in self.data["quiet"] if pid not in used and (p := self.puzzle(pid))]
        nearest = min(ready, key=lambda p: abs(p.rating - level), default=None)
        return nearest.id if nearest and abs(nearest.rating - level) <= NEAR else None

    def spares(self) -> int:
        """How many there are for the next round."""
        used, level = self._used(), self._tactics().rating - EASIER
        return sum(pid not in used and p is not None and abs(p.rating - level) <= NEAR
                   for pid in self.data["quiet"] for p in [self.puzzle(pid)])

    def checked(self, puzzle: Puzzle, lines: Sequence[Line] | None) -> None:
        """Note what nothing_there() said, so that it isn't asked twice."""
        if lines is None:
            self.data["not_quiet"][puzzle.id] = None
        else:
            self.data["quiet"][puzzle.id] = keep(position(puzzle, quiet=True), lines)
        self.save()

    def begin(self, quiet: Sequence[str], tactics: Sequence[str]) -> dict[str, Any]:
        """A new round with these puzzles, in an order nobody could guess."""
        positions = [{"puzzle": pid, "quiet": True, "lines": self.data["quiet"].pop(pid)} for pid in quiet]
        positions += [{"puzzle": pid, "quiet": False, "lines": []} for pid in tactics]
        self.rng.shuffle(positions)
        self.data["seen"].update(dict.fromkeys(p["puzzle"] for p in positions))
        self.data["round"] = {
            "id": f"{int(self.clock().timestamp() * 1000):x}", "at": iso(self.clock()), "positions": positions,
            "said": None, "results": [], "seconds": 0.0, "done": False,
        }
        self.save()
        return self.data["round"]

    # Playing

    @property
    def round(self) -> dict[str, Any] | None:
        """The round being played, or the last one if that's finished."""
        return self.data["round"]

    @property
    def going(self) -> bool:
        return self.round is not None and not self.round["done"]

    def say(self, something: bool, seconds: float) -> None:
        """The answer to the position on the board, which has a move to come."""
        self.round["said"] = something
        self.round["seconds"] += seconds
        self.save()

    def answer(self, said: bool, right: bool, seconds: float, move: str | None = None, reply: str | None = None,
               text: str = "") -> bool:
        """How the position on the board went. Returns whether that finishes the round, which keeps its tally."""
        now = self.round
        now["results"].append({"said": said, "right": right, "move": move, "reply": reply, "text": text})
        now["said"] = None
        now["seconds"] += seconds
        now["done"] = len(now["results"]) == len(now["positions"])
        if now["done"]:
            self.data["rounds"].append({"at": iso(self.clock()), "seconds": round(now["seconds"], 1), **tally(now)})
        self.save()
        return now["done"]

    def history(self) -> list[dict[str, Any]]:
        """The finished rounds, oldest first: {"at", "seconds", "right", "of", "tactics", "spotted", "found",
        "false_alarms"}."""
        return list(self.data["rounds"])

    def summary(self) -> dict[str, Any]:
        """For a card: rounds done, the last one, and how many positions of a round in progress are answered (None
        when there isn't one)."""
        rounds = self.data["rounds"]
        return {
            "rounds": len(rounds), "last": rounds[-1] if rounds else None,
            "answered": len(self.round["results"]) if self.going else None, "of": ROUND,
        }
