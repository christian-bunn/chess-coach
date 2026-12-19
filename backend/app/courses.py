"""Opening courses: a repertoire learned line by line, each line on its own spaced-repetition schedule.

A course is a PGN file in data/courses/ (grown from a hand-written seed by tools/grow_course.py), one game per
chapter, whose headers name the course (Course) and the side the student plays (Side). Every path from the start
to the end of a variation is a line. At each of the student's turns a course has exactly one move, the
repertoire move, while the opponent can have many replies. Opponent moves marked ? or ?? are mistakes the line
shows how to punish. A move's last comment says why it's played, from the engine (see app/explain.py); any
comments before it are written notes on the plan. A comment before a chapter's first move introduces it.

A line starts out new. Once it has been learned (played through with the moves shown) it's due straight away,
to be played from memory; after that, each run of a due line is a review, scheduled like the puzzles: a clean
run brings it back later than last time (a day, then 3 days, a week, ...), and a mistake brings it back the next
day. Running a line that isn't due doesn't change its schedule. Progress is kept as JSON in the progress folder,
one file per course.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

import chess
import chess.pgn

from .puzzles import INTERVALS, MASTERED_STREAK

DATA = Path(__file__).resolve().parents[1] / "data" / "courses"
TRAP_NAGS = frozenset({chess.pgn.NAG_MISTAKE, chess.pgn.NAG_BLUNDER})


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class CourseLine:
    id: str  # from its moves, so it stays the same when other lines change
    chapter: int  # index into the course's chapters
    moves: tuple[str, ...]  # UCI, from the start
    sans: tuple[str, ...]
    traps: tuple[int, ...]  # indexes of the opponent's moves that are mistakes (marked ? or ??)
    notes: tuple[str, ...] = ()  # why each move is played, from the engine (its last PGN comment); "" if none
    ideas: tuple[str, ...] = ()  # a written note on the plan behind each move (any comments before that); "" if none


@dataclass(frozen=True)
class Course:
    id: str  # the file's name, without .pgn
    name: str
    side: str  # the side the student plays: "white" or "black"
    chapters: tuple[str, ...]
    lines: tuple[CourseLine, ...]
    intros: tuple[str, ...] = ()  # each chapter's introduction (the comment before its first move); "" if none

    @property
    def color(self) -> chess.Color:
        return chess.WHITE if self.side == "white" else chess.BLACK

    def line(self, lid: str) -> CourseLine | None:
        return next((line for line in self.lines if line.id == lid), None)


def line_id(moves: tuple[str, ...]) -> str:
    return hashlib.sha1(" ".join(moves).encode()).hexdigest()[:12]


def _clean(texts: list[str]) -> str:
    return " ".join(" ".join(texts).split())


def _paths(node: chess.pgn.GameNode, board: chess.Board, moves: list[str], sans: list[str], traps: list[int],
           notes: list[str], ideas: list[str]):
    """Every path from `node` to the end of a variation: (moves, sans, traps, notes, ideas)."""
    if not node.variations:
        yield tuple(moves), tuple(sans), tuple(traps), tuple(notes), tuple(ideas)
        return
    for child in node.variations:
        index = len(moves)
        sans.append(board.san(child.move))
        moves.append(child.move.uci())
        # The engine's explanation is the last comment; any before it are written notes.
        notes.append(_clean(child.comments[-1:]))
        ideas.append(_clean(child.comments[:-1]))
        if child.nags & TRAP_NAGS:
            traps.append(index)
        board.push(child.move)
        yield from _paths(child, board, moves, sans, traps, notes, ideas)
        board.pop()
        for stack in (moves, sans, notes, ideas):
            stack.pop()
        if traps and traps[-1] == index:
            traps.pop()


def parse(path: Path) -> Course:
    """Read a course from its PGN file."""
    chapters: list[str] = []
    intros: list[str] = []
    lines: list[CourseLine] = []
    name, side = path.stem, "white"
    with path.open(encoding="utf-8") as file:
        while (game := chess.pgn.read_game(file)) is not None:
            if game.errors:
                raise ValueError(f"{path.name}: {game.headers.get('Event')}: {game.errors[0]}")
            if not chapters:
                name = game.headers.get("Course", name)
                side = game.headers.get("Side", side)
            chapters.append(game.headers.get("Event", f"Chapter {len(chapters) + 1}"))
            intros.append(_clean(game.comments))
            for moves, sans, traps, notes, ideas in _paths(game, game.board(), [], [], [], [], []):
                lines.append(CourseLine(line_id(moves), len(chapters) - 1, moves, sans, traps, notes, ideas))
    # A line that's the start of a longer one is learned along with it.
    keys = {" ".join(line.moves) for line in lines}
    lines = [line for line in lines if not any(k.startswith(" ".join(line.moves) + " ") for k in keys)]
    return Course(path.stem, name, side, tuple(chapters), tuple(lines), tuple(intros))


def problems(course: Course) -> list[str]:
    """What's wrong with a course: a position where the student has more than one repertoire move (whichever
    moves reach it), or the same line twice."""
    found = []
    chosen: dict[str, tuple[str, str]] = {}  # position -> (the student's move there, the line it's from)
    seen: set[str] = set()
    for line in course.lines:
        if line.id in seen:
            found.append(f"{' '.join(line.sans)}: the same line twice")
        seen.add(line.id)
        board = chess.Board()
        for uci, san in zip(line.moves, line.sans):
            if board.turn == course.color:
                key = board.epd()
                if key in chosen and chosen[key][0] != uci:
                    other_move, other_line = chosen[key]
                    found.append(f"{' '.join(line.sans)}: plays {san} where {other_line} plays {other_move}")
                chosen.setdefault(key, (uci, " ".join(line.sans)))
            board.push_uci(uci)
    return found


@cache
def courses() -> tuple[Course, ...]:
    return tuple(parse(path) for path in sorted(DATA.glob("*.pgn")))


def course(cid: str) -> Course | None:
    return next((c for c in courses() if c.id == cid), None)


# --------------------------------------------------------------------------------------------- progress


@dataclass
class LineProgress:
    learned: str  # ISO times, UTC
    due: str
    streak: int = 0  # reviews in a row without a mistake
    reviews: int = 0
    lapses: int = 0
    last_mistakes: int | None = None


@dataclass
class CourseProgress:
    """The student's progress through one course, by line id."""

    path: Path
    clock: object = field(default=lambda: datetime.now(UTC))
    lines: dict[str, LineProgress] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path, clock=lambda: datetime.now(UTC)) -> CourseProgress:
        progress = cls(path, clock)
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            progress.lines = {lid: LineProgress(**p) for lid, p in data.get("lines", {}).items()}
        return progress

    def _now(self) -> str:
        return _iso(self.clock())

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "lines": {k: asdict(v) for k, v in self.lines.items()}}, indent=1))
        os.replace(tmp, self.path)  # all or nothing, so a crash can't leave half a file

    def learn(self, lid: str) -> LineProgress:
        """Mark a line learned: it's due straight away, to be played from memory. Learning it again keeps its
        schedule."""
        if lid not in self.lines:
            now = self._now()
            self.lines[lid] = LineProgress(learned=now, due=now)
            self._save()
        return self.lines[lid]

    def review(self, lid: str, mistakes: int) -> tuple[LineProgress, bool] | None:
        """Record a run of a learned line from memory. Only a due line's run counts as a review: returns its
        progress, and whether the run counted."""
        line = self.lines.get(lid)
        if line is None:
            return None
        if line.due > self._now():
            return line, False
        line.reviews += 1
        line.last_mistakes = mistakes
        if mistakes == 0:
            line.streak += 1
            days = INTERVALS[min(line.streak - 1, len(INTERVALS) - 1)]
        else:
            line.streak = 0
            line.lapses += 1
            days = INTERVALS[0]
        line.due = _iso(self.clock() + timedelta(days=days))
        self._save()
        return line, True

    def forget(self, lid: str) -> bool:
        """Put a line back to new."""
        if self.lines.pop(lid, None) is None:
            return False
        self._save()
        return True

    def summary(self, course: Course) -> dict:
        now = self._now()
        ids = {line.id for line in course.lines}
        mine = [p for lid, p in self.lines.items() if lid in ids]  # lines since dropped from the course don't count
        return {
            "total": len(ids),
            "learned": len(mine),
            "new": len(ids) - len(mine),
            "due": sum(p.due <= now for p in mine),
            "mastered": sum(p.streak >= MASTERED_STREAK for p in mine),
        }
