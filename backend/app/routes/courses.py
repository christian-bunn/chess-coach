"""Opening courses, learned line by line (/api/courses)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Literal

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..courses import (
    Course, CourseProgress, GamesLookedAt, course as find_course, courses as all_courses, due_lines, look_at_games, next_new,
    next_up, parting,
)
from ..today import LinesDue, NewLine
from .common import activity, replay

router = APIRouter()


def setup(state, settings: Settings) -> None:
    all_courses()  # read them now, so opening the page doesn't wait
    state.courses_dir = settings.progress_dir / "courses"
    state.course_progress = {}  # course id -> CourseProgress, loaded the first time it's asked for
    state.games_looked_at = None  # GamesLookedAt, the same
    _look(state)  # now, so that on the very first start the games so far are told from the ones to come


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    progress = _all_progress(state)
    due = {c.id: progress[c.id].summary(c)["due"] for c in all_courses()}
    new = next_new(progress)
    return {
        "lines_due": tuple(LinesDue(c.id, c.name, due[c.id]) for c in all_courses() if due[c.id]),
        "new_line": new and NewLine(
            new.course, new.name, new.total - new.learned, new.title, new.line,
            start=new.kind == "start", first=not any(p.lines for p in progress.values()),
        ),
    }


class LineLearnIn(BaseModel):
    seconds: float | None = Field(None, ge=0, le=86400)


class LineReviewIn(LineLearnIn):
    mistakes: int = Field(ge=0, le=1000)


class GameIn(BaseModel):
    """A game to read against the courses. (The page doesn't ask about one from a position that was set up.)"""

    moves: list[str] = Field(max_length=2000)  # UCI, from the normal start
    color: Literal["white", "black"]  # the student's


def _course(cid: str) -> Course:
    found = find_course(cid)
    if found is None:
        raise HTTPException(404, "No such course")
    return found


def _opened(state, c: Course) -> CourseProgress:
    loaded: dict[str, CourseProgress] = state.course_progress
    if c.id not in loaded:
        loaded[c.id] = CourseProgress.load(state.courses_dir / f"{c.id}.json")
    return loaded[c.id]


def _look(state) -> GamesLookedAt:
    """Read any games played here since the last time against the courses, which can bring a line back. It's done
    whenever the courses are asked for anything, so what they say always counts the latest game."""
    path = state.courses_dir / "games-looked-at.json"
    looked: GamesLookedAt | None = getattr(state, "games_looked_at", None)
    if looked is None or looked.path != path:
        looked = state.games_looked_at = GamesLookedAt.load(path)
    if (library := getattr(state, "library", None)) is not None:
        look_at_games(library, looked, {c.id: _opened(state, c) for c in all_courses()})
    return looked


def _progress(state, c: Course) -> CourseProgress:
    _look(state)
    return _opened(state, c)


def _all_progress(state) -> dict[str, CourseProgress]:
    _look(state)
    return {c.id: _opened(state, c) for c in all_courses()}


def _course_line(c: Course, lid: str):
    line = c.line(lid)
    if line is None:
        raise HTTPException(404, "No such line in this course")
    return line


def _about(c: Course) -> dict:
    """What a course is, for its card and its page."""
    board = chess.Board()
    position = [board.push_san(san).uci() for san in c.position.split()]
    return {
        "id": c.id, "name": c.name, "side": c.side, "level": c.level, "description": c.description, "suits": c.suits,
        "plan": c.plan, "position": position,
    }


@router.get("/api/courses")
async def list_courses(request: Request) -> list[dict]:
    """The courses, in the order to do them, with how far the student has got in each."""
    progress = _all_progress(request.app.state)
    return [{**_about(c), "chapters": len(c.chapters), **progress[c.id].summary(c)} for c in all_courses()]


@router.get("/api/courses/next")
async def what_next(request: Request) -> dict:
    """What to do next in the courses (see courses.next_up; null if there's nothing), and every line that's due, in any
    course, the one that has waited longest first."""
    progress = _all_progress(request.app.state)
    found = next_up(progress)
    return {"next": found and asdict(found), "due": [asdict(line) for line in due_lines(progress)]}


@router.post("/api/courses/check")
async def check_game(body: GameIn, request: Request) -> dict:
    """Where a game parted from the courses (courses.Parting), for its review: {"parting", "back"}. `parting` is null if
    it never entered one. `back` is when the first of its lines is due again, if this game is what brought it back and
    it hasn't been practised since."""
    replay(body.moves)  # they have to be a game
    state = request.app.state
    progress = _all_progress(state)
    slip = _look(state).slip(body.moves, body.color)
    found = parting(body.moves, body.color, progress, practise=slip and slip.line)
    entry = progress[slip.course].lines.get(slip.line) if slip and found and found.lines[0].line == slip.line else None
    return {"parting": found and asdict(found), "back": entry.due if entry and entry.due == slip.due else None}


@router.get("/api/courses/{cid}")
async def get_course(cid: str, request: Request) -> dict:
    """A course in full: its chapters, and every line with the student's progress on it (null while it's new)."""
    c = _course(cid)
    progress = _progress(request.app.state, c)
    return {
        **_about(c),
        "chapters": list(c.chapters),
        "intros": list(c.intros),
        "lines": [
            {"id": line.id, "chapter": line.chapter, "title": line.title, "moves": list(line.moves),
             "sans": list(line.sans), "traps": list(line.traps), "notes": list(line.notes), "ideas": list(line.ideas),
             "closing": line.closing, "progress": progress.lines.get(line.id)}
            for line in c.lines
        ],
        "summary": progress.summary(c),
    }


@router.post("/api/courses/{cid}/lines/{lid}/learn")
async def learn_line(cid: str, lid: str, request: Request, body: LineLearnIn | None = None) -> dict:
    """Mark a line learned (played through with its moves shown): it's due straight away, to play from memory."""
    c = _course(cid)
    _course_line(c, lid)
    progress = _progress(request.app.state, c)
    if lid not in progress.lines:
        activity(request).add("line", ok=True, seconds=body and body.seconds, course=c.id, line=lid, mode="learn", mistakes=0)
    return {"line": progress.learn(lid), "summary": progress.summary(c)}


@router.post("/api/courses/{cid}/lines/{lid}/review")
async def review_line(cid: str, lid: str, body: LineReviewIn, request: Request) -> dict:
    """Record a run of a learned line from memory. Only a due line's run counts: {"line", "counted", "summary"}."""
    c = _course(cid)
    _course_line(c, lid)
    progress = _progress(request.app.state, c)
    result = progress.review(lid, body.mistakes)
    if result is None:
        raise HTTPException(409, "Learn this line first")
    line, counted = result
    activity(request).add(
        "line", ok=body.mistakes == 0, seconds=body.seconds, course=c.id, line=lid, mode="review", mistakes=body.mistakes,
    )
    return {"line": line, "counted": counted, "summary": progress.summary(c)}


@router.delete("/api/courses/{cid}/lines/{lid}")
async def forget_line(cid: str, lid: str, request: Request) -> dict:
    """Put a line back to new, to learn it again from the start."""
    c = _course(cid)
    _course_line(c, lid)
    progress = _progress(request.app.state, c)
    if not progress.forget(lid):
        raise HTTPException(404, "That line is new already")
    return {"summary": progress.summary(c)}


@router.delete("/api/courses/{cid}/progress")
async def forget_course(cid: str, request: Request) -> dict:
    """Put a whole course back to new. What was learned is set aside in the progress folder, not deleted."""
    c = _course(cid)
    progress = _progress(request.app.state, c)
    if not progress.reset():
        raise HTTPException(404, "That course is new already")
    return {"summary": progress.summary(c)}
