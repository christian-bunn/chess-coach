"""Safe or not: moves from the student's own games, judged before they're played (/api/safe).

The server keeps no rounds while they're going on: the page has the ids of the ten, asks for each to be made ready, and
sends the answers in at the end (see app/safe.py)."""

from __future__ import annotations

import asyncio
from dataclasses import asdict

import chess
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..grading import numbered_san
from ..safe import ROUND, Question, SafeStore, examine, find
from .common import activity, engine_service

router = APIRouter(prefix="/api/safe")

# How many games a card's summary looks through at a time, so that it's quick however many have just been brought in.
AT_ONCE = 10
# How many questions in a row may turn out to be nothing before a place in the round is given up.
TRIES = 6


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.safe = SafeStore(settings.progress_dir / "safe.json")


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    find(state.library, state.safe, AT_ONCE)
    found = state.safe.summary()
    return {"safe_ready": found["ready"] if found["enough"] else 0}


class CheckIn(BaseModel):
    id: str = Field(max_length=40)
    round: list[str] = Field(default_factory=list, max_length=200)  # every id used in this round


class AnswerIn(BaseModel):
    safe: bool


class Answered(AnswerIn):
    id: str = Field(max_length=40)


class DoneIn(BaseModel):
    answers: list[Answered] = Field(min_length=1, max_length=ROUND)
    seconds: float | None = Field(None, ge=0, le=86400)


def _store(request: Request) -> SafeStore:
    return request.app.state.safe


def _view(question: Question) -> dict:
    """A question as it's asked. It doesn't say which sort it is."""
    board = chess.Board(question.fen)
    return {
        "id": question.id, "fen": question.fen, "color": question.color, "uci": question.uci,
        "label": numbered_san(board, chess.Move.from_uci(question.uci)), "before": question.before,
        "opponent": question.opponent, "move": board.fullmove_number,
    }


def _truth(request: Request, question: Question) -> dict:
    return {
        "safe": question.safe, "text": question.text, "line": question.line, "ply": question.ply,
        # Only while the game it's from is still here to open.
        "game": question.game if request.app.state.library.summary(question.game) else None,
    }


@router.get("")
async def overview(request: Request) -> dict:
    """How things stand, after looking for new questions in the games analysed since last time."""
    await asyncio.to_thread(find, request.app.state.library, _store(request))
    return _store(request).summary()


@router.get("/summary")
async def summary(request: Request) -> dict:
    """The same for a card on another page: only a few games are looked through at a time."""
    await asyncio.to_thread(find, request.app.state.library, _store(request), AT_ONCE)
    return _store(request).summary()


@router.post("/questions")
async def questions(request: Request) -> dict:
    """The ids of a new round, in order. Empty if there are too few questions for one."""
    await asyncio.to_thread(find, request.app.state.library, _store(request))
    return {"ids": _store(request).choose()}


@router.post("/check")
async def check(body: CheckIn, request: Request) -> dict:
    """A question of the round, ready to be asked. The first time, it gets a longer look from the engine; if that
    doesn't bear it out, it's dropped for good and another of the same sort takes its place. None if there isn't
    another."""
    store, engines = _store(request), engine_service(request)
    used = {*body.round, body.id}
    # One that's gone was dropped by a check whose answer never reached the page. Which sort it was is gone with it.
    question = store.get(body.id) or store.another(store.rng.random() < 0.5, used)
    for _ in range(TRIES):
        if question is None:
            break
        if not question.checked:
            store.settle(question.id, await examine(question, engines))
        if (ready := store.get(question.id)) is not None:
            return {"question": _view(ready)}
        question = store.another(question.safe, used)
        if question is not None:
            used.add(question.id)
    return {"question": None}


@router.post("/{qid}/answer")
async def answer(qid: str, body: AnswerIn, request: Request) -> dict:
    """The student's answer, which sets whether the question comes back. Returns whether it was right, and the truth."""
    store = _store(request)
    question = store.get(qid)
    if question is None:
        raise HTTPException(404, "This move isn't on your list any more")
    if not question.checked:
        raise HTTPException(400, "This move hasn't been checked yet")
    right = question.safe == body.safe
    store.answer(qid, right)
    return {"right": right, **_truth(request, question)}


@router.post("/done")
async def done(body: DoneIn, request: Request) -> dict:
    """Keep a finished round (once). Returns the tally, with the moves that were answered wrong."""
    store = _store(request)
    answers = {a.id: a.safe for a in body.answers}
    tally = store.finish(answers, body.seconds)
    if tally is None:
        raise HTTPException(404, "None of these moves are on your list any more")
    activity(request).add("safe", seconds=body.seconds, right=tally.right, of=tally.of)
    wrong = [q for qid, said in answers.items() if (q := store.get(qid)) is not None and q.safe != said]
    return {**asdict(tally), "missed": [{"question": _view(q), "truth": _truth(request, q)} for q in wrong]}
