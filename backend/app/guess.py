"""Guess the move: going through a game from the library, guessing one side's moves before seeing them.

A guess is weighed against the move played in the game, both in one search so that the two compare fairly. How far
apart two moves have to be before one is called worse, and the words for why, are why_not.py's own. Nothing is said
about the engine's own first choice: it hasn't been looked for.

The best score for each game and side is kept in progress/guess.json.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any, Literal

import chess
import chess.engine

from . import openings, why_not
from .engine import Line
from .grading import MISSED_MATE_MAX, numbered_san, win_percent
from .solution import _side
from .storage import fill, iso, opened, write_json
from .tactics import mate_reason
from .why_not import DEPTH, EVEN, NOTHING, TIME, WON, Engine, _against, _drawn, _now, _played, _stands, _whole

Verdict = Literal["same", "better", "equal", "little", "clear"]

# What each guess is worth.
POINTS: dict[Verdict, int] = {"same": 3, "better": 3, "equal": 2, "little": 1, "clear": 0}
MOST = max(POINTS.values())
# Stopped before this many guesses, a game isn't kept: it says too little.
HANDFUL = 5


# --- What there is to guess --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Round:
    """A game from the library, ready to be gone through."""

    fen: str | None  # where it starts, if not from the normal starting position
    moves: list[str]  # UCI, both sides'
    asked: dict[str, list[int]]  # for each side, which of the moves (0 = the first) are guessed


def ready(game: dict[str, Any]) -> Round:
    """`game` (GameLibrary.get) with the moves to guess picked out: a side's own, after the ones at the start that are
    in the opening book, and leaving out those where there was only one legal move. ValueError if a move can't be
    played."""
    snapshot = game.get("snapshot") or {}
    fen, moves = snapshot.get("fen") or None, list(game["moves"])
    plies = snapshot.get("plies") or []
    board = chess.Board(fen) if fen else chess.Board()
    asked: dict[str, list[int]] = {"white": [], "black": []}
    book = True
    for i, uci in enumerate(moves):
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"{uci} can't be played at move {i + 1}")
        book = book and openings.book_move(board, move) and _liked(plies[i] if i < len(plies) else {})
        if not book and board.legal_moves.count() > 1:
            asked["white" if board.turn else "black"].append(i)
        board.push(move)
    return Round(fen, moves, asked)


def _liked(ply: dict[str, Any]) -> bool:
    """Whether a move on a named line counts as book, as it does in the review: the lines have bad moves in them too.
    One that hasn't been graded yet gets the benefit of the doubt."""
    grade = ply.get("grade")
    return not grade or grade.get("classification") in openings.BOOK_GRADES | {"book"}


# --- Judging a guess ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    verdict: Verdict
    points: int
    title: str
    text: tuple[str, ...]  # why, a sentence or two each
    guess: str  # "17.Qh5"
    played: str  # the game's move, the same way
    reply: str | None = None  # UCI: the answer that shows what's wrong with the guess, if that's what does


def _mating(line: Line) -> int | None:
    """In how many moves `line` gives checkmate, if it does."""
    mate = line.score.mate()
    return mate if mate is not None and mate > 0 else None


def _mated(line: Line) -> bool:
    mate = line.score.mate()
    return mate is not None and mate <= 0


def _gives_away(better: Line, worse: Line) -> bool:
    """Whether playing `worse` instead of `better` costs enough to say so. A long checkmate that's let go for a move
    that wins just as surely doesn't, as in the grades."""
    if _mating(worse) or (_mated(better) and _mated(worse)):
        return False
    quick = (_mating(better) or MISSED_MATE_MAX + 1) <= MISSED_MATE_MAX
    return quick or _mated(worse) or win_percent(better.score) - win_percent(worse.score) >= EVEN


def judge(guess: Line, played: Line) -> Verdict:
    """How `guess` compares with the move played, both weighed in the same search."""
    if guess.move == played.move:
        return "same"
    if guess.score >= played.score:
        return "better" if _gives_away(guess, played) else "equal"
    if not _gives_away(played, guess):
        return "equal"
    # Still winning, or losing already, it can only be so bad.
    return "clear" if why_not.judge(played, guess) == "clear" else "little"


def _in(moves: int) -> str:
    return "at once" if moves == 1 else f"in {moves} moves"


def _beside(side: str, better: str, high: float, worse: str, low: float) -> str:
    """Where two moves leave things, the better one's label and winning chances first."""
    if _stands(high) != _stands(low):
        return f"After {better} {_now(side, high)}. After {worse} {_now(side, low)}."
    if _stands(high) == "level":
        return f"The game is about level after either, but {worse} gives a little away."
    if low > 50:
        return f"{side} is {_stands(low)} after either, but by less after {worse}."
    return f"{side} is {_stands(low)} after either, and more so after {worse}."


async def _weighed(board: chess.Board, guess: chess.Move, played: chess.Move, engine: Engine) -> tuple[Line, Line]:
    lines = {line.move: line for line in await engine.weigh(board, [guess, played], depth=DEPTH, time=TIME)}
    if guess not in lines or played not in lines:
        raise RuntimeError(f"Engine returned nothing for {guess.uci()} or {played.uci()} in {board.fen()}")
    return await _whole(board, lines[guess], engine), await _whole(board, lines[played], engine)


