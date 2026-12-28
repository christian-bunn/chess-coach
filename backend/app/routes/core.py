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

from ..advice import HINT_LEVELS, Threatened, also_loose, hint, threat_holds, whats_threatened
from ..bots import BOTS, DEFAULT_BOT, choose_move, find_bot
from ..coach import describe_opponent_move, describe_user_move, look_back
from ..engine import Analysis, EngineService
from ..faced import Faced, on_the_way, reply
from ..facts import real_threat
from ..grading import Eval, MoveGrade, san_line
from ..guide import plan
from ..speech import MAX_TEXT, Speech
from .common import MovesIn, engine_service, grade_played, replay

router = APIRouter()

# The longest look at another piece that might be a right answer to a threat check, in seconds: the student is waiting.
ALSO_TIME = 0.2


class BotMoveIn(MovesIn):
    level: str = DEFAULT_BOT  # a bot's id, or one of the old levels' (app/levels.py)
    opening: list[str] | None = Field(None, max_length=100)  # a line the student is practising (UCI, from the start)
    faced: bool = False  # answer as the student's own opponents did, for as long as their games go (app/faced.py)


class AnalyseIn(MovesIn):
    deep: bool = False  # take longer over it


class HintIn(MovesIn):
    student_color: Literal["white", "black"]
    level: int = Field(1, ge=1, le=HINT_LEVELS)


class SpeechIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


@dataclass
class BotMoveOut(MoveGrade):
    # Where the move came from, when the bot was asked to answer as the student's opponents did. None when it wasn't,
    # or while it's still steering for the opening they chose to practise.
    faced: Faced | None = None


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
    depth: int | None = None  # how many half-moves ahead the engine looked; None when there was nothing to look at


@dataclass
class ThreatOut:
    uci: str
    san: str


@dataclass
class HintOut:
    text: str
    square: str | None  # the piece to move (level 2 on), highlighted on the board
    move: str | None  # UCI of the move (level 3), shown as an arrow


def _is_over(board: chess.Board) -> bool:
    """Whether the game has ended, by the page's rules: a third repetition or 50 moves without progress is a draw at
    once. (python-chess's claim_draw also counts a repetition that only the next move would bring about.)"""
    return board.is_game_over() or board.is_repetition(3) or board.halfmove_clock >= 100


async def _look_deeper(engines: EngineService, board: chess.Board, request: Request) -> Analysis:
    """The longer look, given up as soon as the page stops waiting for it, so that the engine is free for whatever the
    student went on to."""
    look = asyncio.ensure_future(engines.analyse(board, deep=True))
    # The request has been read, so the next thing to hear is that the page has gone. (request.is_disconnected() never
    # says so here: it doesn't wait long enough for the answer to get through main.py's check on every request.)
    gone = asyncio.ensure_future(request.receive())
    try:
        await asyncio.wait({look, gone}, return_when=asyncio.FIRST_COMPLETED)
        if not look.done():
            raise HTTPException(499, "Nobody is waiting for this any more")
        return look.result()
    finally:
        look.cancel()
        gone.cancel()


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
async def analyze(body: AnalyseIn, request: Request) -> AnalysisOut:
    """Evaluate the current position (for the eval bar)."""
    board = replay(body.moves, body.fen)
    engines = engine_service(request)
    analysis = await (_look_deeper(engines, board, request) if body.deep else engines.analyse(board))
    lines = [
        LineOut(
            uci=line.move.uci(),
            san=board.san(line.move),
            eval=Eval.from_white_score(chess.engine.PovScore(line.score, board.turn).white()),
            pv=san_line(board, line.pv),
        )
        for line in analysis.lines
    ]
    return AnalysisOut(eval=Eval.from_white_score(analysis.white_score()), lines=lines, depth=analysis.depth)


@router.post("/api/threat")
async def threat(body: MovesIn, request: Request) -> ThreatOut | None:
    """What the side that has just moved is threatening: the move it would play if it could go again, when that wins
    material or forces mate. None when nothing is threatened, or when the side to move is in check."""
    board = replay(body.moves, body.fen)
    found = await engine_service(request).threat(board)
    if found is None or not real_threat(board, found):
        return None
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    return ThreatOut(found.move.uci(), passed.san(found.move))


@router.post("/api/threat-check")
async def threat_check(body: MovesIn, request: Request) -> list[Threatened]:
    """What the move just played threatens, for asking the student to find it before they reply: the threat itself, and
    after it anything else that could be taken for as much. Empty when there's nothing real to ask about."""
    board = replay(body.moves, body.fen)
    if _is_over(board):
        return []
    engines = engine_service(request)
    line = await engines.threat(board)
    found = whats_threatened(board, line)
    if found is None or not threat_holds(board, line):
        return []
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    passed = chess.Board(passed.fen())  # engines don't take a pass in a list of moves
    threats = [found]
    for captures in also_loose(board, found):
        weighed = await engines.weigh(passed, captures, time=ALSO_TIME)
        other = whats_threatened(board, weighed[0]) if weighed else None
        if other and (other.mate or other.gain >= found.gain) and threat_holds(board, weighed[0]):
            threats.append(other)
    return threats


class GradeIn(MovesIn):
    # The last move was the opponent's, so what's said of it is said of them.
    theirs: bool = False


@router.post("/api/grade")
async def grade(body: GradeIn, request: Request) -> MoveGrade:
    """Grade the last move in `moves` (the user's move, or with `theirs` their opponent's) and add the coach's
    comments: `message` for while the game is on, `looking_back` for going through it afterwards."""
    if not body.moves:
        raise HTTPException(400, "No move to grade")
    before = replay(body.moves[:-1], body.fen)
    move = replay(body.moves, body.fen).peek()
    result = await grade_played(engine_service(request), before, move)
    result.message = describe_opponent_move(result, before) if body.theirs else describe_user_move(result, before)
    result.looking_back = look_back(result, before, mine=not body.theirs)
    return result


@router.post("/api/bot-move")
async def bot_move(body: BotMoveIn, request: Request) -> BotMoveOut:
    """The bot's move, and its grade."""
    bot = find_bot(body.level)
    if bot is None:
        raise HTTPException(400, f"There's no opponent called {body.level!r}")
    board = replay(body.moves, body.fen)
    if _is_over(board):
        raise HTTPException(409, "The game is over")
    engines, state = engine_service(request), request.app.state
    move, source = None, None
    if body.faced and not on_the_way(board, body.opening):
        # In a thread: the first time, every game has to be read.
        move, source = await asyncio.to_thread(reply, state.own_games, state.library, board)
    if move is None:
        # The analysis of the current position is usually cached already; if not, run it alongside.
        move, _ = await asyncio.gather(choose_move(engines, board, bot, opening=body.opening), engines.analyse(board))
    result = await grade_played(engines, board, move)
    result.message = describe_opponent_move(result, board)
    result.looking_back = look_back(result, board, mine=False)
    return BotMoveOut(**vars(result), faced=source)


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
