"""Streaks, goals, totals, charts and milestones, over days that aren't always 24 hours long."""

import random
from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.encoders import jsonable_encoder

from app.activity import KINDS, ActivityLog
from app.progress import (
    KIND_ORDER,
    TYPICAL_MINUTES,
    CourseState,
    Facts,
    MilestoneBook,
    calendar,
    charts,
    day_of,
    local_today,
    milestones,
    minutes_of,
    recent_change,
    streak,
    tactics_history,
    totals,
    week,
)

BRISBANE = ZoneInfo("Australia/Brisbane")
SYDNEY = ZoneInfo("Australia/Sydney")
NEW_YORK = ZoneInfo("America/New_York")
SANTIAGO = ZoneInfo("America/Santiago")
APIA = ZoneInfo("Pacific/Apia")


def rec(at, kind="lesson", ok=True, seconds=None, **detail):
    """A record at a UTC time, given as a datetime or as an ISO string without a zone."""
    at = datetime.fromisoformat(at).replace(tzinfo=UTC) if isinstance(at, str) else at.astimezone(UTC)
    return {"at": at.isoformat(timespec="seconds"), "kind": kind, "ok": ok, "seconds": seconds, "detail": detail}


def on(day, hour=12, kind="lesson", ok=True, seconds=None, tz=UTC, **detail):
    """A record at an hour of a day where the student is."""
    return rec(datetime(day.year, day.month, day.day, hour, tzinfo=tz), kind, ok, seconds, **detail)


D = date(2026, 12, 26)  # a Saturday


def back(n):
    return D - timedelta(days=n)


# --- days ------------------------------------------------------------------------------------------------------


def test_every_kind_in_the_log_is_known_here():
    assert set(KIND_ORDER) == KINDS == set(TYPICAL_MINUTES)


def test_a_day_ends_at_the_students_midnight():
    just_before, midnight = "2026-12-25T13:59:59+00:00", "2026-12-25T14:00:00+00:00"
    assert (day_of(just_before, BRISBANE), day_of(midnight, BRISBANE)) == (date(2026, 12, 25), date(2026, 12, 26))
    assert day_of(midnight, UTC) == day_of(midnight, NEW_YORK) == date(2026, 12, 25)
    assert local_today(datetime(2026, 12, 25, 14, tzinfo=UTC), BRISBANE) == date(2026, 12, 26)


def test_the_computers_own_zone_is_the_default():
    now = datetime(2026, 12, 25, 14, tzinfo=UTC)
    assert day_of(now.isoformat()) == local_today(now) == now.astimezone().date()


# --- streak ----------------------------------------------------------------------------------------------------


def test_no_activity():
    s = streak([], D)
    assert (s.current, s.longest, s.today, s.last) == (0, 0, False, None)
    assert calendar([], D)[-1].count == 0 and totals([], D) == {"week": [], "month": [], "all": []}


def test_today_not_done_yet_doesnt_break_the_streak():
    records = [on(back(n)) for n in (3, 2, 1)]
    s = streak(records, D, UTC)
    assert (s.current, s.longest, s.today, s.last) == (3, 3, False, back(1))
    assert s.text == "Anything you do today makes it 4 days in a row."
    s = streak([*records, on(D)], D, UTC)
    assert (s.current, s.today, s.text) == (4, True, "4 days in a row.")


def test_a_gap_starts_again_but_the_longest_is_kept():
    records = [on(back(n)) for n in (20, 19, 18, 17, 9, 2)]
    s = streak(records, D, UTC)
    assert (s.current, s.longest) == (0, 4)
    assert s.text == "Whatever you do today starts a new streak."
    s = streak([*records, on(D)], D, UTC)
    assert (s.current, s.longest, s.text) == (1, 4, "You've started a new streak today.")


def test_several_things_in_a_day_count_once():
    assert streak([on(D, h) for h in (1, 5, 23)] + [on(back(1), h) for h in (0, 23)], D, UTC).current == 2


def test_two_minutes_either_side_of_midnight_are_two_days():
    records = [on(back(1), 23, tz=BRISBANE), rec("2026-12-25T14:01:00")]  # 00:01 on the 26th in Brisbane
    assert streak(records, D, BRISBANE).current == 2
    assert streak(records, back(1), UTC).current == 1  # both on the 25th in UTC


