"""Tactics: rated puzzles, themes, Survival and Sprint (/api/tactics/...).

A puzzle is sent with its solution, so the page can answer the student at once. It only asks here about a move that
isn't in the solution (`check`), and says how the puzzle went (`result`), which sends back the next one.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import asdict
from typing import Literal

import chess
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..endgames import load_mates
from ..engine import EngineService
from ..lessons import lesson_for_theme
from ..solution import walk
from ..tactics import (
    CLIMB, GROUPS, MIX, TELLING, THEMES, PuzzleSet, Shown, TacticsStore, Verdict, example, judge, load_puzzles, settled,
    story,
)
from ..tactics import Puzzle as TacticsPuzzle
from ..today import Tactics, Theme
from .common import activity, engine_service, legal_move, once

router = APIRouter(prefix="/api/tactics")

RunMode = Literal["survival", "sprint"]
MISSED = 10  # how many missed puzzles to go over in one sitting


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    # Home owns the profile, which may be opened after this, so it's asked when it's needed.
    state.tactics = TacticsStore(
        settings.progress_dir / "tactics.json", load_puzzles(), start=lambda: state.profile.profile.rating
    )
    state.tactics_explained = OrderedDict()


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    found = state.tactics.summary()
    weak = tuple(Theme(record.tag, record.success) for record in found.weak_themes)
    return {"tactics": Tactics(rating=found.rating, weak_themes=weak)}


def rating_history(state) -> list[dict]:
    return [{"at": at, "rating": rating} for at, rating in state.tactics.history()]


def _store(request: Request) -> TacticsStore:
    return request.app.state.tactics


def _puzzle(request: Request, pid: str) -> TacticsPuzzle:
    puzzle = _store(request).puzzles.get(pid)
    if puzzle is None:
        raise HTTPException(404, "No such puzzle")
    return puzzle


def _tags(theme: list[str]) -> tuple[str, ...]:
    """The themes asked for, each once, in a fixed order, so the same set is always the same request."""
    unknown = [t for t in theme if t != MIX and t not in THEMES]
    if unknown:
        raise HTTPException(404, f"There's no theme called {unknown[0]!r}")
    return tuple(sorted(set(theme)))


def _brief(puzzle: TacticsPuzzle) -> dict:
    """A puzzle with its solution, for the page to run."""
    return {
        "id": puzzle.id, "fen": puzzle.fen, "moves": puzzle.moves, "rating": puzzle.rating, "side": puzzle.side,
        "themes": [{"tag": t, "name": THEMES[t].name} for t in TELLING if t in puzzle.themes],
    }


def _full(puzzle: TacticsPuzzle, again: bool = False) -> dict:
    """The same with its first hint and what it was about. `again`: it was missed before and has come back."""
    told = story(puzzle)
    return {**_brief(puzzle), "about": told.theme, "idea": told.idea, "story": told.text, "again": again}


def _next(store: TacticsStore, tags: tuple[str, ...]) -> dict | None:
    shown: Shown | None = store.next(tags)
    return _full(shown.puzzle, shown.again) if shown else None


def _theme_card(store: TacticsStore, tag: str) -> dict:
    theme = THEMES[tag]
    return {
        **asdict(store.theme(tag)), "name": theme.name, "what": theme.what, "puzzles": len(store.puzzles.by_theme[tag]),
    }


@router.get("")
async def overview(request: Request) -> dict:
    """Everything on the Tactics page."""
    store = _store(request)
    answered, solved = store.today()
    return {
        "rating": store.rating, "rated": store.rated, "settled": store.settled,
        "history": rating_history(request.app.state)[-150:],
        "today": {"done": answered, "solved": solved},
        "missed": min(MISSED, len(store.missed())),
        "runs": {mode: {"best": store.best(mode), "played": len(store.runs(mode))} for mode in CLIMB},
        "weak": [record.tag for record in store.weak_themes(3)],
        "groups": [
            {"id": g.id, "name": g.name, "about": g.about, "themes": [_theme_card(store, t.tag) for t in g.themes]}
            for g in GROUPS
        ],
        "total": len(store.puzzles.all),
    }


@router.get("/themes/{tag}")
async def theme_page(tag: str, request: Request) -> dict:
    """What a theme is, how to spot it, an example, and how the student does at it."""
    if tag not in THEMES:
        raise HTTPException(404, f"There's no theme called {tag!r}")
    store, theme = _store(request), THEMES[tag]
    shown = example(store.puzzles, tag)
    lesson = lesson_for_theme(tag)
    mate = next((m for m in load_mates() if m.tag == tag), None)
    learn = (
        {"to": f"/learn/basics/{lesson.id}", "title": lesson.title} if lesson
        else {"to": f"/learn/mates/{mate.id}", "title": mate.name} if mate else None
    )
    return {
        **_theme_card(store, tag), "spot": theme.spot, "own_rating": store.rating,
        "example": asdict(shown) if shown else None, "learn": learn,
    }


@router.get("/next")
async def next_puzzle(request: Request, theme: list[str] = Query(default=[])) -> dict | None:
    """The puzzle to do now: a rated one, or one of the themes given ("mix" for a warm-up). It stays the same until
    it has a result."""
    return _next(_store(request), _tags(theme))


@router.get("/missed")
async def missed(request: Request) -> list[dict]:
    """The missed puzzles that are due to be tried again, a sitting's worth."""
    return [_full(p, True) for p in _store(request).missed()[:MISSED]]


