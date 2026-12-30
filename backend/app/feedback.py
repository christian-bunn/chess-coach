"""Notes from the people using the coach to whoever looks after it, and the answers they get back (/api/feedback).

It's for a copy on a server (deploy/README.md): the people using it can't change it, so this is where they say what
went wrong or what they'd like. A note is kept with its writer's progress, in feedback.json: what they wrote, when,
which pages of the app they'd just been on, and what kind of phone or computer it was.

Whoever looks after the copy reads the notes on the server, and can write an answer beside one, which its writer then
sees under it:

    python -m app.feedback                          every note, the oldest first
    python -m app.feedback --new                    only the ones with no answer yet
    python -m app.feedback --json                   the same, for a program to read
    python -m app.feedback answer sam 3 "Fixed."    answer Sam's note 3

(deploy/feedback.sh runs that on the server, from your own computer.)

Two files, each with one writer, so neither can write over the other: the coach writes feedback.json, and answers go
in feedback-answers.json. Both are read afresh each time, so an answer shows without the coach being restarted.

What's in a note was typed by someone else. It's kept, shown and read; nothing here does what it says.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT, load_env_file
from .storage import iso, read_json, write_json

LONGEST = 2000  # characters in a note, or in an answer
MOST = 200  # notes one person can leave: far more than anyone will, and not enough to fill a disk
TRAIL = 6  # how many of the pages they'd just been on are kept with a note
ADDRESS = 200  # characters of each of those
SCREEN = 240  # characters of what their browser says about its screen

# Characters that turn the writing round (right-to-left overrides and the like): they can make a line read as
# something it isn't.
_TURNS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def clean(text: str, longest: int = LONGEST) -> str:
    """Writing as it's kept: line breaks and tabs, but no other control characters (they can do things to a terminal
    that shows them), none that turn the writing round, and no more than `longest` characters."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    kept = "".join(
        c for c in text if c in "\n\t" or (unicodedata.category(c) not in ("Cc", "Cs") and c not in _TURNS)
    )
    return kept.strip()[:longest].rstrip()


class Full(Exception):
    """This person has left as many notes as are kept."""


class Feedback:
    """One person's notes, and the answers to them, in their progress folder."""

    def __init__(self, folder: Path, most: int = MOST):
        self.most = most
        self._notes = folder / "feedback.json"
        self._answers = folder / "feedback-answers.json"
        self._adding = threading.Lock()

    def _written(self) -> list[dict[str, Any]]:
        found = read_json(self._notes, {})
        notes = found.get("notes") if isinstance(found, dict) else None
        return [n for n in notes if isinstance(n, dict) and isinstance(n.get("id"), int)] if isinstance(notes, list) else []

    def _answered(self) -> dict[str, Any]:
        found = read_json(self._answers, {})
        answers = found.get("answers") if isinstance(found, dict) else None
        return answers if isinstance(answers, dict) else {}

    def notes(self) -> list[dict[str, Any]]:
        """Every note, the oldest first, each with its "answer" ({"at", "text"}, or None)."""
        answers = self._answered()
        return [{**note, "answer": answers.get(str(note["id"]))} for note in self._written()]

    def add(self, text: str, pages: list[str] | None = None, screen: str = "", browser: str = "") -> dict[str, Any]:
        """Keep a note. ValueError if there's nothing in it; Full if there's no room for another."""
        text = clean(text)
        if not text:
            raise ValueError("Write something first.")
        with self._adding:
            notes = self._written()
            if len(notes) >= self.most:
                raise Full
            note = {
                "id": max((n["id"] for n in notes), default=0) + 1,
                "at": iso(datetime.now(UTC)),
                "text": text,
                "pages": [clean(p, ADDRESS) for p in (pages or [])][-TRAIL:],
                "screen": clean(screen, SCREEN),
                "browser": clean(browser, 300),
            }
            write_json(self._notes, {"notes": [*notes, note]})
        return {**note, "answer": None}

    def answer(self, note_id: int, text: str) -> dict[str, Any]:
        """Write an answer beside a note (a new one takes the old one's place). KeyError if there's no such note;
        ValueError if there's nothing in the answer."""
        text = clean(text)
        if not text:
            raise ValueError("An answer needs something in it.")
        if all(note["id"] != note_id for note in self._written()):
            raise KeyError(note_id)
        answer = {"at": iso(datetime.now(UTC)), "text": text}
        write_json(self._answers, {"answers": {**self._answered(), str(note_id): answer}})
        return answer


# ---- for whoever looks after the copy

