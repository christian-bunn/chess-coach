import json
from datetime import UTC, datetime, timedelta

import chess
import pytest

from app import courses as module
from app.courses import (
    DATA, CourseProgress, GamesLookedAt, courses, line_id, look_at_games, moved_lines, next_up, parse, parting, problems,
    successor, unfinished,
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


# --------------------------------------------------------------------------------- the courses in real games

JAENISCH = "e4 e5 Nf3 Nc6 c3 Nf6 d4 Nxe4 d5 Ne7 Nxe5".split()
KNIGHTS, ONE_PAIR, D6 = "3dc41a6dd764", "a7eb0b7a7ed0", "0265f2283c27"  # the three lines that go through there


@pytest.fixture
def clock():
    return [datetime(2026, 12, 1, 9, tzinfo=UTC)]


@pytest.fixture
def progress(tmp_path, clock):
    return {c.id: CourseProgress.load(tmp_path / f"{c.id}.json", clock=lambda: clock[0]) for c in courses()}


def test_a_game_the_student_left(progress):
    game = moves_of(*JAENISCH[:8], "Bd3", "d5")
    found = parting(game, "white", progress)
    assert (found.who, found.ply, found.followed, found.played) == ("you", 8, 4, "f1d3")
    [move] = found.expected
    assert (move.san, move.uci) == ("d5", "d4d5") and move.why.startswith("This is the point of the opening.")
    # Five lines go through there. With none of them learned, the course's first is the one to practise.
    assert len(found.lines) == 5 and found.lines[0].line == KNIGHTS
    assert not found.begun and not any(line.learned for line in found.lines) and not found.reordered

    # It's about the lines that have been learned, the one due soonest first.
    progress["ponziani"].learn(D6)
    progress["ponziani"].review(D6, 0)
    progress["ponziani"].learn(ONE_PAIR)
    found = parting(game, "white", progress)
    assert found.begun and [(line.line, line.learned) for line in found.lines] == [(ONE_PAIR, True), (D6, True)]
    assert parting(game, "white", progress, practise=D6).lines[0].line == D6


def test_a_game_the_opponent_left(progress):
    progress["ponziani"].learn(D6)
    found = parting(moves_of(*JAENISCH, "c5", "d6"), "white", progress)
    assert (found.who, found.ply, found.followed, found.played) == ("opponent", 11, 6, "c7c5")
    # What the course has there is said in full, though only one of those lines has been learned.
    assert {m.san for m in found.expected} == {"d6", "Ng6"} and [line.line for line in found.lines] == [D6]


def test_a_whole_line_and_a_game_that_stopped_inside_one(progress):
    line = module.course("ponziani").line(KNIGHTS)
    found = parting((*line.moves, "c7c6"), "white", progress)
    assert (found.who, found.ply, found.followed) == ("whole", 17, 9)
    assert found.played is None and found.expected == () and [there.title for there in found.lines] == [line.title]
    found = parting(line.moves[:9], "white", progress)
    assert (found.who, found.ply, found.played) == ("ended", 9, None)


def test_a_game_that_never_entered_a_course(progress):
    assert parting((), "white", progress) is None
    assert parting(moves_of("b3", "e5", "Bb2"), "white", progress) is None
    assert parting(moves_of("e4", "e5", "f4", "exf4"), "white", progress) is None  # one move isn't following it
    assert parting(moves_of("e4", "e5", "Nf3", "f5"), "white", progress).who == "opponent"


def test_blacks_courses(progress):
    found = parting(moves_of("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6"), "black", progress)
    assert (found.who, found.ply, found.followed, found.played) == ("you", 5, 2, "g8f6")
    assert [m.san for m in found.expected] == ["Bc5"] and {line.course for line in found.lines} == {"black-e5"}
    found = parting(moves_of("e4", "e5", "Nf3", "Nc6", "h3", "Nf6"), "black", progress)
    assert (found.who, found.followed, found.played) == ("opponent", 2, "h2h3")


def test_two_courses_that_share_a_start(progress):
    game = moves_of("e4", "e5", "Nf3", "Nc6", "d4", "exd4")  # the Scotch, which no course plays
    found = parting(game, "white", progress)
    assert [m.san for m in found.expected] == ["c3", "Bc4", "Bb5"]
    # Once one of them is under way, it's the one that counts, whether or not the line itself has been learned.
    progress["italian"].learn(module.course("italian").lines[0].id)
    found = parting(game, "white", progress)
    assert [m.san for m in found.expected] == ["Bc4"] and {line.course for line in found.lines} == {"italian"}
    # Going into another course isn't leaving.
    progress["ponziani"].learn(KNIGHTS)
    found = parting(moves_of("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "b4"), "white", progress)
    assert (found.who, found.ply) == ("you", 6) and {line.course for line in found.lines} == {"italian"}


def test_another_order_of_moves_hasnt_left(progress):
    found = parting(moves_of("d4", "Nf6", "Bf4", "d5", "Nf3", "e6", "e3", "a6"), "white", progress)
    assert (found.who, found.ply, found.followed) == ("opponent", 7, 4) and found.reordered
    assert {line.course for line in found.lines} == {"london"}


class Games:
    """The library as the courses see it."""

    def __init__(self):
        self.kept = []

    def add(self, *sans, source="app", color="white", fen=None, given=0):
        gid = f"{len(self.kept):012x}"
        moves = list(moves_of(*sans))
        plies = [{"uci": uci, "grade": None if i < given else {"san": ""}} for i, uci in enumerate(moves)]
        self.kept.insert(0, {"id": gid, "source": source, "color": color, "set_position": fen is not None, "moves": moves,
                             "snapshot": {"plies": plies, "fen": fen}})
        return gid

    def list(self):
        return [{**g, "moves": len(g["moves"])} for g in self.kept]

    def get(self, gid):
        return next((g for g in self.kept if g["id"] == gid), None)


@pytest.fixture
def learned(progress, clock):
    """The Ponziani, with one line learned, played well twice, and not due until the 5th."""
    ponziani = progress["ponziani"]
    ponziani.learn(KNIGHTS)
    ponziani.review(KNIGHTS, 0)
    clock[0] += timedelta(days=1)
    ponziani.review(KNIGHTS, 0)
    assert ponziani.lines[KNIGHTS].due.startswith("2026-12-05")
    return ponziani


LEFT = (*JAENISCH[:8], "Bd3", "d5")


def test_a_line_left_in_a_game_comes_back_once(tmp_path, clock, progress, learned):
    games, path = Games(), tmp_path / "looked.json"
    games.add(*LEFT)
    looked = GamesLookedAt.load(path)
    before = learned.path.read_text()
    look_at_games(games, looked, progress)  # the games there already are only noted
    assert learned.path.read_text() == before and looked.slips == []

    gid = games.add(*LEFT)
    look_at_games(games, looked, progress)
    line = learned.lines[KNIGHTS]
    assert line.due == "2026-12-03T03:00:00+00:00" and (line.streak, line.lapses, line.reviews) == (0, 1, 2)
    assert [(s.game, s.line, s.due) for s in looked.slips] == [(gid, KNIGHTS, line.due)]
    assert looked.slip(moves_of(*LEFT), "white").game == gid and looked.slip(moves_of(*LEFT), "black") is None

    # Never again for the same game: not on the next look, and not after a restart.
    clock[0] += timedelta(days=1)
    learned.review(KNIGHTS, 0)
    after = learned.path.read_text()
    look_at_games(games, looked, progress)
    again = GamesLookedAt.load(path)
    assert again == looked
    look_at_games(games, again, progress)
    assert learned.path.read_text() == after


def test_what_doesnt_bring_a_line_back(tmp_path, progress, learned):
    games = Games()
    looked = GamesLookedAt.load(tmp_path / "looked.json")
    look_at_games(games, looked, progress)
    before = learned.path.read_text()
    whole = module.course("ponziani").line(KNIGHTS).sans
    games.add(*LEFT, source="lichess")
    games.add(*JAENISCH, "c5", "d6")  # the opponent left
    games.add(*whole, "c6", "Nd2")  # followed to its end
    games.add(*JAENISCH[:5], "d5", "exd5")  # a line that hasn't been learned
    games.add("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "d3")  # another course
    games.add(*LEFT, fen=chess.STARTING_FEN)  # a position that was set up
    games.add(*LEFT, given=9)  # played on from there: the move that left was there already
    games.kept.insert(0, {**games.kept[0], "id": "f" * 12, "moves": ["e2e5"]})  # and one that makes no sense
    look_at_games(games, looked, progress)
    assert learned.path.read_text() == before and looked.slips == []
    assert len(looked.seen) == len(games.kept) - 1  # all but the imported one


def test_a_line_due_already_isnt_put_off(tmp_path, progress, learned, clock):
    games = Games()
    looked = GamesLookedAt.load(tmp_path / "looked.json")
    look_at_games(games, looked, progress)
    clock[0] += timedelta(days=9)
    games.add(*LEFT)
    look_at_games(games, looked, progress)
    assert learned.lines[KNIGHTS].due.startswith("2026-12-05") and learned.lines[KNIGHTS].streak == 0


# ------------------------------------------------------------------------------------------- the courses shipped

SHIPPED = [
    "ponziani", "other-replies", "black-e5", "black-qgd", "italian", "london",
    "ruy-lopez", "vienna", "queens-gambit", "black-caro-kann", "black-sicilian", "black-kings-indian",
]


def test_the_courses_are_all_there_in_order():
    assert [c.id for c in courses()] == SHIPPED
    assert [c.side for c in courses()] == ["white", "white", "black", "black", "white", "white",
                                           "white", "white", "white", "black", "black", "black"]


def test_a_full_set_of_openings_can_be_picked():
    """One to play as White, an answer to 1.e4 and an answer to 1.d4: the page lists them that way, by the first
    move of the position on each course's card."""
    first = {c.id: c.position.split()[0] for c in courses() if c.side == "black"}
    assert {"e4", "d4"} == set(first.values())
    assert [cid for cid, move in first.items() if move == "d4"] == ["black-qgd", "black-kings-indian"]
    assert sum(c.side == "white" for c in courses()) == 7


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
