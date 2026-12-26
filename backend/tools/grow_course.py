#!/usr/bin/env python3
"""Make the opening courses from their hand-written seeds, checking every move with Stockfish.

A seed is a PGN file of chapters (one game each) with every line written out in full by a person: the student's
moves are chosen because they fit one plan a beginner can follow, not because the engine likes them best. The
engine's job is to check them, and to explain them. For each course this script:

- checks each of the student's moves against the engine's best, and fails one that gives away more than TOLERANCE
  win%, unless it's listed in accepted.txt with the reason (3.c3 is what the Ponziani is);
- marks an opponent move that gives away MISTAKE win% or more ? (?? from BLUNDER): those are the traps;
- checks where each line ends: under LOW win% for the student needs a reason in accepted.txt too;
- gives every move, both sides', a comment saying why it's played (app/explain.py), from the board and the
  engine's threat searches before and after it. That's always its last comment.
- puts the written words in. A course's words are in its .notes.txt: 'moves :: note' is a note on the last of
  those moves, wherever it's played from that position; 'moves => title | what next' names the line that ends
  there and says what to do from its last position. A comment before a chapter's first move is its introduction.
- checks claims.txt: what the words say about moves that aren't in a course ('take on e5 and you're lost').

The result goes in data/courses/<course>.pgn, and the engine's verdict on each line in seeds/checks.json, so the
tests can tell, without an engine, that every line shipped has been checked.

Usage, from backend/ (all the courses, or just some):
    .venv/bin/python tools/grow_course.py
    .venv/bin/python tools/grow_course.py ponziani london

Engine results are kept in a cache file (--cache), so doing it again after an edit only analyses the positions
that are new.

When a course is rewritten, --replaces OLD.pgn (the course as it was) records in data/courses/moved.json which of
its lines carries on each old one, so the student's progress moves over (app/courses.py).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import chess
import chess.engine
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import find_stockfish  # noqa: E402
from app.courses import CLOSING, DATA, TITLE, line_id, parse, problems, successor, unfinished  # noqa: E402
from app.engine import THREAT_DEPTH, Line  # noqa: E402
from app.explain import why  # noqa: E402
from app.grading import win_percent  # noqa: E402
from app.storage import read_json, write_json  # noqa: E402

SEEDS = DATA / "seeds"
TOLERANCE = 4.0
MISTAKE = 10.0
BLUNDER = 20.0
LOW = 45.0


class Analyser:
    def __init__(self, cache: Path, nodes: int, threads: int):
        self.engine = chess.engine.SimpleEngine.popen_uci(find_stockfish())
        self.engine.configure({"Threads": threads, "Hash": 128})
        # Positions searched, not seconds: the answer doesn't depend on what else the computer is doing.
        self.limit = chess.engine.Limit(nodes=nodes)
        self.cache_path = cache
        self.cache: dict[str, list] = json.loads(cache.read_text()) if cache.is_file() else {}
        self.runs = 0

    def best(self, board: chess.Board) -> tuple[str, float]:
        """The engine's best move (UCI) with the win% it leaves the side to move."""
        key = f"{board.epd()}|1"
        if key not in self.cache:
            [info] = self.engine.analyse(board, self.limit, multipv=1)
            self._remember(key, [[info["pv"][0].uci(), round(win_percent(info["score"].pov(board.turn)), 1)]])
        return tuple(self.cache[key][0])

    def win_after(self, board: chess.Board, move: chess.Move) -> float:
        """The win% that `move` leaves the side that plays it."""
        after = board.copy(stack=False)
        after.push(move)
        if after.is_checkmate():
            return 100.0
        if after.is_game_over():
            return 50.0
        return 100 - self.best(after)[1]

    def threat(self, board: chess.Board) -> Line | None:
        """What the side that just moved would play if it could move again: a null-move search, as
        EngineService.threat does for the coach."""
        if board.is_check() or board.is_game_over():
            return None
        key = f"threat|{board.epd()}"
        if key not in self.cache:
            passed = board.copy(stack=False)
            passed.push(chess.Move.null())
            probe = chess.Board(passed.fen())  # engines don't take a null move in a move list
            info = self.engine.analyse(probe, chess.engine.Limit(depth=THREAT_DEPTH))
            pv, score = info.get("pv") or [], info.get("score")
            if not pv or score is None:
                found = None
            else:
                score = score.pov(probe.turn)
                found = {"pv": [m.uci() for m in pv], "mate": score.mate(), "cp": score.score()}
            self._remember(key, found)
        found = self.cache[key]
        if found is None:
            return None
        score = chess.engine.Mate(found["mate"]) if found["mate"] is not None else chess.engine.Cp(found["cp"])
        return Line(score, tuple(chess.Move.from_uci(u) for u in found["pv"]))

    def _remember(self, key: str, found: object) -> None:
        self.cache[key] = found
        self.runs += 1
        if self.runs % 25 == 0:
            self.save()
            print(f"  ...{self.runs} positions analysed", flush=True)

    def save(self) -> None:
        self.cache_path.write_text(json.dumps(self.cache))

    def close(self) -> None:
        self.save()
        self.engine.quit()


