"""Am I getting better? The streak, the weekly goal, the calendar, totals, chart data and milestones.

Everything here is worked out from the activity log (app/activity.py) when it's asked for, so there's nothing to keep
in step. Only the days milestones were reached are kept (MilestoneBook), because a rating can fall again and a
milestone shouldn't.

A day is the student's own, midnight to midnight where they are. Records are stored in UTC and turned into local
dates one by one, and everything after that counts dates, never hours: when the clocks change a day has 23 or 25 of
them. Every function takes the time zone (`tz`); None means the one this computer is set to.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from .puzzles import MASTERED_STREAK
from .storage import opened, write_json

Records = Iterable[Mapping[str, Any]]
RatingHistory = Iterable[tuple[str, float]]  # (ISO time, the rating from then on), oldest first

ONE_DAY = timedelta(days=1)
KIND_ORDER = ("game", "tactic", "run", "mistake", "safe", "spot", "line", "opening", "endgame", "finish", "mate",
              "lesson", "vision", "guess")

# About how many minutes each thing takes: for planning a day, and for records that don't say how long they took.
TYPICAL_MINUTES = {"game": 15, "tactic": 1, "mistake": 1, "line": 2, "opening": 2, "endgame": 5, "finish": 6,
                   "mate": 3, "lesson": 6, "vision": 2, "run": 4, "safe": 4, "spot": 6, "guess": 15}
# The most one record can count for: past this, the page was left open.
MOST_MINUTES = {"game": 90, "lesson": 30, "endgame": 30, "finish": 30, "safe": 20, "spot": 30, "guess": 90}
MOST_MINUTES_OTHERWISE = 10
RUN_MODES = ("survival", "sprint")


def day_of(at: str, tz: tzinfo | None = None) -> date:
    """The student's day a stored time falls on."""
    return datetime.fromisoformat(at).astimezone(tz).date()


def local_today(now: datetime, tz: tzinfo | None = None) -> date:
    return now.astimezone(tz).date()


def dated(records: Records, tz: tzinfo | None = None) -> list[tuple[date, Mapping[str, Any]]]:
    """Each record with its day, oldest first."""
    return [(day_of(r["at"], tz), r) for r in sorted(records, key=lambda r: r["at"])]


def minutes_of(record: Mapping[str, Any]) -> float:
    """About how long something took. The puzzles in a Survival or Sprint run count nothing themselves, because the
    run's own record has the time for all of them."""
    kind = record["kind"]
    if kind == "tactic" and record["detail"].get("mode") in RUN_MODES:
        return 0
    if record.get("seconds") is None:
        return TYPICAL_MINUTES.get(kind, 0)
    return min(record["seconds"] / 60, MOST_MINUTES.get(kind, MOST_MINUTES_OTHERWISE))


def _whole(minutes: float, anything: bool) -> int:
    """Whole minutes, but never 0 when something was done."""
    return max(round(minutes), 1 if anything else 0)


# --- Streak, week and calendar ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Streak:
    current: int  # days in a row up to today, or up to yesterday while today is still to come
    longest: int
    today: bool  # whether anything has been done today
    last: date | None  # the last day anything was done
    text: str


def streak(records: Records, today: date, tz: tzinfo | None = None) -> Streak:
    """Days in a row with something done. Today not being done yet doesn't break it."""
    # A day after today can only come from a clock that was wrong.
    days = {day for day, _ in dated(records, tz) if day <= today}
    longest = max((n for _, n in _runs(days)), default=0)
    done_today = today in days
    current, day = 0, today if done_today else today - ONE_DAY
    while day in days:
        current, day = current + 1, day - ONE_DAY
    in_a_row = f"{current} {'day' if current == 1 else 'days'} in a row"
    if done_today:
        text = "You've started a new streak today." if current == 1 else f"{in_a_row}."
    elif current:
        text = f"Anything you do today makes it {current + 1} days in a row."
    else:
        text = "Whatever you do today starts a new streak."
    return Streak(current, longest, done_today, max(days, default=None), text)