def test_a_wrong_clock_in_the_past_doesnt_invent_a_streak():
    future = [on(D + timedelta(days=n)) for n in range(3, 10)]
    s = streak([on(back(1)), on(D), *future], D, UTC)
    assert (s.current, s.longest, s.last) == (2, 2, D)


@pytest.mark.parametrize(("tz", "changes"), [
    (SYDNEY, date(2026, 10, 4)), (SYDNEY, date(2026, 4, 5)), (NEW_YORK, date(2026, 3, 8)),
    (NEW_YORK, date(2026, 11, 1)), (SANTIAGO, date(2026, 9, 6)), (SANTIAGO, date(2026, 4, 5)),
])
@pytest.mark.parametrize("time", [(0, 0), (0, 30), (2, 30), (12, 0), (23, 59)])
def test_the_streak_survives_the_clocks_changing(tz, changes, time):
    # In Santiago it's midnight itself that's skipped or repeated. (Python reads a skipped time as an hour later.)
    days = [changes + timedelta(days=n) for n in range(-3, 4)]
    records = [rec(datetime(d.year, d.month, d.day, *time, tzinfo=tz)) for d in days]
    today = days[-1]
    s = streak(records, today, tz)
    assert (s.current, s.longest) == (7, 7)
    cal = {d.day: d.count for d in calendar(records, today, tz=tz)}
    assert [cal[d] for d in days] == [1] * 7


@pytest.mark.parametrize("tz", [BRISBANE, SYDNEY, NEW_YORK, SANTIAGO, UTC, timezone(timedelta(hours=14))])
def test_a_year_of_daily_practice_is_a_years_streak(tz):
    """An hour of the day at random, every day for a year, across every clock change."""
    rng = random.Random(1)
    first = date(2026, 1, 1)
    records = [rec(datetime(d.year, d.month, d.day, rng.randint(3, 23), rng.randint(0, 59), tzinfo=tz))
               for d in (first + timedelta(days=n) for n in range(365))]
    assert streak(records, date(2026, 12, 31), tz).current == 365
    assert streak(records, date(2027, 1, 1), tz).current == 365  # not done yet on New Year's Day
    assert streak(records, date(2027, 1, 2), tz).current == 0


def test_moving_to_another_time_zone_goes_by_the_new_one():
    # Every evening at 8 in Brisbane is 5 or 6 in the morning the same day in New York.
    records = [on(back(n), 20, tz=BRISBANE) for n in range(5)]
    assert streak(records, D, BRISBANE).current == streak(records, D, NEW_YORK).current == 5
    # Early mornings in Brisbane are the day before in New York, where "today" is still the 25th too.
    records = [on(back(n), 6, tz=BRISBANE) for n in range(5)]
    assert streak(records, D, BRISBANE).current == 5
    assert streak(records, back(1), NEW_YORK).current == 5


def test_a_place_that_skipped_a_whole_day():
    # Samoa went straight from 29 to 31 December 2011: there was no 30th to practise on. That does break a streak,
    # and it's fine, but it mustn't go wrong.
    records = [rec("2011-12-30T08:00:00"), rec("2011-12-30T12:00:00")]
    assert [day_of(r["at"], APIA) for r in records] == [date(2011, 12, 29), date(2011, 12, 31)]
    assert streak(records, date(2011, 12, 31), APIA).current == 1


def test_records_out_of_order_give_the_same_answer():
    records = [on(back(n), kind="tactic", mode="rated", rating=1000 + n) for n in range(6)]
    shuffled = records[:]
    random.Random(2).shuffle(shuffled)
    assert streak(shuffled, D, UTC) == streak(records, D, UTC)
    assert charts(shuffled, tz=UTC) == charts(records, tz=UTC)
    assert charts(shuffled, tz=UTC)["tactics"].latest == 1000


