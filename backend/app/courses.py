"""Opening courses: a repertoire learned line by line, each line on its own spaced-repetition schedule.

A course is a PGN file in data/courses/ (made from a hand-written seed by tools/grow_course.py), one game per
chapter, whose headers name the course (Course) and the side the student plays (Side). What it's about, who it
suits and its main plan are in data/courses/courses.json, which also puts the courses in order. Every path from
the start to the end of a variation is a line. At each of the student's turns a course has exactly one move, the
repertoire move, while the opponent can have many replies. Opponent moves marked ? or ?? are mistakes the line
shows how to punish. A move's last comment says why it's played, from the board and the engine (see
app/explain.py); any comments before it are written notes on the plan. On a line's last move, a comment starting
"Line:" is the line's title and one starting "From here:" says what to do next. A comment before a chapter's
first move introduces it.

A line starts out new. Once it has been learned (played through with the moves shown) it's due straight away,
to be played from memory; after that, each run of a due line is a review, scheduled like the puzzles: a clean
run brings it back later than last time (a day, then 3 days, a week, ...), and a mistake brings it back the next
day. Running a line that isn't due doesn't change its schedule. Progress is kept as JSON in the progress folder,
one file per course.

The student's games are read against the courses too (see `parting`): how far a game followed them, and who left. When
a game played here shows the student leaving a line they had learned, that line comes back the next day, as it does
after a mistake in a run (see `look_at_games`).

A line's id comes from its moves, so when a course is rewritten its old lines' ids mean nothing in the new one.
data/courses/moved.json says which new line, if any, carries on each old one, and a progress file moves over when
it's loaded: nothing the student has learned is lost.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from threading import RLock
from typing import Any, Protocol

import chess
import chess.pgn

from .puzzles import INTERVALS, MASTERED_STREAK, due_after
from .storage import fill, iso, opened, read_json, write_json

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parents[1] / "data" / "courses"
TRAP_NAGS = frozenset({chess.pgn.NAG_MISTAKE, chess.pgn.NAG_BLUNDER})
# How the comments on a line's last move that are about the whole line begin.
TITLE = "Line:"
CLOSING = "From here:"
# A game has to follow a course for this many of the student's own moves before there's anything to say about it.
FOLLOWED = 2
# How long a line may be, in the student's moves: long enough to reach a plan, short enough to remember.
SHORTEST, LONGEST = 5, 10


@dataclass(frozen=True)
class CourseLine:
    id: str  # from its moves, so it stays the same when other lines change
    chapter: int  # index into the course's chapters
    moves: tuple[str, ...]  # UCI, from the start
    sans: tuple[str, ...]
    traps: tuple[int, ...]  # indexes of the opponent's moves that are mistakes (marked ? or ??)
    notes: tuple[str, ...] = ()  # why each move is played, from the engine (its last PGN comment); "" if none
    ideas: tuple[str, ...] = ()  # a written note on the plan behind each move (any comments before that); "" if none
    title: str = ""  # a few words to know the line by
    closing: str = ""  # what to do from its last position


@dataclass(frozen=True)
class Course:
    id: str  # the file's name, without .pgn
    name: str
    side: str  # the side the student plays: "white" or "black"
    chapters: tuple[str, ...]
    lines: tuple[CourseLine, ...]
    intros: tuple[str, ...] = ()  # each chapter's introduction (the comment before its first move); "" if none
    # From courses.json; empty for a course that isn't in it.
    description: str = ""
    suits: str = ""  # who it's for
    plan: str = ""  # the main plan, in a couple of sentences
    level: str = ""
    position: str = ""  # the moves (SAN) to the position it's known by, for a picture of it
    order: int = 1000  # where it goes in the list, and which to recommend first

    @property
    def color(self) -> chess.Color:
        return chess.WHITE if self.side == "white" else chess.BLACK

    def line(self, lid: str) -> CourseLine | None:
        return next((line for line in self.lines if line.id == lid), None)


def line_id(moves: tuple[str, ...]) -> str:
    return hashlib.sha1(" ".join(moves).encode()).hexdigest()[:12]


def _clean(texts: list[str]) -> str:
    return " ".join(" ".join(texts).split())


def _about_line(comments: list[str], start: str) -> str:
    return next((_clean([c]).removeprefix(start).strip() for c in comments if _clean([c]).startswith(start)), "")


def _paths(node: chess.pgn.GameNode, board: chess.Board, moves: list[str], sans: list[str], traps: list[int],
           notes: list[str], ideas: list[str]):
    """Every path from `node` to the end of a variation, as a CourseLine's fields after `chapter`."""
    if not node.variations:
        yield (tuple(moves), tuple(sans), tuple(traps), tuple(notes), tuple(ideas),
               _about_line(node.comments, TITLE), _about_line(node.comments, CLOSING))
        return
    for child in node.variations:
        index = len(moves)
        sans.append(board.san(child.move))
        moves.append(child.move.uci())
        # The engine's explanation is the last comment; any before it are written notes.
        notes.append(_clean(child.comments[-1:]))
        ideas.append(_clean([c for c in child.comments[:-1] if not _clean([c]).startswith((TITLE, CLOSING))]))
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
            for moves, *rest in _paths(game, game.board(), [], [], [], [], []):
                lines.append(CourseLine(line_id(moves), len(chapters) - 1, moves, *rest))
    # A line that's the start of a longer one is learned along with it.
    keys = {" ".join(line.moves) for line in lines}
    lines = [line for line in lines if not any(k.startswith(" ".join(line.moves) + " ") for k in keys)]
    listed = read_json(path.parent / "courses.json", [])
    about = next(({**entry, "order": i} for i, entry in enumerate(listed) if entry["id"] == path.stem), {"id": path.stem})
    return Course(name=name, side=side, chapters=tuple(chapters), lines=tuple(lines), intros=tuple(intros), **about)


