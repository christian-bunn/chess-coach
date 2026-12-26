"""The bots, and the student's playing rating (/api/bots/...)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings

router = APIRouter(prefix="/api/bots")


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
