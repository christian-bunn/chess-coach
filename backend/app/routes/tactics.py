"""Tactics: rated puzzles, themes, Survival and Sprint (/api/tactics/...)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings

router = APIRouter(prefix="/api/tactics")


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