def test_with_a_real_log_and_a_moving_clock(tmp_path):
    now = [datetime(2026, 12, 23, 13, 30, tzinfo=UTC)]  # 23:30 on the 23rd in Brisbane
    log = ActivityLog(tmp_path / "activity.jsonl", clock=lambda: now[0])
    for _ in range(3):
        log.add("lesson", ok=True, lesson="x")
        now[0] += timedelta(minutes=40)  # 00:10 on the 24th, then 00:50
    s = streak(log.records(), local_today(now[0], BRISBANE), BRISBANE)
    assert (s.current, s.last) == (2, date(2026, 12, 24))


# --- week and calendar -----------------------------------------------------------------------------------------


def test_the_week_runs_monday_to_sunday():
    records = [on(back(6)), on(back(5), kind="tactic", seconds=90), on(back(3), kind="game", seconds=1200), on(back(3))]
    w = week(records, D, 5, 20, UTC)  # Saturday; back(6) was last Sunday
    assert w.start == date(2026, 12, 21) and w.start.weekday() == 0
    assert w.done == (True, False, True, False, False, False, False)
    assert (w.days, w.days_goal, w.met, w.text) == (2, 5, False, "2 of 5 days this week.")
    assert (w.minutes, w.minutes_goal) == (28, 100)  # 1.5 + 20 + a lesson's usual 6, rounded
    assert week(records, D, 2, 20, UTC).text == "Weekly goal reached: 2 days."
    assert week(records, D, 1, 20, UTC).met


def test_monday_and_sunday_are_in_the_same_week():
    monday, sunday = date(2026, 12, 21), date(2026, 12, 27)
    assert week([on(monday)], monday, 1, 10, UTC).done[0]
    w = week([on(monday, 0), on(sunday, 23)], sunday, 7, 10, UTC)
    assert w.done == (True, *[False] * 5, True) and w.days == 2
    empty = week([on(sunday, 23)], sunday + timedelta(days=1), 3, 10, UTC)
    assert empty.days == 0 and empty.text == "Your goal is 3 days this week."


def test_the_calendar_is_whole_weeks_up_to_today():
    records = [on(D, kind="game", seconds=600), on(D, kind="tactic", seconds=20), on(back(80)), on(back(200))]
    days = calendar(records, D, tz=UTC)
    assert days[0].day == date(2026, 10, 5) and days[0].day.weekday() == 0
    assert days[-1].day == D and len(days) == 11 * 7 + 6
    assert [d.day for d in days] == [days[0].day + timedelta(days=n) for n in range(len(days))]
    assert (days[-1].count, days[-1].minutes) == (2, 10)
    assert sum(d.count for d in days) == 3  # the one 200 days ago is off the calendar
    assert len(calendar([], date(2026, 12, 27))) == 84 and len(calendar([], date(2026, 12, 21))) == 78


def test_a_few_seconds_is_still_a_minute():
    assert calendar([on(D, kind="tactic", seconds=4)], D, tz=UTC)[-1].minutes == 1


# --- minutes and totals ----------------------------------------------------------------------------------------


def test_minutes():
    assert minutes_of(on(D, kind="game", seconds=600)) == 10
    assert minutes_of(on(D, kind="game", seconds=9 * 3600)) == 90  # left open overnight
    assert minutes_of(on(D, kind="tactic", seconds=3600, mode="rated")) == 10
    assert minutes_of(on(D, kind="mistake")) == TYPICAL_MINUTES["mistake"]  # not timed
    # A run's time is its own record's, not its puzzles' as well.
    sprint = [on(D, kind="tactic", seconds=9, mode="sprint") for _ in range(20)]
    sprint.append(on(D, kind="run", ok=None, seconds=180, mode="sprint", score=17))
    assert sum(map(minutes_of, sprint)) == 3


