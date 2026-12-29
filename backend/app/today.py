"""What to do today: 3 to 5 tasks that fit the minutes the student has.

The plan is made from `Signals`, a plain summary of what the other features know (what's due, what's weak, what
comes next), together with the activity log and the profile. A feature that has nothing to say leaves its field
empty and drops out of the plan.

How it chooses, in order:
1. A real game most days. With 20 minutes a day or less, every third day is a rest from it, to make room for learning.
2. A won position from one of their own games to play out again, when one is due, every other day. It's the size of a
   lesson, so it takes the place of one thing to learn.
3. Reviews that are due, your own mistakes first, for up to about 40% of what's left. A long backlog is spread out.
4. A few tactics every day, on a theme that's costing games or that the student finds hard, or mixed.
5. One thing to learn (two on a long day): a course line, a lesson, an endgame or checkmate drill, a vision drill, or
   a round of Safe or not or of Is there a tactic.
   No new course line while more than a few old ones are due.
6. More tactics and reviews with whatever time is left.

Variety comes from memory, not from dice: what was offered or done in the last week counts against offering it again.
So the same day always gives the same plan.

A task counts work done, not results: a missed puzzle is still practice, and it comes back on its own schedule. The
plan is kept in progress/today.json and stays the same all day, so it doesn't shift as tasks get done.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from statistics import median
from typing import Any
from urllib.parse import urlencode

from .profile import Profile
from .progress import MOST_MINUTES, MOST_MINUTES_OTHERWISE, TYPICAL_MINUTES, dated, local_today
from .storage import iso, read_json, write_json

VERSION = 1
REMEMBER_DAYS = 7  # how far back variety looks


# --- What the other features say -------------------------------------------------------------------------------


@dataclass(frozen=True)
class LinesDue:
    course: str  # the course's id
    name: str  # "Ponziani"
    due: int


@dataclass(frozen=True)
class NewLine:
    """The next line of a course that hasn't been learned yet."""

    course: str
    name: str  # the course's name
    left: int  # how many are still new, this one included
    title: str = ""  # what the line is called (its chapter, say), if anything
    line: str = ""  # its id, so the plan can open it ready to learn (a course with reviews due opens on those)
    # It's the first line of a course the student hasn't begun, and no course is part-way through. Which opening to
    # learn is theirs to choose, so the plan sends them to the list of courses and not to this one.
    start: bool = False
    first: bool = False  # and they haven't begun any course at all


@dataclass(frozen=True)
class Theme:
    theme: str  # a puzzle tag: "fork"
    success: float | None = None  # solved at the first try, 0 to 1


@dataclass(frozen=True)
class Tactics:
    rating: int | None = None  # None before the first rated puzzle
    weak_themes: tuple[Theme, ...] = ()  # weakest first


@dataclass(frozen=True)
class Weakness:
    """Something that keeps going wrong in the student's games."""

    theme: str | None = None  # the puzzle tag that practises it; "" for mixed puzzles; None if puzzles don't
    area: str | None = None  # "openings" or "endgames", if it's that part of the game
    games: int = 0  # how many recent games it cost, if that's known
    certain: bool = True  # False while there are too few games to be sure
    why: str = ""  # said instead of the usual reason

    @classmethod
    def from_report(cls, found: Mapping[str, Any]) -> Weakness:
        """From one of insights.top_weaknesses()."""
        page = found["practice"]
        theme = page.removeprefix("/tactics/theme/") if page.startswith("/tactics/theme/") else None
        return cls("" if page == "/tactics/rated" else theme, certain=found["certain"],
                   why=f"{found['title']}: {found['text'][:1].lower()}{found['text'][1:]}")


@dataclass(frozen=True)
class Drill:
    kind: str  # "endgame" or "mate"
    id: str  # for a checkmate, its pattern's
    title: str
    why: str = ""
    due: bool = False  # a review that's due, not something new


@dataclass(frozen=True)
class Lesson:
    id: str
    title: str
    why: str = ""
    minutes: int | None = None


@dataclass(frozen=True)
class Vision:
    id: str
    title: str
    why: str = ""
    minutes: int | None = None


@dataclass(frozen=True)
class Opponent:
    id: str
    name: str
    rating: int
    why: str = ""  # why this one
    mode: str = ""  # the help to play with, if it matters: "graded" while there's no rating yet, so the game counts


