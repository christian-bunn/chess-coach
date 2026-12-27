"""Is there a tactic: positions that may hold one or may not (/api/spot; see app/spot.py).

The page gets a position and nothing that says which sort it is: that stays here until the student has answered."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..engine import EngineService
from ..spot import (
    ROUND, SPARE, TACTICS, SpotStore, Unsure, nothing_there, position, real_game, show, sound, tally,
)
from ..tactics import judge, story
from .common import activity, engine_service, legal_move

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/spot")

# The most positions the engine looks at to make a round. About one in four turns out to be quiet.
MOST_CHECKS = 80
# Finding some for the next round waits until the engine has been left alone for this long (seconds).
QUIET_FOR = 3.0
RECENT = 12


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.spot = SpotStore(settings.progress_dir / "spot.json", tactics=lambda: state.tactics)
    # One round is made at a time, and one answer taken: a double click is one answer.
    state.spot_making, state.spot_answering = asyncio.Lock(), asyncio.Lock()
    state.spot_ahead = None  # the task that gets the next round's quiet positions ready
    # A puzzle used here has had its solution shown, so the tactics trainer leaves it alone from then on.
    if (tactics := getattr(state, "tactics", None)) is not None:
        tactics.met_elsewhere = lambda: state.spot.data["seen"]


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    return {"spot_ready": True}


async def shutdown(state) -> None:
    await _stop_ahead(state)


async def _stop_ahead(state) -> None:
    task, state.spot_ahead = state.spot_ahead, None
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def _store(request: Request) -> SpotStore:
    return request.app.state.spot


# --- Making a round ----------------------------------------------------------------------------------------------


async def _make(store: SpotStore, engines: EngineService) -> None:
    chosen: dict[bool, list[str]] = {True: [], False: []}  # quiet or not: puzzles

    def taken() -> list[str]:
        return chosen[True] + chosen[False]

    for _ in range(store.rng.choice(TACTICS)):
        puzzle = next(store.candidates(False, store.level(), taken()), None)
        if puzzle is None:
            raise HTTPException(503, "There aren't enough puzzles left near your level for a round")
        chosen[False].append(puzzle.id)
    checks = MOST_CHECKS
    while len(taken()) < ROUND:
        level = store.level()
        pid = store.spare(level, taken())
        if pid is None:
            for puzzle in store.candidates(True, level, taken()):
                if checks == 0:
                    # What was found is kept, so trying again gets further.
                    raise HTTPException(503, "The engine hasn't found enough quiet positions yet. Try again in a moment")
                checks -= 1
                if await _check(store, engines, puzzle):
                    pid = puzzle.id
                    break
            else:
                raise HTTPException(503, "There aren't enough puzzles left near your level for a round")
        chosen[True].append(pid)
    store.begin(chosen[True], chosen[False])


async def _check(store: SpotStore, engines: EngineService, puzzle) -> bool:
    """Whether there's nothing in the position before the puzzle. It's noted, unless the engine couldn't be sure."""
    try:
        lines = await nothing_there(puzzle, engines)
    except Unsure:
        return False
    store.checked(puzzle, lines)
    return lines is not None


async def _ahead(store: SpotStore, engines: EngineService) -> None:
    """Find quiet positions for the next round while this one is being played, a check at a time and only when nobody
    else wants the engine, so that it starts at once."""
    try:
        for _ in range(MOST_CHECKS):
            if store.spares() >= SPARE:
                return
            while (wait := engines.last_used + QUIET_FOR - time.monotonic()) > 0:
                await asyncio.sleep(wait)
            puzzle = next(store.candidates(True, store.level()), None)
            if puzzle is None:
                return
            await _check(store, engines, puzzle)
    except Exception:  # the next round will look for itself
        log.warning("Couldn't get quiet positions ready", exc_info=True)


# --- What the page sees ------------------------------------------------------------------------------------------


def _side(board: chess.Board) -> str:
    return "white" if board.turn else "black"


def _result(store: SpotStore, at: int) -> dict:
    """A position that's been answered, with everything there is to say about it."""
    kept, found = store.round["positions"][at], store.round["results"][at]
    puzzle, quiet = store.puzzle(kept["puzzle"]), kept["quiet"]
    board, said, right, move = position(puzzle, quiet), found["said"], found["right"], found["move"]
    if quiet:
        title = "Nothing here" if said else "That's sound" if right else "Nothing special here, but that isn't sound"
        text = ["The engine's best moves are all about the same."] if said else [found["text"]]
    else:
        title = "You saw it" if right else "There was something, but not that" if said else "There was something"
        text = [found["text"], *story(puzzle).text]
    return {
        "number": at + 1, "tactic": not quiet, "said": said, "right": right, "fen": board.fen(), "side": _side(board),
        "title": title, "text": [t for t in text if t],
        "played": [uci for uci in (move, found["reply"]) if uci],  # the student's move, and the answer that shows what's wrong
        "san": board.san(chess.Move.from_uci(move)) if move else None,
        "solution": [] if quiet else list(puzzle.moves[1:]),
        "lines": show(board, kept["lines"]),
        "game": {"text": real_game(puzzle, move), "moves": list(puzzle.moves[:2])} if quiet else None,
    }