def test_totals_by_kind():
    records = [
        on(D, kind="game", ok=True, seconds=600), on(D, kind="game", ok=None, seconds=600),
        on(back(6), kind="game", ok=False, seconds=600), on(back(6), kind="run", ok=None, seconds=180, mode="sprint"),
        on(back(7), kind="tactic", ok=True, seconds=60), on(back(29), kind="tactic", ok=False, seconds=60),
        on(back(30), kind="tactic", ok=False, seconds=60),
        on(back(40), kind="line", ok=True, mode="learn"), on(back(39), kind="line", ok=False, mode="review"),
    ]
    t = totals(records, D, UTC)
    assert [(k.kind, k.count, k.minutes, k.success) for k in t["week"]] == [("game", 3, 30, 0.5), ("run", 1, 3, None)]
    assert [(k.kind, k.count, k.success) for k in t["month"]] == [("game", 3, 0.5), ("tactic", 2, 0.5), ("run", 1, None)]
    everything = {k.kind: k for k in t["all"]}
    assert everything["tactic"].count == 3 and everything["tactic"].success == 0.333
    assert everything["line"].count == 2 and everything["line"].success == 0  # the shown run-through isn't a test


def test_trying_a_tactic_again_is_work_done_but_not_a_first_try():
    first, again = on(D, kind="tactic", ok=False), on(D, kind="tactic", ok=True, again=True)
    [week_] = totals([first, again], D, UTC)["week"]
    assert (week_.count, week_.minutes, week_.success) == (2, 2, 0)
    assert totals([again], D, UTC)["week"][0].success is None


# --- charts ----------------------------------------------------------------------------------------------------


def test_ratings_have_one_point_a_day():
    records = [on(back(2), 9, "tactic", mode="rated", rating=1000), on(back(2), 10, "tactic", mode="rated", rating=1016),
               on(back(1), 10, "tactic", mode="theme"), on(D, 10, "tactic", False, mode="rated", rating=1004)]
    c = charts(records, playing=[(on(back(5))["at"], 900), (on(D)["at"], 950)], tz=UTC)
    assert [(p.day, p.value) for p in c["tactics"].points] == [(back(2), 1016), (D, 1004)]
    assert (c["tactics"].best, c["tactics"].latest) == (1016, 1004)
    assert [(p.day, p.value) for p in c["playing"].points] == [(back(5), 900), (D, 950)]
    given = charts(records, tactics=[(on(D)["at"], 1500)], tz=UTC)
    assert given["tactics"].latest == 1500
    assert charts([])["tactics"].points == () and charts([])["survival"].best is None


def test_the_recent_change_in_a_rating():
    def history(*points):
        return [(on(back(n))["at"], rating) for n, rating in points]

    assert recent_change([], D, tz=UTC) is None
    assert recent_change(history((3, 1000), (3, 1040)), D, tz=UTC) is None  # one day: nothing to compare it with
    assert recent_change(history((9, 1000), (3, 1040)), D, tz=UTC) == 40  # all there is
    assert recent_change(history((90, 900), (31, 980), (29, 1000), (0, 1010)), D, tz=UTC) == 30
    assert recent_change(history((90, 900), (31, 980)), D, tz=UTC) is None  # nothing lately
    assert recent_change(history((40, 1000), (2, 960)), D, tz=UTC) == -40


def test_accuracy_and_runs():
    records = [on(back(3), kind="game", accuracy=60), on(back(3), kind="game", accuracy=None),
               on(back(3), kind="game", accuracy=80), on(back(1), kind="game", accuracy=70.5)]
    records += [on(back(2), h, "run", None, mode="survival", score=s) for h, s in ((9, 12), (10, 7))]
    records += [on(D, 9, "run", None, mode="survival", score=9), on(D, 9, "run", None, mode="sprint", score=0)]
    c = charts(records, tz=UTC)
    assert [p.value for p in c["accuracy"].points] == [60, 80, 70.5]
    assert [p.value for p in c["accuracy_average"].points] == [60, 70, 70.2]
    assert [(p.day, p.value) for p in c["survival"].points] == [(back(2), 12), (D, 9)]
    assert c["survival"].best == 12 and c["sprint"].best == 0
    many = [on(back(20 - n), kind="game", accuracy=50 + n) for n in range(15)]
    assert charts(many, tz=UTC)["accuracy_average"].latest == sum(range(55, 65)) / 10  # the last ten only


