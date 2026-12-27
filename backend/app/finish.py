"""Finish it off: positions from the student's own games that they were winning and didn't win, played out until they do.

Each game that got away gives one drill: the last position, with the student to move, that was still won. They play it
out against a bot, and after every move the engine (never the bot) says how things stand: still winning, let slip,
drawn, or won. What counts as won and as let slip are insights.py's own lines, WON and NOT_WON.

A drill is converted by checkmate or, where the win was still small, by making it overwhelming and keeping it so for
several moves in a row. One that was overwhelming to begin with (a queen up, say) would pass that by shuffling about,
and it was the finishing that went wrong, so there only checkmate counts.

Drills come back on the mistake puzzles' schedule. They're kept in progress/finish.json, with the games that have been
looked at, so a drill the student has removed isn't found again.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING, Any

import chess
import chess.engine

from .bots import BOTS
from .endgames import _drawn_by_rule, _piece_lost, moves_made, score_for
from .engine import Analysis
from .grading import PIECE_VALUES, material_change, numbered_san, win_percent
from .insights import NOT_WON, UNDECIDED, WON, chances
from .puzzles import INTERVALS, MASTERED_STREAK, due_after, puzzle_id
from .storage import fill, iso, opened, write_json

if TYPE_CHECKING:
    from .background import GameLibrary

log = logging.getLogger(__name__)

# Winning chances from which a win is overwhelming (about eight pawns up, or a forced mate), and how many of the
# student's own moves in a row have to leave it there.
OVERWHELMING = 95.0
HOLD = 5
# Already decided at the start: checkmate is all that's left to do. Well below OVERWHELMING, so that the others have to
# add something to what they began with.
DECIDED = UNDECIDED[1]
# The most moves the student may take.
BUDGET = 40
# Chances this near NOT_WON need a longer look before anyone is told that they've let something slip.
CLOSE = 5.0
# New drills stop coming while this many haven't been tried yet, so importing 200 games doesn't bury the student.
UNTRIED = 10


# --- Finding them ------------------------------------------------------------------------------------------------


@dataclass
class Drill:
    id: str
    fen: str  # the student is to move
    color: str  # the student's side, "white" or "black"
    goal: str  # what converts it: "mate", or "hold" (an overwhelming lead, kept for HOLD moves; mate counts as well)
    game: str  # the library's id for the game it's from
    ply: int  # how many moves of the game had been played, by either side
    opponent: str | None
    bot: str | None  # the opponent's id, if it was one of the bots
    outcome: str  # how the game ended: "draw" or "loss"
    played_at: str | None
    played_san: str | None  # the student's next move in the game; None if there wasn't one (their time ran out, say)
    created: str  # ISO times, UTC
    due: str
    streak: int = 0  # converted at the first try this many times in a row, counting only those when it was due
    reviews: int = 0  # tries
    wins: int = 0  # tries that converted it, with or without help
    lapses: int = 0  # tries that didn't go cleanly, and further games that got away from the same position


def _mate_in_one(board: chess.Board) -> bool:
    for move in board.legal_moves:
        board.push(move)
        mate = board.is_checkmate()
        board.pop()
        if mate:
            return True
    return False


def got_away(game: dict[str, Any]) -> tuple[chess.Board, int, float] | None:
    """The last position of an analysed game, with the student to move, that was still won, if they didn't go on to
    win: the board, how many moves had been played, and the winning chances. After it, it was never won again on
    their move, or the game ended while it still was.

    A position with checkmate in one is passed over for an earlier one: there's nothing to play out, and a missed mate
    is a puzzle already."""
    if game["outcome"] not in ("draw", "loss"):
        return None
    snapshot, side = game["snapshot"], game["color"] == "white"
    evals, c = snapshot.get("evals") or [], chances(snapshot)
    board = chess.Board(snapshot["fen"]) if snapshot.get("fen") else chess.Board()
    plies, found = snapshot["plies"], None
    for i in range(len(plies) + 1):
        # A position nobody evaluated has only the chances before it to go by, so it can't be told.
        known = i < len(evals) and evals[i]
        if known and board.turn == side and c[i] >= WON and not board.is_game_over() and not _mate_in_one(board):
            found = (board.copy(stack=False), i, c[i])
        if i < len(plies):
            board.push_uci(plies[i]["uci"])
    return found


def find(library: GameLibrary, store: DrillStore, most: int | None = None) -> int:
    """Look through the analysed games that haven't been looked at, the latest first, and keep what got away. At most
    `most` games at a time. Returns how many drills were added. Games are left for later while UNTRIED drills haven't
    been tried.

    Coached games count too. Hints and take-backs make a coached game's result say little about the student's
    strength, which is why results and ratings leave them out; but a won position that still wasn't won, even with
    help, is exactly what there is to practise."""
    added = read = 0
    for summary in library.list():
        if store.untried() >= UNTRIED or most is not None and read >= most:
            break
        gid = summary["id"]
        if summary["status"] != "done" or summary["outcome"] not in ("draw", "loss") or store.has_seen(gid):
            continue
        read += 1
        game = library.get(gid)
        if game is None:  # its file is gone or damaged
            continue
        try:
            found = got_away(game)
            added += store.look(game, found)
        except (KeyError, IndexError, TypeError, ValueError, AssertionError):  # it won't read any better next time
            log.warning("Can't look for a drill in game %s; leaving it out", gid)
            store.look(game, None)
    if read:
        store.save()
    return added


class DrillStore:
    """The drills and their schedule, in one file. Looking for new ones happens in a thread, so it has a lock."""

    def __init__(self, path: Path, clock=lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        self._lock = RLock()
        self._drills, self._seen = opened(path, {}, lambda data: (
            {d["id"]: fill(Drill, d) for d in data.get("drills", [])}, dict.fromkeys(data.get("seen", []))
        ))

    def save(self) -> None:
        with self._lock:
            write_json(self.path, {
                "version": 1, "seen": list(self._seen), "drills": [asdict(d) for d in self._drills.values()]
            })

    def _due_in(self, streak: int) -> str:
        return due_after(self.clock(), INTERVALS[min(streak, len(INTERVALS) - 1)])

    def has_seen(self, gid: str) -> bool:
        return gid in self._seen

    def look(self, game: dict[str, Any], found: tuple[chess.Board, int, float] | None) -> bool:
        """Note that a game has been looked at, and keep what got_away() found in it. Returns whether that's a new
        drill: the same position from another game is the same drill, and letting it slip again starts it over. (It's
        for find() to save, once it has been through them all.)"""
        with self._lock:
            self._seen[game["id"]] = None
            return found is not None and self._keep(game, *found)

    def _keep(self, game: dict[str, Any], board: chess.Board, ply: int, chance: float) -> bool:
        did, plies, played_at = puzzle_id(board.epd()), game["snapshot"]["plies"], game["played_at"]
        came_from = {
            "game": game["id"], "ply": ply, "opponent": game["opponent"], "outcome": game["outcome"],
            "bot": next((b.id for b in BOTS if game["source"] == "app" and b.name == game["opponent"]), None),
            "played_at": played_at, "played_san": plies[ply]["san"] if ply < len(plies) else None,
        }
        if (known := self._drills.get(did)) is not None:
            # An older game, brought in since, says nothing about how the student does now.
            if (played_at or "") > known.created:
                known.streak, known.due = 0, self._due_in(0)
                known.lapses += 1
                for name, value in came_from.items():
                    setattr(known, name, value)
            return False
        # The count towards the fifty-move draw starts afresh: with what was left of it, there might be no time to win.
        start = board.copy(stack=False)
        start.halfmove_clock = 0
        # Due the day after the game, so one played just now waits and one from last month is ready.
        played = datetime.fromisoformat(played_at) if played_at else self.clock()
        self._drills[did] = Drill(
            id=did, fen=start.fen(), color=game["color"], goal="mate" if chance >= DECIDED else "hold",
            created=iso(self.clock()), due=due_after(min(played, self.clock()), INTERVALS[0]), **came_from,
        )
        return True

    def get(self, did: str) -> Drill | None:
        return self._drills.get(did)

    def all(self) -> list[Drill]:
        """Every drill, the soonest due (or longest overdue) first."""
        with self._lock:
            return sorted(self._drills.values(), key=lambda d: d.due)

    def untried(self) -> int:
        return sum(d.reviews == 0 for d in self._drills.values())

    def is_due(self, drill: Drill) -> bool:
        return drill.due <= iso(self.clock())

    def record(self, did: str, converted: bool, clean: bool) -> Drill | None:
        """A finished try. `clean` is a conversion without a slip, a take-back or a hint: it moves the drill further
        out, and anything else brings it back tomorrow. A clean one before it's due is only practice."""
        with self._lock:
            drill = self._drills.get(did)
            if drill is None:
                return None
            drill.reviews += 1
            drill.wins += converted
            if not (converted and clean):
                drill.streak = 0
                drill.lapses += 1
                drill.due = self._due_in(0)
            elif self.is_due(drill):
                drill.streak += 1
                drill.due = self._due_in(drill.streak)
            self.save()
            return drill

    def remove(self, did: str) -> bool:
        with self._lock:
            if self._drills.pop(did, None) is None:
                return False
            self.save()
            return True

    def summary(self) -> dict[str, Any]:
        drills = self.all()
        waiting = [d.due for d in drills if not self.is_due(d)]
        return {
            "total": len(drills), "due": len(drills) - len(waiting),
            "mastered": sum(d.streak >= MASTERED_STREAK for d in drills),
            "next_due": min(waiting, default=None),
        }


