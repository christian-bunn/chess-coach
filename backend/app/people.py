"""More than one person on a copy of the coach that's on a server: each has a name, and their own progress.

The coach is for one person: its routes read and write one set of files. On a server copy (app/access.py) each person
who has the passcode also gives a name, and each name gets a folder of its own under progress/people/ and a coach of
its own in front of that folder: the same routes, made the first time that person signs in, with nothing in them
that knows there are others. They share the engine, which takes one question at a time anyway.

A name is all that tells people apart. Anyone with the passcode can open anyone's progress by typing their name:
it's meant for a handful of people who trust each other, not for keeping them out of each other's things.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI

from .storage import iso, read_json, write_json

# Letters and numbers, with spaces, hyphens or underscores between them: 2 to 20 characters.
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,18}[A-Za-z0-9]")
MOST = 12  # people on one copy: each has a coach of their own in memory while the server is up


def person_of(name: str) -> tuple[str, str]:
    """A name as it's shown, and what its folder is called ("Sam Lee" and "sam_lee" are the same person). ValueError
    if it isn't a name the coach takes. The folder's name can only be lower-case letters, digits and hyphens, so no
    name can point anywhere else."""
    shown = " ".join(name.split())
    if not NAME.fullmatch(shown):
        raise ValueError("A name is 2 to 20 letters or numbers.")
    return shown, re.sub(r"[ _-]+", "-", shown.lower())


class Full(Exception):
    """There are as many people on this copy as it takes."""


class People:
    """The people on a server copy, and the coach each of them has."""

    def __init__(self, most: int = MOST):
        self.most = most
        self.root: Path | None = None  # set when the server starts
        self._make: Callable[[Path], FastAPI] | None = None
        self._coaches: dict[str, FastAPI] = {}
        self._open = AsyncExitStack()
        self._opening = asyncio.Lock()

    def start(self, root: Path, make: Callable[[Path], FastAPI]) -> None:
        """`make` builds a coach for the progress in a folder (app/main.py)."""
        self.root, self._make = root, make

    def _file(self, slug: str) -> Path:
        assert self.root is not None, "the server hasn't started"
        return self.root / slug / "person.json"

    def name_of(self, slug: str) -> str | None:
        """What someone is called, or None if nobody by that folder's name is here."""
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug or "") or not self._file(slug).is_file():
            return None
        return read_json(self._file(slug), {}).get("name") or slug

    def count(self) -> int:
        return sum(1 for _ in self.root.glob("*/person.json")) if self.root and self.root.is_dir() else 0

    def add(self, shown: str, slug: str) -> None:
        """Someone new. Full if there's no room for them."""
        if self.name_of(slug) is not None:
            return
        if self.count() >= self.most:
            raise Full
        write_json(self._file(slug), {"name": shown, "since": iso(datetime.now(UTC))})

    async def coach(self, slug: str) -> FastAPI:
        """That person's coach, opened the first time it's wanted and kept open until the server stops."""
        async with self._opening:
            if slug not in self._coaches:
                assert self._make is not None, "the server hasn't started"
                coach = self._make(self._file(slug).parent)
                # Its files are opened, and whatever was waiting when the server last stopped carries on.
                await self._open.enter_async_context(coach.router.lifespan_context(coach))
                self._coaches[slug] = coach
            return self._coaches[slug]

    async def close(self) -> None:
        await self._open.aclose()
        self._coaches.clear()


class ToTheirOwn:
    """Sends a request to the coach of whoever is signed in. (The passcode check has put who that is on the request;
    anything it hasn't marked, such as the page itself or the sign-in, goes on as usual.)"""

    def __init__(self, app, people: People):
        self.app, self.people = app, people

    async def __call__(self, scope, receive, send) -> None:
        person = scope.get("state", {}).get("person") if scope["type"] == "http" else None
        if not person:
            await self.app(scope, receive, send)
            return
        coach = await self.people.coach(person)
        await coach(scope, receive, send)
