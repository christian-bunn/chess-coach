import json
from datetime import UTC, datetime, timedelta

import chess
import pytest

from app import courses as module
from app.courses import (
    DATA, CourseProgress, courses, line_id, moved_lines, next_up, parse, problems, successor, unfinished,
)

SMALL = """[Event "Main"]
[Course "Test Course"]
[Side "white"]

{ The main chapter. }
1. e4 e5 2. Nf3 Nc6 (2... d6 3. d4) (2... Qf6? 3. Nc3) 3. c3 { The Ponziani. } { Line: The quiet move }
{ From here: Play d4. } { Takes control of d4. } *

[Event "Second"]
[Course "Test Course"]
[Side "white"]

1. e4 c5 2. Nf3 d6 3. d4 *
"""


def write(tmp_path, text, name="test.pgn"):
    path = tmp_path / name
    path.write_text(text)
    return path


def chapter(moves, side="white"):
    return f'\n[Event "Another"]\n[Course "Test Course"]\n[Side "{side}"]\n\n{moves} *\n'


def test_lines_chapters_and_traps(tmp_path):
    c = parse(write(tmp_path, SMALL))
    assert (c.id, c.name, c.side, c.chapters) == ("test", "Test Course", "white", ("Main", "Second"))
    assert [" ".join(line.sans) for line in c.lines] == [
        "e4 e5 Nf3 Nc6 c3",
        "e4 e5 Nf3 d6 d4",
        "e4 e5 Nf3 Qf6 Nc3",
        "e4 c5 Nf3 d6 d4",
    ]
    assert [line.chapter for line in c.lines] == [0, 0, 0, 1]
    assert c.lines[2].traps == (3,) and c.lines[0].traps == ()  # 2...Qf6? is the mistake
    # A move's last comment is the engine's note; any before it are written notes on the plan.
    assert c.lines[0].notes == ("", "", "", "", "Takes control of d4.") and len(c.lines[1].notes) == 5
    assert c.lines[0].ideas == ("", "", "", "", "The Ponziani.") and c.lines[1].ideas[4] == ""
    # What's about the whole line is kept apart from what's about its last move.
    assert (c.lines[0].title, c.lines[0].closing) == ("The quiet move", "Play d4.")
    assert (c.lines[1].title, c.lines[1].closing) == ("", "")
    assert c.intros == ("The main chapter.", "")
    assert c.lines[0].id == line_id(("e2e4", "e7e5", "g1f3", "b8c6", "c2c3"))
    assert c.line(c.lines[1].id) is c.lines[1] and c.line("nope") is None
    assert problems(c) == []


def test_what_a_course_is_about(tmp_path):
    path = write(tmp_path, SMALL)
    assert parse(path).description == ""
    about = {"id": "test", "description": "A test.", "suits": "Testers.", "plan": "Test.", "level": "Any"}
    write(tmp_path, json.dumps([{"id": "other"}, about]), "courses.json")
    c = parse(path)
    assert (c.description, c.suits, c.plan, c.level, c.order) == ("A test.", "Testers.", "Test.", "Any", 1)


def test_a_line_inside_a_longer_one_is_dropped(tmp_path):
    assert len(parse(write(tmp_path, SMALL + chapter("1. e4 e5 2. Nf3"))).lines) == 4


def test_problems_find_two_repertoire_moves_for_one_position(tmp_path):
    # The same position after 1.e4 e5 2.Nf3 Nc6 and 1.e4 Nc6 2.Nf3 e5, with different moves for White.
    found = problems(parse(write(tmp_path, SMALL + chapter("1. e4 Nc6 2. Nf3 e5 3. Bb5"))))
    assert len(found) == 1 and "plays Bb5 where" in found[0]


def test_problems_find_a_line_that_ends_or_goes_round_wrongly(tmp_path):
    [found] = problems(parse(write(tmp_path, SMALL + chapter("1. e4 e6 2. d4 d5"))))
    assert "ends on the opponent's move" in found
    # Going back to the first position: the repertoire can't have both moves there either.
    found = problems(parse(write(tmp_path, chapter("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3"))))
    assert any("repeats a position with Ng8" in text for text in found)


def test_unfinished_finds_missing_words(tmp_path):
    found = " / ".join(unfinished(parse(write(tmp_path, SMALL))))
    for missing in ("no description", "Second: no introduction", "e4 e5 Nf3 d6 d4: no title", "no closing",
                    "written notes on only 1 of the student's 3 moves", "3 moves long"):
        assert missing in found


# ----------------------------------------------------------------------------------- a course rewritten


def moves_of(*sans):
    board = chess.Board()
    return tuple(board.push_san(san).uci() for san in sans)


