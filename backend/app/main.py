"""The chess coach's server: it starts the engine, opens the student's files, and serves the API (app/routes/) and,
once it's been built, the page itself.

It's for one person on one computer. Only this machine can reach it: it listens on 127.0.0.1, and requests that
name any other host, or that come from another website's page, are refused, so nothing elsewhere can get at it
through the browser either.

A copy can be put on a server for someone else (deploy/README.md). That copy is told its own name and a passcode,
and then nothing but the page itself is given out until the passcode has been typed (app/access.py). Without both
of those, it's as above.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import replace
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .access import Access, install as install_access
from .activity import ActivityLog
from .backup import daily as back_up
from .config import PROJECT_ROOT, Settings, load_env_file
from .engine import EngineService
from .openings import load as load_openings
from .people import People, ToTheirOwn
from .routes import FEATURES
from .speech import Speech


@asynccontextmanager
async def progress_open(coach: FastAPI, settings: Settings, engines: EngineService, speech: Speech):
    """One person's files behind a coach's routes, for as long as this is open: `settings` says which folder."""
    # Before anything opens the student's files: a copy of them as they were when the coach was started.
    await asyncio.to_thread(back_up, settings.progress_dir)
    coach.state.engines, coach.state.speech = engines, speech
    coach.state.activity = ActivityLog(settings.progress_dir / "activity.jsonl")
    for feature in FEATURES:
        if hasattr(feature, "setup"):
            await asyncio.to_thread(feature.setup, coach.state, settings)
    try:
        yield
    finally:
        for feature in reversed(FEATURES):
            if hasattr(feature, "shutdown"):
                await feature.shutdown(coach.state)


def coach_for(settings: Settings, engines: EngineService, speech: Speech) -> FastAPI:
    """A coach of someone's own, on a copy that more than one person uses (app/people.py): every feature's routes,
    in front of the progress in `settings.progress_dir`."""
    coach = FastAPI(title="Chess Coach", docs_url=None, redoc_url=None, openapi_url=None,
                    lifespan=lambda coach: progress_open(coach, settings, engines, speech))
    for feature in FEATURES:
        coach.include_router(feature.router)
    return coach


def create_app(access: Access) -> FastAPI:
    """The server. Left alone (no passcode), it's one person's coach on their own computer. With a passcode it's a
    copy on a server: people sign in with a name, and each has a coach of their own behind it."""
    people = People() if access.required else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
        settings = Settings.from_env()
        engines = EngineService(settings)
        await engines.start()
        try:
            await asyncio.to_thread(load_openings)
            speech = Speech(settings.voices_dir)
            speech.start()
            if people is None:
                async with progress_open(app, settings, engines, speech):
                    yield
            else:
                app.state.engines, app.state.speech = engines, speech  # for the check that it's running
                people.start(settings.progress_dir / "people",
                             lambda folder: coach_for(replace(settings, progress_dir=folder), engines, speech))
                try:
                    yield
                finally:
                    await people.close()
        finally:
            await engines.stop()

    # A copy on a server doesn't hand out the list of everything it can be asked.
    app = FastAPI(title="Chess Coach", lifespan=lifespan, **({"docs_url": None, "redoc_url": None, "openapi_url": None}
                                                             if access.required else {}))
    app.state.access = access
    # Added from the inside out. Innermost: someone signed in is sent to their own coach. Before that, whether
    # they're signed in at all; and before that (below), where the request comes from.
    if people is not None:
        app.add_middleware(ToTheirOwn, people=people)
    install_access(app, access, people)

    @app.middleware("http")
    async def only_this_page(request: Request, call_next):
        """Refuse a request that another website's page is making. A browser says where a request comes from
        (Origin) on anything that could change something; the coach's own page is on this computer (or, for a copy
        on a server, at the server's own name), and tools like curl send none."""
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).hostname not in access.allowed_hosts:
            return PlainTextResponse("Only the coach's own page can use it.", status_code=403)
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(access.allowed_hosts))
    if people is None:
        for feature in FEATURES:
            app.include_router(feature.router)
    else:
        # Everything else is asked of someone's own coach. The server itself only says that it's running.
        @app.get("/api/health")
        async def health(request: Request) -> dict[str, str]:
            return {"status": "ok", "engine": request.app.state.engines.name}

    # The built page (npm run build), for running the app without Vite. Last, so the API's addresses come first.
    if PAGE.is_dir():
        app.mount("/", StaticFiles(directory=PAGE, html=True), name="page")
    return app


PAGE = PROJECT_ROOT / "frontend" / "dist"
load_env_file()  # the passcode and the server's name can be in .env too
access = Access.from_env()
app = create_app(access)