def _runs(days: Iterable[date]) -> list[tuple[date, int]]:
    """Every active day in order, and how many days in a row it makes."""
    out: list[tuple[date, int]] = []
    for day in sorted(days):
        in_a_row = out[-1][1] + 1 if out and out[-1][0] == day - ONE_DAY else 1
        out.append((day, in_a_row))
    return out


@dataclass(frozen=True)
class Week:
    start: date  # the Monday
    done: tuple[bool, ...]  # Monday to Sunday: whether anything was done
    days: int
    days_goal: int
    minutes: int  # about
    minutes_goal: int
    met: bool  # the goal is the number of days; the minutes are there for interest
    text: str


def week(records: Records, today: date, days_goal: int, minutes_a_day: int, tz: tzinfo | None = None) -> Week:
    """This week (Monday to Sunday) against the goal from the profile."""
    start = today - timedelta(days=today.weekday())
    this_week = [(day, r) for day, r in dated(records, tz) if start <= day <= today]
    active = {day for day, _ in this_week}
    done = tuple(start + timedelta(days=n) in active for n in range(7))
    days = sum(done)
    goal = f"{days_goal} {'day' if days_goal == 1 else 'days'}"
    if days >= days_goal:
        text = f"Weekly goal reached: {days} {'day' if days == 1 else 'days'}."
    elif days:
        text = f"{days} of {goal} this week."
    else:
        text = f"Your goal is {goal} this week."
    minutes = _whole(sum(minutes_of(r) for _, r in this_week), bool(this_week))
    return Week(start, done, days, days_goal, minutes, days_goal * minutes_a_day, days >= days_goal, text)


@dataclass(frozen=True)
class Day:
    day: date
    count: int  # things finished
    minutes: int  # about


def calendar(records: Records, today: date, weeks: int = 12, tz: tzinfo | None = None) -> list[Day]:
    """Every day of the last `weeks` weeks, this one included, from a Monday up to today."""
    start = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
    counts: Counter[date] = Counter()
    minutes: Counter[date] = Counter()
    for day, record in dated(records, tz):
        counts[day] += 1
        minutes[day] += minutes_of(record)
    days = [start + timedelta(days=n) for n in range((today - start).days + 1)]
    return [Day(day, counts[day], _whole(minutes[day], counts[day] > 0)) for day in days]


# --- Totals by kind --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class KindTotal:
    kind: str
    count: int
    minutes: int  # about
    success: float | None  # 0 to 1, or None where there's nothing to pass or fail


def _score(record: Mapping[str, Any]) -> float | None:
    """1 for a success, 0 for a miss, and half for a drawn game, as in a tournament. None if it doesn't count either
    way: a game from a position that was set up may have been won before it began, runs and vision drills have a score
    instead, a lesson can only be finished, a line's first run-through has the moves shown, and a tactic they've answered
    before isn't a first try. A round of Safe or not, or of Is there a tactic, counts for the share of it that was right."""
    if record["kind"] == "game":
        if record["detail"].get("set_position"):
            return None
        return 0.5 if record["ok"] is None else float(record["ok"])
    detail = record["detail"]
    if record["kind"] in ("safe", "spot"):
        right, of = detail.get("right"), detail.get("of")
        whole = isinstance(right, int) and isinstance(of, int) and 0 <= right <= of and of > 0
        return right / of if whole else None
    if record["ok"] is None or record["kind"] in ("run", "lesson", "vision") or detail.get("mode") == "learn":
        return None
    if record["kind"] == "tactic" and detail.get("again"):
        return None
    return float(record["ok"])


def _totals(records: list[Mapping[str, Any]]) -> list[KindTotal]:
    out = []
    for kind in KIND_ORDER:
        mine = [r for r in records if r["kind"] == kind]
        if not mine:
            continue
        scores = [s for r in mine if (s := _score(r)) is not None]
        out.append(KindTotal(kind, len(mine), _whole(sum(map(minutes_of, mine)), True),
                             round(sum(scores) / len(scores), 3) if scores else None))
    return out