def problems(course: Course) -> list[str]:
    """What's wrong with a course's moves: a position where the student has more than one repertoire move
    (whichever moves reach it), the same line twice, a line that ends on the opponent's move, or one that comes
    back to a position it has been in."""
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
            if board.is_repetition(2):
                found.append(f"{' '.join(line.sans)}: repeats a position with {san}")
        if board.turn == course.color:
            found.append(f"{' '.join(line.sans)}: ends on the opponent's move")
    return found


def unfinished(course: Course) -> list[str]:
    """What a course still needs before it can ship: words that are missing, or a line that's too short or long.
    (A short line is fine when the opponent has blundered: it ends once the punishment has landed.)"""
    found = [f"no {name}" for name in ("description", "suits", "plan", "level") if not getattr(course, name)]
    found += [f"{chapter}: no introduction" for chapter, intro in zip(course.chapters, course.intros) if not intro]
    for line in course.lines:
        where = " ".join(line.sans)
        found += [f"{where}: no {name}" for name in ("title", "closing") if not getattr(line, name)]
        if not all(line.notes):
            found.append(f"{where}: a move without an explanation")
        found += [f"{where}: {line.sans[i]} is a mistake, but nothing says why" for i in line.traps if not line.ideas[i]]
        first = 0 if course.side == "white" else 1
        mine = line.ideas[first::2]
        if sum(map(bool, mine)) * 2 <= len(mine):
            found.append(f"{where}: written notes on only {sum(map(bool, mine))} of the student's {len(mine)} moves")
        if len(mine) > LONGEST or (len(mine) < SHORTEST and not line.traps):
            found.append(f"{where}: {len(mine)} moves long")
    return found


@cache
def courses() -> tuple[Course, ...]:
    """The courses, in the order to show and recommend them."""
    return tuple(sorted((parse(path) for path in DATA.glob("*.pgn")), key=lambda c: (c.order, c.id)))


def course(cid: str) -> Course | None:
    return next((c for c in courses() if c.id == cid), None)


# ------------------------------------------------------------------------------------- a course rewritten


def _shared(a: tuple[str, ...], b: tuple[str, ...]) -> int:
    """How many moves two lines have in common from the start."""
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def successor(moves: tuple[str, ...], course: Course) -> CourseLine | None:
    """The line of `course` that carries on an old line with these moves: the one that goes the same way for
    longest, as long as that includes the opponent's reply that sets it apart from the course's other lines.
    None if the old line leaves the course before then: whoever learned it hasn't learned any line there is now."""
    if not course.lines:
        return None
    best = max(course.lines, key=lambda line: _shared(moves, line.moves))
    apart = max((_shared(best.moves, line.moves) for line in course.lines if line is not best), default=0)
    return best if _shared(moves, best.moves) > apart else None


