"""The daily plan: it fits the time, puts first things first, varies, and stays put until midnight."""

import json
import random
import re
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from app.activity import ActivityLog
from app.profile import DAYS, FOCUSES, LEVELS, MINUTES, Profile
from app.today import (
    LEARNING,
    MAX_TASKS,
    Drill,
    Lesson,
    LinesDue,
    NewLine,
    Opponent,
    Signals,
    Tactics,
    Theme,
    TodayStore,
    Vision,
    Weakness,
    make_plan,
    theme_name,
    view,
)

BRISBANE = ZoneInfo("Australia/Brisbane")
SYDNEY = ZoneInfo("Australia/Sydney")

EVERYTHING = Signals(
    mistakes_due=8,
    lines_due=(LinesDue("ponziani", "Ponziani", 3), LinesDue("italian", "Italian Game", 2)),
    new_line=NewLine("ponziani", "Ponziani", 6, "3...d5"),
    openings_due=2,
    tactics=Tactics(1100, (Theme("pin", 0.4), Theme("skewer", 0.5))),
    weaknesses=(Weakness("fork", games=4), Weakness(area="endgames", games=2)),
    drill=Drill("endgame", "kpk", "King and pawn against king"),
    lesson=Lesson("safe", "Is it safe?", minutes=6),
    vision=Vision("squares", "Name the square"),
    opponent=Opponent("rosie", "Rosie", 1000),
)
NOTHING_DUE = replace(EVERYTHING, mistakes_due=0, lines_due=(), openings_due=0)


class Clock:
    def __init__(self, *when, tz=UTC):
        self.now = datetime(*(when or (2026, 12, 21, 9)), tzinfo=tz).astimezone(UTC)

    def __call__(self):
        return self.now


class Student:
    """A log, a clock and a store that share them."""

    def __init__(self, tmp_path, clock=None, tz=UTC, profile=Profile(minutes=30), signals=EVERYTHING):
        self.clock = clock or Clock(tz=tz)
        self.log = ActivityLog(tmp_path / "activity.jsonl", clock=self.clock)
        self.path = tmp_path / "today.json"
        self.store = TodayStore(self.path, self.clock, tz)
        self.profile, self.signals = profile, signals
        self.n = 0

    def look(self):
        return self.store.get(self.signals, self.profile, self.log.records())

    def remake(self):
        return self.store.remake(self.signals, self.profile, self.log.records())

    def do(self, task, times=1):
        """Do something that counts towards a task, on something different each time."""
        kind, _, of = task["id"].partition(":")
        for _ in range(times):
            self.n += 1
            name = f"x{self.n}"
            match kind:
                case "mistakes":
                    self.log.add("mistake", ok=False, puzzle=name)
                case "tactics":
                    self.log.add("tactic", ok=True, puzzle=name, mode="theme" if of else "rated", themes=[of, "short"])
                case "lines" | "new-line":
                    self.log.add("line", ok=True, course=of, line=name, mode="learn" if kind == "new-line" else "review")
                case "openings":
                    self.log.add("opening", ok=True, name=name)
                case "game":
                    self.log.add("game", ok=False, result="loss")
                case "lesson":
                    self.log.add("lesson", ok=True, lesson=of)
                case "run":
                    self.log.add("run", mode=of, score=5)
                case "mate":
                    self.log.add("mate", ok=True, drill=name, pattern=of)
                case _:
                    self.log.add(kind, ok=True, drill=of)

    def do_all(self, shown):
        for task in shown["tasks"]:
            self.do(task, task["amount"] - task["done"])


def plan(signals=EVERYTHING, records=(), when=(2026, 12, 21, 9), before=None, tz=UTC, **profile):
    return make_plan(signals, Profile(**profile), records, datetime(*when, tzinfo=UTC), tz, before)


def kinds(p):
    return [t.kind for t in p.tasks]


# --- What goes in ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("minutes", MINUTES)
def test_a_full_plan_fits_and_is_in_order(minutes):
    p = plan(minutes=minutes)
    assert 3 <= len(p.tasks) <= MAX_TASKS[minutes] <= 5
    assert minutes - 3 <= sum(t.minutes for t in p.tasks) <= minutes
    assert kinds(p)[0] == "mistakes"  # due reviews first
    assert "tactics" in kinds(p) and "game" in kinds(p)
    assert len({t.id for t in p.tasks}) == len(p.tasks)
    assert all(t.title and t.why.endswith(".") and t.page.startswith("/") and t.amount >= 1 for t in p.tasks)