def test_a_round_counts_for_the_share_that_was_right():
    """Safe or not, and Is there a tactic: a round has a score, and a guessed game has nothing to pass or fail."""
    records = [on(back(2), kind="safe", ok=None, seconds=180, right=7, of=10),
               on(back(1), kind="safe", ok=None, seconds=200, right=9, of=10),
               on(back(1), kind="safe", ok=None, right=3),  # cut short: nothing to go by
               on(back(1), kind="spot", ok=None, seconds=400, right=5, of=10),
               on(back(1), kind="guess", ok=None, seconds=900, game="g", side="white")]
    by_kind = {k.kind: k for k in totals(records, D, UTC)["week"]}
    assert (by_kind["safe"].count, by_kind["safe"].success) == (3, 0.8)
    assert by_kind["spot"].success == 0.5 and by_kind["guess"].success is None
    assert by_kind["guess"].minutes == 15


def test_threats_spotted():
    records = [on(back(3), kind="game", accuracy=60, threats=4, threats_spotted=3),
               on(back(2), kind="game", accuracy=70, threats=1, threats_spotted=1),  # too few to say anything
               on(back(2), kind="game", accuracy=70),  # none asked: a graded game, or checks switched off
               on(back(1), kind="game", accuracy=80, threats=5, threats_spotted=0)]
    c = charts(records, tz=UTC)
    assert [(p.day, p.value) for p in c["threats"].points] == [(back(3), 75), (back(1), 0)]
    assert [p.value for p in c["threats_average"].points] == [75, 37.5]
    assert charts([], tz=UTC)["threats"].points == ()


# --- milestones ------------------------------------------------------------------------------------------------

EVERYTHING = Facts(mistakes_fixed=0, courses=(CourseState("Ponziani", 10, 4, 1),), mates=frozenset({"a", "b"}),
                   endgames=frozenset({"kpk"}), lessons=frozenset({"l1", "l2"}))


def found(records, facts=Facts(), **kwargs):
    return {m.id: m for m in milestones(records, D, facts, tz=UTC, **kwargs)}


def game(day, result="win", rating=1000, mode="graded", side="white", hour=12, **detail):
    ok = {"win": True, "loss": False, "draw": None}[result]
    return on(day, hour, "game", ok, result=result, opponent_rating=rating, mode=mode, side=side, **detail)


def test_there_are_about_25_and_none_is_reached_at_the_start():
    ms = found([], EVERYTHING, playing=[])
    assert len(ms) == 28 and len(found([], EVERYTHING)) == 25
    assert all(m.reached is None and 0 <= m.fraction < 1 and m.goal > 0 for m in ms.values())
    assert all(m.title and m.description.endswith(".") for m in ms.values())
    assert len({m.title for m in ms.values()}) == len(ms)
    assert {m.group for m in ms.values()} == {"play", "tactics", "learn", "habit"}


def test_a_missing_feature_leaves_its_milestones_out():
    ids = set(found([]))
    assert not ids & {"course-learned", "course-mastered", "mates", "endgames", "lessons", "playing-1000"}
    assert {"first-win", "tactics-1200", "mistakes-50", "streak-7"} <= ids


def test_beating_bots_counts_only_without_the_coachs_help():
    ms = found([game(back(9), mode="coached", rating=1400)])
    assert ms["first-win"].reached == back(9) and ms["beat-800"].reached is None
    ms = found([game(back(9), rating=850), game(back(5), "loss", 1200), game(back(4), rating=1050),
                game(back(2), rating=1000, side="black")])
    assert (ms["beat-800"].reached, ms["beat-1000"].reached, ms["beat-1200"].reached) == (back(9), back(4), None)
    assert ms["beat-1200"].note == "Best win so far: 1050" and ms["beat-1200"].fraction == pytest.approx(650 / 800, abs=0.001)
    assert ms["both-colours"].reached == back(2)  # the win with Black; the 850 with White wouldn't have counted


def test_a_win_from_a_position_isnt_beating_the_bot():
    head_start = [game(back(9), rating=1700, started_from="Italian Game"),
                  game(back(8), rating=1700, side="black", started_from="Italian Game")]
    ms = found(head_start)
    assert not any(m.reached for mid, m in ms.items() if mid.startswith(("first-win", "beat-", "both-colours")))
    assert ms["days-50"].value == 2  # it's still practice
    assert found([*head_start, game(back(2), rating=850)])["first-win"].reached == back(2)


