"""Games saved from the review (/api/games)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..games import GameStore
from .common import replay

router = APIRouter()


def setup(state, settings: Settings) -> None:
    state.games = GameStore(settings.progress_dir / "games.json")


class SavedPly(BaseModel, extra="allow"):
    uci: str  # plus san, grade and anything else the page keeps; stored as they are


class SavedSnapshot(BaseModel, extra="allow"):
    plies: list[SavedPly] = Field(max_length=2000)  # plus evals, userColor and result, stored as they are


class SaveGameIn(BaseModel):
    snapshot: SavedSnapshot  # the game review as the page holds it
    color: Literal["white", "black"]
    result: str | None = Field(None, max_length=200)
    opponent: str | None = Field(None, max_length=100)  # e.g. "Casual (~1400)"
    assistance: str | None = Field(None, max_length=20)
    opening: str | None = Field(None, max_length=200)
    accuracy: float | None = None
    opponent_accuracy: float | None = None


def _games(request: Request) -> GameStore:
    return request.app.state.games


@router.get("/api/games")
async def saved_games(request: Request) -> list[dict]:
    """The saved games, newest first: what each was, without its moves."""
    return _games(request).list()


@router.get("/api/games/{gid}")
async def saved_game(gid: str, request: Request) -> dict:
    """A saved game in full, with the review the page saved."""
    game = _games(request).get(gid)
    if game is None:
        raise HTTPException(404, "No such saved game")
    return game


@router.post("/api/games")
async def save_game(body: SaveGameIn, request: Request) -> dict:
    """Save a game from its review. Its moves must make a legal game."""
    replay([p.uci for p in body.snapshot.plies])
    summary = body.model_dump(exclude={"snapshot"})
    game = _games(request).add(body.snapshot.model_dump(), **summary)
    return {"id": game["id"]}


@router.delete("/api/games/{gid}")
async def remove_saved_game(gid: str, request: Request) -> dict:
    if not _games(request).remove(gid):
        raise HTTPException(404, "No such saved game")
    return {"removed": True}