def test_the_games_clock_is_in_the_link():
    """And it's one that New game has."""
    source = (Path(__file__).resolve().parents[2] / "frontend/src/board/clock.ts").read_text(encoding="utf-8")
    # The ones New game offers without typing: "10", or "10+5" with seconds added each move.
    offered = re.search(r"TIME_CONTROLS[^=]*=\s*\[([^\]]+)\]", source)
    assert offered, "clock.ts no longer lists its time controls the way this test reads them"
    controls = {i: (int(m), int(s or 0)) for i, m, s in re.findall(r"'((\d+)(?:\+(\d+))?)'", offered.group(1))}
    assert len(controls) >= 8
    for minutes in MINUTES:
        game = next(t for t in plan(NOTHING_DUE, minutes=minutes).tasks if t.kind == "game")
        query = parse_qs(urlsplit(game.page).query)
        each, extra = controls[query["time"][0]]
        assert query["bot"] == ["rosie"] and f"{each} min each" in game.title
        assert (f"+ {extra} sec a move" in game.title) == (extra > 0)
        # Forty moves at most use up the clock, and the bot hardly any of its own.
        assert each * 0.7 <= game.minutes <= each + extra * 40 / 60 + 1.5


def _random_signals(rng):
    maybe = lambda thing: thing if rng.random() < 0.6 else None  # noqa: E731
    return Signals(
        mistakes_due=rng.choice([0, 0, 1, 3, 40]),
        finish_due=rng.choice([0, 0, 1, 5]),
        lines_due=tuple(LinesDue(c, c.title(), rng.choice([0, 1, 4, 30])) for c in "abc"[:rng.randint(0, 3)]),
        new_line=maybe(NewLine("a", "A", rng.choice([0, 1, 9]))),
        openings_due=rng.choice([0, 0, 1, 6]),
        tactics=maybe(Tactics(rng.choice([None, 900]), tuple(
            Theme(t, rng.choice([None, 0.2, 0.9])) for t in rng.sample(["fork", "pin", "skewer"], rng.randint(0, 3))))),
        weaknesses=tuple(Weakness(rng.choice([None, "fork", "mateIn1"]), rng.choice([None, "openings", "endgames"]),
                                  rng.randint(0, 9)) for _ in range(rng.randint(0, 3))),
        drill=maybe(Drill(rng.choice(["endgame", "mate"]), "d", "D", due=rng.random() < 0.5)),
        lesson=maybe(Lesson("l", "L", "", rng.choice([None, 4, 8]))),
        vision=maybe(Vision("v", "V")),
        opponent=maybe(Opponent("o", "O", 900)),
    )


def test_whatever_the_signals_it_fits_and_has_enough():
    rng = random.Random(7)
    pace = [{"at": f"2026-12-0{1 + n % 9}T09:00:00+00:00", "kind": kind, "ok": True, "seconds": 400, "detail": {}}
            for n in range(12) for kind in ("tactic", "mistake", "line")]  # a slow, careful student
    sizes = Counter()
    for _ in range(3000):
        signals = _random_signals(rng)
        profile = Profile(rng.choice(LEVELS).id, rng.choice(MINUTES), rng.choice(DAYS), rng.choice(FOCUSES).id)
        slow = rng.random() < 0.3
        p = make_plan(signals, profile, pace if slow else [], datetime(2026, 12, 21, 9, tzinfo=UTC), UTC)
        assert len(p.tasks) <= 5 and sum(t.minutes for t in p.tasks) <= profile.minutes, (signals, profile, p)
        assert len({t.id for t in p.tasks}) == len(p.tasks)
        offers = sum([signals.mistakes_due > 0, any(c.due for c in signals.lines_due), signals.openings_due > 0,
                      signals.tactics is not None, signals.drill is not None, signals.lesson is not None,
                      signals.vision is not None, signals.opponent is not None])
        if offers >= 5 and not slow:
            assert len(p.tasks) >= 3, (signals, profile, p)
        if offers:
            assert p.tasks
        sizes[len(p.tasks)] += 1
    assert sizes[4] and sizes[5]


def test_no_features_no_plan():
    assert plan(Signals()).tasks == ()
    shown = view(plan(Signals()), [])
    assert (shown["finished"], shown["next"], shown["tasks"]) == (False, None, [])


