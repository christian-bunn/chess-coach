"""Opening courses, learned line by line (/api/courses)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..courses import Course, CourseProgress, course as find_course, courses as all_courses
from .common import activity

router = APIRouter()


def setup(state, settings: Settings) -> None:
    all_courses()  # read them now, so opening the page doesn't wait
    state.courses_dir = settings.progress_dir / "courses"
    state.course_progress = {}  # course id -> CourseProgress, loaded the first time it's asked for


class LineReviewIn(BaseModel):
    mistakes: int = Field(ge=0, le=1000)
    seconds: float | None = Field(None, ge=0, le=86400)


def _course(cid: str) -> Course:
    found = find_course(cid)
    if found is None:
        raise HTTPException(404, "No such course")
    return found


def _course_progress(request: Request, c: Course) -> CourseProgress:
    loaded: dict[str, CourseProgress] = request.app.state.course_progress
    if c.id not in loaded:
        loaded[c.id] = CourseProgress.load(request.app.state.courses_dir / f"{c.id}.json")
    return loaded[c.id]


def _course_line(c: Course, lid: str):
    line = c.line(lid)
    if line is None:
        raise HTTPException(404, "No such line in this course")
    return line


@router.get("/api/courses")
async def list_courses(request: Request) -> list[dict]:
    """The courses, with how far the student has got in each."""
    return [
        {"id": c.id, "name": c.name, "side": c.side, "chapters": len(c.chapters), **_course_progress(request, c).summary(c)}
        for c in all_courses()
    ]


@router.get("/api/courses/{cid}")
async def get_course(cid: str, request: Request) -> dict:
    """A course in full: its chapters, and every line with the student's progress on it (null while it's new)."""
    c = _course(cid)
    progress = _course_progress(request, c)
    return {
        "id": c.id,
        "name": c.name,
        "side": c.side,
        "chapters": list(c.chapters),
        "intros": list(c.intros),
        "lines": [
            {"id": line.id, "chapter": line.chapter, "moves": list(line.moves), "sans": list(line.sans),
             "traps": list(line.traps), "notes": list(line.notes), "ideas": list(line.ideas),
             "progress": progress.lines.get(line.id)}
            for line in c.lines
        ],
        "summary": progress.summary(c),
    }


@router.post("/api/courses/{cid}/lines/{lid}/learn")
async def learn_line(cid: str, lid: str, request: Request) -> dict:
    """Mark a line learned (played through with its moves shown): it's due straight away, to play from memory."""
    c = _course(cid)
    _course_line(c, lid)
    progress = _course_progress(request, c)
    if lid not in progress.lines:
        activity(request).add("line", ok=True, course=c.id, line=lid, mode="learn", mistakes=0)
    return {"line": progress.learn(lid), "summary": progress.summary(c)}


@router.post("/api/courses/{cid}/lines/{lid}/review")
async def review_line(cid: str, lid: str, body: LineReviewIn, request: Request) -> dict:
    """Record a run of a learned line from memory. Only a due line's run counts: {"line", "counted", "summary"}."""
    c = _course(cid)
    _course_line(c, lid)
    progress = _course_progress(request, c)
    result = progress.review(lid, body.mistakes)
    if result is None:
        raise HTTPException(409, "Learn this line first")
    line, counted = result
    activity(request).add("line", ok=body.mistakes == 0, seconds=body.seconds, course=c.id, line=lid, mode="review", mistakes=body.mistakes)
    return {"line": line, "counted": counted, "summary": progress.summary(c)}


@router.delete("/api/courses/{cid}/lines/{lid}")
async def forget_line(cid: str, lid: str, request: Request) -> dict:
    """Put a line back to new, to learn it again from the start."""
    c = _course(cid)
    _course_line(c, lid)
    progress = _course_progress(request, c)
    if not progress.forget(lid):
        raise HTTPException(404, "That line is new already")
    return {"summary": progress.summary(c)}
