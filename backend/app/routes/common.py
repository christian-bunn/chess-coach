"""What every feature's endpoints share: the engine, the activity log, and turning a request's moves into a board."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import TypeVar

import chess
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from ..activity import ActivityLog
from ..engine import EngineService
from ..grading import MoveGrade, grade_move
from ..openings import mark_book


T = TypeVar("T")
KEPT = 64  # answers kept by `once`


async def once(kept: OrderedDict[str, asyncio.Task[T]], key: str, work: Callable[[], Awaitable[T]]) -> T:
    """The answer to something slow that may be asked for twice (by a page getting ready, and again when it's
    wanted): worked out once, and kept in `kept` for whoever asks next. An answer that failed is worked out again."""
    task = kept.get(key)
    if task is None or (task.done() and (task.cancelled() or task.exception() is not None)):
        task = kept[key] = asyncio.ensure_future(work())
        while len(kept) > KEPT:
            kept.popitem(last=False)
    kept.move_to_end(key)
    # Shielded: the page moving on shouldn't stop the work for whoever asks next.
    return await asyncio.shield(task)


class MovesIn(BaseModel):
    """A game so far. The server keeps no games: every request carries its moves, and the engine's results are
    cached by position, so sending a game again costs nothing."""

    moves: list[str] = Field(default_factory=list, max_length=2000)  # UCI
    fen: str | None = Field(None, max_length=100)  # where the moves start, if not from the normal starting position


def engine_service(request: Request) -> EngineService:
    return request.app.state.engines


def activity(request: Request) -> ActivityLog:
    """The log of what the student has done (see app/activity.py): add to it when something is finished."""
    return request.app.state.activity


def start_board(fen: str | None) -> chess.Board:
    """The board a game starts from: the normal starting position, or `fen`, which must be a possible one."""
    if fen is None:
        return chess.Board()
    try:
        board = chess.Board(fen)
    except ValueError:
        raise HTTPException(400, "That isn't a valid position (FEN)")
    if not board.is_valid():
        raise HTTPException(400, "That position can't come up in a game")
    return board


def replay(moves: list[str], fen: str | None = None) -> chess.Board:
    """The board after `moves`, which must be legal."""
    board = start_board(fen)
    for ply, uci in enumerate(moves, start=1):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            raise HTTPException(400, f"Move {ply} is not valid UCI notation: {uci!r}")
        if move not in board.legal_moves:
            raise HTTPException(400, f"Move {ply} ({uci}) is illegal in this position")
        board.push(move)
    return board


def legal_move(board: chess.Board, uci: str) -> chess.Move:
    """`uci` as a move on `board`, which it must be legal on."""
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        raise HTTPException(400, f"Not a move: {uci!r}")
    if move not in board.legal_moves:
        raise HTTPException(400, f"{uci} isn't legal here")
    return move


async def grade_played(engines: EngineService, board: chess.Board, move: chess.Move) -> MoveGrade:
    """The engine's grade of `move`, played on `board`."""
    after_board = board.copy()
    after_board.push(move)
    before = await engines.analyse(board)
    after = await engines.analyse(after_board)
    return mark_book(grade_move(board, move, before, after), board, move)
