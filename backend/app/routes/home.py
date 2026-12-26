"""Today's plan, the profile, streaks and progress (/api/home/...).

Home and Progress are made from what the other features know. Each gives its part through `signals(state)` and
`rating_history(state)` (see __init__.py), and one that isn't there or goes wrong only leaves its own part out: this is
the first page of the day, so it has to open whatever state the rest is in.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import fields
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from ..backup import KEEP, archive, copies
from ..config import Settings
from ..courses import CourseProgress
from ..courses import courses as all_courses
from ..endgames import load_drills, load_mates
from ..lessons import lessons
from ..profile import ProfileStore, options
from ..progress import (
    CourseState,
    Facts,
    Milestone,
    MilestoneBook,
    RatingHistory,
    calendar,
    charts,
    local_today,
    milestones,
    recent_change,
    streak,
    tactics_history,
    totals,
    week,
)
from ..today import Signals, TodayStore
from .common import activity

router = APIRouter(prefix="/api/home")
log = logging.getLogger(__name__)
_logged: set[str] = set()

CHANGE_DAYS = 30


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.profile = ProfileStore(settings.progress_dir / "profile.json")
    state.today = TodayStore(settings.progress_dir / "today.json")
    state.milestones = MilestoneBook(settings.progress_dir / "milestones.json")
    state.progress_dir = settings.progress_dir


# --- What the other features know ------------------------------------------------------------------------------


def _log_once(message: str, exc_info: bool = False) -> None:
    """Home is asked for many times a day, and saying it every time wouldn't help."""
    if message not in _logged:
        _logged.add(message)
        log.warning(message, exc_info=exc_info)


def _attempt[T](what: str, ask: Callable[[], T], otherwise: T) -> T:
    try:
        return ask()
    except Exception:
        _log_once(f"Home carries on without {what}, which failed", exc_info=True)
        return otherwise


def _features() -> dict[str, Any]:
    from . import FEATURES  # here, because that package imports this module

    return {feature.__name__.rpartition(".")[2]: feature for feature in FEATURES}


def gather(state) -> Signals:
    """Everything the features say about what to do next, as one."""
    found: dict[str, Any] = {}
    for name, feature in _features().items():
        if hasattr(feature, "signals"):
            found |= _attempt(f"the {name} signals", lambda feature=feature: dict(feature.signals(state)), {})
    known = {f.name for f in fields(Signals)}
    if missing := known - found.keys():
        _log_once(f"No feature gives the daily plan: {', '.join(sorted(missing))}")
    if unknown := found.keys() - known:
        _log_once(f"The daily plan doesn't know: {', '.join(sorted(unknown))}")
    # Nothing to say can also be said with None, which only some fields take.
    return Signals(**{name: value for name, value in found.items() if name in known and value is not None})


def histories(state) -> dict[str, RatingHistory]:
    """The tactics and playing ratings over time. Tactics falls back on the ratings in the activity log."""
    features = _features()

    def ask(name: str) -> list[tuple[str, float]] | None:
        feature = features.get(name)
        if not hasattr(feature, "rating_history"):
            return None
        return _attempt(f"the {name} ratings",
                        lambda: [(point["at"], point["rating"]) for point in feature.rating_history(state)], None)

    tactics = ask("tactics")
    return {"tactics": tactics_history(state.activity.records()) if tactics is None else tactics,
            "playing": ask("bots") or []}


def facts(state) -> Facts:
    """What the milestones need besides the log."""
    def course_states() -> tuple[CourseState, ...]:
        out = []
        for course in all_courses():
            # The courses' own copy if it's open, as that's the one being changed.
            progress = state.course_progress.get(course.id) or CourseProgress.load(
                state.courses_dir / f"{course.id}.json")
            summary = progress.summary(course)
            out.append(CourseState(course.name, summary["total"], summary["learned"], summary["mastered"]))
        return tuple(out)

    nothing: frozenset[str] = frozenset()
    return Facts(
        mistakes_fixed=_attempt("the mistakes", lambda: state.puzzles.summary()["mastered"], 0),
        courses=_attempt("the courses", course_states, ()),
        mates=_attempt("the checkmates", lambda: frozenset(m.id for m in load_mates()), nothing),
        endgames=_attempt("the endgames", lambda: frozenset(d.id for d in load_drills() if not d.stretch), nothing),
        lessons=_attempt("the lessons", lambda: frozenset(lesson.id for lesson in lessons()), nothing),
    )


# --- The pages -------------------------------------------------------------------------------------------------


def _today(state) -> date:
    return local_today(state.today.clock(), state.today.tz)


