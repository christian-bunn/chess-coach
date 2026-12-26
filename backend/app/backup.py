"""Copies of the student's own files, so that one bad day can't lose their progress.

Once a day, when the coach starts, everything in progress/ goes into progress/backups/progress-<date>.zip, and the
oldest copies beyond KEEP are removed. The same zip can be had from Settings, to keep somewhere else: on another
disk, a copy survives this one. To go back to a copy: stop the coach, and unzip it over progress/.
"""

from __future__ import annotations

import io
import logging
import zipfile
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any, BinaryIO

log = logging.getLogger(__name__)

FOLDER = "backups"
PREFIX = "progress-"
KEEP = 14


def _files(progress: Path) -> Iterator[Path]:
    """Everything worth keeping: not the copies themselves, and not a file that's half written."""
    if not progress.is_dir():
        return
    for path in sorted(progress.rglob("*")):
        inside = path.relative_to(progress)
        if path.is_file() and inside.parts[0] != FOLDER and path.suffix != ".tmp":
            yield path


def write_zip(progress: Path, out: Path | BinaryIO) -> int:
    """Zip progress/ into `out`. Returns how many files went in."""
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in _files(progress):
            try:
                archive.write(path, path.relative_to(progress).as_posix())
            except OSError:  # gone or unreadable just now: the rest is still worth having
                continue
            count += 1
    return count


def archive(progress: Path) -> bytes:
    """The student's files as they are this moment, as one zip."""
    out = io.BytesIO()
    write_zip(progress, out)
    return out.getvalue()


def copies(progress: Path) -> list[dict[str, Any]]:
    """The daily copies there are, the newest first."""
    folder = progress / FOLDER
    found = sorted(folder.glob(f"{PREFIX}*.zip"), reverse=True) if folder.is_dir() else []
    return [{"name": path.name, "day": path.stem.removeprefix(PREFIX), "bytes": path.stat().st_size} for path in found]


def daily(progress: Path, today: date | None = None, keep: int = KEEP) -> Path | None:
    """Make today's copy if there isn't one and there's something to copy. Returns it, or None if nothing was made."""
    today = today or date.today()
    folder = progress / FOLDER
    target = folder / f"{PREFIX}{today.isoformat()}.zip"
    if target.exists() or next(_files(progress), None) is None:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".tmp")
    try:
        write_zip(progress, partial)
        partial.replace(target)
    except OSError:
        log.warning("Today's copy of your progress couldn't be made", exc_info=True)
        partial.unlink(missing_ok=True)
        return None
    # Only the copies made here are counted and removed; anything else in the folder is the student's own.
    for old in sorted(folder.glob(f"{PREFIX}*.zip"), reverse=True)[keep:]:
        old.unlink(missing_ok=True)
    return target