def test_only_tactics_gives_two_different_sets():
    p = plan(Signals(tactics=Tactics(1000, (Theme("fork", 0.3),))), minutes=30, focus="games")
    assert [t.id for t in p.tasks] == ["tactics:fork", "tactics"]
    # The theme is a set with an end.
    assert [t.page for t in p.tasks] == [f"/tactics/theme/fork?count={p.tasks[0].amount}", "/tactics/rated"]


def test_a_backlog_is_spread_out_and_kindly_put():
    p = plan(replace(EVERYTHING, mistakes_due=60), minutes=20)
    mistakes = p.tasks[0]
    assert mistakes.kind == "mistakes" and mistakes.amount <= 8
    assert mistakes.why == f"60 positions are due. {mistakes.amount} is plenty for today."
    assert plan(replace(EVERYTHING, mistakes_due=1)).tasks[0].why == "1 position is due."
    assert {"tactics", "game"} <= set(kinds(p))


def test_no_new_line_while_old_ones_pile_up():
    few = replace(NOTHING_DUE, lesson=None, drill=None, vision=None)
    assert "new-line" in kinds(plan(few, minutes=30))
    behind = replace(few, lines_due=(LinesDue("ponziani", "Ponziani", 6),))
    assert "new-line" not in kinds(plan(behind, minutes=30))
    assert "new-line" not in kinds(plan(replace(few, new_line=NewLine("ponziani", "Ponziani", 0)), minutes=30))


def test_an_opening_is_the_students_to_pick(tmp_path):
    """With no course part-way through, the plan doesn't choose an opening for them: it sends them to the list."""
    few = replace(NOTHING_DUE, lesson=None, drill=None, vision=None)
    new = NewLine("ponziani", "Ponziani Opening", 13, "The knights meet on g6", "abc", start=True, first=True)
    task = next(t for t in plan(replace(few, new_line=new), minutes=30).tasks if t.kind == "new-line")
    assert (task.id, task.page, task.title) == ("new-line", "/learn/courses", "Pick an opening to learn")
    again = next(t for t in plan(replace(few, new_line=replace(new, first=False)), minutes=30).tasks if t.kind == "new-line")
    assert again.title == "Pick your next opening" and "Ponziani" not in again.why
    # Part-way through a course, it's that course's next line, as before.
    named = next(t for t in plan(few, minutes=30).tasks if t.kind == "new-line")
    assert (named.id, named.title) == ("new-line:ponziani", "Learn a new Ponziani line")
    # A first line of whichever course they chose is what ticks it off.
    student = Student(tmp_path, signals=replace(few, new_line=new))
    picked = next(t for t in student.look()["tasks"] if t["kind"] == "new-line")
    student.log.add("line", ok=True, course="black-caro-kann", line="x", mode="learn")
    assert next(t for t in student.look()["tasks"] if t["id"] == picked["id"])["done"] == 1
    student.log.add("line", ok=True, course="black-caro-kann", line="y", mode="review")
    assert next(t for t in student.look()["tasks"] if t["id"] == picked["id"])["done"] == 1


def test_nothing_finished_for_good_comes_back():
    done = [{"at": "2026-11-01T09:00:00+00:00", "kind": "lesson", "ok": True, "seconds": None,
             "detail": {"lesson": "safe"}}]
    only = Signals(lesson=Lesson("safe", "Is it safe?"), opponent=EVERYTHING.opponent)
    assert "lesson" in kinds(plan(only)) and "lesson" not in kinds(plan(only, done))
    strong = Signals(tactics=Tactics(1500, (Theme("fork", 0.9),)), weaknesses=(Weakness("fork", games=1),))
    assert [t.id for t in plan(strong, focus="games").tasks] == ["tactics"]


def test_weaknesses_from_games_come_first():
    t = next(t for t in plan().tasks if t.kind == "tactics")
    assert (t.of, t.why) == ("fork", "These have cost you 4 games lately.")
    # Endgames that keep costing games bring the endgame drill forward, past the lesson.
    assert "endgame" in kinds(plan(NOTHING_DUE)) and "lesson" in kinds(plan(replace(NOTHING_DUE, weaknesses=())))


