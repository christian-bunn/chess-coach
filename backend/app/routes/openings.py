"""The opening explorer and practice (/api/openings), and the student's repertoire (/api/repertoire)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..openings import BookLine, OwnGames, continuations, featured, name_of, opening, practice_moves, search
from ..repertoire import Entry, RepertoireStore
from .common import MovesIn, activity, replay

router = APIRouter()


def setup(state, settings: Settings) -> None:
    state.repertoire = RepertoireStore(settings.progress_dir / "repertoire.json")
    state.own_games = OwnGames()


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    return {"openings_due": state.repertoire.summary()["due"]}


class PracticeIn(MovesIn):
    target: list[str] = Field(max_length=100)  # the opening being practised (UCI, from the start)


class MineIn(MovesIn):
    color: Literal["white", "black"]  # the side the student had


class RepertoireIn(BaseModel):
    name: str = Field(max_length=200)
    eco: str = Field(max_length=10)
    moves: list[str] = Field(max_length=100)  # the opening's line (UCI, from the start)
    side: Literal["white", "black"]


class ReviewIn(BaseModel):
    mistakes: int = Field(ge=0, le=1000)
    seconds: float | None = Field(None, ge=0, le=86400)


@dataclass
class OpeningLineOut:
    name: str
    eco: str
    moves: list[str]  # UCI
    pgn: str  # "1. e4 c5"


def _line_out(line: BookLine) -> OpeningLineOut:
    return OpeningLineOut(line.opening.name, line.opening.eco, list(line.moves), line.pgn)


@router.get("/api/openings/featured")
async def featured_openings() -> list[dict]:
    """Popular openings to learn, grouped by who chooses them: {"group", "side", "lines"}."""
    return [{"group": g, "side": side, "lines": [_line_out(line) for line in lines]} for g, side, lines in featured()]


@router.get("/api/openings/search")
async def search_openings(q: str = "") -> list[OpeningLineOut]:
    """Named lines matching `q` (a name, part of one, or an ECO code)."""
    return [_line_out(line) for line in search(q)]


@router.post("/api/openings/explore")
async def explore_opening(body: MovesIn) -> dict:
    """The position after `moves`: the opening it's in, whether it's a named position itself, and the book
    moves from it (most lines first), each with the named line it leads to."""
    board = replay(body.moves)
    reached, here = opening(board), name_of(board)
    return {
        "opening": {"name": reached.name, "eco": reached.eco} if reached else None,
        "named": here is not None,
        "moves": [
            {"uci": c.move.uci(), "san": board.san(c.move), "name": c.leads_to.name, "eco": c.leads_to.eco,
             "lines": c.lines, "named": c.named}
            for c in continuations(board)
        ],
    }


@router.post("/api/openings/mine")
async def own_games(body: MineIn, request: Request) -> dict:
    """What the student's own games did in the position after `moves` (see OwnGames.at)."""
    board, state = replay(body.moves), request.app.state
    # In a thread: the first time, every game has to be read.
    return await asyncio.to_thread(state.own_games.at, state.library, board, body.color)


@router.post("/api/openings/practice")
async def practice_opening(body: PracticeIn) -> dict:
    """Practising the opening `target`: the book moves that carry `moves` on within its lines, with how many
    lines go each way. `on_line` is false once `moves` has left them; no moves means the line is complete."""
    replay(body.target)
    board = replay(body.moves)
    found = practice_moves(tuple(body.target), tuple(body.moves))
    if found is None:
        return {"on_line": False, "moves": []}
    return {
        "on_line": True,
        "moves": [{"uci": uci, "san": board.san(chess.Move.from_uci(uci)), "lines": n} for uci, n in found],
    }


def _repertoire(request: Request) -> RepertoireStore:
    return request.app.state.repertoire


@router.get("/api/repertoire")
async def repertoire(request: Request) -> dict:
    """The openings in the repertoire, the soonest due first, and how many are due."""
    store = _repertoire(request)
    return {"entries": store.list(), **store.summary()}


@router.post("/api/repertoire")
async def add_to_repertoire(body: RepertoireIn, request: Request) -> Entry:
    """Add an opening (due now). Its moves must be legal."""
    replay(body.moves)
    return _repertoire(request).add(body.name, body.eco, body.moves, body.side)


@router.post("/api/repertoire/{eid}/review")
async def review_opening(eid: str, body: ReviewIn, request: Request) -> dict:
    """Record a completed practice run of an opening: {"entry", "counted"} (only a due opening's run counts)."""
    result = _repertoire(request).review(eid, body.mistakes)
    if result is None:
        raise HTTPException(404, "Not in the repertoire")
    entry, counted = result
    activity(request).add("opening", ok=body.mistakes == 0, seconds=body.seconds, name=entry.name, mistakes=body.mistakes)
    return {"entry": entry, "counted": counted}


@router.delete("/api/repertoire/{eid}")
async def remove_from_repertoire(eid: str, request: Request) -> dict:
    if not _repertoire(request).remove(eid):
        raise HTTPException(404, "Not in the repertoire")
    return {"removed": True}