def totals(records: Records, today: date, tz: tzinfo | None = None) -> dict[str, list[KindTotal]]:
    """What was done, by kind, over the last 7 days ("week"), the last 30 ("month"), and "all" time. Today counts as
    one of the days. Kinds with nothing done are left out."""
    days = dated(records, tz)

    def last(n: int) -> list[Mapping[str, Any]]:
        return [r for day, r in days if today - timedelta(days=n) < day <= today]

    return {"week": _totals(last(7)), "month": _totals(last(30)), "all": _totals([r for _, r in days])}


# --- Charts ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Point:
    day: date
    value: float


@dataclass(frozen=True)
class Series:
    points: tuple[Point, ...]  # oldest first
    best: float | None
    latest: float | None


ACCURACY_WINDOW = 10  # games in the running average
THREATS_ASKED = 2  # fewer threat checks than this in a game, and its share spotted says nothing


def _series(points: Iterable[Point]) -> Series:
    points = tuple(points)
    return Series(points, max((p.value for p in points), default=None), points[-1].value if points else None)


def tactics_history(records: Records) -> list[tuple[str, float]]:
    """The tactics rating after each rated puzzle, from the log."""
    return [(r["at"], r["detail"]["rating"]) for r in sorted(records, key=lambda r: r["at"])
            if r["kind"] == "tactic" and r["detail"].get("mode") == "rated" and r["detail"].get("rating") is not None]


def _last_each_day(history: RatingHistory, tz: tzinfo | None) -> Series:
    by_day = {day_of(at, tz): rating for at, rating in sorted(history)}
    return _series(Point(day, rating) for day, rating in by_day.items())


def recent_change(history: RatingHistory, today: date, days: int = 30, tz: tzinfo | None = None) -> float | None:
    """How far a rating has moved in the last `days`: from where it stood when they began, or from its first day if
    that's later. None if there's nothing to compare."""
    points = _last_each_day(history, tz).points
    before = [p for p in points if p.day <= today - timedelta(days=days)]
    start = before[-1] if before else points[0] if points else None
    return None if start is None or start is points[-1] else points[-1].value - start.value


def _best_each_day(records: list[tuple[date, Mapping[str, Any]]], mode: str) -> Series:
    by_day: dict[date, float] = {}
    for day, r in records:
        if r["kind"] == "run" and r["detail"].get("mode") == mode and r["detail"].get("score") is not None:
            by_day[day] = max(by_day.get(day, 0), r["detail"]["score"])
    return _series(Point(day, score) for day, score in by_day.items())


def _running_average(values: list[tuple[date, float]], window: int, fewest: int = 1) -> list[Point]:
    out = []
    for i, (day, _) in enumerate(values):
        recent = [v for _, v in values[max(0, i + 1 - window):i + 1]]
        if len(recent) >= fewest:
            out.append(Point(day, round(sum(recent) / len(recent), 1)))
    return out