def test_weaknesses_as_the_game_reports_give_them():
    """The shape of insights.top_weaknesses()."""
    def found(practice, title="Missing checkmate", text="Twice, in 2 of your last 12 games.", certain=True):
        return Weakness.from_report({"id": "x", "title": title, "text": text, "practice": practice, "certain": certain})

    t = next(t for t in plan(replace(EVERYTHING, weaknesses=(found("/tactics/theme/mateIn1"),))).tasks
             if t.kind == "tactics")
    assert (t.id, t.title.split(": ")[1]) == ("tactics:mateIn1", "checkmates in one")
    assert t.why == "Missing checkmate: twice, in 2 of your last 12 games."
    t = next(t for t in plan(replace(EVERYTHING, weaknesses=(found("/tactics/rated"),))).tasks if t.kind == "tactics")
    assert (t.id, t.page) == ("tactics", "/tactics/rated") and t.why.startswith("Missing checkmate: twice")
    # One that puzzles don't practise says nothing about which puzzles to do.
    plain = plan(replace(EVERYTHING, weaknesses=()))
    assert plan(replace(EVERYTHING, weaknesses=(found("/play/new"), found("/tactics/mistakes")))).tasks == plain.tasks


def test_the_other_features_own_words_are_used():
    signals = Signals(drill=Drill("mate", "smothered", "Smothered mate", "It got away last time.", due=True),
                      lesson=Lesson("safe", "Is it safe?", "Most games are lost this way.", 4),
                      vision=Vision("checks", "Every check", "Look at each one.", 2),
                      opponent=Opponent("rosie", "Rosie", 1000, "You won your last game."))
    tasks = {t.kind: t for t in plan(signals, minutes=60).tasks}
    assert (tasks["mate"].page, tasks["mate"].why) == ("/learn/mates/smothered", "It got away last time.")
    assert (tasks["lesson"].minutes, tasks["lesson"].why) == (4, "Most games are lost this way.")
    assert tasks["vision"].title == "Board vision: Every check" and tasks["vision"].minutes == 2
    assert tasks["game"].why == "Rated about 1000. You won your last game."


def test_a_round_of_safe_or_not_or_is_there_a_tactic_can_be_the_thing_to_learn(tmp_path):
    """Each is offered only when it can be played, and a finished round is the task done."""
    bare = Signals(tactics=Tactics(1100), opponent=Opponent("rosie", "Rosie", 1000))
    assert not {"safe", "spot"} & set(kinds(plan(bare, minutes=30)))
    assert "safe" not in kinds(plan(replace(bare, safe_ready=9), minutes=30))  # not a round's worth

    safe = {t.kind: t for t in plan(replace(bare, safe_ready=40), minutes=30, focus="blunders").tasks}["safe"]
    assert (safe.page, safe.amount, safe.title) == ("/tactics/safe", 1, "A round of Safe or not")
    spot = {t.kind: t for t in plan(replace(bare, spot_ready=True), minutes=30, focus="tactics").tasks}["spot"]
    assert (spot.page, spot.amount) == ("/tactics/spot", 1) and spot.why.endswith(".")

    student = Student(tmp_path, signals=replace(bare, safe_ready=40), profile=Profile(minutes=30, focus="blunders"))
    task = next(t for t in student.look()["tasks"] if t["kind"] == "safe")
    assert not task["complete"]
    student.log.add("safe", seconds=200, right=7, of=10)
    assert next(t for t in student.look()["tasks"] if t["kind"] == "safe")["complete"]


def test_a_win_that_got_away_is_in_the_plan_when_its_due():
    due = replace(EVERYTHING, finish_due=3)
    for minutes in (20, 30, 45, 60):
        p = plan(due, minutes=minutes)
        task = next(t for t in p.tasks if t.kind == "finish")
        assert (task.id, task.amount, task.page) == ("finish", 1, "/tactics/finish")
        assert task.why == "You were winning it in one of your own games. 3 positions are due. 1 is plenty for today."
        assert "tactics" in kinds(p) and sum(t.minutes for t in p.tasks) <= minutes
        assert kinds(p)[0] == "mistakes"
    # On a shorter day it's instead of something new, and on a long one as well as it.
    assert not set(kinds(plan(due, minutes=30))) & set(LEARNING) and set(kinds(plan(due, minutes=45))) & set(LEARNING)
    assert plan(replace(EVERYTHING, finish_due=1)).tasks != plan().tasks == plan(replace(EVERYTHING, finish_due=0)).tasks