@dataclass(frozen=True)
class Signals:
    mistakes_due: int = 0
    finish_due: int = 0  # won positions from their own games that they let slip, to play out again
    lines_due: tuple[LinesDue, ...] = ()
    new_line: NewLine | None = None
    openings_due: int = 0  # openings in the repertoire
    tactics: Tactics | None = None  # None if there's no tactics trainer
    weaknesses: tuple[Weakness, ...] = ()  # the most costly first
    drill: Drill | None = None  # the next one due, or else new
    lesson: Lesson | None = None  # the next one not finished
    vision: Vision | None = None
    safe_ready: int = 0  # moves from their own games that a round of Safe or not could ask about
    spot_ready: bool = False  # whether a round of Is there a tactic can be made
    opponent: Opponent | None = None  # None leaves games out of the plan


# --- Tasks and what counts towards them ------------------------------------------------------------------------


@dataclass(frozen=True)
class Task:
    id: str  # the kind, and what it's about if there's a choice: "game", "tactics:fork"
    kind: str  # "mistakes", "lines", "openings", "tactics", "game", "new-line", "lesson", "endgame", "mate",
    #            "vision", "safe", "spot", "run" or "finish"
    title: str
    why: str
    minutes: int  # about
    amount: int  # how many to do
    page: str  # where to do it
    of: str = ""  # the theme, course, lesson, drill or kind of run it's about
    skip: int = 0  # how many had been done today before the task was made, and so don't count


REVIEWS = ("mistakes", "finish", "lines", "openings")
LEARNING = ("new-line", "lesson", "endgame", "mate", "vision", "safe", "spot")
SAFE_ROUND = 10  # the moves a round of Safe or not asks about


def _about(kind: str, record: Mapping[str, Any]) -> str | None:
    """What something in the log is about, as a task of this kind would put it (`Task.of`), or None if it isn't that
    kind of thing at all."""
    did, detail = record["kind"], record["detail"]
    match kind:
        case "mistakes":
            return "" if did == "mistake" else None
        case "openings":
            return "" if did == "opening" else None
        case "finish":
            return "" if did == "finish" else None
        case "tactics":
            return "" if did == "tactic" and detail.get("mode") == "rated" else None
        case "game":
            return "" if did == "game" else None
        case "lines":
            return detail.get("course", "") if did == "line" and detail.get("mode") != "learn" else None
        case "new-line":
            return detail.get("course", "") if did == "line" and detail.get("mode") == "learn" else None
        case "lesson":
            return detail.get("lesson", "") if did == "lesson" else None
        case "run":
            return detail.get("mode", "") if did == "run" else None
        case "mate":
            return detail.get("pattern") or detail.get("drill", "") if did == "mate" else None
        case _:
            return detail.get("drill", "") if did == kind else None


def _matches(kind: str, of: str, record: Mapping[str, Any]) -> bool:
    """Whether something in the log counts towards a task."""
    if kind == "tactics" and of:
        return record["kind"] == "tactic" and of in (record["detail"].get("themes") or ())
    if kind == "new-line" and not of:  # an opening to pick: a line of any course
        return _about(kind, record) is not None
    return _about(kind, record) == of


# What tells two of the same thing apart, so that going over one again doesn't count twice.
_NAMED_BY = {"mistake": "puzzle", "tactic": "puzzle", "line": "line", "opening": "name", "finish": "drill"}


def _count(kind: str, of: str, today: Sequence[Mapping[str, Any]], made: str) -> int:
    """How much of today's activity counts towards a task, in a plan made at `made`."""
    # A new line is due straight after it's learned. Playing it then isn't one of the reviews that were waiting.
    just_learned = {
        r["detail"].get("line") for r in today
        if kind == "lines" and r["kind"] == "line" and r["detail"].get("mode") == "learn" and r["at"] >= made
    }
    seen: set[Any] = set()
    for i, record in enumerate(today):
        if _matches(kind, of, record):
            name = record["detail"].get(_NAMED_BY.get(record["kind"], ""))
            if name is None or name not in just_learned:
                seen.add(i if name is None else name)
    return len(seen)


# --- Making the plan -------------------------------------------------------------------------------------------

