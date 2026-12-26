"""Fundamentals lessons and board-vision drills (/api/lessons/...).

The server keeps no place in a lesson beyond the step to pick it up from: checking an answer sends the whole answer.
A vision run's questions come all at once with their answers, because a timed drill can't wait for the network.

Whatever saves is `async`, so it runs on the event loop and two saves can't happen at once (a plain `def` runs in a
thread)."""

from __future__ import annotations

import random
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import vision
from ..activity import local_day
from ..config import Settings
from ..lessons import (
    Lesson, LessonProgress, LessonStore, StepResult, check, lesson, lessons, next_lesson, public_step, solution,
)
from ..today import Lesson as NextLesson
from ..today import Vision as NextDrill
from .common import activity

router = APIRouter(prefix="/api/lessons")

# How many of a drill's last runs the page gets.
HISTORY = 100


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.lessons = LessonStore(settings.progress_dir / "lessons.json")
    state.vision = vision.VisionStore(settings.progress_dir / "vision.json")
    lessons()
    vision.pool()


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    found, drill = next_lesson(state.lessons), vision.suggested_drill(state.vision)
    return {
        "lesson": found and NextLesson(**found),
        "vision": NextDrill(drill["id"], drill["title"], drill["why"], drill["minutes"]),
    }


class PlaceIn(BaseModel):
    step: int = Field(ge=0, le=50)


class FinishIn(BaseModel):
    first_try: int | None = Field(None, ge=0, le=50)  # how many steps were right at the first try
    seconds: float | None = Field(None, ge=0, le=86400)


class RunIn(BaseModel):
    level: int = Field(ge=1, le=vision.LEVELS)
    right: int = Field(ge=0, le=1000)
    wrong: int = Field(ge=0, le=1000)
    seconds: float | None = Field(None, ge=0, le=3600)


def _lessons(request: Request) -> LessonStore:
    return request.app.state.lessons


def _vision(request: Request) -> vision.VisionStore:
    return request.app.state.vision


def _lesson(lid: str) -> Lesson:
    found = lesson(lid)
    if found is None:
        raise HTTPException(404, "There's no such lesson")
    return found


def _drill(drill: str) -> vision.Drill:
    if drill not in vision.DRILLS_BY_ID:
        raise HTTPException(404, "There's no such drill")
    return vision.DRILLS_BY_ID[drill]


# Board vision comes first: "vision" would otherwise be read as a lesson's name.


@router.get("/vision")
async def vision_drills(request: Request) -> dict:
    """Every drill with the student's level, best scores and last runs (oldest first), and the one to do next."""
    store = _vision(request)
    runs: dict[str, list[dict]] = {}
    for record in activity(request).records(["vision"]):
        detail = record["detail"]
        # Runs logged before the level was can't be compared with any others, so they're left out.
        if detail.get("level") is not None and detail.get("score") is not None:
            runs.setdefault(detail.get("drill"), []).append(
                {"day": local_day(record["at"]).isoformat(), "level": detail["level"], "score": detail["score"]})
    drills = [d | {"history": runs.get(d["id"], [])[-HISTORY:]} for d in store.summary()]
    return {"drills": drills, "levels": vision.LEVELS, "next": vision.suggested_drill(store)["id"]}


@router.get("/vision/{drill}/questions")
def vision_questions(drill: str, level: int = Query(ge=1, le=vision.LEVELS), n: int = Query(40, ge=1, le=100),
                     seed: int | None = None) -> list[dict]:
    """Questions for a run, answers included. The same seed gives the same ones."""
    found = vision.questions(_drill(drill).id, level, random.Random(seed), n)
    return [q.as_dict() | {"notes": vision.notes(q)} for q in found]


@router.post("/vision/{drill}/runs")
async def vision_run(drill: str, body: RunIn, request: Request) -> vision.RunResult:
    """Record a finished run. Says how it compares with the best, and the level for next time."""
    result = _vision(request).record(_drill(drill).id, body.level, body.right, body.wrong)
    activity(request).add("vision", seconds=body.seconds, drill=drill, level=body.level, score=result.score)
    return result


@router.get("")
async def lesson_path(request: Request) -> dict:
    """Every lesson in order, with what's done, and the next one."""
    store = _lessons(request)
    found = next_lesson(store)
    return {"lessons": store.summary(), "next": found and found["id"]}


@router.get("/{lid}")
async def get_lesson(lid: str, request: Request) -> dict:
    """A lesson with its steps (not their answers), where the student is up to, and what comes after it."""
    found = _lesson(lid)
    order = [x.id for x in lessons()]
    after = lessons()[order.index(lid) + 1] if order.index(lid) + 1 < len(order) else None
    return {
        "id": found.id, "title": found.title, "why": found.why, "minutes": found.minutes, "takeaway": found.takeaway,
        "part": found.part, "theme": found.themes[0] if found.themes else None,
        "steps": [public_step(s) for s in found.steps], "progress": asdict(_lessons(request).progress(lid)),
        "after": after and {"id": after.id, "title": after.title},
    }


@router.get("/{lid}/steps/{step}/check")
async def check_step(lid: str, step: int, answer: list[str] = Query([], max_length=64)) -> StepResult:
    """Mark an answer: the squares tapped, the option's number, or the student's moves in this step so far."""
    found = _lesson(lid)
    try:
        choice = 0 <= step < len(found.steps) and found.steps[step].type == "choice"
        return check(found, step, int(answer[0]) if choice and answer else answer)
    except ValueError as error:
        raise HTTPException(400, str(error))


@router.get("/{lid}/steps/{step}/solution")
async def step_solution(lid: str, step: int, turn: int = Query(0, ge=0)) -> list[str]:
    """The answer, for a student who asks to be shown."""
    try:
        return solution(_lesson(lid), step, turn) if step >= 0 else []
    except IndexError:
        raise HTTPException(404, "There's no such step")


@router.post("/{lid}/place")
async def save_place(lid: str, body: PlaceIn, request: Request) -> LessonProgress:
    """Remember the step the student has got to."""
    _lesson(lid)
    try:
        return _lessons(request).at(lid, body.step)
    except ValueError:
        raise HTTPException(400, "There's no such step")


@router.post("/{lid}/finish")
async def finish_lesson(lid: str, body: FinishIn, request: Request) -> LessonProgress:
    _lesson(lid)
    activity(request).add("lesson", ok=True, seconds=body.seconds, lesson=lid)
    return _lessons(request).finish(lid, body.first_try)