Key = tuple[str, str]  # (the position before the move, as EPD; the move, UCI)


def read_moves(text: str) -> tuple[chess.Board, chess.Move]:
    """The position before the last of some moves ('1.e4 e5 2.Nf3'), and that move. Move numbers are optional."""
    board = chess.Board()
    sans = [t for t in text.replace(".", ". ").split() if not t.rstrip(".").isdigit() and t.strip(".")]
    for san in sans[:-1]:
        board.push_san(san)
    return board, board.parse_san(sans[-1])


def _entries(path: Path) -> Iterator[tuple[str, str]]:
    """The entries of a notes file, with where they are: one a line, skipping blank lines and ones starting #."""
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if text.strip() and not text.strip().startswith("#"):
            yield f"{path.name}:{number}", " ".join(text.split())


@dataclass
class Words:
    """What's written by hand about a course's moves, and which of it has found its place."""

    notes: dict[Key, str] = field(default_factory=dict)
    ends: dict[Key, tuple[str, str]] = field(default_factory=dict)  # a line's last move -> its title, and what next
    used: set[Key] = field(default_factory=set)

    @classmethod
    def read(cls, path: Path) -> Words:
        words = cls()
        for where, text in _entries(path):
            try:
                if "::" in text:
                    moves, note = text.split("::")
                    into, value = words.notes, note.strip()
                else:
                    moves, about = text.split("=>")
                    title, closing = about.split("|")
                    into, value = words.ends, (title.strip(), closing.strip())
                board, move = read_moves(moves)
            except (ValueError, IndexError) as e:
                raise SystemExit(f"{where}: expected 'moves :: note' or 'moves => title | what next' ({e})")
            key = (board.epd(), move.uci())
            if key in into:
                raise SystemExit(f"{where}: a second one for the same move")
            into[key] = value
        return words

    def comments(self, board: chess.Board, move: chess.Move, last: bool) -> list[str]:
        key = (board.epd(), move.uci())
        self.used.add(key)
        found = [self.notes[key]] if key in self.notes else []
        if last and key in self.ends:
            title, closing = self.ends[key]
            found += [f"{TITLE} {title}", f"{CLOSING} {closing}"]
        return found

    def unused(self) -> list[str]:
        return [str(text) for into in (self.notes, self.ends) for key, text in into.items() if key not in self.used]


def read_accepted() -> dict[Key, str]:
    """The student's moves that may cost more than TOLERANCE, or end a line under LOW, with the reason."""
    accepted = {}
    for where, text in _entries(SEEDS / "accepted.txt"):
        moves, _, reason = text.partition("::")
        board, move = read_moves(moves)
        accepted[(board.epd(), move.uci())] = reason.strip()
    return accepted


def check_claims(analyser: Analyser) -> bool:
    """Check seeds/claims.txt: 'moves :: low-high' says White's win% after those moves is in that range."""
    fine = True
    entries = list(_entries(SEEDS / "claims.txt"))
    for where, text in entries:
        moves, _, span = text.partition("::")
        board, move = read_moves(moves)
        low, high = map(float, span.split("-"))
        win = analyser.win_after(board, move)
        win = win if board.turn == chess.WHITE else 100 - win
        if not low <= win <= high:
            print(f"  ! {where}: White has {win:.0f}% after {moves.strip()}, not {span.strip()}")
            fine = False
    print(f"\nclaims: {len(entries)} checked")
    return fine


@dataclass
class Checked:
    """What the engine made of one course."""

    losses: dict[str, float] = field(default_factory=dict)  # the student's moves (as a line) -> win% given away
    accepted: dict[str, float] = field(default_factory=dict)  # the same, for the moves in accepted.txt
    ends: dict[str, float] = field(default_factory=dict)  # each line -> the student's win% at the end
    lines: dict[str, dict] = field(default_factory=dict)  # by line id, for checks.json
    failures: list[str] = field(default_factory=list)


