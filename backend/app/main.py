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
from .routes import FEATURES
from .speech import Speech


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    settings = Settings.from_env()
    # Before anything opens the student's files: a copy of them as they were when the coach was started.
    await asyncio.to_thread(back_up, settings.progress_dir)
    engines = EngineService(settings)
    await engines.start()
    app.state.engines = engines
    app.state.activity = ActivityLog(settings.progress_dir / "activity.jsonl")
    await asyncio.to_thread(load_openings)
    speech = Speech(settings.voices_dir)
    speech.start()
    app.state.speech = speech
    for feature in FEATURES:
        if hasattr(feature, "setup"):
            await asyncio.to_thread(feature.setup, app.state, settings)
    try:
        yield
    finally:
        for feature in reversed(FEATURES):
            if hasattr(feature, "shutdown"):
                await feature.shutdown(app.state)
        await engines.stop()


load_env_file()  # the passcode and the server's name can be in .env too
access = Access.from_env()
# A copy on a server doesn't hand out the list of everything it can be asked.
app = FastAPI(title="Chess Coach", lifespan=lifespan, **({"docs_url": None, "redoc_url": None, "openapi_url": None}
                                                         if access.required else {}))
# First, so that it's asked last: where a request comes from is checked before whether it's signed in.
install_access(app, access)


@app.middleware("http")
async def only_this_page(request: Request, call_next):
    """Refuse a request that another website's page is making. A browser says where a request comes from (Origin)
    on anything that could change something; the coach's own page is on this computer (or, for a copy on a server,
    at the server's own name), and tools like curl send none."""
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).hostname not in access.allowed_hosts:
        return PlainTextResponse("Only the coach's own page can use it.", status_code=403)
    return await call_next(request)


app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(access.allowed_hosts))
for feature in FEATURES:
    app.include_router(feature.router)

# The built page (npm run build), for running the app without Vite. Last, so the API's addresses come first.
PAGE = PROJECT_ROOT / "frontend" / "dist"
if PAGE.is_dir():
    app.mount("/", StaticFiles(directory=PAGE, html=True), name="page")