# --- Judging a try -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    """How a try stands after a move.

    status: "on_track", "reached" (converted: the try is over), "slipped" (it isn't won any more: offer to take the
    move back), "drawn" or "lost" (the game is over: the try has failed), or "out_of_moves" (the budget is used up: it
    can be played on, but it has failed).

    reason: reached by "mate" or "held"; slipped by "engine", or "already" if it had gone before this move; drawn by
    "stalemate", "bare", "repetition" or "fifty". "" otherwise.
    """

    status: str
    reason: str
    message: str
    chance: int  # the student's winning chances, 0-100
    held: int  # how many of their moves in a row, up to the last, have left an overwhelming win
    moves_made: int
    reply: str | None = None  # SAN of the engine's answer, when that's what shows the slip
    better: str | None = None  # SAN of a move that would have kept the win


_DRAWN = {
    "stalemate": "That's stalemate: they have no legal move and aren't in check, so it's a draw. "
    "Before a quiet move, check that they'll have a move to play.",
    "bare": "There isn't enough left on the board to give checkmate, so it's a draw.",
    "repetition": "The same position has come up three times, so it's a draw. When you're winning, look for a move "
    "that makes progress.",
    "fifty": "Fifty moves each without a capture or a pawn move is a draw.",
}


def chance(analysis: Analysis, side: chess.Color) -> float:
    """`side`'s winning chances, 0-100."""
    return win_percent(score_for(analysis, side))


