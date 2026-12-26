"""Endgame drills and checkmate patterns (/api/endgames/...)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings

router = APIRouter(prefix="/api/endgames")


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