def test_a_game_from_a_set_up_position_is_time_spent_and_nothing_more():
    one = {"rating": 1700, "started_from": "position you set up", "set_position": True, "seconds": 600}
    records = [game(back(n), moves=30, accuracy=95, blunders=0, **one) for n in range(12)]
    ms = found(records)
    assert not any(ms[mid].reached for mid in ("first-win", "beat-800", "both-colours", "clean-game", "steady"))
    assert ms["days-50"].value == 12
    [total] = totals(records, D, UTC)["all"]
    assert (total.kind, total.count, total.minutes, total.success) == ("game", 12, 120, None)
    assert not charts(records, tz=UTC)["accuracy"].points


def test_a_clean_game_is_long_accurate_and_blunder_free():
    good = {"moves": 30, "accuracy": 88, "blunders": 0}
    for change in ({"moves": 8}, {"accuracy": 84}, {"accuracy": None}, {"blunders": 1}, {"blunders": None},
                   {"mode": "coached"}):
        assert found([game(D, **{**good, **change})])["clean-game"].reached is None, change
    assert found([game(D, "loss", **good)])["clean-game"].reached == D


def test_a_steady_average_needs_all_ten_games():
    nine = [game(back(20 - n), accuracy=90, moves=20) for n in range(9)]
    assert found(nine)["steady"].reached is None and found(nine)["steady"].note == ""
    assert found([*nine, game(back(3), accuracy=40, moves=20)])["steady"].reached == back(3)


def test_the_tactics_rating_has_to_settle_first():
    def rated(day, rating, n=1):
        return [on(day, 9, "tactic", mode="rated", rating=rating) for _ in range(n)]

    assert found(rated(back(9), 1450, 19))["tactics-1200"].reached is None
    ms = found(rated(back(9), 1100, 19) + rated(back(7), 1150) + rated(back(5), 1210) + rated(back(3), 1190))
    assert ms["tactics-1200"].reached == back(5)  # and falling back doesn't undo it
    assert ms["tactics-1400"].reached is None and ms["tactics-1400"].note == "Best so far: 1210"
    assert ms["tactics-1400"].fraction == pytest.approx(110 / 300, abs=0.001)  # from where it started, 1100


def test_mistakes_fixed_for_good():
    def reviews(puzzle, results, start=60):
        return [on(back(start - n), kind="mistake", ok=ok, puzzle=puzzle) for n, ok in enumerate(results)]

    log = [r for p in range(9) for r in reviews(f"p{p}", [True] * 4)]
    log += reviews("late", [True, True, True, False, True, True, True])
    assert found(log)["mistakes-10"].value == 9
    log.append(on(back(2), kind="mistake", ok=True, puzzle="late"))
    ms = found(log)
    assert (ms["mistakes-10"].value, ms["mistakes-10"].reached) == (10, back(2))
    assert ms["mistakes-50"].note == "10 of 50"
    # The puzzles' own count includes reviews from before the log began.
    ms = found(log, Facts(mistakes_fixed=50))
    assert ms["mistakes-10"].reached == back(2) and ms["mistakes-50"].reached == D


def test_solving_a_mistake_over_and_over_in_a_day_fixes_nothing():
    def solve(day, *results):
        return [on(day, hour=9 + n, kind="mistake", ok=ok, puzzle="p") for n, ok in enumerate(results)]

    def fixed(log):
        return found(log)["mistakes-10"].value

    assert fixed(solve(D, *[True] * 6)) == 0
    three = [r for n in (4, 3, 2) for r in solve(back(n), True, True)]
    assert fixed(three) == 0 and fixed([*three, *solve(back(1), True)]) == 1
    # Solving it again right after a miss is practice too: it comes back the next day.
    assert fixed([*three, *solve(back(1), False, True)]) == 0
    assert fixed([*solve(back(4), False, True), *three[2:], *solve(back(1), True)]) == 0