def close_call(analysis: Analysis, side: chess.Color) -> bool:
    """Whether it's too near the line between won and let slip to go by without looking further."""
    return analysis.best is not None and abs(chance(analysis, side) - NOT_WON) < CLOSE


def judge(goal: str, board: chess.Board, analysis: Analysis, held: int = 0, before: Analysis | None = None) -> Verdict:
    """How the try stands on `board`, just after either side's move. The board must have been set up from the drill's
    position and had the moves played on it. `analysis` is of `board`, and `held` as in Verdict. `before`, the analysis
    from just before it, goes with a move of the student's."""
    side = board.root().turn
    made, now = moves_made(board, side), chance(analysis, side)

    def verdict(status: str, reason: str = "", message: str = "", **more) -> Verdict:
        return Verdict(status, reason, message, round(now), held, made, **more)

    if board.is_checkmate():
        if board.turn == side:
            return verdict("lost", "", "That's checkmate, and it's your king.")
        return verdict("reached", "mate", f"Checkmate, in {made} {'move' if made == 1 else 'moves'}.")
    if rule := _drawn_by_rule(board):
        now = 50.0
        if rule == "stalemate" and board.turn == side:
            return verdict("drawn", rule, "That's stalemate: you have no legal move, so it's a draw.")
        return verdict("drawn", rule, _DRAWN[rule])
    if now <= NOT_WON:
        return _slipped(board, analysis, before, side, now, verdict)
    if goal == "hold" and held >= HOLD:
        return verdict("reached", "held", f"Your winning chances have been {OVERWHELMING:.0f}% or better after "
                                          f"{HOLD} of your moves in a row. That's the win in the bag.")
    if made >= BUDGET:
        stands = "You're still winning" if now >= WON else "You're still ahead, though it isn't a sure win"
        return verdict("out_of_moves", "", f"That's {BUDGET} moves, all you get for this one. {stands}: your winning "
                                           f"chances are {now:.0f}%.")
    return verdict("on_track")


def _slipped(board: chess.Board, analysis: Analysis, before: Analysis | None, side: chess.Color, now: float,
             verdict) -> Verdict:
    earlier = board.copy()
    move = earlier.pop()
    played = numbered_san(earlier, move)
    if before is None:  # the engine only sees it now, a move further on
        return verdict("slipped", "engine", f"After {played} your winning chances are {now:.0f}%, so the win has gone. "
                                            "Take your last move back and look again.")
    was, best = chance(before, side), before.best
    if was <= NOT_WON or best is None or best.move == move:
        return verdict("slipped", "already", "The win had already gone before that move. Take back further, or start "
                                             "again.")
    better = earlier.san(best.move)
    drop = f"Your winning chances go from {was:.0f}% to {now:.0f}%."
    if analysis.best is None:
        return verdict("slipped", "engine", f"{played} lets the win slip. {drop}", better=better)
    line = analysis.best.pv
    reply = numbered_san(board, line[0])
    mate = analysis.score.mate()
    if mate is not None and mate > 0:
        text = f"{played} lets them give checkmate with {reply}." if mate == 1 else (
            f"{played} lets them force checkmate in {mate}, starting with {reply}.")
    else:
        # Only what the move really costs: a piece that's taken back after taking one isn't lost.
        cost = material_change(earlier, (move, *line), side)
        lost = _piece_lost(board, line, side) if cost <= -PIECE_VALUES[chess.KNIGHT] else None
        then = f"after {reply} you lose your {chess.piece_name(lost)}" if lost else f"they have {reply}"
        text = f"{played} lets the win slip: {then}. {drop}"
    return verdict("slipped", "engine", text, reply=board.san(line[0]), better=better)
