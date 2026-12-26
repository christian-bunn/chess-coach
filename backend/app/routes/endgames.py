"""Endgame drills and checkmate patterns (/api/endgames/...).

The server keeps no runs: a request carries the starting position's id and the moves so far. What's kept is the
result, once, when a run is over (see app/endgames.py)."""

from __future__ import annotations

import time
from dataclasses import asdict, replace

import chess
import chess.engine
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..endgames import (
    Drill, EndgameStore, MatePattern, MatePosition, Result, Start, choose_reply, close_call, exercises, get_drill, get_mate,
    get_start, judge, judge_mate, load_drills, load_mates, pick_start, reply_candidates,
)
from ..engine import Analysis, EngineService
from ..levels import LEVELS_BY_ID
from ..puzzles import MASTERED_STREAK
from ..storage import iso
from ..today import Drill as NextDrill
from .common import activity, engine_service, legal_move, replay

router = APIRouter(prefix="/api/endgames")

# How long to spend looking for the reply that tests the student best, in seconds.
REPLY_TIME = 0.8
# For hints: full strength, and further than an analysis goes. With a rook against a lone king, say, an analysis stops
# before it sees the mate, and a hint from it can wander about without getting any closer.
DEEP = 40
HINTS = replace(LEVELS_BY_ID["max"], limit=chess.engine.Limit(depth=DEEP, time=1.5))


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.endgames = EndgameStore(settings.progress_dir / "endgames.json")
    load_drills()
    load_mates()


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    found = state.endgames.next()
    return {"drill": found and NextDrill(**asdict(found))}


class RunIn(BaseModel):
    start: str = Field(max_length=8)  # the starting position's id
    moves: list[str] = Field(default_factory=list, max_length=300)  # UCI, both sides'


class DrillMoveIn(RunIn):
    uci: str = Field(min_length=4, max_length=5)


class DrillResultIn(BaseModel):
    start: str = Field(max_length=8)
    passed: bool  # reached the goal, within the budget
    clean: bool = False  # at the first try: no slips, take-backs or hints
    moves: int | None = Field(None, ge=1, le=300)  # how many the student took
    seconds: float | None = Field(None, ge=0, le=86400)


class MateRunIn(BaseModel):
    position: int = Field(ge=0, le=50)  # which of the pattern's exercises
    moves: list[str] = Field(default_factory=list, max_length=20)


class MateMoveIn(MateRunIn):
    uci: str = Field(min_length=4, max_length=5)


class MateResultIn(BaseModel):
    clean: bool  # every position at the first try, without a hint
    seconds: float | None = Field(None, ge=0, le=86400)


def _store(request: Request) -> EndgameStore:
    return request.app.state.endgames


def _progress(store: EndgameStore, result: Result) -> dict:
    """A drill's or pattern's record, as the pages show it."""
    return {
        "attempts": result.attempts, "wins": result.wins, "clean": result.clean, "streak": result.streak,
        "due": result.due or None, "last_seen": result.last_seen or None,
        "is_due": bool(result.due) and result.due <= iso(store.clock()),
        "mastered": result.streak >= MASTERED_STREAK, "best_moves": result.best_moves,
    }


def _overview(store: EndgameStore, kind: str) -> dict:
    return {"summary": store.summary()[kind], "next": store.next_of(kind)}


# --- Endgame drills ----------------------------------------------------------------------------------------------


def _drill(drill_id: str) -> Drill:
    drill = get_drill(drill_id)
    if drill is None:
        raise HTTPException(404, "There's no such endgame drill")
    return drill


def _start(drill: Drill, start_id: str) -> Start:
    start = get_start(drill, start_id)
    if start is None:
        raise HTTPException(404, "That starting position isn't in this drill any more. Start again.")
    return start


@router.get("")
async def drills(request: Request) -> dict:
    """Every drill in its group, easiest first, with how the student is going, and which to do next."""
    store = _store(request)
    groups: dict[str, list[dict]] = {}
    for d in load_drills():
        groups.setdefault(d.group, []).append({
            "id": d.id, "title": d.title, "goal": d.goal, "side": d.side, "stretch": d.stretch,
            "fen": d.positions[0], "progress": _progress(store, store.get("endgame", d.id)),
        })
    return {"groups": [{"name": name, "drills": ds} for name, ds in groups.items()], **_overview(store, "endgame")}


