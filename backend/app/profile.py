"""What the first-run setup asks: how strong the student is, how much time they have, and what they want most.

It decides how long the daily plan is and what it leans towards (app/today.py), the weekly goal (app/progress.py),
and where the student's ratings start. Every answer has a default, so the app works the same if setup is skipped.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

from .storage import read_json, write_json


@dataclass(frozen=True)
class Level:
    id: str
    name: str
    description: str
    rating: int  # where the student's ratings start


@dataclass(frozen=True)
class Focus:
    id: str
    name: str
    description: str


LEVELS = (
    Level("new", "New to chess", "I'm still learning the rules, or I've only just learned them.", 600),
    Level("some", "Some games played", "I know the rules, but I lose pieces and miss things.", 1000),
    Level("club", "Club player", "I know some openings and spot most simple tactics.", 1400),
)
FOCUSES = (
    Focus("blunders", "Stop blundering", "Keep my pieces safe and see what my opponent is up to."),
    Focus("tactics", "Get sharper at tactics", "Spot forks, pins and checkmates when they're there."),
    Focus("openings", "Know my openings", "Start each game with a plan I understand."),
    Focus("endgames", "Finish games off", "Turn a winning position into a win."),
    Focus("games", "Win more games", "Play a lot, and learn from every game."),
)
MINUTES = (10, 20, 30, 45, 60)  # a day
DAYS = (1, 2, 3, 4, 5, 6, 7)  # a week

ALLOWED: dict[str, tuple] = {
    "level": tuple(level.id for level in LEVELS),
    "minutes": MINUTES,
    "days": DAYS,
    "focus": tuple(focus.id for focus in FOCUSES),
    "finished": (False, True),
}


@dataclass(frozen=True)
class Profile:
    """The defaults are for a student who has played a bit and wants to stop losing pieces."""

    level: str = "some"
    minutes: int = 20  # a day
    days: int = 5  # a week
    focus: str = "blunders"
    finished: bool = False  # whether setup has been done (or skipped), so it isn't shown again

    @property
    def rating(self) -> int:
        """Where a rating starts when there's nothing better to go on."""
        return next(level.rating for level in LEVELS if level.id == self.level)


def _allowed(name: str, value: Any) -> bool:
    # The type matters too: in Python 1 == True, and 20.0 == 20.
    return any(type(value) is type(choice) and value == choice for choice in ALLOWED[name])


def options() -> dict[str, Any]:
    """The choices the setup page offers."""
    return {
        "levels": [asdict(level) for level in LEVELS],
        "minutes": list(MINUTES),
        "days": list(DAYS),
        "focuses": [asdict(focus) for focus in FOCUSES],
    }


class ProfileStore:
    """The profile, kept in progress/profile.json."""

    def __init__(self, path: Path):
        self.path = path
        try:
            data = read_json(path, {})
        except ValueError:
            data = {}  # unreadable: ask again, rather than stop the whole app from starting
        if not isinstance(data, dict):
            data = {}
        # An answer that's no longer one of the choices goes back to its default; the others are kept.
        self.profile = Profile(**{f.name: data[f.name] for f in fields(Profile)
                                  if f.name in data and _allowed(f.name, data[f.name])})

    def update(self, **answers: Any) -> Profile:
        """Change some answers (from setup or the settings page). An answer that isn't a choice is a ValueError,
        and then nothing changes."""
        for name, value in answers.items():
            if name not in ALLOWED:
                raise ValueError(f"The profile has no {name!r}")
            if not _allowed(name, value):
                raise ValueError(f"{value!r} isn't a choice for {name}")
        self.profile = replace(self.profile, **answers)
        write_json(self.path, {"version": 1, **asdict(self.profile)})
        return self.profile

    def finish(self, **answers: Any) -> Profile:
        """Setup is over: with its answers, or with none if it was skipped."""
        return self.update(**{**answers, "finished": True})

    def view(self) -> dict[str, Any]:
        """The profile as the page wants it: the answers, and the starting rating they give."""
        return {**asdict(self.profile), "rating": self.profile.rating}