NOBODY = "-"  # what the notes of a copy without names go by (your own computer's)


def progress_folder() -> Path:
    """Where this copy keeps progress (as app.config.Settings says, without needing the engine to be there)."""
    load_env_file()
    return Path(os.environ.get("COACH_PROGRESS_DIR") or PROJECT_ROOT / "progress")


def everyones(root: Path) -> dict[str, tuple[str, Feedback]]:
    """Whose notes are on this copy: {what to call them when answering: (their name as they typed it, their notes)}.
    On a server copy that's each person's folder (app/people.py); on a copy without names it's the one set."""
    found: dict[str, tuple[str, Feedback]] = {}
    if (root / "feedback.json").is_file():
        found[NOBODY] = ("(no name)", Feedback(root))
    for folder in sorted((root / "people").glob("*")) if (root / "people").is_dir() else []:
        if folder.is_dir() and (folder / "feedback.json").is_file():
            person = read_json(folder / "person.json", {})
            name = person.get("name") if isinstance(person, dict) else None
            found[folder.name] = (name if isinstance(name, str) and name else folder.name, Feedback(folder))
    return found


def gathered(root: Path, new: bool = False) -> list[dict[str, Any]]:
    """Every note on this copy with who wrote it ("who", "name"), the oldest first. `new`: only the unanswered."""
    notes = [
        {"who": who, "name": name, **note}
        for who, (name, feedback) in everyones(root).items()
        for note in feedback.notes()
        if not (new and note["answer"])
    ]
    return sorted(notes, key=lambda n: (str(n.get("at", "")), n["who"], n["id"]))


def _when(at: object) -> str:
    try:
        return f"{datetime.fromisoformat(str(at)).astimezone(UTC):%-d %b %Y, %H:%M} UTC"
    except ValueError:
        return "some time"


def _indented(text: object, mark: str) -> str:
    return "\n".join(f"{mark}{line}" for line in str(text).splitlines() or [""])


def shown(notes: list[dict[str, Any]], new: bool = False) -> str:
    """The notes as a page of plain writing."""
    if not notes:
        return "No notes that haven't been answered." if new else "Nobody has written a note yet."
    waiting = sum(1 for n in notes if not n["answer"])
    count = f"{len(notes)} note{'' if len(notes) == 1 else 's'}"
    out = [f"{count}, not answered yet." if new else f"{count}, {waiting} not answered yet."]
    for note in notes:
        answer = note["answer"] if isinstance(note["answer"], dict) else None
        state = f"answered {_when(answer.get('at'))}" if answer else "not answered"
        out.append("")
        out.append(f"{note['name']} (answer as: {note['who']} {note['id']}) · {_when(note.get('at'))} · {state}")
        if note.get("pages"):
            out.append(f"  had just been on: {', '.join(str(p) for p in note['pages'])}")
        if note.get("screen") or note.get("browser"):
            out.append(f"  on: {' · '.join(str(x) for x in (note.get('screen'), note.get('browser')) if x)}")
        out.append(_indented(note.get("text", ""), "  | "))
        if answer:
            out.append(_indented(answer.get("text", ""), "  answer: "))
    return "\n".join(out)


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.feedback", description="Read what people have written to you from the coach, and answer."
    )
    parser.add_argument("--new", action="store_true", help="only the notes with no answer yet")
    parser.add_argument("--json", action="store_true", help="as JSON, for a program to read")
    did = parser.add_subparsers(dest="do")
    answer = did.add_parser("answer", help='answer a note: answer <who> <number> "<what to say>"')
    answer.add_argument("who", help=f"whose note, as the list shows it ({NOBODY} on a copy without names)")
    answer.add_argument("number", type=int)
    answer.add_argument("text")
    args = parser.parse_args(argv)
    root = root or progress_folder()

    if args.do == "answer":
        found = everyones(root).get(args.who)
        if found is None:
            print(f"Nobody called {args.who} has written a note here.", file=sys.stderr)
            return 1
        try:
            found[1].answer(args.number, args.text)
        except KeyError:
            print(f"{found[0]} has no note {args.number}.", file=sys.stderr)
            return 1
        except ValueError as problem:
            print(problem, file=sys.stderr)
            return 1
        print(f"Answered. {found[0]} will see it under the note, in Settings, Feedback.")
        return 0

    notes = gathered(root, new=args.new)
    print(json.dumps(notes, indent=1, ensure_ascii=False) if args.json else shown(notes, new=args.new))
    return 0


if __name__ == "__main__":
    sys.exit(main())
