"""The chess coach's server: it starts the engine, opens the student's files, and serves the API (app/routes/) and,
once it's been built, the page itself.

It's for one person on one computer. Only this machine can reach it: it listens on 127.0.0.1, and requests that
name any other host are refused, so a web page elsewhere can't get at it through the browser either.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles

from .activity import ActivityLog
from .config import PROJECT_ROOT, Settings
from .engine import EngineService
from .openings import load as load_openings
from .routes import FEATURES
from .speech import Speech


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    settings = Settings.from_env()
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


app = FastAPI(title="Chess Coach", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
for feature in FEATURES:
    app.include_router(feature.router)

# The built page (npm run build), for running the app without Vite. Last, so the API's addresses come first.
PAGE = PROJECT_ROOT / "frontend" / "dist"
if PAGE.is_dir():
    app.mount("/", StaticFiles(directory=PAGE, html=True), name="page")
