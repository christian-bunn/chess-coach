"""Imported games, their analysis in the background, and what they say about the student's play (/api/analyse/...)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings

router = APIRouter(prefix="/api/analyse")


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
