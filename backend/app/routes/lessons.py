"""Fundamentals lessons and board-vision drills (/api/lessons/...)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings

router = APIRouter(prefix="/api/lessons")


def setup(state, settings: Settings) -> None:
    """Open this feature's files, once, when the server starts."""
