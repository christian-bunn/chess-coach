"""Guess the move: going through a game from the library, guessing one side's moves (/api/guess).

The server keeps nothing of a game half done: the page does, and sends one guess at a time. What's kept is the score,
once, when it's over (see app/guess.py)."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import asdict
from typing import Literal

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..guess import HANDFUL, POINTS, GuessStore, Round, Verdict, compare, counted, ready, verdicts
from .common import activity, engine_service, legal_move, once, replay

router = APIRouter(prefix="/api/guess")

Side = Literal["white", "black"]


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.guess = GuessStore(settings.progress_dir / "guess.json")
    state.guesses = OrderedDict()  # answers, by game, move and guess (common.once)


class AttemptIn(BaseModel):
    ply: int = Field(ge=0)  # how many of the game's moves have been played
    uci: str = Field(min_length=4, max_length=5)


class ResultIn(BaseModel):
    side: Side
    verdicts: list[Verdict] = Field(max_length=2000)  # the guesses, in order
    finished: bool  # to the end of the game
    seconds: float | None = Field(None, ge=0, le=86400)


def _store(request: Request) -> GuessStore:
    return request.app.state.guess


def _summary(request: Request) -> dict:
    found = _store(request).summary()
    if found["last"]:
        game = request.app.state.library.summary(found["last"]["game"])
        found["last"] = {**found["last"], "opponent": game["opponent"] if game else None}
    return found


async def _round(gid: str, request: Request) -> Round:
    game = await asyncio.to_thread(request.app.state.library.get, gid)
    if game is None:
        raise HTTPException(404, "That game isn't here any more")
    try:
        return await asyncio.to_thread(ready, game)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(409, "That game's moves couldn't be read") from None


@router.get("")
async def scores(request: Request) -> dict:
    """The best score for each game and side gone through (guess.Best), and `summary` as below."""
    return {"best": [asdict(b) for b in _store(request).all()], "summary": _summary(request)}


@router.get("/summary")
async def summary(request: Request) -> dict:
    """For a card: {games, last: {game, side, score, of, finished, at, opponent} or null}. `opponent` is null when the
    game isn't kept here any more."""
    return _summary(request)


@router.get("/{gid}")
async def game(gid: str, request: Request) -> dict:
    """A game to go through: its summary (as in /api/games), where it starts (`fen`, or null), its `moves`, which of
    them each side is asked for (`asked`, 0 = the first), the `best` so far by side, what each kind of guess is worth
    (`points`), and how many guesses it takes for a game that's stopped to be kept (`handful`)."""
    found = await _round(gid, request)
    return {
        "game": request.app.state.library.summary(gid), **asdict(found),
        "best": {side: _store(request).best(gid, side) for side in ("white", "black")},
        "points": POINTS, "handful": HANDFUL,
    }


@router.post("/{gid}/attempt")
async def attempt(gid: str, body: AttemptIn, request: Request) -> dict:
    """How a guess compares with the move played in the game there (guess.Answer). Asked again, it's the same answer
    and costs nothing."""
    found = await _round(gid, request)
    if body.ply >= len(found.moves):
        raise HTTPException(400, "The game was over by then")
    board = replay(found.moves[:body.ply], found.fen)
    guess, played = legal_move(board, body.uci), chess.Move.from_uci(found.moves[body.ply])

    async def work() -> dict:
        return asdict(await compare(board, guess, played, engine_service(request)))

    return await once(request.app.state.guesses, f"{gid}|{body.ply}|{guess.uci()}", work)


@router.post("/{gid}/result")
async def result(gid: str, body: ResultIn, request: Request) -> dict:
    """Record a game gone through (once), finished or stopped. One stopped after fewer than HANDFUL guesses isn't kept.
    Returns {recorded, beaten: whether it's the best score so far, before: the best until now, best: the best now}."""
    found = await _round(gid, request)
    done = counted(body.verdicts, body.finished)
    if done.guesses > len(found.asked[body.side]):
        # The game may have been analysed since they began, which can only make fewer of its moves book.
        raise HTTPException(400, "That's more guesses than there are moves to guess")
    store = _store(request)
    kept = store.best(gid, body.side)
    before = asdict(kept) if kept else None
    if done.guesses == 0 or (not done.finished and done.guesses < HANDFUL):
        return {"recorded": False, "beaten": False, "before": before, "best": before}
    beaten = store.record(gid, body.side, done)
    activity(request).add(
        "guess", seconds=body.seconds, game=gid, side=body.side, score=done.score, of=done.most,
        guesses=done.guesses, **verdicts(done),
    )
    return {"recorded": True, "beaten": beaten, "before": before, "best": asdict(store.best(gid, body.side))}
