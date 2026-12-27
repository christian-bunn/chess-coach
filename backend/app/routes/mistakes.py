"""Puzzles from the student's own mistakes, coming back on a schedule (/api/puzzles)."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import asdict, dataclass

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..background import GameLibrary
from ..coach import describe_user_move
from ..engine import EngineService
from ..grading import RETRY_CLASSIFICATIONS, MoveGrade, material_balance
from ..puzzles import Puzzle, PuzzleStore
from ..solution import walk
from .common import MovesIn, activity, engine_service, grade_played, legal_move, once, replay, start_board

router = APIRouter()


def setup(state, settings: Settings) -> None:
    state.puzzles = PuzzleStore(settings.progress_dir / "puzzles.json")
    state.mistakes_explained = OrderedDict()


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    return {"mistakes_due": state.puzzles.summary()["due"]}


class AttemptIn(BaseModel):
    uci: str = Field(min_length=4, max_length=5)


class ResultIn(BaseModel):
    solved: bool  # found at the first try, without asking for the solution
    seconds: float | None = Field(None, ge=0, le=86400)  # how long it took


@dataclass
class AttemptOut:
    grade: MoveGrade
    correct: bool
    close: bool  # a good move, but not the one: it doesn't count either way


# The grades of a move that the opponent could punish, as against one that only passed something up.
PUNISHED = frozenset({"inaccuracy", "mistake", "blunder"})
# A puzzle counts as solved by a move as good as the engine's, or nearly.
SOLVED_GRADES = frozenset({"best", "great", "excellent", "book"})
# Good, but there's something better to find: neither a solve nor a miss.
CLOSE_GRADES = frozenset({"good"})


def _puzzles(request: Request) -> PuzzleStore:
    return request.app.state.puzzles


def _puzzle(request: Request, pid: str) -> Puzzle:
    puzzle = _puzzles(request).get(pid)
    if puzzle is None:
        raise HTTPException(404, "No such puzzle")
    return puzzle


@router.get("/api/puzzles")
async def puzzles_summary(request: Request) -> dict:
    """How many puzzles are saved, due now and mastered, and when the next one is due."""
    return _puzzles(request).summary()


@router.get("/api/puzzles/next")
async def next_puzzle(request: Request, early: bool = False) -> Puzzle | None:
    """The puzzle to do now: the one due longest ago. With `early`, the one due soonest if none is due."""
    return _puzzles(request).next(early)


@router.get("/api/puzzles/all")
async def all_puzzles(request: Request) -> list[Puzzle]:
    """Every saved puzzle, the soonest due first, to pick from."""
    return _puzzles(request).all()


@router.get("/api/puzzles/{pid}")
async def get_puzzle(pid: str, request: Request) -> Puzzle:
    return _puzzle(request, pid)


@router.post("/api/puzzles")
async def save_puzzle(body: MovesIn, request: Request) -> dict:
    """Save the last move in `moves` (the student's) as a puzzle if it was a mistake, a missed win or a blunder,
    or missed a mate. The puzzle is the position before it."""
    if not body.moves:
        raise HTTPException(400, "No move to save")
    # The normal starting position, written out, isn't a set one.
    fen = None if start_board(body.fen).fen() == chess.STARTING_FEN else body.fen
    board = replay(body.moves[:-1], fen)
    move = replay(body.moves, fen).peek()
    grade = await grade_played(engine_service(request), board, move)
    puzzle = _save_as_puzzle(_puzzles(request), board, move, grade, body.moves[:-1], fen)
    return {"saved": puzzle is not None, "id": puzzle.id if puzzle else None}


def _save_as_puzzle(
    store: PuzzleStore, board: chess.Board, move: chess.Move, grade: MoveGrade, moves: list[str],
    fen: str | None,
) -> Puzzle | None:
    """Save `move` (played on `board`, reached by `moves` from `fen`, or from the normal start) as a puzzle if it
    was a mistake, a missed win or a blunder, or missed a mate."""
    if not (grade.classification in RETRY_CLASSIFICATIONS or grade.missed_mate_in) or not grade.best_move:
        return None
    return store.add(
        board.epd(),
        moves=moves,
        color="white" if board.turn == chess.WHITE else "black",
        played=move.uci(),
        played_san=board.san(move),
        best=grade.best_move,
        best_san=grade.best_san,
        grade=grade.classification,
        comment=describe_user_move(grade, board),
        opening=grade.opening,
        fen=fen,
    )


@router.post("/api/puzzles/{pid}/attempt")
async def attempt_puzzle(pid: str, body: AttemptIn, request: Request) -> AttemptOut:
    """Grade a move tried on a puzzle, with the coach's comment, and whether it solves it."""
    puzzle = _puzzle(request, pid)
    board = replay(puzzle.moves, puzzle.fen)
    move = legal_move(board, body.uci)
    grade = await grade_played(engine_service(request), board, move)
    grade.message = describe_user_move(grade, board)
    correct, close = grade.classification in SOLVED_GRADES or grade.delivers_mate, grade.classification in CLOSE_GRADES
    if close and puzzle.best == move.uci():
        # A deeper look can come to prefer another move, but this is the one the puzzle gives as its solution.
        correct = True
    return AttemptOut(grade, correct, close and not correct)


@router.get("/api/puzzles/{pid}/why")
async def why(pid: str, request: Request) -> dict:
    """Why the engine's move is the one: what it does, the reply the engine expects and what follows, and how
    things stand after that. The line is the engine's own, as far as the move that wins what there is to win. The
    page asks when a puzzle comes up, so it's ready when it's wanted."""
    puzzle, engines = _puzzle(request, pid), engine_service(request)
    return await once(request.app.state.mistakes_explained, f"{pid}:{puzzle.best}", lambda: _explain(puzzle, engines))


async def _explain(puzzle: Puzzle, engines: EngineService) -> dict:
    board = replay(puzzle.moves, puzzle.fen)
    best = legal_move(board, puzzle.best)
    after = board.copy()
    after.push(best)
    reply = (await engines.analyse(after)).best
    line = [best, *(reply.pv[:4] if reply else ())]
    found = await walk(
        board, _as_far_as_it_pays(board, line), board.turn, engines,
        alternatives=False, positional=True, punished=await _punished(engines, board, after, puzzle),
    )
    return asdict(found)


async def _punished(engines: EngineService, board: chess.Board, after: chess.Board, puzzle: Puzzle) -> chess.Move | None:
    """The reply that punished the move the student played in the game, if it lost something, and if the same reply
    would be the same kind of move after the engine's (on `after`): still taking the same thing, or still taking
    nothing."""
    if puzzle.grade not in PUNISHED:
        return None
    try:
        played = board.parse_uci(puzzle.played)
    except ValueError:
        return None
    then = board.copy()
    then.push(played)
    reply = (await engines.analyse(then)).best
    if reply is None or then.piece_at(reply.move.to_square) != after.piece_at(reply.move.to_square):
        return None
    return reply.move if then.piece_at(reply.move.from_square) == after.piece_at(reply.move.from_square) else None


def _as_far_as_it_pays(board: chess.Board, line: list[chess.Move]) -> list[chess.Move]:
    """`line` (the student's move, the reply, and so on), ending on a move of the student's: three moves, or five
    if that's where the material is won."""
    if len(line) < 3:
        return line[:1]
    student, probe, balance = board.turn, board.copy(stack=False), []
    for move in line:
        probe.push(move)
        balance.append(material_balance(probe, student))
    return line[:5] if len(line) >= 5 and balance[4] > balance[2] else line[:3]


@router.get("/api/puzzles/{pid}/game")
async def puzzle_game(pid: str, request: Request) -> dict:
    """The game a puzzle is from, and the move in it that went wrong (1 = the first)."""
    puzzle = _puzzle(request, pid)
    # The list doesn't hold the moves, so the games' own files have to be read.
    gid = await asyncio.to_thread(_game_of, request.app.state.library, puzzle)
    if gid is None:
        raise HTTPException(404, "The game this is from isn't here")
    return {"id": gid, "move": len(puzzle.moves) + 1}


def _game_of(library: GameLibrary, puzzle: Puzzle) -> str | None:
    """The latest game that reached the puzzle's position by the same moves, from the same start, and went wrong there in the same way. If
    there's none, the latest that only reached it: in a coached game the bad move may have been taken back."""
    n, reached = len(puzzle.moves), None
    for summary in library.list():
        if summary["color"] != puzzle.color or summary["moves"] < n:
            continue
        game = library.get(summary["id"])
        if game is None or game["moves"][:n] != puzzle.moves:
            continue
        # Games that began from different positions can have the same moves and nothing else in common.
        if ((game["snapshot"] or {}).get("fen") or None) != puzzle.fen:
            continue
        if game["moves"][n : n + 1] == [puzzle.played]:
            return summary["id"]
        reached = reached or summary["id"]
    return reached


@router.post("/api/puzzles/{pid}/result")
async def puzzle_result(pid: str, body: ResultIn, request: Request) -> Puzzle:
    """Record a review (once per puzzle shown), which sets when the puzzle comes back."""
    puzzle = _puzzle(request, pid)
    activity(request).add("mistake", ok=body.solved, seconds=body.seconds, puzzle=pid, grade=puzzle.grade)
    return _puzzles(request).record(pid, body.solved)


@router.delete("/api/puzzles/{pid}")
async def remove_puzzle(pid: str, request: Request) -> dict:
    _puzzle(request, pid)
    _puzzles(request).remove(pid)
    return {"removed": True}
