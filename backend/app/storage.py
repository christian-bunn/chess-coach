"""Reading and writing the student's own files, so that a crash can't lose them and one bad file can't stop the app."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import os
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

log = logging.getLogger(__name__)
T = TypeVar("T")


def iso(t: datetime) -> str:
    """A time as stored everywhere in progress/: ISO, UTC, to the second."""
    return t.astimezone(UTC).isoformat(timespec="seconds")


def set_aside(path: Path, problem: object) -> Path | None:
    """Move a file that can't be used out of the way, as <name>.damaged-<time>, and say so. It's kept, not deleted:
    the next save would otherwise write over whatever could still be recovered from it."""
    target = path.with_name(f"{path.name}.damaged-{datetime.now():%Y%m%d-%H%M%S}")
    try:
        os.replace(path, target)
    except OSError:
        return None
    log.error("%s couldn't be read (%s). It's kept as %s, and the app carries on without it.", path, problem, target.name)
    return target


def read_json(path: Path, default: Any) -> Any:
    """What's in the JSON file at `path`, or `default` if there's no such file. A file that isn't JSON (cut short
    by a power cut, say) is set aside and counts as not there."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as problem:  # not JSON, or not text. (A file that can't be opened just now is left where it is.)
        set_aside(path, problem)
        return default


def opened(path: Path, default: Any, make: Callable[[Any], T]) -> T:
    """`make(what's in the file)`, for a store that's opening its file. If the contents aren't what `make` expects
    (a field missing, the wrong shape), the file is set aside and the store starts from `default`: a page with
    nothing on it is better than an app that won't start."""
    data = read_json(path, default)
    try:
        return make(data)
    except (KeyError, TypeError, ValueError, AttributeError) as problem:
        set_aside(path, problem)
        return make(default)


def fill(cls: type[T], data: dict[str, Any]) -> T:
    """A dataclass from what was stored, leaving out fields this version doesn't have (a newer one wrote them)."""
    known = {f.name for f in dataclasses.fields(cls)}  # type: ignore[arg-type]
    return cls(**{k: v for k, v in data.items() if k in known})


def write_json(path: Path, data: Any) -> None:
    """Write `data` to `path` all at once: the file is either the old one or the new one, never half of it, and
    two writers at the same moment can't trip over each other."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1, ensure_ascii=False)
    handle, tmp = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())  # on the disk before it takes the old file's place
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
