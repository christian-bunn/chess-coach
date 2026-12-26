"""The background analysis of the student's games, and what they say about their play (/api/analyse/...)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..background import PUZZLES_PER_GAME, UNTRIED_PUZZLES, Analyser, LowPriorityStockfish
from ..config import Settings
from ..insights import by_phase, game_report, outcome_of, overview, top_weaknesses
from ..today import Weakness
from .common import replay
from .games import SnapshotIn



@asynccontextmanager
async def lifespan(app):
    """Carry on with whatever was waiting when the server last stopped. It runs once every feature is set up, on the
    server's event loop (setup() doesn't, and the queue needs it)."""
    app.state.analyser.wake()
    yield


router = APIRouter(prefix="/api/analyse", lifespan=lifespan)


def setup(state, settings: Settings) -> None:
    state.analyser = Analyser(
        state.library,
        lambda: LowPriorityStockfish.start(settings.stockfish_path),
        puzzles=lambda: getattr(state, "puzzles", None),
        last_used=lambda: getattr(state.engines, "last_used", None),
    )


async def shutdown(state) -> None:
    await state.analyser.close()


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    reports = state.library.reports()
    found = [Weakness.from_report(w) for w in top_weaknesses(reports)]
    # The part of the game that costs the most, so that the plan leans towards openings or endgames.
    area = {"opening": "openings", "endgame": "endgames"}.get(by_phase(reports)["weakest"])
    if area:
        found.append(Weakness(area=area))
    return {"weaknesses": tuple(found)}


def _analyser(request: Request) -> Analyser:
    return request.app.state.analyser


def _status(request: Request) -> dict:
    analyser = _analyser(request)
    return {
        **analyser.progress(), **{k: analyser.library.settings[k] for k in ("paused", "puzzles", "accounts")},
        "puzzle_limits": {"game": PUZZLES_PER_GAME, "untried": UNTRIED_PUZZLES},
    }


@router.get("/queue")
async def queue(request: Request) -> dict:
    """How the background analysis is going (Analyser.progress), its settings (paused, puzzles, accounts), and how
    many puzzles it makes at most: from one game, and waiting to be tried."""
    _analyser(request).wake()
    return _status(request)


class QueueIn(BaseModel):
    paused: bool | None = None  # the student's own switch
    puzzles: bool | None = None  # whether mistakes in imported games become puzzles
    first: str | None = Field(None, max_length=20)  # a game to do next
    stop: bool = False  # take everything off the queue
    again: bool = False  # and put it back


@router.post("/queue")
async def change_queue(body: QueueIn, request: Request) -> dict:
    """Change how the background analysis runs. Returns what GET does."""
    analyser = _analyser(request)
    library = analyser.library
    if body.puzzles is not None:
        library.set(puzzles=body.puzzles)
    if body.stop:
        analyser.cancel()
    if body.again:
        analyser.queue([*library.with_status("stopped"), *library.with_status("failed")])
    if body.first:
        if library.status(body.first) is None:
            raise HTTPException(404, "That game isn't here any more")
        analyser.first(body.first)
    if body.paused is not None:
        analyser.pause(body.paused)
    return _status(request)


@router.get("/overview")
async def what_games_say(request: Request) -> dict:
    """insights.overview over every analysed game: weaknesses, results by colour and opening, phases and trend."""
    return await asyncio.to_thread(overview, request.app.state.library.reports())


class ReportIn(BaseModel):
    snapshot: SnapshotIn


@router.post("/report")
async def report(body: ReportIn, request: Request) -> dict:
    """insights.game_report for a review the page has, such as a game that's just finished."""
    snapshot = body.snapshot.model_dump()
    replay([p["uci"] for p in snapshot["plies"]], snapshot.get("fen"))
    try:
        return await asyncio.to_thread(game_report, {
            "color": snapshot["userColor"], "outcome": outcome_of(snapshot.get("result")), "snapshot": snapshot,
        })
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "That game's grades couldn't be read") from None