@pytest.mark.parametrize("minutes", [20, 30, 45, 60])
def test_a_win_that_got_away_leaves_room_for_the_rest(tmp_path, minutes):
    """With a pile of them, there's still something new to learn."""
    student = Student(tmp_path, profile=Profile(minutes=minutes), signals=replace(EVERYTHING, finish_due=9))
    pattern, learned = [], 0
    for _ in range(8):
        shown = student.look()
        pattern.append("finish" in [t["kind"] for t in shown["tasks"]])
        learned += any(t["kind"] in LEARNING for t in shown["tasks"])
        student.do_all(shown)
        assert student.look()["finished"]
        student.clock.now += timedelta(days=1)
    assert pattern[::2] == [True] * 4 and learned >= (1 if minutes == 20 else 3)
    if minutes == 30:
        assert pattern == [True, False] * 4
    if minutes >= 45:
        assert learned == 8


def test_a_win_that_got_away_and_then_removed_isnt_asked_for(tmp_path):
    student = Student(tmp_path, signals=replace(EVERYTHING, finish_due=1))
    assert "finish" in [t["id"] for t in student.look()["tasks"]]
    student.signals = replace(student.signals, finish_due=0)
    assert "finish" not in [t["id"] for t in student.look()["tasks"]]
    student.log.add("finish", ok=False, drill="a")  # tried, and it's back tomorrow
    assert next(t for t in student.look()["tasks"] if t["id"] == "finish")["complete"]


def test_what_they_want_most_changes_the_plan():
    learn = {f: [k for k in kinds(plan(replace(NOTHING_DUE, weaknesses=()), minutes=30, focus=f)) if k in LEARNING]
             for f in ("openings", "endgames")}
    assert learn == {"openings": ["new-line"], "endgames": ["endgame"]}

    def puzzles(focus):
        return sum(t.amount for t in plan(NOTHING_DUE, minutes=60, focus=focus).tasks if t.kind == "tactics")

    assert puzzles("tactics") > puzzles("games")
    no_history = replace(NOTHING_DUE, weaknesses=(), tactics=Tactics())
    assert plan(no_history, focus="blunders").tasks[0].id == "tactics:hangingPiece"
    assert plan(no_history, focus="openings").tasks[0].id == "tactics"


def test_time_goes_by_how_long_this_student_takes():
    def timed(seconds, n=12):
        return [{"at": f"2026-12-01T09:{i:02}:00+00:00", "kind": "tactic", "ok": True, "seconds": seconds,
                 "detail": {"mode": "rated"}} for i in range(n)]

    def tactics(records):
        return next(t for t in plan(NOTHING_DUE, records, minutes=20).tasks if t.kind == "tactics")

    usual, slow, fast = tactics([]), tactics(timed(120)), tactics(timed(30))
    assert slow.amount < usual.amount < fast.amount and slow.minutes == slow.amount * 2
    assert tactics(timed(120, n=5)) == usual  # not enough to go on yet
    assert tactics(timed(36000)).amount >= 1  # left open overnight


def test_theme_names_are_words():
    assert theme_name("hangingPiece") == "undefended pieces"
    assert theme_name("rookEndgame") == "rook endgame" and theme_name("mateIn4") == "mate in4"