def test_the_line_that_carries_on_an_old_one(tmp_path):
    c = parse(write(tmp_path, SMALL))
    knights, d6, qf6, sicilian = c.lines
    # Past the reply that makes the line what it is, the rest can differ.
    assert successor(moves_of("e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4"), c) is knights
    assert successor(moves_of("e4", "c5", "c3"), c) is sicilian
    # A reply the course doesn't have any more isn't the same line, though it shares a start.
    assert successor(moves_of("e4", "e5", "Nf3", "Nf6", "Nxe5"), c) is None
    assert successor(moves_of("d4", "d5"), c) is None


def test_every_old_line_is_accounted_for():
    """moved.json lists the lines a course used to have, moves and all, so what it says can be worked out again."""
    listed = json.loads((DATA / "moved.json").read_text())
    assert len(listed["ponziani"]) == 102
    for cid, old_lines in listed.items():
        c = module.course(cid)
        for old in old_lines:
            moves = moves_of(*old["moves"].split())
            assert line_id(moves) == old["id"]
            now = successor(moves, c)
            assert old["now"] == (now.id if now else None), old["moves"]
            assert c.line(old["id"]) is None


# The two lines the student had learned before the Ponziani course was cut down.
OLD = {
    "1b7a41bc47c4": {"learned": "2026-12-19T11:49:56+00:00", "due": "2026-12-20T12:16:27+00:00", "streak": 0,
                     "reviews": 1, "lapses": 1, "last_mistakes": 3},
    "e4b3fe301c77": {"learned": "2026-12-20T02:30:46+00:00", "due": "2026-12-21T02:32:47+00:00", "streak": 0,
                     "reviews": 1, "lapses": 1, "last_mistakes": 1},
}


def test_progress_on_old_lines_moves_over(tmp_path):
    path = write(tmp_path, json.dumps({"version": 1, "lines": {**OLD, "unknown": OLD["1b7a41bc47c4"]}}), "ponziani.json")
    c = module.course("ponziani")
    now = moved_lines("ponziani")
    progress = CourseProgress.load(path)
    # Both lines are still in the course, a little shorter, with their schedules as they were.
    first, second = (c.line(now[lid]) for lid in OLD)
    assert first.sans[:14] == ("e4", "e5", "Nf3", "Nc6", "c3", "Nf6", "d4", "Nxe4", "d5", "Ne7", "Nxe5", "Ng6", "Qe2", "Qe7")
    assert second.sans[13] == "Nxe5"
    assert progress.lines[first.id].due == OLD["1b7a41bc47c4"]["due"] and progress.lines[first.id].reviews == 1
    assert progress.summary(c)["learned"] == 2
    # Nothing is dropped, and reading didn't write.
    assert set(progress.moved) == set(OLD) and "unknown" in progress.lines
    assert json.loads(path.read_text())["version"] == 1

    # It happens once: a line put back to new after that stays new.
    assert progress.forget(first.id)
    again = CourseProgress.load(path)
    assert first.id not in again.lines and second.id in again.lines and set(again.moved) == set(OLD)
    assert again == progress


def test_two_old_lines_can_become_one(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "moved_lines", lambda cid: {"1b7a41bc47c4": "new", "e4b3fe301c77": "new"})
    path = write(tmp_path, json.dumps({"version": 1, "lines": OLD}), "any.json")
    assert CourseProgress.load(path).lines["new"].due == OLD["1b7a41bc47c4"]["due"]  # the first one due
    already = {**OLD, "new": {"learned": "2026-12-24T00:00:00+00:00", "due": "2026-12-30T00:00:00+00:00"}}
    write(tmp_path, json.dumps({"version": 1, "lines": already}), "any.json")
    assert CourseProgress.load(path).lines["new"].due.startswith("2026-12-30")  # and never over a newer run


# ----------------------------------------------------------------------------------------------- progress


def test_line_schedule(tmp_path):
    now = [datetime(2026, 12, 1, 9, tzinfo=UTC)]
    progress = CourseProgress.load(tmp_path / "c.json", clock=lambda: now[0])
    assert progress.review("x", 0) is None  # not learned yet
    first = progress.learn("x")
    assert first.due == first.learned  # due straight away
    line, counted = progress.review("x", 0)
    assert counted and line.streak == 1
    assert progress.review("x", 0)[1] is False  # not due again until tomorrow
    now[0] += timedelta(days=1)
    line, counted = progress.review("x", 0)
    assert counted and line.streak == 2 and line.due.startswith("2026-12-05")  # then 3 days
    now[0] += timedelta(days=3)
    line, _ = progress.review("x", 2)
    assert line.streak == 0 and line.lapses == 1 and line.last_mistakes == 2 and line.due.startswith("2026-12-06")
    # Saved, and read back.
    again = CourseProgress.load(tmp_path / "c.json", clock=lambda: now[0])
    assert again.lines["x"] == line
    assert again.forget("x") and not again.forget("x")


def test_summary_counts_only_the_course_lines(tmp_path):
    c = parse(write(tmp_path, SMALL))
    progress = CourseProgress.load(tmp_path / "c.json")
    assert progress.summary(c)["next_due"] is None
    due = progress.learn(c.lines[0].id).due
    progress.learn("a-line-no-longer-in-the-course")
    assert progress.summary(c) == {"total": 4, "learned": 1, "new": 3, "due": 1, "mastered": 0, "next_due": due}


