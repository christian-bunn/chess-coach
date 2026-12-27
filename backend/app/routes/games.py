"""The student's games: the ones played here and the ones they bring in, with their reviews (/api/games/...)."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..background import GameLibrary
from ..config import Settings
from ..imports import MAX_GAMES, MAX_PGN_CHARS, ImportProblem, ImportResult, import_chesscom, import_lichess, import_pgn
from .common import replay

router = APIRouter(prefix="/api/games")

SITES = {"chess.com": import_chesscom, "lichess": import_lichess}


def setup(state, settings: Settings) -> None:
    state.library = GameLibrary(settings.progress_dir / "games")
    state.library.adopt(settings.progress_dir / "games.json")  # games saved before there was a library
    state.importing = asyncio.Lock()


class PlyIn(BaseModel, extra="allow"):
    uci: str  # plus san and grade, stored as they are


class SnapshotIn(BaseModel, extra="allow"):
    """The page's review of a game (ReviewSnapshot in frontend/src/board/game.ts), stored as it is."""

    plies: list[PlyIn] = Field(max_length=2000)
    userColor: Literal["white", "black"]


class SaveGameIn(BaseModel):
    snapshot: SnapshotIn
    opponent: str | None = Field(None, max_length=100)
    opponent_rating: int | None = Field(None, ge=0, le=4000)
    assistance: Literal["coached", "graded", "unassisted"] | None = None


class SiteIn(BaseModel):
    site: Literal["chess.com", "lichess"]
    username: str = Field(max_length=60)
    limit: int = Field(50, ge=1, le=MAX_GAMES)
    speeds: list[Literal["bullet", "blitz", "rapid", "classical", "daily"]] = Field(default_factory=list)


class PgnIn(BaseModel):
    text: str = Field(max_length=MAX_PGN_CHARS)
    color: Literal["white", "black"] | None = None  # which side was the student's, if we had to ask
    me: str | None = Field(None, max_length=60)  # or the name they played under


class ChosenIn(BaseModel):
    ids: list[str] = Field(max_length=5000)


def _library(request: Request) -> GameLibrary:
    return request.app.state.library


@router.get("")
async def games(request: Request) -> list[dict]:
    """Every game, the latest first: what each was, without its moves (background.SUMMARY_FIELDS)."""
    _wake(request)
    return _library(request).list()


@router.get("/{gid}")
async def game(gid: str, request: Request) -> dict:
    """One game in full: its summary, plus `uci` (the moves), `clocks`, `snapshot` (the review) and `report`
    (insights.game_report). The last two are null until it's been analysed, but a game from a set position has
    a `snapshot` with no grades in it before then, for its `fen`."""
    library = _library(request)
    found = library.get(gid)
    if found is None:
        raise HTTPException(404, "That game isn't here any more")
    return {
        **library.summary(gid), "uci": found["moves"], "clocks": found["clocks"], "snapshot": found["snapshot"],
        "report": library.report(gid),
    }


@router.post("")
async def save_game(body: SaveGameIn, request: Request) -> dict:
    """Keep a game from its review. Its moves must make a legal game."""
    replay([p.uci for p in body.snapshot.plies], (body.snapshot.model_extra or {}).get("fen"))
    gid = _library(request).add_played(
        body.snapshot.model_dump(), opponent=body.opponent, opponent_rating=body.opponent_rating, mode=body.assistance
    )
    _wake(request)
    return {"id": gid}


@router.delete("/{gid}")
async def remove_game(gid: str, request: Request) -> dict:
    if not _library(request).remove(gid):
        raise HTTPException(404, "That game isn't here any more")
    return {"removed": True}


# ---------------------------------------------------------------------------------- bringing games in


def _brought_in(request: Request, result: ImportResult) -> dict[str, Any]:
    """Add what an import found, start on it, and say what happened: {added, duplicates, unclear: [{white, black,
    played_at}], text}."""
    added = _library(request).add(result.games)
    _wake(request)
    return {"added": added, "duplicates": result.duplicates, "text": result.text(),
            "unclear": [vars(game) for game in result.unclear]}


@router.post("/import")
async def import_games(body: SiteIn, request: Request) -> dict:
    """Ask Chess.com or Lichess for the latest games of `username`. The name is all that's sent."""
    library, lock = _library(request), request.app.state.importing
    if lock.locked():
        raise HTTPException(409, "Still fetching your games from last time. Give it a moment.")
    async with lock:
        try:
            result = await asyncio.to_thread(SITES[body.site], body.username, body.limit, body.speeds, library.ids())
        except ImportProblem as problem:
            raise HTTPException(400, str(problem)) from None
        library.set(accounts={**library.settings["accounts"], body.site: body.username.strip()})
        return _brought_in(request, result)


@router.post("/import-pgn")
async def import_pasted(body: PgnIn, request: Request) -> dict:
    """Read one or many games from PGN text. Where it isn't clear which side was the student's, they come back in
    `unclear`: ask, and send the text again with `color` or `me`."""
    library = _library(request)
    me = [body.me] if body.me else list(library.settings["accounts"].values())
    try:
        result = await asyncio.to_thread(import_pgn, body.text, me, body.color, library.ids())
    except ImportProblem as problem:
        raise HTTPException(400, str(problem)) from None
    return _brought_in(request, result)


def _wake(request: Request) -> None:
    """Get the background analysis going on anything new (routes/analyse.py keeps it on `state`)."""
    if (analyser := getattr(request.app.state, "analyser", None)) is not None:
        analyser.wake()
