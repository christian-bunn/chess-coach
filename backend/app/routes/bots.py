"""The bots, the student's finished games against them, and the playing rating that comes from those (/api/bots/...).

The bots' moves are core.py's /api/bot-move.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Literal

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..bots import BOTS, PlayRating, Suggestion, find_bot, practice_openings
from ..config import Settings
from ..faced import games_to_follow
from ..insights import accuracy
from ..openings import opening
from ..today import Opponent
from .common import activity, replay

router = APIRouter(prefix="/api/bots")
log = logging.getLogger(__name__)

# A game given up, or lost on time, before this many moves by either side in all wasn't really played.
FEWEST_PLIES = 10


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.play_rating = PlayRating(settings.progress_dir / "play.json")


def signals(state) -> dict:
    mine: PlayRating = state.play_rating
    found = mine.suggest()
    # Coached games don't count, so until there's a rating to go by, the plan asks for one that does.
    mode = "" if mine.settled else "graded"
    return {"opponent": Opponent(found.bot.id, found.bot.name, found.bot.rating, found.reason, mode=mode)}


def rating_history(state) -> list[dict]:
    return [{"at": game.at, "rating": game.after} for game in state.play_rating.rated]


def _suggested(found: Suggestion) -> dict:
    return {"id": found.bot.id, "chance": found.chance, "reason": found.reason}


@router.get("")
async def opponents(request: Request) -> dict:
    """Everything for choosing an opponent: the bots, the student's record against each, their rating, who to play
    next, the openings a bot can be steered into, and how many games there are for it to open as their opponents did."""
    mine: PlayRating = request.app.state.play_rating
    return {
        "bots": [{**bot.card(), "record": mine.against(bot.id)} for bot in BOTS],
        "rating": mine.summary(),
        "suggested": _suggested(mine.suggest()),
        "openings": practice_openings(),
        "faced": games_to_follow(request.app.state.library),
    }


class PlayedPly(BaseModel, extra="allow"):
    uci: str
    grade: dict | None = None


class PlayedSnapshot(BaseModel, extra="allow"):
    """The page's ReviewSnapshot: the moves with their grades, the evaluations, and how it ended in words."""

    plies: list[PlayedPly] = Field(max_length=2000)
    fen: str | None = Field(None, max_length=100)  # where the moves start, if not from the normal starting position


class FinishedGameIn(BaseModel):
    id: str = Field(min_length=8, max_length=64)  # the page's own name for the game, so it's only recorded once
    bot: str
    side: Literal["white", "black"]
    mode: Literal["coached", "graded", "unassisted"]
    result: Literal["win", "loss", "draw"]
    seconds: float | None = Field(None, ge=0)
    # For a game played on from a position: what it's from ("Italian Game"), and how many of the moves were there.
    started_from: str | None = Field(None, max_length=200)
    set_plies: int = Field(0, ge=0)
    # For a timed game: "600+5" (seconds, plus seconds a move), and what the mover had left (seconds) after each move.
    time_control: str | None = Field(None, pattern=r"^\d{1,6}(\+\d{1,4})?$")
    clocks: list[Annotated[float, Field(ge=0)] | None] | None = Field(None, max_length=2000)
    # Threat checks in a coached game: how many threats it asked about, and how many were spotted at the first try.
    threats_asked: int = Field(0, ge=0)
    threats_spotted: int = Field(0, ge=0)
    faced: bool = False  # the bot was asked to open as the student's own opponents did
    snapshot: PlayedSnapshot


@router.post("/games")
async def finished_game(body: FinishedGameIn, request: Request) -> dict:
    """Record a game the student has just finished: their rating, the activity log, and the library of games."""
    state = request.app.state
    mine: PlayRating = state.play_rating
    bot = find_bot(body.bot)
    if bot is None:
        raise HTTPException(400, f"There's no opponent called {body.bot!r}")
    plies = body.snapshot.plies
    fen = body.snapshot.fen
    board = replay([ply.uci for ply in plies], fen)
    # The normal starting position, written out, isn't a set one.
    if fen is not None and chess.Board(fen).fen() == chess.STARTING_FEN:
        fen = body.snapshot.fen = None
    if len(plies) - body.set_plies < FEWEST_PLIES and not board.is_checkmate():
        return {"recorded": False, "rated": False, "before": mine.rating, "after": mine.rating, "accuracy": None,
                "game": None, "suggested": _suggested(mine.suggest())}

    grades = [ply.grade for ply in plies[body.set_plies:] if ply.grade and ply.grade.get("color") == body.side]
    how_well = accuracy(grades)
    how_well = None if how_well is None else round(how_well, 1)
    new = mine.find(body.id) is None
    started_from = body.started_from or ("a set position" if body.set_plies or fen else None)
    # A position that was set up can be a queen up for one side, so how it went says nothing about either player.
    game = mine.record(body.id, bot, body.result, body.side, body.mode, set_position=started_from is not None,
                       counted=fen is None)
    library_id = None
    if new:
        found = None if fen else opening(board)
        activity(request).add(
            "game", ok={"win": True, "loss": False, "draw": None}[body.result], seconds=body.seconds,
            result=body.result, side=body.side, opponent=bot.name, opponent_rating=bot.rating, accuracy=how_well,
            mode=body.mode, opening=found.name if found else None, eco=found.eco if found else None,
            moves=(len(plies) + 1) // 2,
            blunders=sum(grade["classification"] == "blunder" for grade in grades) if grades else None,
            **({"started_from": started_from} if started_from else {}), **({"set_position": True} if fen else {}),
            **({"threats": body.threats_asked, "threats_spotted": min(body.threats_spotted, body.threats_asked)}
               if body.threats_asked else {}),
            **({"faced": True} if body.faced else {}),
        )
        library_id = await _add_to_library(state, body, bot)
    return {"recorded": True, "rated": game.rated, "before": game.before, "after": game.after,
            "accuracy": how_well, "game": library_id, "suggested": _suggested(mine.suggest())}


async def _add_to_library(state, body: FinishedGameIn, bot) -> str | None:
    """Keep the whole game with the others. The result has been recorded by now, so a problem here is only logged."""
    library = getattr(state, "library", None)
    if library is None:
        return None
    try:
        library_id = await asyncio.to_thread(
            library.add_played, body.snapshot.model_dump(), opponent=bot.name, opponent_rating=bot.rating,
            mode=body.mode, seconds=body.seconds, time_control=body.time_control, clocks=body.clocks,
        )
        if analyser := getattr(state, "analyser", None):
            analyser.wake()  # a move that was never graded (the last one, when resigning) still needs it
        return library_id
    except Exception:
        log.exception("Couldn't add the finished game to the library")
        return None
