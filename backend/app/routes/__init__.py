"""The API, one module per feature. Each has a `router`, and can have a `setup(state, settings)` that opens its
files when the server starts (run in a thread, so it may block) and an async `shutdown(state)`.

Features don't call each other. What Home and Progress need from one, its module offers as plain functions of `state`:
`signals(state)`, its fields of app.today.Signals, for the daily plan; and, if it keeps a rating,
`rating_history(state)`, [{"at": ISO time, "rating": number}, ...], oldest first."""

from . import (
    analyse, bots, core, courses, endgames, feedback, finish, games, guess, home, lessons, mistakes, openings, safe,
    spot, tactics,
)

FEATURES = (
    core, mistakes, games, openings, courses, tactics, endgames, finish, safe, spot, guess, lessons, bots, analyse,
    home, feedback,
)
