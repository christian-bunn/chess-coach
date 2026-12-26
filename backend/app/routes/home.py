"""Today's plan, the profile, streaks and progress (/api/home/...)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings

router = APIRouter(prefix="/api/home")


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