THEME_NAMES = {
    "fork": "forks", "pin": "pins", "skewer": "skewers", "discoveredAttack": "discovered attacks",
    "doubleCheck": "double checks", "hangingPiece": "undefended pieces", "trappedPiece": "trapped pieces",
    "backRankMate": "back-rank checkmates", "smotheredMate": "smothered checkmates", "mate": "checkmates",
    "mateIn1": "checkmates in one", "mateIn2": "checkmates in two", "mateIn3": "checkmates in three",
    "deflection": "luring a defender away", "attraction": "luring a piece onto a bad square",
    "capturingDefender": "taking the defender", "intermezzo": "in-between moves", "sacrifice": "sacrifices",
    "promotion": "pawn promotion", "advancedPawn": "far-advanced pawns", "defensiveMove": "defensive moves",
    "exposedKing": "exposed kings", "kingsideAttack": "attacks on a castled king", "endgame": "endgame tactics",
    "opening": "opening tactics", "xRayAttack": "attacks through another piece", "quietMove": "quiet moves",
}
STRONG = 0.85  # a theme solved this often at the first try isn't a weakness any more

# The clock for the suggested game (an id from TIME_CONTROLS in frontend/src/board/clock.ts: minutes for each side, and
# seconds added after every move), and about how long it takes in all, by minutes a day.
GAME = {10: ("5", 5), 20: ("10", 10), 30: ("10+5", 14), 45: ("10+5", 14), 60: ("15+10", 22)}
MIN_TASKS = 3  # when there's enough on offer
MAX_TASKS = {10: 4, 20: 4, 30: 5, 45: 5, 60: 5}  # a short day split five ways is all starting and no doing
MOST_TACTICS = {10: 6, 20: 10, 30: 12, 45: 15, 60: 20}
FEWEST_TACTICS = 3
BACKLOG = 5  # course lines due before new ones wait


def theme_name(tag: str) -> str:
    """'hangingPiece' in words: "undefended pieces"."""
    return THEME_NAMES.get(tag) or re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", tag).lower()


def _n(count: int, thing: str) -> str:
    return f"{count} {thing}" if count == 1 else f"{count} {thing}s"


@dataclass
class _Idea:
    """A task that could go in the plan, before it's decided how much of it there's time for."""

    kind: str
    of: str
    page: str
    each: float  # minutes for one
    most: int  # how many there are to do
    words: Callable[[int], tuple[str, str]]  # the title and reason, for an amount
    score: float = 0

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.of}" if self.of else self.kind


def _due(count: int, thing: str, amount: int) -> str:
    waiting = f"{_n(count, thing)} {'is' if count == 1 else 'are'} due"
    return f"{waiting}. {amount} is plenty for today." if count > amount else f"{waiting}."


