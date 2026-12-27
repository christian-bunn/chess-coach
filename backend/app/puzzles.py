"""Puzzles from the student's own mistakes, brought back with spaced repetition.

Every mistake, missed win and blunder in a game (and every missed mate) is saved with the position just
before it. A puzzle comes back the next day; each time it's solved at the first try the gap grows (3 days,
a week, two weeks, a month, ...), and a miss sends it back to the next day. Solving one before it's due doesn't
change its schedule. Puzzles are kept as JSON in the progress folder (git-ignored), so they last across games and
browsers.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .storage import fill, iso, opened, write_json

# Days until a puzzle comes back, by how many times in a row it has been solved at the first try.
INTERVALS = (1, 3, 7, 14, 30, 60, 120)
# Solved this many times in a row: it's next due in a month or more.
MASTERED_STREAK = 4


def due_after(now: datetime, days: int) -> str:
    """When something put off for `days` is due again (ISO, UTC): six hours early, so that someone who practises a
    little earlier each day still finds it due."""
    return iso(now + timedelta(days=days, hours=-6))


@dataclass
class Puzzle:
    id: str
    moves: list[str]  # the game up to the puzzle position (UCI), from `fen`; the student is to move
    color: str  # the student's side, "white" or "black"
    played: str  # what the student played there in the game (UCI)
    played_san: str
    best: str  # the engine's move (UCI)
    best_san: str
    grade: str  # how the game move was graded ("blunder", ...)
    comment: str | None  # the coach's comment on the game move
    opening: str | None
    created: str  # ISO times, UTC
    due: str
    streak: int = 0  # solved at the first try this many times in a row
    reviews: int = 0
    lapses: int = 0  # times it was missed (including making the same mistake again in a game)
    fen: str | None = None  # where `moves` start, if the game began from a position that was set up


def puzzle_id(position_key: str) -> str:
    """The same position always gets the same id, however the game came to it, so a mistake made twice is one puzzle."""
    return hashlib.sha1(position_key.encode()).hexdigest()[:12]


class PuzzleStore:
    def __init__(self, path: Path, clock=lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        self._puzzles: dict[str, Puzzle] = opened(
            path, {}, lambda data: {p["id"]: fill(Puzzle, p) for p in data.get("puzzles", [])}
        )

    def _save(self) -> None:
        write_json(self.path, {"version": 1, "puzzles": [asdict(p) for p in self._puzzles.values()]})

    def _due_in(self, streak: int) -> str:
        return due_after(self.clock(), INTERVALS[min(streak, len(INTERVALS) - 1)])

    def add(self, key: str, **fields) -> Puzzle:
        """Save a mistake as a puzzle, due the next day. The same position again (the same mistake in another
        game) starts its schedule over."""
        pid = puzzle_id(key)
        if (existing := self._puzzles.get(pid)) is not None:
            existing.streak = 0
            existing.lapses += 1
            existing.due = self._due_in(0)
            existing.played, existing.played_san = fields["played"], fields["played_san"]
            existing.grade, existing.comment = fields["grade"], fields["comment"]
            self._save()
            return existing
        now = iso(self.clock())
        puzzle = Puzzle(id=pid, created=now, due=self._due_in(0), **fields)
        self._puzzles[pid] = puzzle
        self._save()
        return puzzle

    def get(self, pid: str) -> Puzzle | None:
        return self._puzzles.get(pid)

    def all(self) -> list[Puzzle]:
        """Every puzzle, the soonest due (or longest overdue) first."""
        return sorted(self._puzzles.values(), key=lambda p: p.due)

    def next(self, early: bool = False) -> Puzzle | None:
        """The puzzle due longest ago. With `early`, the one due soonest when none is due yet."""
        now = iso(self.clock())
        ordered = sorted(self._puzzles.values(), key=lambda p: p.due)
        due = [p for p in ordered if p.due <= now]
        if due:
            return due[0]
        return ordered[0] if early and ordered else None

    def record(self, pid: str, solved: bool) -> Puzzle | None:
        """The result of a review: solved at the first try moves it further out, anything else brings it back
        tomorrow. Solving one that isn't due yet is only practice, and leaves its schedule alone: remembering it a
        minute later says nothing about next month."""
        puzzle = self._puzzles.get(pid)
        if puzzle is None:
            return None
        puzzle.reviews += 1
        if not solved:
            puzzle.streak = 0
            puzzle.lapses += 1
            puzzle.due = self._due_in(0)
        elif puzzle.due <= iso(self.clock()):
            puzzle.streak += 1
            puzzle.due = self._due_in(puzzle.streak)
        self._save()
        return puzzle

    def remove(self, pid: str) -> bool:
        if self._puzzles.pop(pid, None) is None:
            return False
        self._save()
        return True

    def summary(self) -> dict:
        now = iso(self.clock())
        waiting = [p.due for p in self._puzzles.values() if p.due > now]
        return {
            "total": len(self._puzzles),
            "due": sum(p.due <= now for p in self._puzzles.values()),
            "mastered": sum(p.streak >= MASTERED_STREAK for p in self._puzzles.values()),
            "next_due": min(waiting) if waiting else None,
        }