def test_courses_and_drills():
    log = [on(back(5), kind="mate", drill="a1", pattern="a"), on(back(4), kind="mate", drill="a2", pattern="a"),
           on(back(4), kind="mate", ok=False, drill="b1", pattern="b"), on(back(3), kind="mate", drill="x", pattern="x"),
           on(back(3), kind="endgame", ok=False, drill="kpk"), on(back(1), lesson="l1"), on(D, lesson="l2")]
    ms = found(log, EVERYTHING)
    assert (ms["mates"].value, ms["mates"].reached) == (1, None)
    assert ms["endgames"].reached is None and ms["lessons"].reached == D
    assert ms["course-learned"].note == "Ponziani: 4 of 10 lines" and ms["course-learned"].fraction == 0.4
    ms = found([*log, on(D, kind="mate", drill="b1", pattern="b")], EVERYTHING)
    assert ms["mates"].reached == D
    two = Facts(courses=(CourseState("Long", 100, 50, 0), CourseState("Short", 8, 8, 0), CourseState("Empty", 0, 0, 0)))
    assert found([], two)["course-learned"].reached == D and found([], two)["course-mastered"].reached is None


def test_habits():
    ms = found([on(back(30 - n)) for n in range(6)] + [on(back(20 - n)) for n in range(8)])
    assert ms["streak-7"].reached == back(14)
    assert ms["days-50"].value == 14 and ms["days-50"].fraction == 0.28


def test_runs():
    ms = found([on(back(3), kind="run", ok=None, mode="survival", score=16),
                on(back(2), kind="run", ok=None, mode="sprint", score=9)])
    assert ms["survival-15"].reached == back(3) and ms["survival-30"].note == "Best so far: 16"
    assert ms["sprint-10"].reached is None and ms["sprint-10"].fraction == 0.9


def test_playing_rating():
    history = [(on(back(30 - n))["at"], 900.0 + 15 * n) for n in range(9)]  # up to 1020, but nine games is too few
    assert found([], playing=history)["playing-1000"].reached is None
    ms = found([], playing=[*history, (on(back(5))["at"], 990.0), (on(back(3))["at"], 1005.0)])
    assert ms["playing-1000"].reached == back(3)
    assert ms["playing-1200"].fraction == pytest.approx(105 / 300) and ms["playing-1200"].note == "Best so far: 1005"


def test_the_book_keeps_the_day_even_if_the_reason_goes(tmp_path):
    path = tmp_path / "milestones.json"
    book = MilestoneBook(path)
    done = Facts(courses=(CourseState("Ponziani", 10, 10, 0),))
    assert book.record(milestones([], D, done, tz=UTC)) == ["course-learned"]
    assert book.record(milestones([], D, done, known=book.reached, tz=UTC)) == []
    # Later the course gets longer, so it isn't finished any more; the milestone still is.
    later = D + timedelta(days=30)
    again = MilestoneBook(path)
    grown = Facts(courses=(CourseState("Ponziani", 12, 10, 0),))
    m = {m.id: m for m in milestones([], later, grown, known=again.reached, tz=UTC)}["course-learned"]
    assert (m.reached, m.fraction, m.note) == (D, 1.0, "Ponziani: 10 of 12 lines")
    assert not MilestoneBook(tmp_path / "none.json").reached


def test_records_with_details_missing_dont_break_anything():
    """An older or newer version of a feature may not write every field."""
    bare = [on(back(n % 5), kind=kind, ok=ok) for n, kind in enumerate(sorted(KINDS)) for ok in (True, False, None)]
    assert streak(bare, D, UTC).current == 5
    json_ready = jsonable_encoder([week(bare, D, 5, 20, UTC), calendar(bare, D, tz=UTC), totals(bare, D, UTC),
                                   charts(bare, tz=UTC), milestones(bare, D, EVERYTHING, tz=UTC)])
    assert json_ready[1][-1]["day"] == "2026-12-26"
    assert tactics_history(bare) == []


@pytest.mark.parametrize("damaged", ["", "[]", '{"reached": {"first-win": "one day"}}'])
def test_a_damaged_book_is_set_aside(tmp_path, damaged):
    path = tmp_path / "milestones.json"
    path.write_text(damaged)
    assert MilestoneBook(path).reached == {}
    assert [p.read_text() for p in tmp_path.glob("milestones.json.damaged-*")] == [damaged]
