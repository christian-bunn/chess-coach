"""The engine's side of every board in the app: evaluating a position, grading a move, hints, a bot's reply, and
the coach's voice."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal

import chess
import chess.engine
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..advice import HINT_LEVELS, hint
from ..bots import BOTS, DEFAULT_BOT, choose_move, find_bot
from ..coach import describe_opponent_move, describe_user_move
from ..grading import Eval, MoveGrade, san_line
from ..guide import plan
from ..speech import MAX_TEXT, Speech
from .common import MovesIn, engine_service, grade_played, replay

router = APIRouter()


class BotMoveIn(MovesIn):
    level: str = DEFAULT_BOT  # a bot's id, or one of the old levels' (app/levels.py)
    opening: list[str] | None = Field(None, max_length=100)  # a line the student is practising (UCI, from the start)


class HintIn(MovesIn):
    student_color: Literal["white", "black"]
    level: int = Field(1, ge=1, le=HINT_LEVELS)


class SpeechIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


@dataclass
class LineOut:
    uci: str
    san: str
    eval: Eval
    pv: list[str]


@dataclass
class AnalysisOut:
    eval: Eval
    lines: list[LineOut]


@dataclass
class HintOut:
    text: str
    square: str | None  # the piece to move (level 2 on), highlighted on the board
    move: str | None  # UCI of the move (level 3), shown as an arrow


def _is_over(board: chess.Board) -> bool:
    """Whether the game has ended, by the page's rules: a third repetition or 50 moves without progress is a draw at
    once. (python-chess's claim_draw also counts a repetition that only the next move would bring about.)"""
    return board.is_game_over() or board.is_repetition(3) or board.halfmove_clock >= 100


def _students_move(body: HintIn) -> chess.Board:
    """The position in `body`, which must be the student's move in a game that's still going."""
    board = replay(body.moves, body.fen)
    student_color = chess.WHITE if body.student_color == "white" else chess.BLACK
    if board.turn != student_color or _is_over(board):
        raise HTTPException(409, "It isn't your move")
    return board


@router.get("/api/health")
async def health(request: Request) -> dict[str, str]:
    return {"status": "ok", "engine": engine_service(request).name}


@router.get("/api/config")
async def config(request: Request) -> dict[str, bool]:
    return {"voice": request.app.state.speech.available}


@router.post("/api/speech")
async def speech(body: SpeechIn, request: Request) -> Response:
    """`text` read aloud by the coach's voice, as a WAV file."""
    voice: Speech = request.app.state.speech
    if not voice.available:
        raise HTTPException(503, "The coach's voice isn't set up (see README: Speak)")
    return Response(await voice.wav(body.text), media_type="audio/wav")


@router.get("/api/levels")
async def levels() -> list[dict]:
    """The opponents, weakest first. (/api/bots has the student's record against each as well.)"""
    return [{**bot.card(), "elo": bot.rating, "description": bot.about} for bot in BOTS]


@router.post("/api/analyze")
async def analyze(body: MovesIn, request: Request) -> AnalysisOut:
    """Evaluate the current position (for the eval bar)."""
    board = replay(body.moves, body.fen)
    analysis = await engine_service(request).analyse(board)
    lines = [
        LineOut(
            uci=line.move.uci(),
            san=board.san(line.move),
            eval=Eval.from_white_score(chess.engine.PovScore(line.score, board.turn).white()),
            pv=san_line(board, line.pv),
        )
        for line in analysis.lines
    ]
    return AnalysisOut(eval=Eval.from_white_score(analysis.white_score()), lines=lines)


@router.post("/api/grade")
async def grade(body: MovesIn, request: Request) -> MoveGrade:
    """Grade the last move in `moves` (the user's move) and add a coach comment."""
    if not body.moves:
        raise HTTPException(400, "No move to grade")
    before = replay(body.moves[:-1], body.fen)
    move = replay(body.moves, body.fen).peek()
    result = await grade_played(engine_service(request), before, move)
    result.message = describe_user_move(result, before)
    return result


@router.post("/api/bot-move")
async def bot_move(body: BotMoveIn, request: Request) -> MoveGrade:
    """The bot's move, and its grade."""
    bot = find_bot(body.level)
    if bot is None:
        raise HTTPException(400, f"There's no opponent called {body.level!r}")
    board = replay(body.moves, body.fen)
    if _is_over(board):
        raise HTTPException(409, "The game is over")
    engines = engine_service(request)
    # The analysis of the current position is usually cached already; if not, run it alongside.
    move, _ = await asyncio.gather(choose_move(engines, board, bot, opening=body.opening), engines.analyse(board))
    result = await grade_played(engines, board, move)
    result.message = describe_opponent_move(result, board)
    return result


@router.post("/api/hint")
async def hint_endpoint(body: HintIn, request: Request) -> HintOut:
    """A hint for the student's move. Level 1 names the idea, level 2 shows the piece to move, and
    level 3 shows the move itself."""
    board = _students_move(body)
    engines = engine_service(request)
    analysis = await engines.analyse(board)
    threat = await engines.threat(board)
    result = hint(board, analysis, threat, body.level, plan(board, analysis, threat))
    return HintOut(result.text, result.square, result.move)