def test_the_next_review_is_the_soonest(tmp_path):
    now = [datetime(2026, 12, 1, 9, tzinfo=UTC)]
    c = parse(write(tmp_path, SMALL))
    progress = CourseProgress.load(tmp_path / "c.json", clock=lambda: now[0])
    for line in c.lines[:2]:
        progress.learn(line.id)
        progress.review(line.id, 0)
    now[0] += timedelta(days=1)
    progress.review(c.lines[0].id, 0)  # back in 3 days, while the other is waiting
    assert progress.summary(c)["next_due"] == progress.lines[c.lines[1].id].due
    progress.review(c.lines[1].id, 1)
    assert progress.summary(c)["due"] == 0 and progress.summary(c)["next_due"].startswith("2026-12-03")


def test_a_course_put_back_to_new_is_set_aside(tmp_path):
    path = tmp_path / "c.json"
    progress = CourseProgress.load(path)
    assert not progress.reset()
    progress.learn("x")
    before = path.read_text()
    assert progress.reset() and not progress.lines and not CourseProgress.load(path).lines
    [kept] = tmp_path.glob("c.json.reset-*")
    assert kept.read_text() == before
    progress.learn("y")  # and it carries on from there
    assert list(CourseProgress.load(path).lines) == ["y"]


def test_what_to_do_next(tmp_path):
    first = parse(write(tmp_path, SMALL, "first.pgn"))
    second = parse(write(tmp_path, chapter("1. d4 d5 2. c4") + chapter("1. d4 Nf6 2. c4"), "second.pgn"))
    now = [datetime(2026, 12, 1, 9, tzinfo=UTC)]
    progress = {c.id: CourseProgress.load(tmp_path / f"{c.id}.json", clock=lambda: now[0]) for c in (first, second)}

    def following(have=progress):
        found = next_up(have, (first, second))
        return found and (found.kind, found.course, found.line)

    # Nothing started: the first course, whether or not anything has been loaded for it.
    assert following() == following({}) == ("start", "first", first.lines[0].id)
    # A line just learned is due, before anything new.
    progress["second"].learn(second.lines[0].id)
    assert following() == ("review", "second", second.lines[0].id)
    progress["second"].review(second.lines[0].id, 0)
    # Then the course under way, not the first in the list.
    found = next_up(progress, (first, second))
    assert (found.kind, found.course, found.line) == ("learn", "second", second.lines[1].id)
    assert (found.name, found.due, found.learned, found.total) == ("Test Course", 0, 1, 2)
    # With two under way, the one a line was learned in last.
    now[0] += timedelta(hours=1)
    progress["first"].learn(first.lines[0].id)
    progress["first"].review(first.lines[0].id, 0)
    assert following() == ("learn", "first", first.lines[1].id)
    # Of two lines due, the one that has waited longer.
    now[0] += timedelta(days=2)
    assert following() == ("review", "second", second.lines[0].id)
    # Everything learned and nothing due.
    for c in (first, second):
        for line in c.lines:
            progress[c.id].learn(line.id)
            progress[c.id].review(line.id, 0)
    assert following() is None


# ------------------------------------------------------------------------------------------- the courses shipped

SHIPPED = ["ponziani", "other-replies", "black-e5", "black-qgd", "italian", "london"]


def test_the_courses_are_all_there_in_order():
    assert [c.id for c in courses()] == SHIPPED
    assert [c.side for c in courses()] == ["white", "white", "black", "black", "white", "white"]


@pytest.mark.parametrize("cid", SHIPPED)
def test_a_course_is_sound_and_finished(cid):
    c = module.course(cid)
    assert problems(c) == [] and unfinished(c) == []
    assert 8 <= len(c.lines) <= 14  # short enough to finish and remember
    assert len({line.title for line in c.lines}) == len(c.lines)
    # The position on its card is one the course goes through.
    assert any(" ".join(line.sans).startswith(c.position + " ") for line in c.lines)
    for line in c.lines:
        assert len(line.title) <= 40 and len(line.closing) <= 260, line.title
        for idea in line.ideas:
            assert len(idea) <= 240, idea
        # The opponent can be marked as going wrong, never the student.
        assert all((i % 2 == 0) != (c.side == "white") for i in line.traps)


@pytest.mark.parametrize("cid", SHIPPED)
def test_the_engine_has_checked_every_line(cid):
    """checks.json is what tools/grow_course.py found with Stockfish. A line that's not in it hasn't been checked."""
    checked = json.loads((DATA / "seeds" / "checks.json").read_text())[cid]
    c = module.course(cid)
    assert {line.id for line in c.lines} == set(checked)
    for line in c.lines:
        assert checked[line.id]["worst"] <= 4, line.title  # win% given away by the student's worst move
        assert checked[line.id]["end"] >= 45, line.title  # and the student's win% where it ends