def _milestones(state, records: list[dict], ratings: dict[str, RatingHistory]) -> list[Milestone]:
    found = milestones(records, _today(state), facts(state), ratings["playing"], ratings["tactics"],
                       state.milestones.reached, state.today.tz)
    state.milestones.record(found)
    return found


def _plan(state) -> dict[str, Any] | None:
    """Today's plan, or None until setup is done: the answers decide what's in it."""
    if not state.profile.profile.finished:
        return None
    return state.today.get(gather(state), state.profile.profile, state.activity.records())


def _home(state) -> dict[str, Any]:
    records, today, tz = state.activity.records(), _today(state), state.today.tz
    profile, ratings = state.profile.profile, histories(state)

    def rating(name: str) -> dict[str, Any]:
        latest = max(ratings[name], default=None)
        return {"rating": latest and round(latest[1]), "change": recent_change(ratings[name], today, CHANGE_DAYS, tz)}

    return {
        "profile": state.profile.view(),
        "setup": None if profile.finished else options(),
        "plan": _plan(state),
        "streak": streak(records, today, tz),
        "week": week(records, today, profile.days, profile.minutes, tz),
        "ratings": {"days": CHANGE_DAYS, "tactics": rating("tactics"), "playing": rating("playing")},
        "milestones": [m for m in _milestones(state, records, ratings) if m.reached == today],
        # The game played or brought in most recently, for a way straight into its review.
        "last_game": _attempt("the last game", lambda: next(iter(state.library.list()), None), None),
    }


@router.get("")
async def home(request: Request) -> dict:
    """Everything on Home: the profile; `setup`, the choices to ask about first, until that's done; today's plan
    (see app/today.py view), null until then; the streak, the week and the ratings; and today's new milestones."""
    return _home(request.app.state)


@router.post("/plan")
async def another_plan(request: Request) -> dict:
    """Different tasks for today, keeping the ones that are finished. Returns the plan."""
    state = request.app.state
    if not state.profile.profile.finished:
        raise HTTPException(409, "Answer the first few questions, and your plan comes straight after")
    return state.today.remake(gather(state), state.profile.profile, state.activity.records())


class ProfileIn(BaseModel):
    """Only the answers that were given."""

    model_config = ConfigDict(extra="forbid")

    level: str | None = None
    minutes: int | None = None
    days: int | None = None
    focus: str | None = None
    finished: bool | None = None  # setup is over: answered or skipped


@router.get("/profile")
async def get_profile(request: Request) -> dict:
    """The answers so far, and the choices there are."""
    return {"profile": request.app.state.profile.view(), "options": options()}


@router.post("/profile")
async def set_profile(body: ProfileIn, request: Request) -> dict:
    """Save answers, from setup or Settings. If that changes what today should hold, the plan is made again around
    what's already finished. Returns everything on Home."""
    state = request.app.state
    before = state.profile.profile
    try:
        after = state.profile.update(**body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if after.finished and not before.finished:
        # The first opponent suited to what they've just said, or to the usual guess if they skipped the questions, so
        # that both ratings start from the same place. (The tactics rating asks the profile itself.) It changes nothing
        # for someone who has already played.
        _attempt("a starting rating", lambda: state.play_rating.start_at(after.rating), False)
    if before.finished and (before.level, before.minutes, before.focus) != (after.level, after.minutes, after.focus):
        state.today.remake(gather(state), after, state.activity.records(), different=False)
    return _home(state)


@router.get("/backups")
async def backups(request: Request) -> dict:
    """The copies of the student's files that are made by themselves, one a day, and where they are."""
    folder = request.app.state.progress_dir.resolve()
    return {"folder": str(folder / "backups"), "progress": str(folder), "keep": KEEP, "copies": copies(folder)}


@router.get("/backup")
async def backup(request: Request) -> Response:
    """Everything the student has done, as one zip to keep somewhere else."""
    state = request.app.state
    data = await asyncio.to_thread(archive, state.progress_dir)
    name = f"chess-coach-progress-{_today(state).isoformat()}.zip"
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/progress")
async def progress(request: Request) -> dict:
    """Everything on Progress (each part is described in app/progress.py)."""
    state = request.app.state
    records, today, tz = state.activity.records(), _today(state), state.today.tz
    profile, ratings = state.profile.profile, histories(state)
    return {
        "today": today,
        "minutes_a_day": profile.minutes,
        "streak": streak(records, today, tz),
        "week": week(records, today, profile.days, profile.minutes, tz),
        "charts": charts(records, ratings["playing"], ratings["tactics"], tz),
        "calendar": calendar(records, today, tz=tz),
        "totals": totals(records, today, tz),
        "milestones": _milestones(state, records, ratings),
    }
