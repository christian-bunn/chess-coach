"""Endgame drills and checkmate patterns: the content, the judging, and spaced review.

An endgame drill (data/endgames/drills.json) is one skill, such as mating with a rook or holding a draw a pawn
down, with several starting positions so the answer can't be learned by heart. The student plays it out against
Stockfish. After every move the position is judged from the engine's analysis: still on track, goal reached, or
let slip, which is said at once so the move can be taken back. A checkmate pattern (data/endgames/mates.json) is
an example with its mating line and, where the tactics puzzles have none for it, practice positions.

Everything that judges is a plain function of the board and the engine's Analysis of it. The board must have been
set up from the starting position and had the moves played on it, since its move stack is the record of the run.

Results are kept in progress/endgames.json, scheduled like the puzzles: a clean run brings a drill back later than
last time, anything else brings it back the next day, and an extra run before it's due only counts against it.
tools/check_endgames.py checks the content with the engine.
"""

from __future__ import annotations

import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Literal

import chess
import chess.engine

from .engine import Analysis
from .grading import MATERIAL_HORIZON, PIECE_VALUES, material_change, numbered_san, san_line
from .puzzles import INTERVALS, MASTERED_STREAK, due_after
from .storage import fill, iso, opened, write_json

DATA = Path(__file__).resolve().parents[1] / "data" / "endgames"

# Centipawns that separate a won ending from a drawn one. Stockfish shows the drawn positions here within about
# +-130 even when it can't see the draw outright, and the won ones well above this.
WIN_LINE = 200
# A score this near the line needs a longer look before anyone is told that they've let something slip.
CLOSE = 60
# A pawn has "queened safely" once the engine shows at least this much for its owner (or a forced mate).
DECISIVE = 500
# How many of the opponent's replies are worth analysing to find the one that tests a draw best.
MAX_CANDIDATES = 8
# How many past starting positions to remember, so that a drill doesn't repeat them.
RECENT = 6

Outcome = Literal["win", "draw", "loss"]


# --- Content -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Drill:
    id: str
    group: str
    title: str
    side: str  # the side the student plays, "white" or "black"; the student is always to move first
    goal: str  # "win" or "draw"
    finish: str  # when it's done: "mate", "convert" (a pawn safely queened, or a bare king) or "hold" (a draw)
    idea: str  # what it's about, in a short paragraph
    steps: tuple[str, ...]
    positions: tuple[str, ...]  # FENs
    turns: str  # how a position may be turned to make new ones: "sideways", or "any" if there are no pawns
    budget: int  # to win: the most moves the student may take; to draw: how many to hold out for
    stretch: bool = False  # harder than the rest, so it isn't suggested until they've all been tried

    @property
    def color(self) -> chess.Color:
        return self.side == "white"


@dataclass(frozen=True)
class Start:
    """One starting position of a drill: one of its positions, perhaps turned round."""

    id: str  # "2" or "2:h"
    fen: str


@dataclass(frozen=True)
class MatePosition:
    fen: str
    moves: tuple[str, ...]  # UCI, the student's move first
    goal: str  # "mate": the line ends in checkmate; "stop": the move stops the opponent's mate
    note: str  # what the position shows

    @property
    def mate_in(self) -> int:
        return (len(self.moves) + 1) // 2


@dataclass(frozen=True)
class MatePattern:
    id: str
    name: str
    spot: str  # how to recognise it
    example: MatePosition
    tag: str | None  # the tactics puzzles' theme for it
    practice: tuple[MatePosition, ...]  # our own positions, for patterns without a tag


def _mate_position(data: Mapping) -> MatePosition:
    return MatePosition(data["fen"], tuple(data["moves"].split()), data.get("goal", "mate"), data["note"])


@cache
def load_drills() -> tuple[Drill, ...]:
    """Every endgame drill, easiest group first."""
    data = json.loads((DATA / "drills.json").read_text(encoding="utf-8"))
    return tuple(
        Drill(**{**d, "group": group["name"], "steps": tuple(d["steps"]), "positions": tuple(d["positions"])})
        for group in data["groups"]
        for d in group["drills"]
    )


@cache
def load_mates() -> tuple[MatePattern, ...]:
    """Every checkmate pattern, easiest first."""
    data = json.loads((DATA / "mates.json").read_text(encoding="utf-8"))
    return tuple(
        MatePattern(
            p["id"], p["name"], p["spot"], _mate_position(p["example"]), p["tag"],
            tuple(_mate_position(x) for x in p.get("practice", ())),
        )
        for p in data["patterns"]
    )