@router.get("/puzzles")
async def puzzles(request: Request, id: list[str] = Query(max_length=100)) -> list[dict]:
    """Particular puzzles, to try again. Any that aren't there are left out."""
    store: PuzzleSet = _store(request).puzzles
    return [_full(p, True) for pid in id if (p := store.get(pid))]


class CheckIn(BaseModel):
    answer: int = Field(ge=0, le=20)  # which of the student's moves it is, from 0
    uci: str = Field(min_length=4, max_length=5)


@router.post("/puzzles/{pid}/check")
async def check(pid: str, body: CheckIn, request: Request) -> Verdict:
    """Whether a move that isn't in the solution will do anyway, and if not, what's wrong with it."""
    puzzle = _puzzle(request, pid)
    if body.answer >= puzzle.answers:
        raise HTTPException(400, "The puzzle is already finished by then")
    move = legal_move(puzzle.board(body.answer), body.uci)
    return await judge(puzzle, body.answer, move, engine_service(request).look)


async def _explain(puzzle: TacticsPuzzle, engine: EngineService) -> dict:
    board = chess.Board(puzzle.fen)
    line = [chess.Move.from_uci(uci) for uci in puzzle.moves]
    # The story already says what's won, when it can tell from the moves; if it can't, the engine says how it stands.
    return asdict(await walk(board, line, not board.turn, engine, result=not settled(puzzle)))


@router.get("/puzzles/{pid}/why")
async def why(pid: str, request: Request) -> dict:
    """Why the solution works, a move at a time: what each move does, what happens if the opponent does something
    else, and what's wrong with the move that looks more natural. The page asks as soon as a puzzle is on the board,
    so it's ready by the time it's solved; asked again, it's the same answer and costs nothing."""
    puzzle, engine = _puzzle(request, pid), engine_service(request)
    return await once(request.app.state.tactics_explained, pid, lambda: _explain(puzzle, engine))


class ResultIn(BaseModel):
    mode: Literal["rated", "theme", "survival", "sprint"]
    solved: bool  # every move right at the first try
    hinted: bool = False
    seconds: float | None = Field(None, ge=0, le=86400)
    theme: list[str] = Field(default_factory=list, max_length=20)  # theme mode: what's being practised
    more: bool = True  # whether to send the next puzzle


@router.post("/puzzles/{pid}/result")
async def result(pid: str, body: ResultIn, request: Request) -> dict:
    """Record the first answer to a puzzle, the only one that counts, and send the next puzzle."""
    puzzle, store, tags = _puzzle(request, pid), _store(request), _tags(body.theme)
    again = {"again": True} if store.answered(pid) else {}  # asked before this answer is recorded
    recorded = store.record(pid, body.mode, body.solved, body.hinted)
    rating = {"rating": recorded.rating} if body.mode == "rated" else {}
    activity(request).add(
        "tactic", ok=body.solved and not body.hinted, seconds=body.seconds,
        puzzle=pid, puzzle_rating=puzzle.rating, themes=list(puzzle.themes), mode=body.mode, **rating, **again,
    )
    return {**asdict(recorded), "next": _next(store, tags) if body.more else None}


@router.post("/runs/{mode}/start")
async def start_run(mode: RunMode, request: Request) -> dict:
    """The puzzles for a Survival or Sprint, each harder than the last."""
    store = _store(request)
    return {"puzzles": [_brief(p) for p in store.run(mode)], "best": store.best(mode)}


class RunIn(BaseModel):
    score: int = Field(ge=0, le=1000)
    seconds: float | None = Field(None, ge=0, le=86400)


@router.post("/runs/{mode}/finish")
async def finish_run(mode: RunMode, body: RunIn, request: Request) -> dict:
    """Record a finished run. `best` is the best before it."""
    store = _store(request)
    before = store.best(mode)
    record = store.finish_run(mode, body.score, body.seconds)
    activity(request).add("run", seconds=body.seconds, mode=mode, score=body.score)
    recent = [r["score"] for r in store.runs(mode)][-12:]
    return {"best": before, "record": record, "recent": recent}