# --- Variety ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("minutes", MINUTES)
@pytest.mark.parametrize("does_it", [True, False])
def test_four_weeks_have_variety(tmp_path, minutes, does_it):
    """Whether the student does the plan or only looks at it."""
    student = Student(tmp_path, profile=Profile(minutes=minutes, focus="tactics"))
    weeks = [Counter() for _ in range(4)]
    themes = [Counter() for _ in range(4)]
    for n in range(28):
        shown = student.look()
        for task in shown["tasks"]:
            weeks[n // 7][task["kind"]] += 1
            if task["kind"] == "tactics":
                themes[n // 7][task["id"]] += 1
        if does_it:
            student.do_all(shown)
            student.signals = replace(student.signals, lesson=Lesson(f"lesson{n}", "Another"))
            # Everything due is done; the next day it's as if as much were due again.
        student.clock.now += timedelta(days=1)
    for counts, theme in zip(weeks, themes, strict=True):
        assert counts["tactics"] >= 7
        assert counts["game"] >= 4  # most days
        assert counts["mistakes"] == 7
        assert len(theme) >= 3 and max(theme.values()) <= 4
    total = sum(weeks, Counter())
    assert total["lines"] and total["openings"]  # both get their turn
    learned = {k for k in LEARNING if total[k]}
    if minutes >= 30:
        assert learned == {"new-line", "lesson", "endgame", "vision"}
    elif does_it:
        assert learned  # short days with this much due still get something new


def test_a_short_day_rests_from_games_every_third_day(tmp_path):
    student = Student(tmp_path, profile=Profile(minutes=20))
    pattern = []
    for _ in range(9):
        shown = student.look()
        pattern.append(any(t["kind"] == "game" for t in shown["tasks"]))
        student.do_all(shown)
        student.clock.now += timedelta(days=1)
    assert pattern == [True, True, False] * 3
    student.profile = Profile(minutes=20, focus="games")
    assert any(t["kind"] == "game" for t in student.look()["tasks"])


# --- One day ---------------------------------------------------------------------------------------------------


def test_the_plan_stays_put_while_its_done(tmp_path):
    student = Student(tmp_path)
    first = student.look()
    assert first["done"] == 0 and first["next"] == first["tasks"][0]["id"] and first["extra"] is None
    assert first["text"] == f"{len(first['tasks'])} things for today, about {first['minutes']} minutes."
    ids = [t["id"] for t in first["tasks"]]
    for n, task in enumerate(first["tasks"]):
        student.do(task, task["amount"])
        student.clock.now += timedelta(minutes=10)
        # What's due and weak has changed since; the plan hasn't.
        if task["kind"] == "mistakes":
            student.signals = replace(student.signals, mistakes_due=8 - task["amount"], weaknesses=(), lesson=None)
        shown = student.look()
        assert [t["id"] for t in shown["tasks"]] == ids
        assert [t["complete"] for t in shown["tasks"]] == [i <= n for i in range(len(ids))]
        assert shown["done"] == n + 1
        if n + 1 < len(ids):
            left = sum(t["minutes"] for t in first["tasks"][n + 1:])
            assert shown["text"].startswith(f"{n + 1} of {len(ids)} done, about {left} minute")
    assert shown["finished"] and shown["next"] is None and shown["text"].startswith("That's today's plan done")


def test_part_done_and_overdone(tmp_path):
    student = Student(tmp_path)
    task = next(t for t in student.look()["tasks"] if t["kind"] == "tactics")
    student.do(task, 2)
    now = next(t for t in student.look()["tasks"] if t["kind"] == "tactics")
    assert (now["done"], now["complete"]) == (2, False)
    student.do(task, 50)
    now = next(t for t in student.look()["tasks"] if t["kind"] == "tactics")
    assert (now["done"], now["complete"]) == (now["amount"], True)


def test_the_same_puzzle_twice_counts_once(tmp_path):
    student = Student(tmp_path)
    student.look()
    for _ in range(3):
        student.log.add("mistake", ok=False, puzzle="same")
    assert student.look()["tasks"][0]["done"] == 1


def test_only_the_right_things_count(tmp_path):
    student = Student(tmp_path, signals=replace(EVERYTHING, mistakes_due=0, openings_due=0, lines_due=(
        LinesDue("ponziani", "Ponziani", 2),)))
    shown = student.look()
    assert {"lines:ponziani", "tactics:fork"} <= {t["id"] for t in shown["tasks"]}
    student.log.add("line", ok=True, course="italian", line="a", mode="review")
    student.log.add("line", ok=True, course="ponziani", line="b", mode="learn")
    student.log.add("line", ok=True, course="ponziani", line="b", mode="review")  # due because it's new, not waiting
    student.log.add("tactic", ok=True, puzzle="p", mode="theme", themes=["pin"])
    assert all(t["done"] == 0 for t in student.look()["tasks"] if t["kind"] in ("lines", "tactics"))
    student.log.add("line", ok=False, course="ponziani", line="c", mode="review")
    student.log.add("tactic", ok=False, puzzle="q", mode="rated", themes=["middlegame", "fork"])
    assert all(t["done"] == 1 for t in student.look()["tasks"] if t["kind"] in ("lines", "tactics"))


def test_a_review_that_cant_be_done_isnt_asked_for(tmp_path):
    student = Student(tmp_path, signals=replace(EVERYTHING, mistakes_due=3))
    task = student.look()["tasks"][0]
    assert (task["id"], task["amount"]) == ("mistakes", 3)
    student.do(task)
    student.signals = replace(student.signals, mistakes_due=1)  # one done, and one deleted
    task = student.look()["tasks"][0]
    assert (task["amount"], task["done"]) == (2, 1)
    student.signals = replace(student.signals, mistakes_due=0)
    assert student.look()["tasks"][0]["complete"]
    fresh = Student(tmp_path / "other", signals=replace(EVERYTHING, mistakes_due=3))
    fresh.look()
    fresh.signals = replace(fresh.signals, mistakes_due=0)  # all deleted before any was done
    assert "mistakes" not in [t["id"] for t in fresh.look()["tasks"]]


def test_what_was_done_before_the_first_look(tmp_path):
    student = Student(tmp_path)
    student.log.add("game", ok=True, result="win")
    for n in range(4):
        student.log.add("mistake", ok=True, puzzle=f"early{n}")
    shown = {t["id"]: t for t in student.look()["tasks"]}
    assert shown["game"]["complete"]  # today's game has been played
    assert shown["mistakes"]["done"] == 0  # these are the ones still due
    student.log.add("mistake", ok=True, puzzle="another")
    assert {t["id"]: t for t in student.look()["tasks"]}["mistakes"]["done"] == 1


def test_one_extra_when_its_finished(tmp_path):
    student = Student(tmp_path)
    student.do_all(student.look())
    shown = student.look()
    extra = shown["extra"]
    assert shown["finished"] and extra["id"] not in [t["id"] for t in shown["tasks"]]
    assert (extra["done"], extra["complete"], extra["page"]) == (0, False, "/tactics/survival")
    assert student.look()["extra"] == extra
    student.do(extra)
    shown = student.look()
    assert shown["extra"]["complete"] and shown["finished"] and shown["extra"]["id"] == extra["id"]
    student.clock.now += timedelta(days=1)
    assert student.look()["extra"] is None  # a new day, a new plan
    student.do_all(student.look())
    assert student.look()["extra"]["page"] == "/tactics/sprint"  # not the one from yesterday


def test_an_extra_already_done_today_starts_from_nothing(tmp_path):
    only = Signals(tactics=Tactics(1000), opponent=EVERYTHING.opponent)
    student = Student(tmp_path, signals=only)
    for mode in ("survival", "sprint"):
        student.log.add("run", mode=mode, score=3)
    student.do_all(student.look())
    extra = student.look()["extra"]
    assert extra["kind"] == "run" and not extra["complete"]


# --- Keeping it, remaking it, and midnight ---------------------------------------------------------------------


def test_kept_across_restarts(tmp_path):
    student = Student(tmp_path)
    shown = student.look()
    student.do(shown["tasks"][0])
    student.store = TodayStore(student.path, student.clock, UTC)
    student.signals = Signals(mistakes_due=5, lines_due=EVERYTHING.lines_due, openings_due=2)
    again = student.look()
    assert [t["id"] for t in again["tasks"]] == [t["id"] for t in shown["tasks"]]
    assert again["tasks"][0]["done"] == 1
    json.dumps(again)


@pytest.mark.parametrize("text", ["", "[]", "{\"version\": 1}", "{\"version\": 0, \"day\": \"2026-12-21\"}",
                                  "{\"version\": 1, \"day\": \"2026-12-21\", \"made\": \"x\", \"tasks\": [{\"id\": 1}]"
                                  ", \"extra\": null, \"offered\": {}}"])
def test_a_plan_that_cant_be_read_is_made_again(tmp_path, text):
    student = Student(tmp_path)
    student.path.write_text(text)
    student.store = TodayStore(student.path, student.clock, UTC)
    assert student.look()["total"] >= 3


def test_an_empty_plan_isnt_kept(tmp_path):
    student = Student(tmp_path, signals=Signals())
    assert student.look()["total"] == 0 and not student.path.exists()
    student.signals = EVERYTHING
    assert student.look()["total"] >= 3


def test_another_plan_keeps_whats_finished_and_changes_the_rest(tmp_path):
    student = Student(tmp_path, signals=NOTHING_DUE)
    before = {t["id"]: t for t in student.look()["tasks"]}
    student.do(before["game"])
    after = {t["id"]: t for t in student.remake()["tasks"]}
    assert after["game"] == {**before["game"], "done": 1, "complete": True}
    assert not (set(before) - {"game"}) & set(after)
    assert sum(t["minutes"] for t in after.values()) <= 30
    assert set(student.look()["tasks"][0]) == {"id", "kind", "title", "why", "minutes", "page", "amount", "done",
                                               "complete"}


def test_another_plan_partway_through_the_reviews(tmp_path):
    student = Student(tmp_path, signals=replace(EVERYTHING, mistakes_due=5, lines_due=(), openings_due=0))
    task = student.look()["tasks"][0]
    student.do(task, 2)
    student.signals = replace(student.signals, mistakes_due=3)
    again = student.remake()["tasks"][0]
    assert (again["id"], again["done"]) == ("mistakes", 0) and again["amount"] <= 3
    student.do(again, again["amount"])
    assert student.look()["tasks"][0]["complete"]


def test_another_plan_after_changing_the_minutes(tmp_path):
    student = Student(tmp_path, profile=Profile(minutes=60))
    shown = student.look()
    assert shown["minutes"] > 30
    student.profile = Profile(minutes=10)
    assert student.remake()["minutes"] <= 10
    student.do(next(t for t in shown["tasks"] if t["kind"] == "game"))
    student.remake()
    assert student.look()["total"] >= 1


def test_the_same_plan_again_when_only_the_profile_was_saved(tmp_path):
    student = Student(tmp_path)
    shown = student.look()
    again = student.store.remake(student.signals, student.profile, student.log.records(), different=False)
    assert again["tasks"] == shown["tasks"]


def test_a_finished_plan_can_be_remade_without_losing_it(tmp_path):
    student = Student(tmp_path)
    shown = student.look()
    student.do_all(shown)
    assert {t["id"] for t in shown["tasks"]} <= {t["id"] for t in student.remake()["tasks"]}


def test_a_new_plan_at_the_students_midnight(tmp_path):
    student = Student(tmp_path, Clock(2026, 12, 21, 23, 50, tz=BRISBANE), BRISBANE)
    shown = student.look()
    assert shown["day"] == "2026-12-21"
    student.do(shown["tasks"][0], 2)
    student.clock.now += timedelta(minutes=9)
    assert student.look()["tasks"][0]["done"] == 2
    student.clock.now += timedelta(minutes=2)  # 00:01, still the same day in UTC
    shown = student.look()
    assert shown["day"] == "2026-12-22" and all(t["done"] == 0 for t in shown["tasks"])
    student.clock.now += timedelta(hours=10)  # past midnight in UTC
    assert student.look()["day"] == "2026-12-22"


@pytest.mark.parametrize("day", [date(2026, 10, 4), date(2026, 4, 5)])
def test_one_plan_on_the_day_the_clocks_change(tmp_path, day):
    student = Student(tmp_path, Clock(day.year, day.month, day.day, 0, 5, tz=SYDNEY), SYDNEY)
    made = student.look()
    seen = set()
    while student.clock.now.astimezone(SYDNEY).date() == day:
        seen.add((student.look()["day"], student.store.plan.made))
        student.clock.now += timedelta(minutes=30)
    assert seen == {(day.isoformat(), student.store.plan.made)} and made["day"] == day.isoformat()
    assert student.look()["day"] == (day + timedelta(days=1)).isoformat()


def test_flying_west_goes_back_a_day_without_trouble(tmp_path):
    student = Student(tmp_path, Clock(2026, 12, 22, 8, tz=BRISBANE), BRISBANE)
    student.do_all(student.look())
    student.store = TodayStore(student.path, student.clock, ZoneInfo("America/Los_Angeles"))
    assert student.look()["day"] == "2026-12-21"  # where it's still yesterday, and that morning's work counts there
    student.clock.now += timedelta(days=1)
    assert student.look()["day"] == "2026-12-22"


def test_coming_back_after_a_long_break(tmp_path):
    student = Student(tmp_path)
    student.do_all(student.look())
    student.clock.now += timedelta(days=90)
    student.signals = replace(EVERYTHING, mistakes_due=45)
    shown = student.look()
    assert shown["minutes"] <= 30 and shown["total"] >= 3
    words = " ".join(t["title"] + t["why"] for t in shown["tasks"]) + shown["text"]
    assert not any(word in words.lower() for word in ("missed", "behind", "overdue", "late "))
    assert student.store.plan.offered == {}  # plans from before the break don't count