def _view(store: SpotStore, answered: int | None = None) -> dict:
    """The round as it stands. `answered`: the position (from 0) whose result goes with it."""
    now = store.round
    at, done = len(now["results"]), now["done"]
    on_board = None
    if not done:
        kept = now["positions"][at]
        board = position(store.puzzle(kept["puzzle"]), kept["quiet"])
        # `said` is None until they've answered; after that a move is wanted, and the answer was right as far as it went.
        on_board = {"number": at + 1, "fen": board.fen(), "side": _side(board), "said": now["said"]}
    return {
        "id": now["id"], "of": len(now["positions"]), "marks": [r["right"] for r in now["results"]], "done": done,
        "position": on_board, "result": None if answered is None else _result(store, answered),
        "tally": tally(now) if done else None,
        "results": [_result(store, i) for i in range(at)] if done else [],
        "recent": [r["right"] for r in store.history()[-RECENT:]] if done else [],
    }


@router.get("")
async def summary(request: Request) -> dict:
    """For a card: rounds done, the last one's tally, and how far a round in progress has got."""
    return _store(request).summary()


@router.get("/round")
async def current(request: Request) -> dict | None:
    """The round being played or, if that's finished, the last one. None before the first."""
    store = _store(request)
    return _view(store) if store.round else None


@router.post("/round")
async def start(request: Request) -> dict:
    """A new round, or the one that's still going. The first takes a while: the engine has to make sure that there's
    nothing in the quiet positions."""
    state, store, engines = request.app.state, _store(request), engine_service(request)
    async with state.spot_making:
        if not store.going:
            await _stop_ahead(state)
            await _make(store, engines)
            state.spot_ahead = asyncio.create_task(_ahead(store, engines))
    return _view(store)


class SayIn(BaseModel):
    number: int = Field(ge=1, le=100)  # which position it's about, from 1
    something: bool
    seconds: float = Field(0, ge=0, le=3600)  # since the last answer


class PlayIn(BaseModel):
    number: int = Field(ge=1, le=100)
    uci: str = Field(min_length=4, max_length=5)
    seconds: float = Field(0, ge=0, le=3600)


def _going(request: Request, rid: str, number: int) -> bool:
    """Whether position `number` is the one on the board. False if it has been answered already (the same answer sent
    twice), which is no harm."""
    store = _store(request)
    if store.round is None or store.round["id"] != rid:
        raise HTTPException(404, "That round isn't here any more. Start a new one")
    answered = len(store.round["results"])
    if number > answered + 1 or number > len(store.round["positions"]):
        raise HTTPException(409, "That position hasn't come up yet")
    return number == answered + 1


def _answered(request: Request, **result) -> None:
    store = _store(request)
    if store.answer(**result):
        last = store.history()[-1]
        activity(request).add("spot", seconds=last["seconds"], right=last["right"], of=last["of"])


@router.post("/round/{rid}/say")
async def say(rid: str, body: SayIn, request: Request) -> dict:
    """Whether there's something in the position. If they have that right, a move comes next (`position.said` is set);
    if not, that's its result."""
    store = _store(request)
    async with request.app.state.spot_answering:
        if not _going(request, rid, body.number):
            return _view(store, body.number - 1)
        if store.round["said"] is None:
            if body.something == store.round["positions"][body.number - 1]["quiet"]:
                _answered(request, said=body.something, right=False, seconds=body.seconds)
                return _view(store, body.number - 1)
            store.say(body.something, body.seconds)
    return _view(store)


@router.post("/round/{rid}/play")
async def play(rid: str, body: PlayIn, request: Request) -> dict:
    """The move that goes with a right answer: the tactic's first move, or any sound one where there's nothing."""
    store, engines = _store(request), engine_service(request)
    async with request.app.state.spot_answering:
        if _going(request, rid, body.number):
            said = store.round["said"]
            if said is None:
                raise HTTPException(409, "First say whether there's a tactic")
            kept = store.round["positions"][body.number - 1]
            puzzle = store.puzzle(kept["puzzle"])
            board = position(puzzle, kept["quiet"])
            move = legal_move(board, body.uci)
            if kept["quiet"]:
                found = await sound(board, move, engines)
                right = found.ok
            else:
                found = await judge(puzzle, 0, move, engines.look)
                # "close" is a good move too, only not the best: they saw that there was something, and won by it.
                right = found.result != "wrong"
            _answered(request, said=said, right=right, seconds=body.seconds, move=move.uci(), reply=found.reply,
                      text=found.text)
        return _view(store, body.number - 1)