class _Planner:
    def __init__(self, signals: Signals, profile: Profile, records: Sequence[Mapping[str, Any]], today: date,
                 offered: Mapping[str, Collection[str]], avoid: Collection[str], tz: tzinfo | None):
        self.signals, self.profile, self.today, self.avoid = signals, profile, today, avoid
        self.days = [(day, r) for day, r in dated(records, tz) if day <= today]
        self.done_today = [r for day, r in self.days if day == today]
        # Task ids by how many days ago they were in the plan.
        self.offered = {(today - date.fromisoformat(day)).days: set(ids) for day, ids in offered.items()}

    # What has been offered or done lately

    def _lately(self, kind: str, of: str | None = None) -> set[int]:
        """How many days ago, up to a week, this was offered or done: a kind of task, or only one about `of`."""
        ago = {n for n, ids in self.offered.items()
               if any(tid.partition(":")[0] == kind and of in (None, tid.partition(":")[2]) for tid in ids)}
        if kind != "tactics":  # a puzzle has several tags, most of them by chance, so go by the plans alone
            ago |= {(self.today - day).days for day, r in self.days
                    if (about := _about(kind, r)) is not None and of in (None, about)}
        return {n for n in ago if n <= REMEMBER_DAYS}

    def _gap(self, kind: str, of: str | None = None) -> int:
        """Days since this was last offered or done, up to a week."""
        return min(self._lately(kind, of), default=REMEMBER_DAYS)

    def _each(self, kind: str) -> float:
        """Minutes for one of something: this student's own usual time once that's known, within reason."""
        usual = TYPICAL_MINUTES[kind]
        most = MOST_MINUTES.get(kind, MOST_MINUTES_OTHERWISE)
        timed = [min(r["seconds"] / 60, most) for _, r in self.days
                 if r["kind"] == kind and r.get("seconds") is not None and r["detail"].get("mode") not in
                 ("survival", "sprint")][-30:]
        return max(usual / 2, min(usual * 3, median(timed))) if len(timed) >= 10 else usual

    # The things there are to do

    def game(self) -> _Idea | None:
        bot = self.signals.opponent
        if bot is None:
            return None
        clock, minutes = GAME[self.profile.minutes]
        each, _, extra = clock.partition("+")
        title = f"Play {bot.name}, {each} min each" + (f" + {extra} sec a move" if extra else "")
        why = f"Rated about {bot.rating}. {bot.why or 'A real game is where all the practice comes together.'}"
        ask = {"bot": bot.id, "time": clock, **({"mode": bot.mode} if bot.mode else {})}
        return _Idea("game", "", f"/play/new?{urlencode(ask)}", minutes, 1,
                     lambda n: (title, why))

    def rest_from_games(self) -> bool:
        """Short days have no room for both a game and something new, so every third day goes without the game."""
        if self.profile.focus == "games" or self.profile.minutes > 20:
            return False
        lately = self._lately("game")
        return 0 not in lately and {1, 2} <= lately

    def finish(self) -> _Idea | None:
        """A won position they let slip, to play out. One a day at most: it's a game's worth of thinking."""
        waiting = self.signals.finish_due
        if waiting <= 0:
            return None
        return _Idea("finish", "", "/tactics/finish", self._each("finish"), 1,
                     lambda n: ("Finish off a win that got away",
                                f"You were winning it in one of your own games. {_due(waiting, 'position', n)}"))

    def reviews(self) -> list[_Idea]:
        """Everything due: the student's own mistakes, then whatever has the most waiting for the longest."""
        s = self.signals
        others = []
        for c in s.lines_due:
            if c.due > 0:
                others.append(_Idea("lines", c.course, f"/learn/courses/{c.course}", self._each("line"), c.due,
                                    lambda n, c=c: (f"Review {_n(n, f'{c.name} line')}", _due(c.due, "line", n)),
                                    c.due + self._gap("lines", c.course)))
        if s.openings_due > 0:
            others.append(_Idea("openings", "", "/learn/explorer", self._each("opening"), s.openings_due,
                                lambda n: (f"Practise {_n(n, 'opening')} from your repertoire",
                                           _due(s.openings_due, "opening", n)),
                                s.openings_due + self._gap("openings")))
        others.sort(key=lambda idea: -idea.score)
        if s.mistakes_due > 0:
            others.insert(0, _Idea("mistakes", "", "/tactics/mistakes", self._each("mistake"), s.mistakes_due,
                                   lambda n: (f"Fix {_n(n, 'mistake')} from your own games",
                                              _due(s.mistakes_due, "position", n))))
        return others

    def tactics(self) -> list[_Idea]:
        """Themes to practise and a mixed set, best first."""
        t = self.signals.tactics
        if t is None:
            return []
        level = f"around your rating of {t.rating}" if t.rating else "at your level"
        # By theme, with "" for a mixed set.
        weights = {"": 1.5}
        whys = {"": f"All sorts, {level}. As in a real game, nobody says what to look for."}
        success = {theme.theme: theme.success for theme in t.weak_themes}
        costly: set[str] = set()
        for place, w in enumerate(self.signals.weaknesses):
            if w.theme is None or w.theme in costly or (success.get(w.theme) or 0) >= STRONG:
                continue
            costly.add(w.theme)
            weights[w.theme] = 2 + (min(w.games, 6) / 2 if w.games else 1.5 if w.certain else 0) - min(place, 4) / 4
            if w.why or w.theme:
                whys[w.theme] = w.why or (f"These have cost you {_n(w.games, 'game')} lately." if w.games
                                          else "These keep coming up in your games.")
        for place, theme in enumerate(t.weak_themes):
            if (theme.success or 0) >= STRONG:
                continue
            weights[theme.theme] = weights.get(theme.theme, 0) + 2 - min(place, 4) / 4
            whys.setdefault(theme.theme, "One of the themes you find harder." if theme.success is None else
                            f"You solve {theme.success:.0%} of these at the first try, so there's room to grow.")
        if self.profile.focus == "blunders" and (success.get("hangingPiece") or 0) < STRONG:
            weights["hangingPiece"] = weights.get("hangingPiece", 0) + 2
            whys.setdefault("hangingPiece", "Spotting what's undefended is the first step to not leaving pieces there.")
        return self._best_first([
            _Idea("tactics", theme, f"/tactics/theme/{theme}" if theme else "/tactics/rated", self._each("tactic"), 100,
                  lambda n, theme=theme: (f"Solve {_n(n, 'puzzle')}: {theme_name(theme)}" if theme else
                                          f"Solve {_n(n, 'mixed puzzle')}", whys[theme]),
                  weight / (1 + len(self._lately("tactics", theme))))
            for theme, weight in weights.items()
        ])

    def learning(self) -> list[_Idea]:
        """New things, best first: what this student needs most, and hasn't been offered or done for longest."""
        s, focus, level = self.signals, self.profile.focus, self.profile.level
        weak = {w.area for w in s.weaknesses}
        ideas = []
        if (new := s.new_line) is not None and new.left > 0 and sum(c.due for c in s.lines_due) <= BACKLOG:
            what = f"Next up: {new.title}." if new.title else "One new line at a time is how it sticks."
            weight = 2 * (2 if focus == "openings" else 1) * (1.5 if "openings" in weak else 1)
            page = f"/learn/courses/{new.course}" + (f"?{urlencode({'line': new.line, 'mode': 'learn'})}" if new.line else "")
            if new.start:
                says = (("Pick an opening to learn",
                         "There's a short course on each of the main openings. Choose one, and learn its first line.")
                        if new.first else
                        ("Pick your next opening",
                         "You know every line of the courses you've begun. Choose another to go with them."))
                ideas.append(_Idea("new-line", "", "/learn/courses", 5, 1, lambda n: says, weight * self._gap("new-line")))
            else:
                ideas.append(_Idea("new-line", new.course, page, 5, 1,
                                   lambda n: (f"Learn a new {new.name} line", f"{what} {new.left} still to learn."),
                                   weight * self._gap("new-line")))
        finished = {r["detail"].get("lesson") for _, r in self.days if r["kind"] == "lesson"}
        if (lesson := s.lesson) is not None and lesson.id not in finished:
            weight = {"new": 4, "some": 2.5, "club": 1}[level]
            ideas.append(_Idea("lesson", lesson.id, f"/learn/basics/{lesson.id}",
                               lesson.minutes or TYPICAL_MINUTES["lesson"], 1,
                               lambda n: (f"Lesson: {lesson.title}", lesson.why or "The next one in the fundamentals."),
                               weight * self._gap("lesson")))
        if (drill := s.drill) is not None:
            weight = 2 * (2 if focus == "endgames" else 1) * (1.5 if "endgames" in weak else 1)
            weight *= 1.5 if drill.due else 1
            endgame = drill.kind == "endgame"
            why = drill.why or ("An endgame to know by heart." if endgame else
                                "Once you know the pattern, you'll start to see it in your games.")
            ideas.append(_Idea(drill.kind, drill.id, f"/learn/{'endgames' if endgame else 'mates'}/{drill.id}",
                               self._each(drill.kind), 1,
                               lambda n: (f"{'Endgame' if endgame else 'Checkmate'}: {drill.title}", why),
                               weight * min(self._gap("endgame"), self._gap("mate"))))
        if (vision := s.vision) is not None:
            weight = {"new": 2, "some": 1, "club": 0.5}[level] * (1.5 if focus == "blunders" else 1)
            ideas.append(_Idea("vision", vision.id, f"/learn/vision/{vision.id}",
                               vision.minutes or self._each("vision"), 1,
                               lambda n: (f"Board vision: {vision.title}",
                                          vision.why or "A quick drill to help you see the whole board."),
                               weight * self._gap("vision")))
        if s.safe_ready >= SAFE_ROUND:
            weight = 1.5 * (2 if focus == "blunders" else 1)
            ideas.append(_Idea("safe", "", "/tactics/safe", self._each("safe"), 1,
                               lambda n: ("A round of Safe or not",
                                          "Moves from your own games. Would each have been safe to play?"),
                               weight * self._gap("safe")))
        if s.spot_ready:
            weight = 1.5 if focus in ("tactics", "games") else 1
            ideas.append(_Idea("spot", "", "/tactics/spot", self._each("spot"), 1,
                               lambda n: ("Is there a tactic? Ten positions",
                                          "Some hold a tactic and some don't. As in a game, nobody says which."),
                               weight * self._gap("spot")))
        return self._best_first(ideas)

    def _best_first(self, ideas: list[_Idea]) -> list[_Idea]:
        # What the student has just asked to change goes to the back.
        return sorted(ideas, key=lambda idea: -idea.score * (0.1 if idea.id in self.avoid else 1))

    # Fitting them in

    def plan(self, keep: Sequence[Task] = (), made: str = "") -> list[Task]:
        """Today's tasks, after the ones to `keep`."""
        left: float = self.profile.minutes - sum(t.minutes for t in keep)
        kept_kinds = {t.kind for t in keep}
        kept_ids = {t.id for t in keep}
        chosen: list[tuple[_Idea, int]] = []  # with how many to do

        def room() -> int:
            return MAX_TASKS[self.profile.minutes] - len(keep) - len(chosen)

        def spare() -> float:
            return left - sum(math.ceil(idea.each * n) for idea, n in chosen)

        def take(idea: _Idea, most_minutes: float, fewest: int = 1) -> int:
            """Put as much of it in the plan as fits, and return the minutes that takes: 0 if it doesn't fit."""
            n = min(idea.most, int(min(most_minutes, spare()) / idea.each))
            if room() <= 0 or n < fewest:
                return 0
            chosen.append((idea, n))
            return math.ceil(idea.each * n)

        def grow(kinds: Collection[str], most: Callable[[_Idea], int]) -> None:
            """Give the time that's left to tasks already in the plan, one more at a time to each in turn."""
            growing = True
            while growing:
                growing = False
                for i, (idea, n) in enumerate(chosen):
                    more = math.ceil(idea.each * (n + 1)) - math.ceil(idea.each * n)
                    if idea.kind in kinds and n < min(idea.most, most(idea)) and more <= spare():
                        chosen[i] = (idea, n + 1)
                        growing = True

        game = self.game() if "game" not in kept_kinds else None
        if game and not self.rest_from_games():
            take(game, spare())

        tactics = self.tactics() if "tactics" not in kept_kinds else []
        for_tactics = math.ceil(FEWEST_TACTICS * tactics[0].each) if tactics else 0

        reviews = [idea for idea in self.reviews() if idea.id not in kept_ids]
        long_day = self.profile.minutes >= 45
        finish = self.finish() if "finish" not in kept_kinds else None
        if finish and self._gap("finish") > 1 and finish.id not in self.avoid:
            # Not if that and a few tactics would be the whole of a very short day.
            beside = spare() - for_tactics - finish.each
            if len(keep) + len(chosen) + 2 >= MIN_TASKS or any(idea.each <= beside for idea in reviews):
                take(finish, spare() - for_tactics)
        finishing = "finish" in kept_kinds or any(idea is finish for idea, _ in chosen)

        share = max(2.0, spare() * (0.5 if self.profile.focus == "blunders" else 0.4))
        # Two kinds of review at most to begin with, and the first leaves some of the time to the second. (A won position
        # is one of the two on a long day, so that there's still a place for something new.)
        first = reviews[:1 if long_day and finishing else 2]
        for i, idea in enumerate(first):
            leave_some = i == 0 and len(first) > 1 and share >= idea.each + reviews[1].each
            share -= take(idea, min(share * 0.6 if leave_some else share, spare() - for_tactics))

        if tactics:
            take(tactics[0], for_tactics)

        learning = [idea for idea in self.learning() if idea.id not in kept_ids]
        wanted = 2 if long_day else 1
        wanted -= sum(t.kind in LEARNING for t in keep) + finishing  # which takes about as long
        for idea in learning:
            if wanted > 0 and take(idea, spare()):
                wanted -= 1

        # Whatever else there is, if that's too few tasks, or once they've grown and there's still time left: more
        # reviews, a game on a rest day, more to learn, or a second set of puzzles.
        others = [*reviews, *([finish] if finish else ()), *([game] if game else ()), *learning, *tactics[1:2]]

        def add(needed: Callable[[], bool]) -> None:
            for idea in others:
                if needed() and not any(idea is already for already, _ in chosen):
                    fewest = FEWEST_TACTICS if idea.kind == "tactics" else 1
                    take(idea, math.ceil(idea.each * fewest), fewest)

        most_tactics = MOST_TACTICS[self.profile.minutes] * (1.5 if self.profile.focus == "tactics" else 1)

        def grow_all() -> None:
            grow(("tactics",), lambda idea: int(most_tactics / max(1, idea.each)))
            grow(REVIEWS, lambda idea: idea.most)

        add(lambda: len(keep) + len(chosen) < MIN_TASKS)
        grow_all()
        add(lambda: spare() >= 5)
        grow_all()

        order = {kind: i for i, kind in enumerate((*REVIEWS, "tactics", "game", *LEARNING))}
        chosen.sort(key=lambda pick: order[pick[0].kind])
        return [*keep, *(self._task(idea, n, made) for idea, n in chosen)]

    def _task(self, idea: _Idea, n: int, made: str) -> Task:
        title, why = idea.words(n)
        # What's due now leaves out what has been reviewed already today. Anything else done today counts.
        skip = _count(idea.kind, idea.of, self.done_today, made) if idea.kind in REVIEWS else 0
        # A theme's puzzles come as a set of that many, so the task has an end.
        page = f"{idea.page}?count={n}" if idea.page.startswith("/tactics/theme/") else idea.page
        return Task(idea.id, idea.kind, title, why, math.ceil(idea.each * n), n, page, idea.of, skip)

    def extra(self, planned: Collection[str], made: str) -> Task | None:
        """One more thing for after the plan, if the student feels like it: light, and not one of today's tasks."""
        ideas = []
        if self.signals.tactics is not None:
            ideas = [
                _Idea("run", "survival", "/tactics/survival", TYPICAL_MINUTES["run"], 1,
                      lambda n: ("A round of Survival", "See how far you get before three misses.")),
                _Idea("run", "sprint", "/tactics/sprint", 3, 1,
                      lambda n: ("A quick Sprint", "As many puzzles as you can in three minutes.")),
            ]
        ideas += [idea for idea in self.learning() if idea.kind in ("vision", "safe", "spot")]
        if (game := self.game()) is not None:
            ideas.append(game)
        ideas = [idea for idea in ideas if idea.id not in planned]
        if not ideas:
            return None
        idea = max(ideas, key=lambda idea: self._gap(idea.kind, idea.of or None))
        task = self._task(idea, 1, made)
        return replace(task, skip=_count(idea.kind, idea.of, self.done_today, made))