def exercises(pattern: MatePattern) -> tuple[MatePosition, ...]:
    """What the student solves for a pattern: its example, then its practice positions. A pattern that has a puzzle
    tag gets its practice there, so here it's only the example again with the colours swapped."""
    if pattern.practice:
        return (pattern.example, *pattern.practice)
    swapped = "".join(str(9 - int(c)) if c.isdigit() else c for c in " ".join(pattern.example.moves)).split()
    side = "White" if pattern.example.fen.split()[1] == "b" else "Black"
    return (
        pattern.example,
        MatePosition(chess.Board(pattern.example.fen).mirror().fen(), tuple(swapped), "mate",
                     f"The same mate, this time with {side}."),
    )


def get_drill(drill_id: str) -> Drill | None:
    return next((d for d in load_drills() if d.id == drill_id), None)


def get_mate(pattern_id: str) -> MatePattern | None:
    return next((p for p in load_mates() if p.id == pattern_id), None)


# Every way of turning the board that leaves the game the same. With pawns on, only left and right can swap.
_TURNS = {
    "": lambda bb: bb,
    "h": chess.flip_horizontal,
    "v": chess.flip_vertical,
    "d": chess.flip_diagonal,
    "a": chess.flip_anti_diagonal,
    "r": lambda bb: chess.flip_horizontal(chess.flip_vertical(bb)),
    "dh": lambda bb: chess.flip_horizontal(chess.flip_diagonal(bb)),
    "dv": lambda bb: chess.flip_vertical(chess.flip_diagonal(bb)),
}
_ALLOWED = {"none": ("",), "sideways": ("", "h"), "any": tuple(_TURNS)}


def starts(drill: Drill) -> tuple[Start, ...]:
    """Every starting position of the drill, turned round in each way that keeps it the same problem."""
    found: dict[str, Start] = {}
    for i, fen in enumerate(drill.positions):
        for name in _ALLOWED[drill.turns]:
            turned = chess.Board(fen).transform(_TURNS[name]).fen()
            found.setdefault(turned, Start(f"{i}:{name}" if name else str(i), turned))
    return tuple(found.values())


def get_start(drill: Drill, start_id: str) -> Start | None:
    return next((s for s in starts(drill) if s.id == start_id), None)


def pick_start(drill: Drill, recent: Sequence[str] = (), rng: random.Random | None = None) -> Start:
    """A starting position the student hasn't just had. `recent` is the ids of the last ones, newest last."""
    used = [r.split(":")[0] for r in recent]
    # Leave at least two positions to choose from (if there are that many), so there's no order to learn either.
    skip = set(used[-max(1, len(drill.positions) - 2):]) if len(drill.positions) > 1 and used else set()
    choices = [s for s in starts(drill) if s.id.split(":")[0] not in skip]
    return (rng or random).choice(choices or starts(drill))


