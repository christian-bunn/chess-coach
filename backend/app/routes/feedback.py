"""Feedback: a note to whoever looks after this copy of the coach, and the answers that have come back
(/api/feedback). See app/feedback.py."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..feedback import ADDRESS, LONGEST, SCREEN, TRAIL, Feedback, Full

router = APIRouter(prefix="/api/feedback")


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
    state.feedback = Feedback(settings.progress_dir)


class NoteIn(BaseModel):
    text: str = Field(max_length=LONGEST)
    # The pages they'd just been on, the latest last, so that whoever reads the note knows where the trouble was.
    pages: list[Annotated[str, Field(max_length=ADDRESS)]] = Field(default_factory=list, max_length=TRAIL)
    # The screen as their browser reports it ("390x664 of 390x844 laid 664 ..."): what a page that looks wrong is
    # explained by. See ui/screen.ts.
    screen: str = Field("", max_length=SCREEN)


def _view(note: dict) -> dict:
    """A note as its writer sees it: what they wrote and what was said back, not what was sent along with it."""
    return {"id": note["id"], "at": note.get("at"), "text": note.get("text", ""), "answer": note.get("answer")}


@router.get("")
async def notes(request: Request) -> dict:
    """{"notes": [{id, at, text, answer: {at, text} or null}, ...]}, the newest first."""
    return {"notes": [_view(note) for note in reversed(request.app.state.feedback.notes())]}


@router.post("")
async def send(body: NoteIn, request: Request) -> dict:
    try:
        note = request.app.state.feedback.add(
            body.text, pages=body.pages, screen=body.screen, browser=request.headers.get("user-agent", "")
        )
    except ValueError as problem:
        raise HTTPException(400, str(problem))
    except Full:
        raise HTTPException(400, "There's no room for more notes just now.")
    return _view(note)
