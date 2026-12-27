"""Finish it off: won positions the student let slip in their own games, played out until they win them (/api/finish).

The server keeps no tries: a request carries the drill's id and the moves so far. What's kept is the result, once, when a
try is over (see app/finish.py)."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, replace

import chess
import chess.engine
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..bots import Bot, choose_move, find_bot
from ..config import Settings
from ..engine import Analysis, EngineService
from ..finish import (
    BUDGET, HOLD, OVERWHELMING, Drill, DrillStore, Verdict, chance, close_call, find, judge,
)
from ..insights import NOT_WON
from ..levels import LEVELS_BY_ID
from ..puzzles import MASTERED_STREAK
from .common import activity, engine_service, legal_move, replay

router = APIRouter(prefix="/api/finish")

# For hints, and for a longer look at a close call: further than an analysis goes. With a rook against a lone king, say,
# an analysis stops before it sees the mate, and a hint from it can wander about without getting any closer.
DEEP = 40
HINTS = replace(LEVELS_BY_ID["max"], limit=chess.engine.Limit(depth=DEEP, time=1.5))
# How many games Home looks through at a time, so that it opens quickly however many have just been brought in.
AT_ONCE = 10


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.finish = DrillStore(settings.progress_dir / "finish.json")


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    find(state.library, state.finish, AT_ONCE)
    return {"finish_due": state.finish.summary()["due"]}


class TryIn(BaseModel):
    moves: list[str] = Field(default_factory=list, max_length=600)  # UCI, both sides', from the drill's position


class MoveIn(TryIn):
    uci: str = Field(min_length=4, max_length=5)
    bot: str = Field(max_length=40)  # who the student is playing


class ResultIn(BaseModel):
    converted: bool
    clean: bool = False  # at the first try: no slips, take-backs or hints
    seconds: float | None = Field(None, ge=0, le=86400)


def _store(request: Request) -> DrillStore:
    return request.app.state.finish


def _drill(request: Request, did: str) -> Drill:
    drill = _store(request).get(did)
    if drill is None:
        raise HTTPException(404, "This position isn't on your list any more")
    return drill


def _view(request: Request, drill: Drill) -> dict:
    """A drill as the pages show it."""
    store = _store(request)
    return {
        **asdict(drill), "move": chess.Board(drill.fen).fullmove_number, "is_due": store.is_due(drill),
        "mastered": drill.streak >= MASTERED_STREAK,
        # Only while the game it's from is still here to open.
        "game": drill.game if request.app.state.library.summary(drill.game) else None,
    }


@router.get("")
async def drills(request: Request) -> dict:
    """Every drill, the soonest due first, after looking for new ones in the games analysed since last time."""
    store = _store(request)
    await asyncio.to_thread(find, request.app.state.library, store)
    return {"drills": [_view(request, d) for d in store.all()], "summary": store.summary()}


@router.get("/{did}")
async def drill(did: str, request: Request) -> dict:
    """One drill, who to play it against, and what it takes to convert it.

    The game was analysed quickly. If a longer look at a position that hasn't been tried says that it wasn't won, it
    comes off the list: nobody should be asked to win it."""
    found, store = _drill(request, did), _store(request)
    if found.reviews == 0:
        board = chess.Board(found.fen)
        if chance(await _analysed(engine_service(request), board, board.turn), board.turn) <= NOT_WON:
            store.remove(did)
            raise HTTPException(404, "A longer look says this position wasn't won after all, so it's off your list")
    bot: Bot = (find_bot(found.bot) if found.bot else None) or request.app.state.play_rating.suggest().bot
    return {
        **_view(request, found), "budget": BUDGET, "hold": HOLD, "overwhelming": round(OVERWHELMING),
        "against": {"id": bot.id, "name": bot.name, "rating": bot.rating},
    }


async def _analysed(engines: EngineService, board: chess.Board, side: chess.Color) -> Analysis:
    """The position as it's judged: the usual analysis or, where that leaves it unclear whether it's still won, a longer
    look at its best move."""
    analysis = await engines.analyse(board)
    if not close_call(analysis, side):
        return analysis
    lines = await engines.look(board, DEEP, [analysis.best.move], time=2.0)
    return Analysis(board.turn, lines[0].score, (lines[0], *analysis.lines[1:])) if lines else analysis


async def _held(engines: EngineService, board: chess.Board) -> int:
    """How many of the student's moves in a row, up to the one just played on `board`, left an overwhelming win. (The
    engine remembers the positions it has just looked at, so this is quick.)"""
    b, side, held = board.copy(), board.root().turn, 0
    while held < HOLD and b.move_stack and chance(await engines.analyse(b), side) >= OVERWHELMING:
        held += 1
        b.pop()
        if b.move_stack:
            b.pop()
    return held


@router.post("/{did}/move")
async def move(did: str, body: MoveIn, request: Request) -> dict:
    """The student's move: how the try stands after it and, unless that ends it, the bot's reply and how it stands after
    that. `verdict` is always the latest."""
    d, bot = _drill(request, did), find_bot(body.bot)
    if bot is None:
        raise HTTPException(400, f"There's no opponent called {body.bot!r}")
    board = replay(body.moves, d.fen)
    side = board.root().turn
    if board.turn != side:
        raise HTTPException(400, "It isn't your move")
    played = legal_move(board, body.uci)
    engines = engine_service(request)
    before = await _analysed(engines, board, side)
    san = board.san(played)
    board.push(played)
    held = await _held(engines, board) if d.goal == "hold" else 0
    verdict: Verdict = judge(d.goal, board, await _analysed(engines, board, side), held, before)
    reply = None
    if verdict.status in ("on_track", "out_of_moves"):
        answer = await choose_move(engines, board, bot)
        reply = {"uci": answer.uci(), "san": board.san(answer)}
        board.push(answer)
        verdict = judge(d.goal, board, await _analysed(engines, board, side), held)
    return {"san": san, "reply": reply, "verdict": verdict}


@router.post("/{did}/hint")
async def hint(did: str, body: TryIn, request: Request) -> dict:
    """The engine's move here. The page gives it away a bit at a time."""
    board = replay(body.moves, _drill(request, did).fen)
    if board.is_game_over() or board.turn != board.root().turn:
        raise HTTPException(400, "There's no move to find here")
    best = await engine_service(request).play(board, HINTS)
    return {"uci": best.uci(), "san": board.san(best), "piece": chess.piece_name(board.piece_type_at(best.from_square))}


@router.post("/{did}/result")
async def result(did: str, body: ResultIn, request: Request) -> dict:
    """Record a finished try (once), which sets when the drill comes back. Returns the drill as it is now."""
    _drill(request, did)
    after = _store(request).record(did, body.converted, body.clean)
    activity(request).add("finish", ok=body.converted, seconds=body.seconds, drill=did)
    return _view(request, after)


@router.delete("/{did}")
async def remove(did: str, request: Request) -> dict:
    _drill(request, did)
    _store(request).remove(did)
    return {"removed": True}
