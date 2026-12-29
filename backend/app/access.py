"""Who may use the coach when it isn't on the student's own computer.

Left alone, nothing here does anything: the coach listens on this computer only, answers only to its own names, and
asks for no passcode. A copy put on a server for someone else (deploy/README.md) is told two things in its
environment:

    COACH_PASSCODE   what they type once to get in: at least 12 characters, and best made by a machine
    COACH_HOSTS      the server's own name or names, separated by commas (chess.example.com)

With a passcode set, everything but the page itself, the sign-in and the health check answers 401 until the passcode
has been given. Signing in sets a cookie that scripts can't read and that only goes over https; it's signed with a
key made from the passcode, so changing the passcode signs everyone out, and nothing about a session is kept on the
server. Wrong tries are counted, by address and all together, and after a few the sign-in answers 429 for a while.

A server copy can be for a handful of people. Each gives a name with the passcode, the cookie says who they are, and
every request of theirs goes to a coach of their own (app/people.py). A name nobody has used is asked about before
it's taken on, so a slip of the keyboard doesn't start someone afresh.

A server name without a passcode is refused when the coach starts: there is no way to put it on the internet open.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .people import Full, People, person_of

LOCAL = ("127.0.0.1", "localhost", "testserver")
COOKIE = "coach_session"
SHORTEST = 12  # characters in a passcode
SESSION = 90 * 24 * 3600  # seconds a sign-in lasts; it's renewed while the coach is in use
# Wrong tries allowed in WINDOW seconds, from one address and from everywhere, before the sign-in stops answering.
TRIES, TRIES_BY_EVERYONE, WINDOW = 8, 60, 15 * 60
ADDRESSES_KEPT = 5000
WRONG_TAKES = 0.4  # seconds before a wrong try is answered: never quick
# What needs no passcode: whether one is needed, giving it, and the check that the coach is running.
OPEN = frozenset({"/api/access", "/api/signin", "/api/signout", "/api/health"})


class PasscodeIn(BaseModel):
    passcode: str = Field(max_length=200)
    name: str = Field("", max_length=60)  # who they are, on a copy that more than one person uses
    new: bool = False  # they've said yes to starting as someone nobody has been before


@dataclass(frozen=True)
class Session:
    """A sign-in, as its cookie tells it."""

    expires: int  # seconds since 1970
    person: str  # their folder's name; "" where the copy doesn't ask who


@dataclass
class Access:
    passcode: str | None = None
    hosts: tuple[str, ...] = ()  # the server's names, besides this computer's own
    clock: Callable[[], float] = time.time
    _wrong: dict[str, deque[float]] = field(default_factory=dict, repr=False)
    _all_wrong: deque[float] = field(default_factory=deque, repr=False)

    def __post_init__(self) -> None:
        if self.hosts and not self.passcode:
            raise RuntimeError("COACH_HOSTS names a server, so COACH_PASSCODE must be set: the coach is never open to all")
        if self.passcode is not None and len(self.passcode) < SHORTEST:
            raise RuntimeError(f"COACH_PASSCODE has to be at least {SHORTEST} characters")

    @classmethod
    def from_env(cls) -> Access:
        passcode = os.environ.get("COACH_PASSCODE", "").strip() or None
        hosts = tuple(h.strip().lower() for h in os.environ.get("COACH_HOSTS", "").split(",") if h.strip())
        return cls(passcode, hosts)

    @property
    def required(self) -> bool:
        return self.passcode is not None

    @property
    def allowed_hosts(self) -> tuple[str, ...]:
        """The names the coach answers to, and the only pages that may ask it for anything."""
        return (*LOCAL, *self.hosts)

    # ------------------------------------------------------------------------------------------ the cookie

    def _mac(self, expires: int, person: str) -> str:
        key = hashlib.sha256(b"chess-coach session\0" + (self.passcode or "").encode()).digest()
        return hmac.new(key, f"{expires}.{person}".encode(), hashlib.sha256).hexdigest()

    def token(self, person: str = "") -> str:
        """What the cookie holds: when the sign-in ends and whose it is, signed."""
        expires = int(self.clock()) + SESSION
        return f"{expires}.{person}.{self._mac(expires, person)}"

    def session(self, token: str | None) -> Session | None:
        """The sign-in a cookie stands for, or None if it isn't one of ours or has ended already."""
        parts = (token or "").split(".")
        if len(parts) != 3 or not parts[0].isdigit():
            return None
        when, person, mac = int(parts[0]), parts[1], parts[2]
        if not hmac.compare_digest(mac, self._mac(when, person)) or when <= self.clock():
            return None
        return Session(when, person)

    # ------------------------------------------------------------------------------------------ signing in

    def _recent(self, tries: deque[float]) -> int:
        while tries and tries[0] <= self.clock() - WINDOW:
            tries.popleft()
        return len(tries)

    def try_passcode(self, given: str, address: str) -> str:
        """ "ok", "wrong", or "wait" when there have been too many wrong tries lately (the passcode isn't looked at
        then, so a right one doesn't get through either: guessing gains nothing by going on)."""
        mine = self._wrong.setdefault(address, deque())
        if self._recent(mine) >= TRIES or self._recent(self._all_wrong) >= TRIES_BY_EVERYONE:
            return "wait"
        if hmac.compare_digest(given.strip().encode(), (self.passcode or "").encode()):
            self._wrong.pop(address, None)
            return "ok"
        now = self.clock()
        mine.append(now)
        self._all_wrong.append(now)
        if len(self._wrong) > ADDRESSES_KEPT:  # the ones with nothing recent against them go
            for other in [a for a, tries in self._wrong.items() if self._recent(tries) == 0]:
                del self._wrong[other]
        return "wrong"