# --- Judging a drill ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    """How a drill stands after a move.

    status: "on_track", "reached" (the goal: the run is over), "slipped" (the win or draw has gone: offer to take
    the move back) or "out_of_moves" (still winning, but the budget is used up: it can be played on, but not passed).

    reason: reached by "mate", "converted", "stalemate", "bare" (the opponent can't win with what's left),
    "repetition", "fifty" or "held"; slipped by "stalemate", "bare", "repetition", "fifty", "mated" or "engine"
    (the engine's evaluation), or "already" if it had gone before this move. "" otherwise.
    """

    status: str
    reason: str
    message: str
    now: Outcome  # how the game stands for the student, with best play
    moves_made: int
    moves_left: int
    reply: str | None = None  # SAN of the engine's answer, when that's what shows the slip
    line: tuple[str, ...] = ()  # SAN, starting with the reply
    better: str | None = None  # SAN of a move that would have kept the goal, if `before` was given


def score_for(analysis: Analysis, side: chess.Color) -> chess.engine.Score:
    return analysis.score if analysis.turn == side else -analysis.score


def _drawn_by_rule(board: chess.Board) -> str | None:
    if board.is_stalemate():
        return "stalemate"
    if board.is_insufficient_material():
        return "bare"
    if board.is_repetition(3):
        return "repetition"
    if board.is_fifty_moves():
        return "fifty"
    return None


def outcome(board: chess.Board, analysis: Analysis, side: chess.Color) -> Outcome:
    """How the game ends for `side` with best play: by the rules if they settle it, else by the engine."""
    if board.is_checkmate():
        return "loss" if board.turn == side else "win"
    if _drawn_by_rule(board):
        return "draw"
    score = score_for(analysis, side)
    if score >= chess.engine.Cp(WIN_LINE):
        return "win"
    return "loss" if score <= chess.engine.Cp(-WIN_LINE) else "draw"


def close_call(analysis: Analysis) -> bool:
    """Whether the score is too near the line between a win and a draw to go by without looking further."""
    score = analysis.score.score()
    return score is not None and abs(abs(score) - WIN_LINE) < CLOSE and analysis.best is not None


def _heavy(board: chess.Board, side: chess.Color) -> int:
    return len(board.pieces(chess.QUEEN, side)) + len(board.pieces(chess.ROOK, side))


def _bare_king_beaten(board: chess.Board, side: chess.Color) -> bool:
    """Whether the opponent has only a king, and `side` has a queen or rook that it can't just take."""
    if board.occupied_co[not side] != board.kings & board.occupied_co[not side] or not _heavy(board, side):
        return False
    if board.turn == side:
        return True
    return not any(board.is_capture(m) and _heavy(board, side) == 1
                   and board.piece_type_at(m.to_square) in (chess.QUEEN, chess.ROOK) for m in board.legal_moves)


def converted(board: chess.Board, analysis: Analysis, side: chess.Color) -> bool:
    """Whether the win is now a matter of a basic mate: only a king is left to beat, or a pawn has queened (or
    become a rook) and the engine shows it's safe and decisive."""
    if _bare_king_beaten(board, side):
        return True
    promoted = _heavy(board, side) > _heavy(board.root(), side)
    return (
        promoted
        and not board.pieces(chess.QUEEN, not side)
        and score_for(analysis, side) >= chess.engine.Cp(DECISIVE)
    )


def moves_made(board: chess.Board, side: chess.Color) -> int:
    """How many moves `side` has played since the starting position."""
    plies = len(board.move_stack)
    return (plies + 1) // 2 if board.root().turn == side else plies // 2


def _count(n: int) -> str:
    return f"{n} move" if n == 1 else f"{n} moves"


_REACHED = {
    "stalemate": "Stalemate: you have no legal move and you're not in check, so it's a draw. Just what you wanted.",
    "bare": "They haven't enough left to give checkmate, so it's a draw. Well held.",
    "repetition": "The same position has come up three times, so it's a draw. Well held.",
    "fifty": "Fifty moves each without a capture or a pawn move is a draw. Well held.",
}
_SLIPPED = {
    "stalemate": "That's stalemate: their king isn't in check but has no legal move, so it's a draw. "
    "Before a quiet move, check that they'll have a move to play.",
    "bare": "You haven't enough left to give checkmate now, so it's a draw.",
    "repetition": "The same position has come up three times, so it's a draw. Look for a move that makes progress.",
    "fifty": "Fifty moves each without a capture or a pawn move is a draw.",
}


def _last_move(board: chess.Board) -> str:
    earlier = board.copy()
    move = earlier.pop()
    return numbered_san(earlier, move)


def _slip_message(drill: Drill, board: chess.Board, analysis: Analysis, now: Outcome) -> str:
    """What went wrong with the student's last move, from the engine's answer to it."""
    played = _last_move(board)
    best = analysis.best
    if best is None:
        return f"{played} lets it slip."
    reply = numbered_san(board, best.move)
    mate = analysis.score.mate()
    if mate is not None and mate > 0:
        return f"{played} loses: {reply} is checkmate." if mate == 1 else (
            f"{played} loses: after {reply} it's mate in {mate}."
        )
    taken = board.piece_type_at(best.move.to_square) if board.is_capture(best.move) else None
    lost = _piece_lost(board, best.pv, drill.color)
    if taken:
        then = f"your {chess.piece_name(taken)} is gone, and "
    else:
        then = f"you lose your {chess.piece_name(lost)}, and " if lost else ""
    if now == "loss":
        return f"{played} loses: after {reply} {then}they're winning."
    return f"{played} lets the win slip: after {reply} {then}it's a draw{'' if then else ' with best play'}."


def _piece_lost(board: chess.Board, line: Sequence[chess.Move], side: chess.Color) -> chess.PieceType | None:
    """The piece (not a pawn) `side` is going to lose along the engine's line, if it comes out behind."""
    if material_change(board, tuple(line), side) > -PIECE_VALUES[chess.KNIGHT]:
        return None
    b = board.copy(stack=False)
    taken = []
    for move in line[:MATERIAL_HORIZON]:
        if b.turn != side and b.is_capture(move) and not b.is_en_passant(move):
            taken.append(b.piece_type_at(move.to_square))
        b.push(move)
    piece = max(taken, default=chess.PAWN)
    return piece if piece != chess.PAWN else None


def judge(drill: Drill, board: chess.Board, analysis: Analysis, before: Analysis | None = None) -> Verdict:
    """How the drill stands on `board`, just after either side's move. `analysis` is of `board`. `before`, the
    analysis from just before the student's move, is only used to name a better move and to tell a new slip from
    an old one."""
    side = drill.color
    made = moves_made(board, side)
    now = outcome(board, analysis, side)
    wants_win = drill.goal == "win"

    def verdict(status: str, reason: str = "", message: str = "", **more) -> Verdict:
        return Verdict(status, reason, message, now, made, max(0, drill.budget - made), **more)

    if board.is_checkmate() and now == "win":
        return verdict("reached", "mate", f"Checkmate, in {_count(made)}.")
    rule = _drawn_by_rule(board)
    if rule and not wants_win:
        text = _REACHED[rule]
        if rule == "stalemate" and board.turn != side:
            text = "Stalemate: they have no legal move and aren't in check, so it's a draw. That'll do."
        return verdict("reached", rule, text)

    if now == "loss" or (wants_win and now == "draw"):
        return _slipped(drill, board, analysis, before, verdict, rule, now)

    if wants_win:
        if drill.finish == "convert" and converted(board, analysis, side):
            queened = _heavy(board, side) > _heavy(board.root(), side)
            text = "Your pawn has made it, and nothing can stop you now. That's a win." if queened else (
                "Only their king is left, and you have plenty to mate it with. That's a win."
            )
            return verdict("reached", "converted", text)
        if made > drill.budget or made == drill.budget and board.turn != side:
            return verdict("out_of_moves", "", _over_budget(drill))
        return verdict("on_track")

    if board.has_insufficient_material(not side):
        return verdict("reached", "bare", _REACHED["bare"])
    if made >= drill.budget:
        return verdict("reached", "held", f"You've held for {_count(made)} and it's still a draw. That's the skill.")
    return verdict("on_track")


def _over_budget(drill: Drill) -> str:
    return (
        f"That's {_count(drill.budget)}, all you get for this one. You're still winning, so finish it off if you "
        "like, then try for a quicker win."
    )


def _slipped(drill, board, analysis, before, verdict, rule, now) -> Verdict:
    side = drill.color
    better = None
    if board.turn != side and before is not None and board.move_stack:
        earlier = board.copy()
        earlier.pop()
        was = outcome(earlier, before, side)
        if was == "loss" or (drill.goal == "win" and was == "draw"):
            goal = "win" if drill.goal == "win" else "draw"
            return verdict("slipped", rule or "already", _SLIPPED.get(rule) or (
                f"The {goal} had already gone. Go back to where it slipped, or start again."
            ))
        if before.best is not None:
            better = earlier.san(before.best.move)
    if board.is_checkmate():
        return verdict("slipped", "mated", "That's checkmate, and it's your king.", better=better)
    if rule:
        theirs = rule != "stalemate" or board.turn != side
        text = _SLIPPED[rule] if theirs else "That's stalemate: you have no legal move, so it's a draw."
        return verdict("slipped", rule, text, better=better)
    if board.turn == side:  # the engine only sees it now, a move further on
        last = f"After {_last_move(board)} it's" if board.move_stack else "It's"
        shown = {"draw": "a draw", "loss": "lost"}[now]
        return verdict("slipped", "engine", f"{last} {shown} with best play. Take your last move back and look again.")
    line = san_line(board, analysis.best.pv) if analysis.best else []
    return verdict(
        "slipped", "engine", _slip_message(drill, board, analysis, now),
        reply=line[0] if line else None, line=tuple(line), better=better,
    )


# --- The opponent's reply ----------------------------------------------------------------------------------------
# With a win to defend against, the engine's best move is the toughest. But in a drawn position every move is 0.00
# to it, and it may just shuffle. So in the drawing drills it plays the move that's easiest to go wrong against.


def reply_candidates(drill: Drill, board: chess.Board, analysis: Analysis) -> list[chess.Move]:
    """The opponent's replies to analyse (the positions after them) before choose_reply. Empty when there's
    nothing to choose, because the engine's best move is the one to play."""
    if drill.goal == "win" or outcome(board, analysis, drill.color) != "draw":
        return []
    ranked = [line.move for line in analysis.lines]
    rest = [m for m in board.legal_moves if m not in ranked]
    # Checks and pawn moves ask the most questions, then the king coming closer.
    king = board.king(drill.color)
    rest.sort(key=lambda m: (
        not board.gives_check(m),
        board.piece_type_at(m.from_square) != chess.PAWN,
        chess.square_distance(m.to_square, king),
        m.uci(),
    ))
    return (ranked + rest)[:MAX_CANDIDATES]


def choose_reply(
    drill: Drill, board: chess.Board, analysis: Analysis, after: Mapping[chess.Move, Analysis] | None = None
) -> chess.Move:
    """The opponent's move. `after` has the analysis of the position after each of reply_candidates."""
    if analysis.best is None:
        raise ValueError("The game is over")
    if not after:
        return analysis.best.move
    order = list(after)

    def appeal(move: chess.Move) -> tuple:
        b = board.copy()
        b.push(move)
        answers = after[move]
        if outcome(b, answers, drill.color) != "draw":
            return (0, 0, 0, 0)  # throws the game away
        if _drawn_by_rule(b):
            return (2, 0, 0, 0)  # ends it, which is still better than leaving something to be taken
        best = answers.best
        gives_away = best is not None and b.is_capture(best.move) and not b.is_check()
        losing = sum(line.score <= chess.engine.Cp(-WIN_LINE) for line in answers.lines[1:])
        only_one = len(answers.lines) > 1 and losing == len(answers.lines) - 1
        return (1 if gives_away else 3, not b.is_repetition(2), 2 * only_one + (losing > 0), -order.index(move))

    chosen = max(order, key=appeal)
    return chosen if appeal(chosen)[0] else analysis.best.move


# --- Judging a checkmate pattern ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class MateVerdict:
    """status: "solved", "on_track" (right so far; the reply to play is `reply`) or "wrong"."""

    status: str
    reply: str | None = None  # UCI


def judge_mate(position: MatePosition, board: chess.Board, analysis: Analysis | None = None) -> MateVerdict:
    """The student has just moved on `board`, which was set up from position.fen and had the moves played on it.
    The written line is right without asking the engine; any other move needs `analysis` of `board`, and is just
    as right if it mates as quickly (or, for "stop", if it doesn't lose)."""
    played = tuple(m.uci() for m in board.move_stack)
    if board.is_checkmate():
        return MateVerdict("solved")
    on_line = played == position.moves[:len(played)]
    if position.goal == "stop":
        if on_line:
            return MateVerdict("solved")
        safe = analysis is not None and outcome(board, analysis, not board.turn) != "loss"
        return MateVerdict("solved" if safe else "wrong")
    if on_line and len(played) < len(position.moves):
        return MateVerdict("on_track", position.moves[len(played)])
    left = position.mate_in - (len(played) + 1) // 2
    mate = analysis.score.mate() if analysis is not None else None
    if left > 0 and mate is not None and -left <= mate < 0:
        return MateVerdict("on_track", analysis.best.move.uci())
    return MateVerdict("wrong")


# --- Results and review ------------------------------------------------------------------------------------------


@dataclass
class Result:
    """The student's record with one drill or checkmate pattern."""

    attempts: int = 0
    wins: int = 0  # reached the goal, with or without taking moves back
    clean: int = 0  # reached it first time: no slips, take-backs or hints
    streak: int = 0  # clean runs in a row, counting only those made when it was due
    due: str = ""  # ISO, UTC
    last_seen: str = ""
    recent: list[str] = field(default_factory=list)  # ids of the last starting positions, newest last
    best_moves: int | None = None  # the fewest moves a clean win has taken; None until there's one that was counted


@dataclass(frozen=True)
class Suggestion:
    kind: str  # "endgame" or "mate", as in the activity log
    id: str
    title: str
    why: str
    due: bool  # a review that's due, not something new


class EndgameStore:
    """Results for both kinds, in one file. `kind` is "endgame" or "mate" throughout."""

    def __init__(self, path: Path, clock=lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        self._results: dict[str, dict[str, Result]] = opened(path, {}, lambda data: {
            kind: {i: fill(Result, r) for i, r in data.get(kind, {}).items()} for kind in ("endgame", "mate")
        })

    def get(self, kind: str, item_id: str) -> Result:
        return self._results[kind].get(item_id) or Result()

    def record(self, kind: str, item_id: str, passed: bool, clean: bool, start: str | None = None,
               moves: int | None = None) -> Result:
        """A finished run. `clean` is a pass without a slip, take-back or hint. `start` is the starting position.
        `moves` is how many it took, where fewer is better. Only a clean run's count is kept: with moves taken back
        or hints, it says little."""
        now = self.clock()
        r = self._results[kind].setdefault(item_id, Result())
        clean = clean and passed
        was_due = not r.due or r.due <= iso(now)
        r.attempts += 1
        r.wins += passed
        r.clean += clean
        r.last_seen = iso(now)
        if clean and moves is not None:
            r.best_moves = min(moves, r.best_moves or moves)
        if start is not None:
            r.recent = [*r.recent, start][-RECENT:]
        if not clean:
            r.streak = 0
            r.due = due_after(now, INTERVALS[0])
        elif was_due:
            r.streak += 1
            r.due = due_after(now, INTERVALS[min(r.streak, len(INTERVALS) - 1)])
        write_json(self.path, {
            "version": 1, **{k: {i: asdict(x) for i, x in rs.items()} for k, rs in self._results.items()}
        })
        return r

    def results(self, kind: str) -> dict[str, Result]:
        return dict(self._results[kind])

    def summary(self) -> dict[str, dict[str, int]]:
        """For each kind: how many there are, how many have been tried, have been done (reached the goal at least
        once), are due, and are mastered."""
        now = iso(self.clock())
        totals = {"endgame": len(load_drills()), "mate": len(load_mates())}
        return {
            kind: {
                "total": totals[kind],
                "tried": len(rs),
                "done": sum(r.wins > 0 for r in rs.values()),
                "due": sum(r.due <= now for r in rs.values()),
                "mastered": sum(r.streak >= MASTERED_STREAK for r in rs.values()),
            }
            for kind, rs in self._results.items()
        }

    def next(self) -> Suggestion | None:
        return next_up(self._results["endgame"], self._results["mate"], self.clock())

    def next_of(self, kind: str) -> Suggestion | None:
        """The same for one kind only, for its own page."""
        return next_up(self._results["endgame"], self._results["mate"], self.clock(), kinds=(kind,))


def next_up(
    endgames: Mapping[str, Result], mates: Mapping[str, Result], now: datetime,
    kinds: Sequence[str] = ("endgame", "mate"),
) -> Suggestion | None:
    """The endgame drill or checkmate pattern to do next: the review that's been due longest, else the next new one
    in order. New ones come from whichever of the two the student is less far through, so they keep pace. None when
    everything has been tried and nothing is due."""
    drills = {d.id: d for d in load_drills()}
    patterns = {p.id: p for p in load_mates()}
    due = [
        (r.due, kind, item_id)
        for kind, results, known in (("endgame", endgames, drills), ("mate", mates, patterns))
        for item_id, r in results.items()
        if kind in kinds and item_id in known and r.due <= iso(now)
    ]
    if due:
        _, kind, item_id = min(due)
        r = (endgames if kind == "endgame" else mates)[item_id]
        why = "Due for review: it was clean last time, so check that it's stuck." if r.streak else (
            "It got away last time. Have another go."
        )
        title = drills[item_id].title if kind == "endgame" else patterns[item_id].name
        return Suggestion(kind, item_id, title, why, True)

    new_drills = sorted((d for d in drills.values() if d.id not in endgames), key=lambda d: d.stretch)
    new_mates = [p for p in patterns.values() if p.id not in mates]
    drills_done = 1 - len(new_drills) / len(drills)
    mates_done = 1 - len(new_mates) / len(patterns)
    if "endgame" not in kinds:
        new_drills = []
    if "mate" not in kinds:
        new_mates = []
    if new_drills and (not new_mates or drills_done <= mates_done):
        d = new_drills[0]
        goal = "win it" if d.goal == "win" else "hold the draw"
        return Suggestion("endgame", d.id, d.title, f"Next in {d.group}: learn to {goal}, then play it out.", False)
    if new_mates:
        p = new_mates[0]
        return Suggestion("mate", p.id, p.name, "A checkmate pattern you haven't tried yet.", False)
    return None