@cache
def moved_lines(cid: str) -> Mapping[str, str]:
    """For a course that has been rewritten: each old line's id, and the id of the line that carries it on."""
    return {old["id"]: old["now"] for old in read_json(DATA / "moved.json", {}).get(cid, []) if old["now"]}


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
    """The student's progress through one course, by line id. The file's name is the course's id."""

    path: Path
    clock: object = field(default=lambda: datetime.now(UTC))
    lines: dict[str, LineProgress] = field(default_factory=dict)
    # Lines from before the course was rewritten that now count as another line, as they were.
    moved: dict[str, LineProgress] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path, clock=lambda: datetime.now(UTC)) -> CourseProgress:
        # A file that can't be used is set aside, and the course starts as new (see storage.opened).
        lines, moved = opened(path, {}, lambda data: tuple(
            {lid: fill(LineProgress, p) for lid, p in data.get(key, {}).items()} for key in ("lines", "moved")
        ))
        progress = cls(path, clock, lines, moved)
        progress._carry_over(moved_lines(path.stem))
        return progress

    def _carry_over(self, now: Mapping[str, str]) -> None:
        """Move progress on old lines to the lines that carry them on. An old line's entry is then set aside in
        `moved`, so this happens once: if the student puts the new line back to new, it stays that way."""
        old = sorted((lid for lid in self.lines if lid in now), key=lambda lid: self.lines[lid].due)
        for lid in old:
            entry = self.moved[lid] = self.lines.pop(lid)
            # Two old lines can become one: the one due first stands.
            self.lines.setdefault(now[lid], replace(entry))

    def _now(self) -> str:
        return iso(self.clock())

    def due(self, course: Course) -> list[CourseLine]:
        """The course's lines that are due, the one that has waited longest first."""
        now = self._now()
        waiting = [line for line in course.lines if line.id in self.lines and self.lines[line.id].due <= now]
        return sorted(waiting, key=lambda line: self.lines[line.id].due)

    def _save(self) -> None:
        entries = {key: {lid: asdict(p) for lid, p in getattr(self, key).items()} for key in ("lines", "moved")}
        write_json(self.path, {"version": 2, **entries})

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
        line.due = due_after(self.clock(), days)  # a little early, so the same hour tomorrow finds it due
        self._save()
        return line, True

    def slip(self, lid: str) -> LineProgress | None:
        """The student left a line they had learned in a real game: it comes back the next day, as after a mistake
        in a run, or when it was due already if that's sooner. None if it isn't learned."""
        line = self.lines.get(lid)
        if line is None:
            return None
        line.streak = 0
        line.lapses += 1
        line.due = min(line.due, due_after(self.clock(), INTERVALS[0]))
        self._save()
        return line

    def forget(self, lid: str) -> bool:
        """Put a line back to new."""
        if self.lines.pop(lid, None) is None:
            return False
        self._save()
        return True

    def reset(self) -> bool:
        """Put the whole course back to new. The file so far is kept beside the new one, as <name>.reset-<time>, in
        case it was a mistake."""
        if not self.lines:
            return False
        if self.path.is_file():
            os.replace(self.path, self.path.with_name(f"{self.path.name}.reset-{self.clock():%Y%m%d-%H%M%S-%f}"))
        self.lines, self.moved = {}, {}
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
            # When the first of them is due: in the past if one is waiting, None if no line has been learned.
            "next_due": min((p.due for p in mine), default=None),
        }


@dataclass(frozen=True)
class NextUp:
    """The next thing to do in the courses."""

    kind: str  # "review" (a line is due), "learn" (the next new line of a course under way) or "start" (a new course)
    course: str  # its id
    name: str
    line: str  # the line's id
    title: str
    due: int  # lines due in this course
    learned: int  # and how far the student has got in it
    total: int


def _next(kind: str, c: Course, line: CourseLine, mine: CourseProgress | None) -> NextUp:
    counts = mine.summary(c) if mine else {"due": 0, "learned": 0, "total": len(c.lines)}
    return NextUp(kind, c.id, c.name, line.id, line.title, counts["due"], counts["learned"], counts["total"])


def due_lines(progress: Mapping[str, CourseProgress], among: Iterable[Course] | None = None) -> list[NextUp]:
    """Every line that's due, in any course, the one that has waited longest first. `progress` is by course id; a
    course the student hasn't touched can be left out."""
    found = [
        (progress[c.id].lines[line.id].due, _next("review", c, line, progress[c.id]))
        for c in (courses() if among is None else among) if c.id in progress for line in progress[c.id].due(c)
    ]
    return [line for _, line in sorted(found, key=lambda pair: pair[0])]