def charts(records: Records, playing: RatingHistory = (), tactics: RatingHistory | None = None,
           tz: tzinfo | None = None) -> dict[str, Series]:
    """The lines on the Progress page. `playing` is the playing rating's history, from whoever works it out; the
    tactics rating comes from the log unless its history is given.

    Ratings have a point per day (the last of the day), survival and sprint too (the best of the day). "accuracy" has
    a point per game, so a day can have several (but none for one from a position that was set up), and
    "accuracy_average" runs over the last ten games. "threats" is the share of a coached game's threat checks that
    were spotted at the first try, a point for each game that asked at least THREATS_ASKED of them, and
    "threats_average" runs over the last ten of those."""
    records = list(records)
    days = dated(records, tz)
    accuracy = [(day, r["detail"]["accuracy"]) for day, r in days
                if r["kind"] == "game" and r["detail"].get("accuracy") is not None
                and not r["detail"].get("set_position")]
    threats = [(day, 100 * r["detail"].get("threats_spotted", 0) / r["detail"]["threats"]) for day, r in days
               if r["kind"] == "game" and (r["detail"].get("threats") or 0) >= THREATS_ASKED]
    return {
        "tactics": _last_each_day(tactics_history(records) if tactics is None else tactics, tz),
        "playing": _last_each_day(playing, tz),
        "accuracy": _series(Point(day, value) for day, value in accuracy),
        "accuracy_average": _series(_running_average(accuracy, ACCURACY_WINDOW)),
        "threats": _series(Point(day, value) for day, value in threats),
        "threats_average": _series(_running_average(threats, ACCURACY_WINDOW)),
        "survival": _best_each_day(days, "survival"),
        "sprint": _best_each_day(days, "sprint"),
    }


# --- Milestones ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CourseState:
    name: str
    total: int  # lines in the course
    learned: int
    mastered: int


@dataclass(frozen=True)
class Facts:
    """What the milestones need that isn't in the log. One that's missing leaves out the milestones about it."""

    mistakes_fixed: int = 0  # PuzzleStore.summary()["mastered"]; the log knows only the reviews since it began
    courses: tuple[CourseState, ...] = ()
    mates: frozenset[str] = frozenset()  # the id of every checkmate pattern (`pattern` in the log)
    endgames: frozenset[str] = frozenset()  # of every basic endgame drill (`drill` in the log)
    lessons: frozenset[str] = frozenset()  # and of every fundamentals lesson


@dataclass(frozen=True)
class Milestone:
    id: str
    group: str  # "play", "tactics", "learn" or "habit"
    title: str
    description: str
    value: float  # the best so far
    goal: float
    fraction: float  # how far along, 0 to 1
    note: str  # the same in words, such as "34 of 50"; "" before there's anything to say
    reached: date | None


# A rating starts from a guess and means little until it has settled, so its milestones wait for this many puzzles, or
# games. (Ten games is about when PlayRating in bots.py calls itself settled.)
SETTLED_PUZZLES = 20
SETTLED_GAMES = 10
REAL_GAME = 15  # moves: a quick checkmate says little about how accurate someone is
ON_YOUR_OWN = ("graded", "unassisted")  # no hints, warnings or take-backs
WEAKEST_BOT = 400  # about: where the climb through the bots begins


def _distinct(days: list[tuple[date, Mapping[str, Any]]], kind: str, key: str, wanted: frozenset[str]) -> list[Point]:
    """How many of `wanted` have been done, each time another one is."""
    done: set[str] = set()
    out = []
    for day, r in days:
        item = r["detail"].get(key)
        if r["kind"] == kind and r["ok"] and item in wanted and item not in done:
            done.add(item)
            out.append(Point(day, len(done)))
    return out


def _fixed(days: list[tuple[date, Mapping[str, Any]]]) -> list[Point]:
    """How many mistakes are fixed for good after each review: solved at the first try enough times in a row that
    they won't be back for a month (the same rule as the puzzles'). A puzzle solved again on a day it's already been
    tried is practice, so it adds nothing; a miss always starts it over."""
    in_a_row: Counter[str] = Counter()
    tried: dict[str, date] = {}  # the last day each was tried
    out = []
    for day, r in days:
        if r["kind"] == "mistake":
            puzzle = r["detail"].get("puzzle")
            if not r["ok"]:
                in_a_row[puzzle] = 0
            elif tried.get(puzzle) != day:
                in_a_row[puzzle] += 1
            tried[puzzle] = day
            out.append(Point(day, sum(n >= MASTERED_STREAK for n in in_a_row.values())))
    return out