def check(analyser: Analyser, game: chess.pgn.Game, student: chess.Color, words: Words,
          accepted: dict[Key, str], found: Checked) -> None:
    """Check one chapter, marking the opponent's mistakes and writing every move's comments."""

    def visit(node: chess.pgn.GameNode, worst: float) -> None:
        board = node.board()
        if not node.variations:
            return
        best, best_win = analyser.best(board)
        before = analyser.threat(board)
        for child in node.variations:
            move = child.move
            key = (board.epd(), move.uci())
            win = best_win if move.uci() == best else analyser.win_after(board, move)
            loss = max(0.0, round(best_win - win, 1))
            after = child.board()
            here = chess.Board().variation_san(after.move_stack)
            lost = worst
            if board.turn == student:
                (found.accepted if key in accepted else found.losses)[here] = loss
                if loss > TOLERANCE and key not in accepted:
                    better = board.san(chess.Move.from_uci(best))
                    found.failures.append(f"{here}: gives away {loss:.1f}% (engine: {better})")
                lost = worst if key in accepted else max(worst, loss)
            else:
                child.nags -= {chess.pgn.NAG_MISTAKE, chess.pgn.NAG_BLUNDER}
                if loss >= MISTAKE:
                    child.nags.add(chess.pgn.NAG_BLUNDER if loss >= BLUNDER else chess.pgn.NAG_MISTAKE)
            last = not child.variations
            reason = why(board, move, before, analyser.threat(after))
            child.comments = [*words.comments(board, move, last), reason]
            if last:
                # From the position itself, so it doesn't matter whose search it came from.
                end = 100.0 if after.is_checkmate() else round(100 - analyser.best(after)[1], 1)
                found.ends[here] = end
                found.lines[line_id(tuple(m.uci() for m in after.move_stack))] = {"end": end, "worst": lost}
                if end < LOW and key not in accepted:
                    found.failures.append(f"{here}: ends at {end:.0f}% for the student")
            visit(child, lost)

    visit(game, 0.0)


def read_games(path: Path) -> list[chess.pgn.Game]:
    games = []
    with path.open(encoding="utf-8") as file:
        while (game := chess.pgn.read_game(file)) is not None:
            if game.errors:
                raise SystemExit(f"{path.name}: {game.headers.get('Event')}: {game.errors}")
            games.append(game)
    return games


def grow(cid: str, analyser: Analyser, accepted: dict[Key, str]) -> bool:
    """Make one course from its seed, and say how the check went. False if something needs fixing."""
    games = read_games(SEEDS / f"{cid}.pgn")
    words = Words.read(SEEDS / f"{cid}.notes.txt")
    found = Checked()
    for game in games:
        student = chess.WHITE if game.headers.get("Side", "white") == "white" else chess.BLACK
        check(analyser, game, student, words, accepted, found)

    out = DATA / f"{cid}.pgn"
    with out.open("w", encoding="utf-8") as file:
        for game in games:
            print(game, file=file, end="\n\n")
    write_json(SEEDS / "checks.json", {**read_json(SEEDS / "checks.json", {}), cid: found.lines})

    course = parse(out)
    worst = max(found.losses, key=found.losses.get)
    lowest, highest = min(found.ends, key=found.ends.get), max(found.ends, key=found.ends.get)
    lengths = [len(line.moves[0 if course.side == "white" else 1::2]) for line in course.lines]
    print(f"\n{cid}: {len(course.lines)} lines in {len(course.chapters)} chapters, {min(lengths)}-{max(lengths)} moves")
    print(f"  worst student move  {found.losses[worst]:.1f}%  {worst}")
    for path, loss in found.accepted.items():
        print(f"  accepted            {loss:.1f}%  {path}")
    print(f"  line ends           {found.ends[lowest]:.0f}% ({lowest})\n"
          f"                      to {found.ends[highest]:.0f}% ({highest})")
    wrong = found.failures + problems(course) + unfinished(course)
    wrong += [f"written for a move that isn't in the course: {text[:70]}" for text in words.unused()]
    for text in wrong:
        print(f"  ! {text}")
    return not wrong


def replaces(old_path: Path, cid: str) -> None:
    """Record which line of the course now carries on each line of the one it replaces."""
    old, now = parse(old_path), parse(DATA / f"{cid}.pgn")
    entries = []
    for line in old.lines:
        if now.line(line.id):
            continue  # still in the course, under the same id
        new = successor(line.moves, now)
        entries.append({"id": line.id, "moves": " ".join(line.sans), "now": new.id if new else None})
    path = DATA / "moved.json"
    write_json(path, {**read_json(path, {}), cid: entries})
    print(f"{sum(e['now'] is not None for e in entries)} of {len(entries)} old lines carried on -> {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("courses", nargs="*", help="course ids; all of them by default")
    parser.add_argument("--nodes", type=int, default=600_000, help="how much to search in each position")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--cache", type=Path, default=SEEDS / "engine-cache.json",
                        help="JSON file to keep engine results in")
    parser.add_argument("--replaces", type=Path, default=None, metavar="OLD.pgn",
                        help="the course as it was (one course only): record where its lines went")
    args = parser.parse_args()
    if args.replaces and len(args.courses) != 1:
        parser.error("--replaces needs the one course it was")

    accepted = read_accepted()
    analyser = Analyser(args.cache, args.nodes, args.threads)
    try:
        fine = [grow(cid, analyser, accepted) for cid in args.courses or sorted(p.stem for p in SEEDS.glob("*.pgn"))]
        fine.append(check_claims(analyser))
    finally:
        analyser.close()
    if args.replaces:
        replaces(args.replaces, args.courses[0])
    return 0 if all(fine) else 1


if __name__ == "__main__":
    sys.exit(main())