async def compare(board: chess.Board, guess: chess.Move, played: chess.Move, engine: Engine) -> Answer:
    """What there is to say about `guess`, where `played` is what the game went on with. Both must be legal."""
    mine, theirs, side = numbered_san(board, guess), numbered_san(board, played), _side(board.turn)

    def answer(verdict: Verdict, title: str, *text: str, reply: str | None = None) -> Answer:
        return Answer(verdict, POINTS[verdict], title, tuple(t for t in text if t), mine, theirs, reply)

    if guess == played:
        return answer("same", "That's the game's move")
    ends, ended = _played(board, [guess]), _played(board, [played]).is_checkmate()
    if ends.is_checkmate():
        if ended:
            return answer("equal", "That's checkmate too", f"{mine} and the game's {theirs} are both checkmate.")
        return answer("better", "Better than the game's move", f"{mine} is checkmate. {mate_reason(ends)}")

    a, b = await _weighed(board, guess, played, engine)
    verdict, win, had = judge(a, b), win_percent(a.score), win_percent(b.score)
    if verdict == "equal":
        if (one := _mating(a)) and (other := _mating(b)):
            game = "is checkmate" if ended else f"does {_in(other)}"
            return answer(verdict, "That wins too", f"{mine} forces checkmate {_in(one)}. The game's {theirs} {game}.")
        if _mated(a) and _mated(b):
            return answer(verdict, "It's lost either way", f"{side} is checkmated by force after either move.")
        near = "nothing" if abs(win - had) < NOTHING else "very little"
        stands = f"{'Either way' if _stands(win) == _stands(had) else f'After {mine}'}, {_now(side, win)}."
        return answer(verdict, "As good as the game's move", f"There's {near} between {mine} and the game's {theirs}.",
                      _drawn(ends) or stands)

    if verdict == "better":
        wins = f"{mine} forces checkmate {_in(mate)}." if (mate := _mating(a)) else ""
        # What's wrong with the game's move, unless it was winning all the same.
        why = [point.text for point in await _against(board, b, side, engine)] if had < WON else []
        stands = f"{side} is still winning after {theirs}, but it lets that go." if wins and had >= WON else \
            "" if wins or _mated(b) else _beside(side, mine, win, theirs, had)
        return answer(verdict, "Better than the game's move", wins, *why, stands)

    mate = _mating(b)
    wins = "" if not mate else f"The game's {theirs} is checkmate." if ended else \
        f"The game's {theirs} forces checkmate {_in(mate)}."
    if wins and win >= WON:
        return answer(verdict, "That still wins, but it lets a checkmate go", wins)
    why = [point.text for point in await _against(board, a, side, engine)]
    title = "Clearly worse than the game's move" if verdict == "clear" else \
        "That still wins, but by less" if win >= WON else \
        "That makes a lost position worse" if _stands(had) == "losing" else "A little worse than the game's move"
    stands = wins or ("" if _mated(a) else _beside(side, theirs, had, mine, win))
    # A move that ends the game has no answer to show.
    reply = a.pv[1].uci() if why and len(a.pv) > 1 and not _drawn(ends) else None
    return answer(verdict, title, *why, stands, reply=reply)


# --- Keeping the scores ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Result:
    """How the guesses of one time through a game went."""

    same: int = 0
    better: int = 0
    equal: int = 0
    little: int = 0
    clear: int = 0
    finished: bool = True  # to the end of the game, and not stopped early

    @property
    def guesses(self) -> int:
        return sum(getattr(self, verdict) for verdict in POINTS)

    @property
    def score(self) -> int:
        return sum(points * getattr(self, verdict) for verdict, points in POINTS.items())

    @property
    def most(self) -> int:
        return MOST * self.guesses


@dataclass
class Best:
    """The best time through a game, guessing one side's moves. (A game stopped early has fewer points to its name, so
    the most points are the best.)"""

    game: str
    side: str
    score: int
    of: int  # the most those guesses could have scored
    same: int
    better: int
    equal: int
    little: int
    clear: int
    finished: bool
    at: str  # ISO, UTC
    times: int = 1  # how often this side of the game has been gone through


def verdicts(result: Result) -> dict[str, Any]:
    return {f.name: getattr(result, f.name) for f in fields(result)}


class GuessStore:
    """The best scores, in one file, and how the last game went."""

    def __init__(self, path: Path, clock=lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        self._lock = RLock()
        self._best, self._last = opened(path, {}, lambda data: (
            {(b.game, b.side): b for b in (fill(Best, kept) for kept in data.get("best", []))},
            dict(data["last"]) if data.get("last") else None,
        ))

    def _save(self) -> None:
        write_json(self.path, {"version": 1, "last": self._last, "best": [asdict(b) for b in self._best.values()]})

    def best(self, game: str, side: str) -> Best | None:
        return self._best.get((game, side))

    def all(self) -> list[Best]:
        with self._lock:
            return list(self._best.values())

    def record(self, game: str, side: str, result: Result) -> bool:
        """Keep how a game went. Returns whether it beats the best before it (the first time through does)."""
        with self._lock:
            now, before = iso(self.clock()), self.best(game, side)
            self._last = {"game": game, "side": side, "score": result.score, "of": result.most,
                          "finished": result.finished, "at": now}
            beats = before is None or (result.score, result.finished) > (before.score, before.finished)
            times = before.times + 1 if before else 1
            if beats:
                self._best[game, side] = Best(game, side, result.score, result.most, at=now, times=times, **verdicts(result))
            else:
                before.times = times
            self._save()
            return beats

    def summary(self) -> dict[str, Any]:
        """For a card: `games` gone through (one done from both sides is one game), and the `last` of them: {game, side,
        score, of, finished, at}, or None."""
        with self._lock:
            return {"games": len({game for game, _ in self._best}), "last": self._last}


def counted(judged: Sequence[Verdict], finished: bool = True) -> Result:
    """The guesses of one time through, counted up."""
    return Result(**{verdict: judged.count(verdict) for verdict in POINTS}, finished=finished)
