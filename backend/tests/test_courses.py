from datetime import UTC, datetime, timedelta

import chess

from app.courses import CourseProgress, courses, line_id, parse, problems

SMALL = """[Event "Main"]
[Course "Test Course"]
[Side "white"]

{ The main chapter. }
1. e4 e5 2. Nf3 Nc6 (2... d6 3. d4) (2... Qf6? 3. Nc3) 3. c3 { The Ponziani. } { Takes control of d4. } *

[Event "Second"]
[Course "Test Course"]
[Side "white"]

1. e4 c5 2. Nf3 d6 3. d4 *
"""


def write(tmp_path, text, name="test.pgn"):
    path = tmp_path / name
    path.write_text(text)
    return path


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
    assert c.intros == ("The main chapter.", "")
    assert c.lines[0].id == line_id(("e2e4", "e7e5", "g1f3", "b8c6", "c2c3"))
    assert c.line(c.lines[1].id) is c.lines[1] and c.line("nope") is None
    assert problems(c) == []


def test_a_line_inside_a_longer_one_is_dropped(tmp_path):
    text = SMALL + '\n[Event "Short"]\n[Course "Test Course"]\n[Side "white"]\n\n1. e4 e5 2. Nf3 *\n'
    assert len(parse(write(tmp_path, text)).lines) == 4


def test_problems_find_two_repertoire_moves_for_one_position(tmp_path):
    # The same position after 1.e4 e5 2.Nf3 Nc6 and 1.e4 Nc6 2.Nf3 e5, with different moves for White.
    text = SMALL + '\n[Event "Transposed"]\n[Course "Test Course"]\n[Side "white"]\n\n1. e4 Nc6 2. Nf3 e5 3. Bb5 *\n'
    found = problems(parse(write(tmp_path, text)))
    assert len(found) == 1 and "plays Bb5 where" in found[0]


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
    progress.learn(c.lines[0].id)
    progress.learn("a-line-no-longer-in-the-course")
    assert progress.summary(c) == {"total": 4, "learned": 1, "new": 3, "due": 1, "mastered": 0}


def test_the_courses_shipped():
    found = courses()
    assert found, "no course in data/courses"
    for c in found:
        assert problems(c) == [], c.id
        color = c.color
        for line in c.lines:
            board = chess.Board()
            for uci in line.moves:
                board.push_uci(uci)
            # Every line ends with the student's own move, so a run finishes on something they recalled.
            assert board.turn != color, " ".join(line.sans)
        assert len({line.id for line in c.lines}) == len(c.lines)
