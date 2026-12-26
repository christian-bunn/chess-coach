"""Puzzles from the student's own mistakes, coming back on a schedule (/api/puzzles)."""

from __future__ import annotations

from dataclasses import dataclass

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..coach import describe_user_move
from ..grading import RETRY_CLASSIFICATIONS, MoveGrade
from ..puzzles import Puzzle, PuzzleStore
from .common import MovesIn, activity, engine_service, grade_played, legal_move, replay

router = APIRouter()


def setup(state, settings: Settings) -> None:
    state.puzzles = PuzzleStore(settings.progress_dir / "puzzles.json")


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


# A puzzle counts as solved by a move as good as the engine's, or nearly.
SOLVED_GRADES = frozenset({"best", "great", "excellent", "book"})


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
    board = replay(body.moves[:-1])
    move = replay(body.moves).peek()
    grade = await grade_played(engine_service(request), board, move)
    puzzle = _save_as_puzzle(_puzzles(request), board, move, grade, body.moves[:-1])
    return {"saved": puzzle is not None, "id": puzzle.id if puzzle else None}


def _save_as_puzzle(
    store: PuzzleStore, board: chess.Board, move: chess.Move, grade: MoveGrade, moves: list[str]
) -> Puzzle | None:
    """Save `move` (played on `board`, reached by `moves`) as a puzzle if it was a mistake, a missed win or a
    blunder, or missed a mate."""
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
    )


@router.post("/api/puzzles/{pid}/attempt")
async def attempt_puzzle(pid: str, body: AttemptIn, request: Request) -> AttemptOut:
    """Grade a move tried on a puzzle, with the coach's comment, and whether it solves it."""
    board = replay(_puzzle(request, pid).moves)
    move = legal_move(board, body.uci)
    grade = await grade_played(engine_service(request), board, move)
    grade.message = describe_user_move(grade, board)
    return AttemptOut(grade, grade.classification in SOLVED_GRADES or grade.delivers_mate)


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
