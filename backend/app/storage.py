"""Reading and writing the student's own files, so a crash can't lose or half-write them."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def iso(t: datetime) -> str:
    """A time as stored everywhere in progress/: ISO, UTC, to the second."""
    return t.astimezone(UTC).isoformat(timespec="seconds")


def read_json(path: Path, default: Any) -> Any:
    """What's in the JSON file at `path`, or `default` if there's no such file."""
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    """Write `data` to `path` all at once: the file is either the old one or the new one, never half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