@router.get("/drills/{drill_id}")
async def drill_start(drill_id: str, request: Request, start: str | None = None, after: str | None = None) -> dict:
    """A drill and a position to start from: `start`, or one the student hasn't just had (`after` is the one that's
    on the board now)."""
    d = _drill(drill_id)
    result = _store(request).get("endgame", d.id)
    found = _start(d, start) if start is not None else pick_start(d, [*result.recent, *([after] if after else [])])
    return {
        "id": d.id, "group": d.group, "title": d.title, "side": d.side, "goal": d.goal, "finish": d.finish,
        "idea": d.idea, "steps": d.steps, "budget": d.budget, "start": found,
        "progress": _progress(_store(request), result),
    }


async def _analysed(engines: EngineService, board: chess.Board) -> Analysis:
    """The position as the drills are judged on it: the usual analysis or, where that leaves it unclear whether
    it's a win or a draw, a longer look at its best move."""
    analysis = await engines.analyse(board)
    if not close_call(analysis):
        return analysis
    lines = await engines.look(board, DEEP, [analysis.best.move], time=2.0)
    return Analysis(board.turn, lines[0].score, (lines[0], *analysis.lines[1:])) if lines else analysis


async def _reply(engines: EngineService, drill: Drill, board: chess.Board) -> chess.Move:
    """The opponent's move: in a drawn position the one that asks the most of the student, else the engine's best."""
    analysis = await engines.analyse(board)
    after = {}
    started = time.monotonic()
    for move in reply_candidates(drill, board, analysis):
        if after and time.monotonic() - started > REPLY_TIME:
            break
        b = board.copy()
        b.push(move)
        after[move] = await engines.analyse(b)
    return choose_reply(drill, board, analysis, after)


@router.post("/drills/{drill_id}/move")
async def drill_move(drill_id: str, body: DrillMoveIn, request: Request) -> dict:
    """The student's move: how the drill stands after it and, unless that ends it, the opponent's reply and how it
    stands after that. `verdict` is always the latest. `mate_in` comes with the first move: the mate the engine saw
    from the starting position, or null if it saw none."""
    d = _drill(drill_id)
    board = replay(body.moves, _start(d, body.start).fen)
    if board.turn != d.color:
        raise HTTPException(400, "It isn't your move")
    move = legal_move(board, body.uci)
    engines = engine_service(request)
    before = await _analysed(engines, board)
    san = board.san(move)
    board.push(move)
    verdict = judge(d, board, await _analysed(engines, board), before)
    reply = None
    if verdict.status == "on_track" or verdict.status == "out_of_moves" and not board.is_game_over():
        answer = await _reply(engines, d, board)
        reply = {"uci": answer.uci(), "san": board.san(answer)}
        board.push(answer)
        latest = judge(d, board, await _analysed(engines, board))
        verdict = latest if latest.status != "on_track" else verdict
    mate = before.score.mate() if not body.moves else None
    return {"san": san, "reply": reply, "verdict": verdict, "mate_in": mate if mate and mate > 0 else None}


@router.post("/drills/{drill_id}/hint")
async def drill_hint(drill_id: str, body: RunIn, request: Request) -> dict:
    """The engine's move here. The page gives it away a bit at a time."""
    d = _drill(drill_id)
    board = replay(body.moves, _start(d, body.start).fen)
    if board.is_game_over() or board.turn != d.color:
        raise HTTPException(400, "There's no move to find here")
    return _hint(board, await engine_service(request).play(board, HINTS))


def _hint(board: chess.Board, move: chess.Move) -> dict:
    return {"uci": move.uci(), "san": board.san(move), "piece": chess.piece_name(board.piece_type_at(move.from_square))}


@router.post("/drills/{drill_id}/result")
async def drill_result(drill_id: str, body: DrillResultIn, request: Request) -> dict:
    """Record a finished run (once), which sets when the drill comes back. Also what to do next, and whether
    it's the student's quickest win in this drill."""
    d = _drill(drill_id)
    store = _store(request)
    before = store.get("endgame", d.id).best_moves
    # Holding a draw always takes the same number of moves, so there's nothing to beat.
    moves = body.moves if d.goal == "win" else None
    result = store.record("endgame", d.id, body.passed, body.clean, _start(d, body.start).id, moves)
    activity(request).add("endgame", ok=body.passed, seconds=body.seconds, drill=d.id, group=d.group)
    return {"progress": _progress(store, result), "quickest": result.best_moves != before, **_overview(store, "endgame")}