# --- The plan for the day --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    day: str  # the student's local day, "2026-12-26"
    made: str  # ISO time, UTC
    tasks: tuple[Task, ...]
    extra: Task | None = None  # offered when the rest is done
    offered: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # earlier days' task ids, for variety


def make_plan(signals: Signals, profile: Profile, records: Sequence[Mapping[str, Any]], now: datetime,
              tz: tzinfo | None = None, before: Plan | None = None, different: bool = True) -> Plan:
    """A plan for the day `now` is in. `before` is the last one: for variety if it's from an earlier day. If it's
    today's, what's finished is kept, and unless `different` is off, the rest is changed where it can be."""
    today, made = local_today(now, tz), iso(now)
    offered = dict(before.offered) if before else {}
    keep: list[Task] = []
    avoid: set[str] = set()
    if before and before.day == today.isoformat():
        done_today = [r for day, r in dated(records, tz) if day == today]
        keep = [t for t in before.tasks if _count(t.kind, t.of, done_today, before.made) - t.skip >= t.amount]
        avoid = {t.id for t in before.tasks if different} - {t.id for t in keep}
    elif before:
        offered[before.day] = tuple(t.id for t in before.tasks)
    # Only the last week matters. (A day after today is from before the student flew west, or fixed the clock.)
    earliest = (today - timedelta(days=REMEMBER_DAYS)).isoformat()
    offered = {day: ids for day, ids in offered.items() if earliest <= day < today.isoformat()}
    planner = _Planner(signals, profile, records, today, offered, avoid, tz)
    if keep:
        # Kept tasks go on counting from when they were made.
        made = before.made
    return Plan(today.isoformat(), made, tuple(planner.plan(keep, made)), None, offered)


