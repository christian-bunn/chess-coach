"""What the student has done, one record per thing finished: the one place features tell each other about it.

A feature adds a record when something is completed; Home and Progress read them. So a new feature shows up in
the daily plan, the streak and the charts without those knowing about it. Kept as one JSON object per line in
progress/activity.jsonl, only ever added to.

Kinds, and what goes in `detail`:

    game     a finished game against a bot. ok: won (None for a draw).
             result "win"|"loss"|"draw", side "white"|"black", opponent, opponent_rating, accuracy (0-100 or None),
             mode "coached"|"graded"|"unassisted", opening, eco, moves (number of full moves),
             blunders (the student's own, when the game was graded), started_from (the opening or position it was
             played on from; absent for a game from the beginning. Those don't count towards the playing rating or
             the milestones for beating a bot), set_position (True when it began from a position that was set up,
             absent otherwise. Either side may have been far ahead, so it's time spent and nothing more: see
             progress.py), threats and threats_spotted (a coached game with threat checks on: how many threats it
             asked about, and how many were spotted at the first click; both absent when none was asked),
             faced (True when the bot was asked to open as the student's own opponents did, absent otherwise)
    tactic   one tactics puzzle. ok: solved at the first try.
             puzzle, puzzle_rating, themes [..], mode "rated"|"theme"|"survival"|"sprint", rating (after; rated only),
             again (True when they'd answered this puzzle before, absent otherwise. It's work done, but it isn't a
             first try, so it doesn't count towards the success rate), hinted (True when it was found with a hint,
             absent otherwise: ok is False for those too)
    run      a finished Survival or Sprint. mode, score
    mistake  a review of a puzzle from the student's own games. ok: solved at the first try. puzzle, grade
    line     a run through a course line. ok: no mistakes. course, line, mode "learn"|"review", mistakes
    opening  a practice run of a repertoire opening. ok: no mistakes. name, mistakes
    endgame  an endgame drill played out. ok: reached its goal. drill, group
    finish   a won position from one of the student's games, played out again. ok: converted it. drill
    mate     a checkmate drill. ok: solved. drill, pattern
    lesson   a fundamentals lesson finished. ok: True. lesson
    vision   a board-vision drill finished. drill, level, score
    safe     a round of Safe or not: moves from the student's own games, judged before they're played. right, of
    spot     a round of Is there a tactic: positions that may hold one or may not. right, of
    guess    a game gone through guessing one side's moves, to the end or stopped after a handful. game, side,
             score and of (points, and the most there were to get), guesses, and how many of them were the game's
             move (same), better, as good (equal), a little worse (little) or clearly worse (clear), finished
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from .storage import iso

KINDS = frozenset(
    {"game", "tactic", "run", "mistake", "line", "opening", "endgame", "finish", "mate", "lesson", "vision",
     "safe", "spot", "guess"}
)


def local_day(at: str) -> date:
    """The day a record belongs to where the student is (streaks go by their midnight, not UTC's)."""
    return datetime.fromisoformat(at).astimezone().date()


def _read(line: str) -> dict[str, Any] | None:
    """The record on a line of the file, or None if it isn't one (cut short by a crash, or edited by hand)."""
    try:
        record = json.loads(line)
        local_day(record["at"])
        return record if record["kind"] in KINDS and isinstance(record["detail"], dict) else None
    except (ValueError, TypeError, KeyError):
        return None


class ActivityLog:
    def __init__(self, path: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        self._records: list[dict[str, Any]] = []
        if path.is_file():
            # A line cut short in the middle of a letter isn't text any more. Only that line should be lost.
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if (record := _read(line)) is not None:
                    self._records.append(record)

    def add(self, kind: str, ok: bool | None = None, seconds: float | None = None, **detail: Any) -> dict[str, Any]:
        """Record something finished. `seconds` is how long it took, if that's known."""
        if kind not in KINDS:
            raise ValueError(f"Unknown activity {kind!r}")
        record = {
            "at": iso(self.clock()),
            "kind": kind,
            "ok": ok,
            "seconds": None if seconds is None else round(seconds, 1),
            "detail": detail,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # A line cut short earlier would swallow this one, so start on a fresh line.
        ragged = self.path.is_file() and self.path.stat().st_size > 0 and not self.path.read_bytes().endswith(b"\n")
        with self.path.open("a", encoding="utf-8") as file:
            file.write(("\n" if ragged else "") + json.dumps(record, ensure_ascii=False) + "\n")
        self._records.append(record)
        return record

    def records(self, kinds: Iterable[str] | None = None, since: date | None = None) -> list[dict[str, Any]]:
        """The records, oldest first: only of `kinds`, and only from the (local) day `since` on, if given."""
        wanted = None if kinds is None else frozenset(kinds)
        return [
            r for r in self._records
            if (wanted is None or r["kind"] in wanted) and (since is None or local_day(r["at"]) >= since)
        ]