# --- Checkmate patterns ------------------------------------------------------------------------------------------


def _pattern(pattern_id: str) -> MatePattern:
    pattern = get_mate(pattern_id)
    if pattern is None:
        raise HTTPException(404, "There's no such checkmate pattern")
    return pattern


def _exercise(pattern: MatePattern, index: int) -> MatePosition:
    found = exercises(pattern)
    if index >= len(found):
        raise HTTPException(404, "There's no such position for this pattern")
    return found[index]


def _side(position: MatePosition) -> str:
    return "white" if position.fen.split()[1] == "w" else "black"


@router.get("/mates")
async def mates(request: Request) -> dict:
    """Every checkmate pattern, easiest first, with the mate itself to show and how the student is going."""
    store = _store(request)
    found = []
    for p in load_mates():
        final = replay(list(p.example.moves), p.example.fen)
        found.append({
            "id": p.id, "name": p.name, "tag": p.tag, "side": _side(p.example), "fen": final.fen(),
            "last_move": p.example.moves[-1], "progress": _progress(store, store.get("mate", p.id)),
        })
    return {"patterns": found, **_overview(store, "mate")}


@router.get("/mates/{pattern_id}")
async def mate(pattern_id: str, request: Request) -> dict:
    p = _pattern(pattern_id)
    store = _store(request)
    example = p.example
    return {
        "id": p.id, "name": p.name, "tag": p.tag, "spot": p.spot,
        "example": {"fen": example.fen, "side": _side(example), "moves": example.moves, "note": example.note},
        "exercises": [
            {"fen": x.fen, "side": _side(x), "goal": x.goal, "mate_in": x.mate_in} for x in exercises(p)
        ],
        "progress": _progress(store, store.get("mate", p.id)),
    }


@router.post("/mates/{pattern_id}/move")
async def mate_move(pattern_id: str, body: MateMoveIn, request: Request) -> dict:
    """The student's move in an exercise: "solved", "on_track" with the opponent's reply, or "wrong"."""
    x = _exercise(_pattern(pattern_id), body.position)
    board = replay(body.moves, x.fen)
    if board.turn != chess.Board(x.fen).turn:
        raise HTTPException(400, "It isn't your move")
    move = legal_move(board, body.uci)
    san = board.san(move)
    board.push(move)
    verdict = judge_mate(x, board)
    if verdict.status == "wrong" and not board.is_game_over():
        # Not the move we had in mind, but perhaps just as good.
        analysis = await engine_service(request).analyse(board)
        verdict = judge_mate(x, board, analysis)
        if verdict.status == "wrong":
            return {"status": "wrong", "san": san, "reply": None, "note": None,
                    "answer": _answer(board, analysis.best.move)}
    reply = None
    if verdict.reply is not None:
        answer = chess.Move.from_uci(verdict.reply)
        reply = {"uci": answer.uci(), "san": board.san(answer)}
    return {"status": verdict.status, "san": san, "reply": reply, "answer": None,
            "note": x.note if verdict.status == "solved" else None}


def _answer(board: chess.Board, move: chess.Move) -> dict:
    """The opponent's best answer to a wrong try: the reason it doesn't work."""
    return {"uci": move.uci(), "san": board.san(move)}


@router.post("/mates/{pattern_id}/hint")
async def mate_hint(pattern_id: str, body: MateRunIn, request: Request) -> dict:
    """The move to play here. The page gives it away a bit at a time."""
    x = _exercise(_pattern(pattern_id), body.position)
    board = replay(body.moves, x.fen)
    n = len(body.moves)
    if tuple(body.moves) == x.moves[:n] and n < len(x.moves):
        return _hint(board, chess.Move.from_uci(x.moves[n]))
    best = (await engine_service(request).analyse(board)).best
    if best is None:
        raise HTTPException(400, "There's no move to find here")
    return _hint(board, best.move)


@router.post("/mates/{pattern_id}/result")
async def mate_result(pattern_id: str, body: MateResultIn, request: Request) -> dict:
    """Record that every exercise of a pattern has been solved (once), which sets when it comes back."""
    p = _pattern(pattern_id)
    store = _store(request)
    result = store.record("mate", p.id, passed=True, clean=body.clean)
    activity(request).add("mate", ok=True, seconds=body.seconds, drill=p.id, pattern=p.id)
    return {"progress": _progress(store, result), **_overview(store, "mate")}