def view(plan: Plan, records: Sequence[Mapping[str, Any]], signals: Signals | None = None,
         tz: tzinfo | None = None) -> dict[str, Any]:
    """The plan with how much of it is done, for the page:

        day, minutes (the whole plan's), done and total (tasks), finished, next (the id of the first task not done,
        or None), text, tasks [..] and extra (a task, or None until the plan is finished), where a task has
        id, kind, title, why, minutes, amount, done (never more than amount), complete, page

    With `signals`, a review task asks for no more than is still due: a puzzle the student has since deleted
    can't be done."""
    today = [r for day, r in dated(records, tz) if day.isoformat() == plan.day]
    due = None
    if signals is not None:
        due = {"mistakes": signals.mistakes_due, "finish": signals.finish_due, "openings": signals.openings_due,
               **{f"lines:{c.course}": c.due for c in signals.lines_due}}

    def show(task: Task) -> dict[str, Any] | None:
        done = max(0, _count(task.kind, task.of, today, plan.made) - task.skip)
        amount = task.amount
        if due is not None and task.kind in REVIEWS:
            amount = min(amount, done + due.get(task.id, 0))
        if amount == 0:
            return None
        return {
            **{k: getattr(task, k) for k in ("id", "kind", "title", "why", "minutes", "page")},
            "amount": amount, "done": min(done, amount), "complete": done >= amount,
        }

    tasks = [shown for t in plan.tasks if (shown := show(t)) is not None]
    complete = sum(t["complete"] for t in tasks)
    finished = bool(plan.tasks) and complete == len(tasks)
    left = sum(math.ceil(t["minutes"] * (1 - t["done"] / t["amount"])) for t in tasks)
    if not plan.tasks:
        text = "Nothing's planned yet. Play a game, and the plan will grow from there."
    elif finished:
        text = "That's today's plan done. Nice work."
    elif complete:
        text = f"{complete} of {len(tasks)} done, about {_n(left, 'minute')} to go."
    else:
        text = f"{_n(len(tasks), 'thing')} for today, about {_n(left, 'minute')}."
    return {
        "day": plan.day,
        "minutes": sum(t["minutes"] for t in tasks),
        "done": complete,
        "total": len(tasks),
        "finished": finished,
        "next": next((t["id"] for t in tasks if not t["complete"]), None),
        "text": text,
        "tasks": tasks,
        "extra": show(plan.extra) if finished and plan.extra else None,
    }