def install(app: FastAPI, access: Access, people: People | None = None) -> None:
    """Put the passcode in front of the API (if there is one), and add the sign-in. With `people`, a sign-in is
    someone's, and their requests are marked as theirs. Call it before the app's other middleware is added, so that
    the checks on where a request comes from are made first."""

    def set_cookie(response, request: Request, person: str) -> None:
        response.set_cookie(
            COOKIE, access.token(person), max_age=SESSION, path="/", httponly=True, samesite="lax",
            secure=request.url.scheme == "https",  # always, behind the server's https; not on this computer's http
        )

    def signed_in(request: Request) -> Session | None:
        """The sign-in this request comes with, if it's still good: and, where people have names, still someone's."""
        session = access.session(request.cookies.get(COOKIE))
        if session is not None and people is not None and people.name_of(session.person) is None:
            return None
        return session

    @app.middleware("http")
    async def signed_in_only(request: Request, call_next):
        path = request.url.path
        if not access.required or not path.startswith("/api/") or path in OPEN:
            return await call_next(request)
        session = signed_in(request)
        if session is None:
            return JSONResponse({"detail": "Sign in first."}, status_code=401)
        if people is not None:
            request.state.person = session.person  # app/people.py sends it to their own coach
        response = await call_next(request)
        if session.expires - access.clock() < SESSION / 2:  # in use, so it carries on
            set_cookie(response, request, session.person)
        return response

    @app.get("/api/access")
    async def how_to_get_in(request: Request) -> dict:
        """Whether this copy asks for a passcode, whether it asks who you are, and whether this browser has said."""
        session = signed_in(request) if access.required else None
        return {
            "required": access.required,
            "people": access.required and people is not None,
            "signed_in": not access.required or session is not None,
            "name": people.name_of(session.person) if session and people else None,
        }

    @app.post("/api/signin")
    async def sign_in(body: PasscodeIn, request: Request):
        if not access.required:
            return {"signed_in": True}
        found = access.try_passcode(body.passcode, request.client.host if request.client else "")
        if found == "wait":
            return JSONResponse({"detail": "Too many tries. Wait a few minutes and try again."}, status_code=429,
                                headers={"Retry-After": str(WINDOW)})
        if found == "wrong":
            await asyncio.sleep(WRONG_TAKES)
            return JSONResponse({"detail": "That isn't the passcode."}, status_code=401)
        shown, person = None, ""
        if people is not None:  # the passcode is right, so it's safe to say whether a name is known
            try:
                shown, person = person_of(body.name)
            except ValueError as e:
                return JSONResponse({"detail": str(e)}, status_code=422)
            if people.name_of(person) is None:
                if not body.new:
                    return JSONResponse({"detail": f"Nobody called {shown} has used this copy yet.", "unknown": shown},
                                        status_code=404)
                try:
                    await asyncio.to_thread(people.add, shown, person)
                except Full:
                    return JSONResponse({"detail": f"This copy has all the people it takes ({people.most}). "
                                                   "Ask whoever looks after it."}, status_code=403)
            shown = people.name_of(person)
        response = JSONResponse({"signed_in": True, "name": shown})
        set_cookie(response, request, person)
        return response

    @app.post("/api/signout")
    async def sign_out():
        response = JSONResponse({"signed_in": False})
        response.delete_cookie(COOKIE, path="/")
        return response