def milestones(records: Records, today: date, facts: Facts = Facts(), playing: RatingHistory | None = None,
               tactics: RatingHistory | None = None, known: Mapping[str, date] | None = None,
               tz: tzinfo | None = None) -> list[Milestone]:
    """Every milestone, with the progress towards it and the day it was reached.

    `known` has the days already on record (MilestoneBook.reached): those stay reached whatever happens since. For
    the ones about `facts`, which have no dates, the day is today when they first turn out to be reached. Without a
    `playing` history the milestones about that rating are left out."""
    records = list(records)
    days = dated(records, tz)
    known = known or {}
    out: list[Milestone] = []

    def add(mid: str, group: str, title: str, description: str, goal: float, points: Iterable[Point],
            note: Callable[[float], str], start: float = 0) -> None:
        points = [p for p in points if p.day <= today]
        value = max((p.value for p in points), default=0)
        reached = known.get(mid) or next((p.day for p in points if p.value >= goal), None)
        fraction = 1.0 if reached else max(0.0, min(1.0, (value - start) / (goal - start))) if goal > start else 0.0
        out.append(Milestone(mid, group, title, description, value, goal, round(fraction, 3),
                             note(value) if points else "", reached))

    def of(goal: int, things: str = "") -> Callable[[float], str]:
        return lambda value: f"{value:g} of {goal}{things and ' ' + things}"

    def best(value: float) -> str:
        return f"Best so far: {value:g}"

    # Playing
    # One from a position that was set up can be easy to win, and to play accurately, so it earns none of these.
    games = [(day, r["detail"]) for day, r in days if r["kind"] == "game" and not r["detail"].get("set_position")]
    own = [(day, g) for day, g in games if g.get("mode") in ON_YOUR_OWN]
    # A game played on from an opening or a position may have started out won, so beating the bot in it doesn't count.
    won = [(day, g) for day, g in games if g.get("result") == "win" and not g.get("started_from")]
    wins = [(day, g) for day, g in won if g.get("mode") in ON_YOUR_OWN]
    add("first-win", "play", "First win", "Win a game against any bot, from the first move.", 1,
        [Point(day, 1) for day, g in won], of(1))
    for rating, title in ((800, "Up and running"), (1000, "Four figures"), (1200, "Climbing"), (1400, "Tough to beat"),
                          (1600, "Giant killer")):
        add(f"beat-{rating}", "play", title,
            f"Beat a bot rated {rating} or more on your own: a graded or unassisted game, so no hints or take-backs.",
            rating, [Point(day, g["opponent_rating"]) for day, g in wins if g.get("opponent_rating")],
            lambda value: f"Best win so far: {value:g}", start=WEAKEST_BOT)
    colours: set[str] = set()
    both = []
    for day, g in wins:
        if (g.get("opponent_rating") or 0) >= 1000 and g.get("side"):
            colours.add(g["side"])
            both.append(Point(day, len(colours)))
    add("both-colours", "play", "Either side of the board",
        "Beat bots rated 1000 or more with White and with Black, on your own.", 2, both, of(2, "colours"))
    long = [(day, g) for day, g in own if (g.get("moves") or 0) >= REAL_GAME and g.get("accuracy") is not None]
    add("clean-game", "play", "A clean game",
        f"Play a game of {REAL_GAME} moves or more on your own with 85% accuracy and no blunders.", 85,
        [Point(day, g["accuracy"]) for day, g in long if g.get("blunders") == 0],
        lambda value: f"Best without a blunder: {value:g}%")
    add("steady", "play", "Steady hands",
        f"Average 75% accuracy over {ACCURACY_WINDOW} games in a row, each {REAL_GAME} moves or more and on your own.",
        75, _running_average([(day, g["accuracy"]) for day, g in long], ACCURACY_WINDOW, fewest=ACCURACY_WINDOW),
        lambda value: f"Best average so far: {value:g}%")
    if playing is not None:
        playing = sorted(playing)
        for rating in (1000, 1200, 1400):
            add(f"playing-{rating}", "play", f"Playing rating {rating}",
                f"Bring your playing rating up to {rating}, with at least {SETTLED_GAMES} rated games played.", rating,
                [Point(day_of(at, tz), r) for at, r in playing[SETTLED_GAMES - 1:]], best,
                start=playing[0][1] if playing else 0)

    # Tactics
    rated = sorted(tactics_history(records) if tactics is None else tactics)
    began = rated[0][1] if rated else 0
    for rating, title in ((1200, "Sharp eyes"), (1400, "Sharper still"), (1600, "Razor sharp")):
        add(f"tactics-{rating}", "tactics", title,
            f"Bring your tactics rating up to {rating}, with at least {SETTLED_PUZZLES} rated puzzles done.", rating,
            [Point(day_of(at, tz), r) for at, r in rated[SETTLED_PUZZLES - 1:]], best, start=began)
    for mode, name, scores in (("survival", "Survival", (15, 30)), ("sprint", "Sprint", (10, 20))):
        for score in scores:
            add(f"{mode}-{score}", "tactics", f"{name}: {score}", f"Solve {score} puzzles in one {name} run.", score,
                [Point(day, r["detail"].get("score") or 0) for day, r in days
                 if r["kind"] == "run" and r["detail"].get("mode") == mode], best)
    fixed = _fixed(days) + ([Point(today, facts.mistakes_fixed)] if facts.mistakes_fixed else [])
    for count, title in ((10, "Lessons learned"), (50, "Never again")):
        add(f"mistakes-{count}", "tactics", title,
            f"Fix {count} of your own mistakes for good: each solved at the first try {MASTERED_STREAK} times in a row, "
            "days apart.", count, fixed, of(count))

    # Learning
    courses = [c for c in facts.courses if c.total > 0]
    for mid, title, description, field in (
        ("course-learned", "Course finished", "Learn every line of an opening course.", "learned"),
        ("course-mastered", "Know it cold",
         f"Play every line of a course from memory {MASTERED_STREAK} times in a row without a mistake, days apart.",
         "mastered"),
    ):
        if courses:
            closest = max(courses, key=lambda c: getattr(c, field) / c.total)
            add(mid, "learn", title, description, closest.total, [Point(today, getattr(closest, field))],
                lambda value, c=closest: f"{c.name}: {value:g} of {c.total} lines")
    for mid, title, description, kind, key, wanted in (
        ("mates", "Checkmate artist", "Solve a drill for every basic checkmate pattern.", "mate", "pattern",
         facts.mates),
        ("endgames", "Safe hands", "Reach the goal of every basic endgame drill.", "endgame", "drill", facts.endgames),
        ("lessons", "Solid foundations", "Finish every fundamentals lesson.", "lesson", "lesson", facts.lessons),
    ):
        if wanted:
            add(mid, "learn", title, description, len(wanted), _distinct(days, kind, key, wanted), of(len(wanted)))

    # Habit
    active = _runs({day for day, _ in days})
    add("streak-7", "habit", "A full week", "Do something 7 days in a row.", 7,
        [Point(day, n) for day, n in active], lambda value: f"Longest so far: {value:g}")
    add("days-50", "habit", "Fifty days", "Practise on 50 different days. Gaps are fine.", 50,
        [Point(day, n) for n, (day, _) in enumerate(active, 1)], of(50))
    return out


class MilestoneBook:
    """The day each milestone was reached, kept in progress/milestones.json."""

    def __init__(self, path: Path):
        self.path = path
        self.reached: dict[str, date] = opened(path, {}, lambda data: {
            mid: date.fromisoformat(day) for mid, day in data.get("reached", {}).items()
        })

    def record(self, found: list[Milestone]) -> list[str]:
        """Write down any that have just been reached, and return their ids (to celebrate)."""
        new = {m.id: m.reached for m in found if m.reached and m.id not in self.reached}
        if new:
            self.reached |= new
            days = {mid: day.isoformat() for mid, day in self.reached.items()}
            write_json(self.path, {"version": 1, "reached": days})
        return list(new)