class TodayStore:
    """Today's plan, kept in progress/today.json."""

    def __init__(self, path: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC),
                 tz: tzinfo | None = None):
        self.path = path
        self.clock = clock
        self.tz = tz  # None: the zone this computer is set to
        self.plan = self._load()

    def _load(self) -> Plan | None:
        try:
            data = read_json(self.path, {})
            if data.get("version") != VERSION:
                return None
            extra = data["extra"]
            return Plan(date.fromisoformat(data["day"]).isoformat(), data["made"],
                        tuple(Task(**t) for t in data["tasks"]), Task(**extra) if extra else None,
                        {date.fromisoformat(day).isoformat(): tuple(ids) for day, ids in data["offered"].items()})
        except (ValueError, TypeError, KeyError, AttributeError):
            return None  # a plan is easily made again, so one that can't be read isn't worth stopping for

    def _save(self, plan: Plan) -> None:
        self.plan = plan
        write_json(self.path, {"version": VERSION, **asdict(plan)})

    def get(self, signals: Signals, profile: Profile, records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Today's plan with how much is done (see `view`), made now if there isn't one for today yet."""
        now = self.clock()
        if self.plan is None or self.plan.day != local_today(now, self.tz).isoformat() or not self.plan.tasks:
            self._make(signals, profile, records, now)
        shown = view(self.plan, records, signals, self.tz)
        if shown["finished"] and self.plan.extra is None:
            planner = _Planner(signals, profile, records, local_today(now, self.tz), self.plan.offered, (), self.tz)
            if (extra := planner.extra({t.id for t in self.plan.tasks}, self.plan.made)) is not None:
                self._save(replace(self.plan, extra=extra))
                shown = view(self.plan, records, signals, self.tz)
        return shown

    def remake(self, signals: Signals, profile: Profile, records: Sequence[Mapping[str, Any]],
               different: bool = True) -> dict[str, Any]:
        """Another plan for today: a different one because the student asked, or (`different` off) one that fits the
        profile they've just changed. What's finished stays."""
        self._make(signals, profile, records, self.clock(), different)
        return self.get(signals, profile, records)

    def _make(self, signals: Signals, profile: Profile, records: Sequence[Mapping[str, Any]], now: datetime,
              different: bool = True) -> None:
        plan = make_plan(signals, profile, records, now, self.tz, self.plan, different)
        if plan.tasks:
            self._save(plan)
        else:
            self.plan = plan  # nothing to plan with yet, so it isn't written down and the next look tries again
