"""The API, one module per feature. Each has a `router`, and can have a `setup(state, settings)` that opens its
files when the server starts (run in a thread, so it may block) and an async `shutdown(state)`."""

from . import analyse, bots, core, courses, endgames, games, home, lessons, mistakes, openings, tactics

FEATURES = (core, mistakes, games, openings, courses, tactics, endgames, lessons, bots, analyse, home)