def next_new(progress: Mapping[str, CourseProgress], among: Iterable[Course] | None = None) -> NextUp | None:
    """The next line to learn: in the course the student is part-way through (the one they last learned a line of), or
    else the first line of the first course they haven't started, in the order the courses are listed. None when
    every line of every course is learned."""
    found = tuple(courses() if among is None else among)
    learned = {
        c.id: [progress[c.id].lines[line.id].learned for line in c.lines if line.id in progress[c.id].lines]
        if c.id in progress else [] for c in found
    }
    under_way = [c for c in found if 0 < len(learned[c.id]) < len(c.lines)]
    if under_way:
        c = max(under_way, key=lambda c: max(learned[c.id]))
        return _next("learn", c, next(line for line in c.lines if line.id not in progress[c.id].lines), progress[c.id])
    c = next((c for c in found if c.lines and not learned[c.id]), None)
    return _next("start", c, c.lines[0], progress.get(c.id)) if c else None


def next_up(progress: Mapping[str, CourseProgress], among: Iterable[Course] | None = None) -> NextUp | None:
    """What to do next in the courses: the line that has been due longest, in any of them, or else the next new one.
    None when everything is learned and nothing is due."""
    found = tuple(courses() if among is None else among)
    return next(iter(due_lines(progress, found)), None) or next_new(progress, found)


# ------------------------------------------------------------------------------- the courses in real games


@dataclass(frozen=True)
class Place:
    """A position in a line: the one after its first `at` moves."""

    course: Course
    line: CourseLine
    at: int


@dataclass(frozen=True)
class CourseMove:
    """A move the courses have in a position."""

    uci: str
    san: str
    why: str  # the course's own words for it: the written note, or the engine's if there isn't one


@dataclass(frozen=True)
class LineThere:
    """A line that goes through the last position a game had in common with the courses."""

    course: str  # its id
    name: str
    line: str  # the line's id
    title: str
    learned: bool


@dataclass(frozen=True)
class Parting:
    """Where a game and the courses parted."""

    # "you" or "opponent" played a move no line has there; "whole": the game went right through a line; "ended": the
    # game stopped while it was still in one.
    who: str
    ply: int  # how many of the game's moves (both sides') the courses have; the move that left is the next one
    followed: int  # how many of those were the student's
    reordered: bool  # the game got there by another order of moves than the lines have
    played: str | None  # the move that left (UCI)
    expected: tuple[CourseMove, ...]  # what the courses have there instead; none after a whole line
    begun: bool  # the student has learned a line of the courses it's about
    lines: tuple[LineThere, ...]  # the lines that go through there, the one to practise first


@cache
def _places(among: tuple[Course, ...], side: str) -> Mapping[str, tuple[Place, ...]]:
    """Every position in the courses for `side`, and where in their lines it comes up."""
    found: dict[str, list[Place]] = {}
    for c in among:
        if c.side != side:
            continue
        for line in c.lines:
            board = chess.Board()
            found.setdefault(board.epd(), []).append(Place(c, line, 0))
            for at, uci in enumerate(line.moves, start=1):
                board.push_uci(uci)
                found.setdefault(board.epd(), []).append(Place(c, line, at))
    return {key: tuple(places) for key, places in found.items()}


def parting(moves: Sequence[str], side: str, progress: Mapping[str, CourseProgress],
            among: Iterable[Course] | None = None, practise: str | None = None) -> Parting | None:
    """Where a game (UCI moves, from the normal start) parted from the courses for the student's `side`. None if it
    never really entered one: fewer than FOLLOWED of the student's own moves are in it.

    Positions are compared, not the order of moves, as in `problems`: a game that comes back into a course by another
    order of moves hasn't left it, so it's the last position they share that counts. Where several lines go through
    that position, it's about the ones the student has learned; if there are none, the ones in a course they've begun;
    and otherwise all of them. `practise` is the id of the line to put first, if it's one of those.
    """
    index = _places(tuple(courses() if among is None else among), side)
    board, shared, places = chess.Board(), 0, ()
    for ply, uci in enumerate(moves, start=1):
        board.push_uci(uci)
        if here := index.get(board.epd()):
            shared, places = ply, here
    followed = (shared + 1) // 2 if side == "white" else shared // 2
    if followed < FOLLOWED:
        return None

    def learned(p: Place) -> LineProgress | None:
        return progress[p.course.id].lines.get(p.line.id) if p.course.id in progress else None

    begun = {p.course.id for p in places
             if p.course.id in progress and any(line.id in progress[p.course.id].lines for line in p.course.lines)}
    about = [p for p in places if learned(p)] or [p for p in places if p.course.id in begun] or list(places)
    ends = [p for p in about if p.at == len(p.line.moves)]
    about = ends or about
    # The one to practise is the one due soonest; of new ones, the first in its course.
    about.sort(key=lambda p: (p.line.id != practise, entry.due if (entry := learned(p)) else ""))

    # Everything those courses have there, learned or not: what they say about a reply mustn't depend on that.
    theirs = {p.course.id for p in about}
    expected: dict[str, CourseMove] = {}
    for p in () if ends else (*about, *(p for p in places if p.course.id in theirs and p.at < len(p.line.moves))):
        why = (p.line.ideas[p.at:p.at + 1] or ("",))[0] or (p.line.notes[p.at:p.at + 1] or ("",))[0]
        expected.setdefault(p.line.moves[p.at], CourseMove(p.line.moves[p.at], p.line.sans[p.at], why))
    if ends:
        who = "whole"
    elif shared == len(moves):
        who = "ended"
    else:
        who = "you" if (shared % 2 == 0) == (side == "white") else "opponent"
    return Parting(
        who=who, ply=shared, followed=followed,
        reordered=not any(p.line.moves[:p.at] == tuple(moves[:shared]) for p in about),
        played=moves[shared] if who in ("you", "opponent") else None,
        expected=tuple(expected.values()),
        begun=any(p.course.id in begun for p in about),
        lines=tuple(LineThere(p.course.id, p.course.name, p.line.id, p.line.title, learned(p) is not None) for p in about),
    )


class Library(Protocol):
    """What's needed of the student's games (app/background.py's GameLibrary)."""

    def list(self) -> list[dict[str, Any]]: ...
    def get(self, gid: str) -> dict[str, Any] | None: ...


@dataclass
class Slip:
    """A learned line the student left in a game played here, and when that brought it back."""

    game: str  # its id in the library
    moves: str  # line_id of the game's moves, to know it again by them
    course: str
    line: str
    due: str


@dataclass
class GamesLookedAt:
    """Which of the games played here have been read against the courses, so that each one counts once."""

    path: Path
    seen: set[str] | None = None  # None before the first look
    slips: list[Slip] = field(default_factory=list)
    lock: RLock = field(default_factory=RLock, compare=False)

    @classmethod
    def load(cls, path: Path) -> GamesLookedAt:
        seen, slips = opened(path, {}, lambda data: (
            set(data["seen"]) if "seen" in data else None, [fill(Slip, s) for s in data.get("slips", [])]))
        return cls(path, seen, slips)

    def _save(self) -> None:
        write_json(self.path, {"version": 1, "seen": sorted(self.seen or ()), "slips": [asdict(s) for s in self.slips]})

    def slip(self, moves: Sequence[str], side: str) -> Slip | None:
        """The line that a game with these moves brought back, if it did."""
        key = line_id(tuple(moves))
        return next((s for s in reversed(self.slips)
                     if s.moves == key and (c := course(s.course)) is not None and c.side == side), None)


def _own_move(game: Mapping[str, Any], ply: int) -> bool:
    """Whether the move at 0-based `ply` was really played in this game. One played on from a position (the end of a
    course line, say) starts with moves that were there already, and those were never graded."""
    return any(p.get("grade") for p in game["snapshot"]["plies"][:ply + 1])


def look_at_games(library: Library, looked: GamesLookedAt, progress: Mapping[str, CourseProgress]) -> None:
    """Read the games played here since the last look against the courses. One where the student left a line they had
    learned brings that line back (see CourseProgress.slip). The very first look changes nothing: it only notes the
    games there are, and it starts from there. Imported games never count: bringing in a few hundred old ones would
    turn the whole course over."""
    with looked.lock:
        played = [g for g in library.list() if g.get("source") == "app"]
        if looked.seen is None:
            looked.seen = {g["id"] for g in played}
            looked._save()
            return
        for summary in reversed([g for g in played if g["id"] not in looked.seen]):  # the oldest first
            looked.seen.add(summary["id"])
            found = None
            try:
                game = None if summary.get("set_position") else library.get(summary["id"])
                if game is not None:
                    found = parting(game["moves"], game["color"], progress)
                    if found and not (found.who == "you" and found.lines[0].learned and _own_move(game, found.ply)):
                        found = None
            except (KeyError, TypeError, ValueError, AttributeError):
                log.warning("Can't read the game %s against the courses; leaving it out", summary["id"])
            # Noted before anything is changed, so that however it's cut short, no game counts twice.
            looked._save()
            if found and (entry := progress[found.lines[0].course].slip(found.lines[0].line)):
                there = found.lines[0]
                looked.slips.append(Slip(summary["id"], line_id(tuple(game["moves"])), there.course, there.line, entry.due))
                looked._save()
