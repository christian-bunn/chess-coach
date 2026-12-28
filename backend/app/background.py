"""The student's games, and going over the ones that haven't been analysed yet while they do something else.

GameLibrary keeps every game, whether it was played here or imported: one file each in progress/games/, plus two
files made from them that can be thrown away and rebuilt (index.json for the list, reports.json for the insights),
so a thousand games open quickly.

Analyser works through the games with no review yet, with a Stockfish of its own at low priority, and only while the
app's own engine is resting, so a game being played doesn't notice. It finishes a game before saving it: after a
restart it simply starts again on the one it was in the middle of.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import shutil
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from threading import RLock
from typing import Any, Protocol

import chess
import chess.engine

from . import openings
from .coach import describe_opponent_move, describe_user_move, look_back
from .engine import Analysis, Line
from .grading import Eval, MoveGrade, grade_move
from .imports import ImportedGame, _time_control
from .insights import REPORT_VERSION, game_report, outcome_of
from .puzzles import PuzzleStore, puzzle_id
from .storage import iso, opened, read_json, write_json

log = logging.getLogger(__name__)

# What the list shows of a game: everything but the moves themselves, the clocks and the review.
SUMMARY_FIELDS = (
    "id", "source", "url", "played_at", "added", "color", "outcome", "ended", "result", "opponent", "opponent_rating",
    "rating", "time_control", "speed", "mode", "opening", "eco", "status", "accuracy", "opponent_accuracy", "puzzled",
    "set_position", "mistakes_saved", "player",
)
# The ones that came later. A list written before them is still good: they're simply not known for those games.
LATER_FIELDS = ("player",)
_ID = re.compile(r"[0-9a-f]{12}")  # so an id from outside can never be a path
SAME_GAME_SECONDS = 120  # a game sent twice within this is one game


def _alone(method):
    """One at a time: imports and finished games come in from other threads than the analysis."""
    @wraps(method)
    def locked(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return locked


class GameLibrary:
    """Every game the student has finished here or imported. A game is a dict:

    id; source ("app", "chess.com", "lichess" or "pgn"); url; played_at; added; color; outcome ("win", "loss", "draw"
    or None); ended; result (a sentence); opponent; opponent_rating; rating; time_control; speed; mode (how much help
    there was, for games played here: "coached", "graded" or "unassisted"); helped; opening; eco; moves (UCI); clocks;
    status ("waiting" to be analysed, "done", "stopped" by the student, or "failed"); snapshot, the review as the page
    takes it: {plies: [{uci, san, grade}], evals (one more than plies), userColor, result}, or None until there is
    one; accuracy and opponent_accuracy; puzzled, the plies that have been made into puzzles; mistakes_saved, True for a
    game played here whose mistakes were saved as they happened, or have been since (see catch_up); player, the name
    on the student's side in an imported game (None in a game played here, and in games brought in before it was kept).

    A game that began from a position that was set up has it as `fen` in its snapshot, and `set_position` in the list. (So
    an imported one has a snapshot from the start, with no grades in it until it's been analysed.)

    In the list (SUMMARY_FIELDS) `moves` is how many there were, counting both sides'.
    """

    def __init__(self, folder: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.folder = folder
        self.clock = clock
        self._lock = RLock()
        # paused: the student switched the analysis off. puzzles: mistakes from imported games become puzzles.
        # accounts: the names they last imported from, by site.
        self.settings: dict[str, Any] = {"paused": False, "puzzles": True, "accounts": {}}
        self._index: dict[str, dict[str, Any]] = {}
        self._reports: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        on_disk = {path.stem for path in self.folder.glob("*.json") if _ID.fullmatch(path.stem)}
        index = self._read("index.json")
        self.settings |= {k: v for k, v in _part(index, "settings", dict).items()
                          if isinstance(v, type(self.settings.get(k, v)))}
        self._index = {g["id"]: {**dict.fromkeys(LATER_FIELDS), **g} for g in _part(index, "games", list)
                       if isinstance(g, dict) and g.keys() >= set(SUMMARY_FIELDS) - set(LATER_FIELDS)
                       and g["id"] in on_disk}
        self._reports = {k: r for k, r in _part(self._read("reports.json"), "reports", dict).items()
                         if k in on_disk and isinstance(r, dict) and r.get("version") == REPORT_VERSION}
        # Whatever's missing or makes no sense is read from the games themselves (all of it, if those files are gone).
        lost = on_disk - set(self._index)
        lost |= {gid for gid, g in self._index.items() if g["status"] == "done" and gid not in self._reports}
        for gid in lost:
            try:
                game = self._game(gid)
                self._index[gid] = _summary(game)
                if game["status"] == "done":
                    self._reports[gid] = game_report(game)
            except (ValueError, KeyError, TypeError, AttributeError):
                log.warning("Can't read the saved game %s; leaving it out", gid)
                self._index.pop(gid, None)
        if lost:
            self._save_index()
            self._save_reports()

    def _read(self, name: str) -> dict[str, Any]:
        """The index or the reports. A damaged one counts as missing: it gets rebuilt."""
        data = read_json(self.folder / name, {})
        return data if isinstance(data, dict) else {}

    def _game(self, gid: str) -> dict[str, Any] | None:
        """A game from its file, or None if the file is gone or damaged (then it's set aside)."""
        def whole(game: dict[str, Any] | None) -> dict[str, Any] | None:
            if game is not None and not (game["id"] == gid and game["status"] and isinstance(game["moves"], list)):
                raise ValueError("That isn't a saved game")
            return game
        return opened(self._path(gid), None, whole)

    def _path(self, gid: str) -> Path:
        if not _ID.fullmatch(gid):
            raise KeyError(gid)
        return self.folder / f"{gid}.json"

    def _save_index(self) -> None:
        write_json(
            self.folder / "index.json",
            {"version": 1, "settings": self.settings, "games": list(self._index.values())},
        )

    def _save_reports(self) -> None:
        write_json(self.folder / "reports.json", {"version": 1, "reports": self._reports})

    def _save(self, game: dict[str, Any]) -> None:
        write_json(self._path(game["id"]), game)
        self._index[game["id"]] = _summary(game)

    @_alone
    def set(self, **settings: Any) -> None:
        """Change some of the settings (see __init__)."""
        self.settings |= settings
        self._save_index()

    # ---- putting games in

    @_alone
    def ids(self) -> frozenset[str]:
        """Every game's id, to tell an import what's here already."""
        return frozenset(self._index)

    @_alone
    def add(self, games: Iterable[ImportedGame]) -> int:
        """Add imported games, waiting to be analysed. Returns how many were new."""
        new = [g for g in games if g.id not in self._index]
        for g in new:
            game = {**_blank(self.clock()), **asdict(g)}
            if fen := game.pop("fen"):
                game["snapshot"] = _ungraded(g, fen)
            self._save(game)
        if new:
            self._save_index()
        return len(new)

    @_alone
    def add_played(
        self, snapshot: dict[str, Any], *, opponent: str | None, opponent_rating: int | None, mode: str | None,
        seconds: float | None = None, time_control: str | None = None, clocks: list[float | None] | None = None,
    ) -> str:
        """Keep a game played here, from the page's review of it (ReviewSnapshot). Returns its id. `time_control` and
        `clocks` are as in ImportedGame.

        If some of the moves played were never graded, it waits for the background analysis like an imported game. The
        same game sent twice in a row is only kept once.
        """
        now = self.clock()
        moves = [p["uci"] for p in snapshot["plies"]]
        for g in self.list()[:3]:
            recent = (now - datetime.fromisoformat(g["added"])).total_seconds() < SAME_GAME_SECONDS
            if g["source"] != "app" or not recent or (kept := self.get(g["id"])) is None:
                continue
            if kept["moves"] == moves and _set_up(kept) == (snapshot.get("fen") or None):
                return g["id"]
        gid = secrets.token_hex(6)
        self._keep_played(
            gid, iso(now), snapshot, opponent, opponent_rating, mode, seconds, time_control, clocks, mistakes_saved=True
        )
        self._save_index()
        self._save_reports()
        return gid

    def _keep_played(
        self, gid: str, at: str, snapshot: dict[str, Any], opponent: str | None, opponent_rating: int | None,
        mode: str | None, seconds: float | None = None, time_control: str | None = None,
        clocks: list[float | None] | None = None, mistakes_saved: bool | None = None,
    ) -> None:
        moves, fen = [p["uci"] for p in snapshot["plies"]], snapshot.get("fen")
        board = chess.Board(fen) if fen else chess.Board()
        for uci in moves:
            board.push_uci(uci)
        named = None if fen else openings.opening(board)
        control, speed = _time_control(time_control)
        # Clocks that don't go with the moves would say the wrong thing about them.
        timed = control and clocks and len(clocks) == len(moves) and any(c is not None for c in clocks)
        game = {
            **_blank(self.clock()), "id": gid, "source": "app", "played_at": at, "added": at,
            "color": snapshot["userColor"], "outcome": outcome_of(snapshot.get("result")),
            "result": snapshot.get("result"), "opponent": opponent or "the computer", "opponent_rating": opponent_rating,
            "mode": mode,
            # Hints and take-backs change what the numbers mean, so these don't count towards averages.
            "helped": mode == "coached",
            "opening": named.name if named else None, "eco": named.eco if named else None, "moves": moves,
            "snapshot": snapshot, "seconds": seconds, "time_control": control, "speed": speed,
            "clocks": clocks if timed else None, "mistakes_saved": mistakes_saved,
        }
        graded = [bool(p.get("grade")) for p in snapshot["plies"]]
        try:
            # A game played on from a set position starts with moves nobody graded, and that's fine. A gap isn't.
            if True not in graded or not all(graded[graded.index(True):]):
                raise ValueError("Not every move is graded")
            report = game_report(game)
        except (KeyError, TypeError, ValueError):
            game["status"] = "waiting"
        else:
            game |= {"status": "done", "accuracy": report["accuracy"], "opponent_accuracy": report["opponent_accuracy"]}
            self._reports[gid] = report
        self._save(game)

    @_alone
    def adopt(self, old: Path) -> int:
        """Take in the games saved from the review before there was a library (progress/games.json). The file is kept,
        under another name, so nothing is lost. Returns how many there were. Any that can't be read are passed over."""
        if not old.is_file():
            return 0
        taken = 0
        for n, g in enumerate(opened(old, {}, lambda data: list(data.get("games", [])))):
            try:
                if g["id"] in self._index:
                    continue
                self._path(g["id"]), datetime.fromisoformat(g["saved"])  # raise if they aren't an id and a time
                against = re.fullmatch(r"(.*) \(~(\d+)\)", g.get("opponent") or "")  # "Casual (~1400)"
                self._keep_played(
                    g["id"], g["saved"], g["snapshot"], against[1] if against else g.get("opponent"),
                    int(against[2]) if against else None, g.get("assistance"),
                )
                taken += 1
            except (KeyError, TypeError, ValueError, AttributeError):
                log.warning("Can't take in saved game number %d; it's still in the old file", n + 1)
        self._save_index()
        self._save_reports()
        if old.is_file():  # it isn't if it was damaged: then it's been set aside
            old.rename(old.with_name("games-before-library.json"))
        return taken

    # ---- getting them out

    @_alone
    def list(self) -> list[dict[str, Any]]:
        """Every game's summary (SUMMARY_FIELDS), the latest played first."""
        return sorted(self._index.values(), key=lambda g: (g["played_at"] or "", g["added"]), reverse=True)

    def summary(self, gid: str) -> dict[str, Any] | None:
        return self._index.get(gid)

    @_alone
    def get(self, gid: str) -> dict[str, Any] | None:
        """A game in full, or None if it isn't here or its file can't be read."""
        return self._game(gid) if gid in self._index else None

    def report(self, gid: str) -> dict[str, Any] | None:
        """insights.game_report for an analysed game."""
        return self._reports.get(gid)

    @_alone
    def reports(self) -> list[dict[str, Any]]:
        """The reports of every analysed game, for the functions in insights.py."""
        return list(self._reports.values())

    def status(self, gid: str) -> str | None:
        return self._index[gid]["status"] if gid in self._index else None

    def with_status(self, status: str) -> list[str]:
        """The ids of the games with that status, the latest played first."""
        return [g["id"] for g in self.list() if g["status"] == status]

    # ---- changing them

    @_alone
    def finish(self, gid: str, snapshot: dict[str, Any], report: dict[str, Any]) -> None:
        """Keep a game's review and the report on it."""
        game = self.get(gid)
        if game is None:  # removed meanwhile
            return
        self._save({**game, "status": "done", "snapshot": snapshot, "accuracy": report["accuracy"],
                    "opponent_accuracy": report["opponent_accuracy"]})
        self._reports[gid] = report
        self._save_index()
        self._save_reports()

    @_alone
    def keep_given(self, gid: str, grades: list[dict[str, Any]]) -> int:
        """Keep the grades of the moves that were on the board when a game began (one played on from the end of an
        opening line, say), which its review works out the first time it's opened. Each goes beside its move as
        `given`, apart from `grade`: they're there to be shown, and nothing that counts the game's moves (its
        accuracy, its mistakes) counts them. They're taken in order from the first move, as far as they match the
        moves and those have no grade of their own. Returns how many were kept; KeyError if the game isn't here."""
        game = self.get(gid)
        if game is None or not game.get("snapshot"):
            raise KeyError(gid)
        kept = 0
        for ply, grade in zip(game["snapshot"]["plies"], grades):
            if ply.get("grade") or grade.get("uci") != ply["uci"]:
                break
            ply["given"] = grade
            kept += 1
        if kept:
            self._save(game)
        return kept

    @_alone
    def set_status(self, gids: Iterable[str], status: str) -> int:
        """Change what's to happen with games that aren't analysed yet. Returns how many changed. One whose file is
        gone or damaged leaves the list, so that it isn't tried for ever and can be imported again."""
        changed = lost = 0
        for gid in gids:
            if gid in self._index and self._index[gid]["status"] not in ("done", status):
                if (game := self.get(gid)) is None:
                    del self._index[gid]
                    lost += 1
                else:
                    self._save({**game, "status": status})
                    changed += 1
        if changed or lost:
            self._save_index()
        return changed

    @_alone
    def mark_puzzled(self, gid: str, plies: Iterable[int], all_saved: bool = False) -> None:
        """Note which of a game's moves have been made into puzzles, so they aren't again. `all_saved`: there's nothing
        more to save from this one."""
        game = self.get(gid)
        if game is not None:
            saved = all_saved or game.get("mistakes_saved")
            self._save({**game, "puzzled": sorted({*game["puzzled"], *plies}), "mistakes_saved": saved})
            self._save_index()

    @_alone
    def remove(self, gid: str) -> bool:
        if self._index.pop(gid, None) is None:
            return False
        self._path(gid).unlink(missing_ok=True)
        self._save_index()
        if self._reports.pop(gid, None) is not None:
            self._save_reports()
        return True


def _blank(now: datetime) -> dict[str, Any]:
    """A game with nothing known about it yet."""
    return {**dict.fromkeys(SUMMARY_FIELDS), "added": iso(now), "status": "waiting", "moves": [], "clocks": None,
            "helped": False, "snapshot": None, "puzzled": []}


def _part(data: dict[str, Any], key: str, kind: type) -> Any:
    """data[key], or an empty one if that isn't there or isn't a `kind`."""
    return data[key] if isinstance(data.get(key), kind) else kind()


def _ungraded(game: ImportedGame, fen: str) -> dict[str, Any]:
    """The snapshot of a game from `fen` that nobody has gone over yet, as the page sends one."""
    board, plies = chess.Board(fen), []
    for uci in game.moves:
        plies.append({"uci": uci, "san": board.san_and_push(chess.Move.from_uci(uci)), "grade": None})
    return {"plies": plies, "evals": [None] * (len(plies) + 1), "userColor": game.color, "result": game.result, "fen": fen}


def _set_up(game: dict[str, Any]) -> str | None:
    """The position a game began from (FEN), or None for the normal one."""
    return (game.get("snapshot") or {}).get("fen") or None


def _summary(game: dict[str, Any]) -> dict[str, Any]:
    return {**{k: game.get(k) for k in SUMMARY_FIELDS}, "moves": len(game["moves"]),
            "set_position": _set_up(game) is not None}


# --------------------------------------------------------------------------------------- the review


class Engine(Protocol):
    async def analyse(self, board: chess.Board) -> Analysis: ...
    async def close(self) -> None: ...


@dataclass(frozen=True)
class Depth:
    """How hard to look at each position: lighter than live play, which goes to depth 18."""

    depth: int = 14
    time: float = 1.5  # seconds at most
    lines: int = 2  # two are needed to tell a "great" move (the only good one) from the best of several


class LowPriorityStockfish:
    """A Stockfish that gives way to everything else the computer is doing."""

    def __init__(self, protocol: chess.engine.UciProtocol, depth: Depth):
        self._protocol = protocol
        self._depth = depth

    @classmethod
    async def start(cls, path: str, depth: Depth = Depth(), threads: int = 1, hash_mb: int = 64) -> LowPriorityStockfish:
        nice = shutil.which("nice")
        command = [nice, "-n", "15", path] if nice else [path]
        # In a session of its own, so Ctrl-C in the server's terminal doesn't kill it halfway through a game. (It quits
        # by itself if the server goes away.)
        _, protocol = await chess.engine.popen_uci(command, start_new_session=True)
        await protocol.configure({"Threads": max(1, min(2, threads)), "Hash": hash_mb})
        return cls(protocol, depth)

    async def analyse(self, board: chess.Board) -> Analysis:
        if board.is_checkmate():
            return Analysis(board.turn, chess.engine.Mate(0), ())
        if board.is_game_over():
            return Analysis(board.turn, chess.engine.Cp(0), ())
        limit = chess.engine.Limit(depth=self._depth.depth, time=self._depth.time)
        infos = await self._protocol.analyse(board, limit, multipv=self._depth.lines)
        lines = tuple(Line(i["score"].pov(board.turn), tuple(i["pv"])) for i in infos if i.get("pv") and "score" in i)
        if not lines:
            raise chess.engine.EngineError(f"No analysis for {board.fen()}")
        return Analysis(board.turn, lines[0].score, lines)

    async def close(self) -> None:
        try:
            await asyncio.wait_for(self._protocol.quit(), 5)
        except (chess.engine.EngineError, TimeoutError):
            pass


_GRADE_FIELDS = frozenset(f.name for f in fields(MoveGrade))


def looked_back_on(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
    """A game's review with what the coach says of each move looking back (coach.look_back), put into words again
    from the grades as they were kept: games reviewed before there was such a thing have it too, and every game
    has it in today's words. Nothing is asked of the engine, and nothing kept is changed. A move it can't be worked
    out for is left as it was."""
    if not snapshot or not snapshot.get("plies"):
        return snapshot
    try:
        board = chess.Board(snapshot["fen"]) if snapshot.get("fen") else chess.Board()
    except ValueError:
        return snapshot
    plies = []
    for ply in snapshot["plies"]:
        said = dict(ply)
        # `given`: the grade of a move that was on the board when the game began (keep_given).
        for key in ("grade", "given"):
            kept = ply.get(key)
            if not kept:
                continue
            try:
                grade = MoveGrade(**{k: v for k, v in kept.items() if k in _GRADE_FIELDS})
                said[key] = {**kept, "looking_back": look_back(grade, board, grade.color == snapshot.get("userColor"))}
            except (TypeError, ValueError, KeyError, AttributeError):
                pass
        plies.append(said)
        try:
            board.push_uci(ply["uci"])
        except (ValueError, KeyError):
            return snapshot
    return {**snapshot, "plies": plies}


async def review(
    engine: Engine, moves: list[str], color: str, result: str | None, fen: str | None = None,
    before_each: Callable[[int], Any] | None = None,
) -> dict[str, Any]:
    """The review of a whole game, as the page's review takes it (ReviewSnapshot): every move graded the way it is
    in live play, with the coach's comments, and the evaluation of every position.

    `before_each(ply)` is awaited before each position is analysed; raising from it stops the review.
    """
    board = chess.Board(fen) if fen else chess.Board()
    if before_each:
        await before_each(0)
    before = await engine.analyse(board)
    plies, evals = [], [asdict(Eval.from_white_score(before.white_score()))]
    for ply, uci in enumerate(moves, start=1):
        move = chess.Move.from_uci(uci)
        after_board = board.copy()
        after_board.push(move)
        if before_each:
            await before_each(ply)
        after = await engine.analyse(after_board)
        grade = openings.mark_book(grade_move(board, move, before, after), board, move)
        grade.ply = ply  # its place in this game, which from a set position isn't the move number's
        mine = grade.color == color
        grade.message = describe_user_move(grade, board) if mine else describe_opponent_move(grade, board)
        grade.looking_back = look_back(grade, board, mine)
        plies.append({"uci": uci, "san": grade.san, "grade": asdict(grade)})
        evals.append(asdict(grade.eval_after))
        board, before = after_board, after
    return {"plies": plies, "evals": evals, "userColor": color, "result": result, **({"fen": fen} if fen else {})}


# ---------------------------------------------------------------------------- mistakes into puzzles

PUZZLES_PER_GAME = 3
# New puzzles stop coming while this many haven't been tried yet, so importing 200 games doesn't bury the student.
UNTRIED_PUZZLES = 30


def clearest_mistakes(report: dict[str, Any], limit: int = PUZZLES_PER_GAME) -> list[dict[str, Any]]:
    """The mistakes in a report that make the best puzzles, the best first: something definite went wrong (or was
    missed), and it mattered. Chances the student missed come before slips, because there's something to find."""
    def worth(m: dict[str, Any]) -> float:
        return m["cost"] + (15 if m["kind"] in ("missed_mate", "missed_tactic", "free_piece", "threat") else 0)

    clear = [m for m in report["mistakes"] if m["kind"] != "quiet" and (m["cost"] >= 10 or m["kind"] == "missed_mate")
             and m["before"] >= 10]  # already lost: nothing there is worth learning by heart
    return sorted(clear, key=worth, reverse=True)[:limit]


def save_puzzles(library: GameLibrary, store: PuzzleStore, untried: int = UNTRIED_PUZZLES) -> int:
    """Turn the clearest mistakes of the latest games into puzzles, while fewer than `untried` are waiting to be
    tried. Returns how many were added. Call it again when some have been done, to bring in the next ones.
    (Mistakes in games played here are saved as they happen.)"""
    room, added = _room(store, untried), 0
    for summary in library.list():
        if added >= room:
            break
        if summary["source"] == "app":
            continue
        report = library.report(summary["id"])
        wanted = [m["ply"] for m in clearest_mistakes(report)] if report else []
        wanted = [ply for ply in wanted if ply not in summary["puzzled"]]
        if not wanted:
            continue
        game, done = library.get(summary["id"]), []
        for ply in wanted:
            if added >= room:
                break
            done.append(ply)
            added += _save_puzzle(store, game, ply)
        library.mark_puzzled(summary["id"], done)
    return added


def catch_up(library: GameLibrary, store: PuzzleStore, untried: int = UNTRIED_PUZZLES) -> int:
    """Puzzles from the games played here from a position that was set up, before mistakes in those were saved as they
    happen. Returns how many were added.

    Each game is only done once, so a puzzle the student has removed since stays away: the game itself says when it's
    done. One that hasn't been analysed, or that there's no room for yet, is left for another time."""
    room, added = _room(store, untried), 0
    for summary in library.list():
        gid = summary["id"]
        if summary["source"] != "app" or not summary["set_position"] or summary["mistakes_saved"]:
            continue
        report = library.report(gid)
        if report is None or (game := library.get(gid)) is None:
            continue
        done, finished = [], True
        for ply in (m["ply"] for m in clearest_mistakes(report) if m["ply"] not in game["puzzled"]):
            if added >= room:
                finished = False
                break
            done.append(ply)
            try:
                added += _save_puzzle(store, game, ply, start_over=False)
            except (KeyError, IndexError, TypeError, ValueError, AssertionError):  # it won't read any better next time
                log.warning("Can't make a puzzle of move %d in game %s; leaving it out", ply, gid)
        if done or finished:
            library.mark_puzzled(gid, done, all_saved=finished)
    return added


def _room(store: PuzzleStore, untried: int) -> int:
    """How many more puzzles there's room for, with at most `untried` waiting to be tried."""
    return untried - sum(p.reviews == 0 for p in store.all())


def _save_puzzle(store: PuzzleStore, game: dict[str, Any], ply: int, start_over: bool = True) -> bool:
    """Save the student's move at `ply` as a puzzle, as mistakes in live games are. False if it's there already.
    Without `start_over`, one that's there is left exactly as it is."""
    moves, grade = game["moves"][: ply - 1], game["snapshot"]["plies"][ply - 1]["grade"]
    if not grade["best_move"]:
        return False
    fen = _set_up(game)
    board = chess.Board(fen) if fen else chess.Board()
    for uci in moves:
        board.push_uci(uci)
    known = store.get(puzzle_id(board.epd()))
    # Making the same mistake again starts a puzzle over, but not when the "again" was before it was saved.
    if known is not None and (not start_over or (game["played_at"] or "") <= known.created):
        return False
    store.add(
        board.epd(), moves=moves, color=grade["color"], played=grade["uci"], played_san=grade["san"],
        best=grade["best_move"], best_san=grade["best_san"], grade=grade["classification"], comment=grade["message"],
        opening=grade["opening"], fen=fen,
    )
    return known is None


# --------------------------------------------------------------------------------------- the queue


class _Dropped(Exception):
    """The game being analysed was taken off the queue, or another one is wanted first."""


class Analyser:
    """Works through the library's waiting games, the latest first, while the app's own engine is resting.

    Its methods must be called from the server's event loop.
    """

    QUIET = 10.0  # seconds since the app's engine was last used, before it's this one's turn
    IDLE_CLOSE = 60.0  # seconds with nothing to do before Stockfish is closed

    def __init__(
        self, library: GameLibrary, start_engine: Callable[[], Any],
        puzzles: Callable[[], PuzzleStore | None] = lambda: None,
        last_used: Callable[[], float | None] = lambda: None, now: Callable[[], float] = time.monotonic,
    ):
        """`start_engine` is an async function that gives an Engine; it's called when there's work to do. `puzzles`
        gives the store for the mistakes it finds. `last_used` says when (by `now`) the app's engine was last used."""
        self.library = library
        self._puzzles = puzzles
        self._start_engine = start_engine
        self._last_used = last_used
        self._now = now
        self._engine: Engine | None = None
        self._task: asyncio.Task | None = None
        self._changed = asyncio.Event()
        self._first: str | None = None  # the game to do next, whatever its date
        self._current: str | None = None
        self._ply = 0
        self._finished = 0  # games done since the queue was last empty
        self._pace: float | None = None  # seconds per position, lately
        self._position_started: float | None = None
        self._problem: str | None = None

    # ---- what the routes call

    def wake(self) -> None:
        """Start on whatever's waiting. Call it when the server starts, and after games are added."""
        self._catch_up()
        self._changed.set()
        if (self._task is None or self._task.done()) and self.library.with_status("waiting"):
            self._task = asyncio.create_task(self._run())

    def pause(self, paused: bool = True) -> None:
        """The student's own switch. It stays as they left it over a restart."""
        self.library.set(paused=paused)
        self.wake()

    def first(self, gid: str) -> None:
        """Do this game next, ahead of the one being worked on (the student is looking at it)."""
        if self.library.status(gid) in ("stopped", "failed"):
            self.library.set_status([gid], "waiting")
        if self.library.status(gid) == "waiting":
            self._first = gid
            self.wake()

    def cancel(self, gids: Iterable[str] | None = None) -> int:
        """Take games (every waiting one, if not given) off the queue, the one being worked on too. They stay in the
        list, not analysed, and can be queued again. Returns how many."""
        stopped = self.library.set_status(self.library.with_status("waiting") if gids is None else gids, "stopped")
        self._changed.set()
        return stopped

    def queue(self, gids: Iterable[str]) -> int:
        """Put games that were stopped, or didn't work, back on the queue. Returns how many."""
        queued = self.library.set_status(gids, "waiting")
        self.wake()
        return queued

    def progress(self) -> dict[str, Any]:
        """{state: "idle"|"working"|"paused"|"aside", waiting, finished, stopped, current: {id, opponent, move, of} or
        None, seconds_left (a guess, or None), problem}. "aside": it's leaving the computer to the app's engine."""
        games = self.library.list()
        waiting = [g for g in games if g["status"] == "waiting"]
        current = self.library.summary(self._current) if self._current else None
        left = None
        if self._pace is not None and waiting:
            positions = sum(g["moves"] for g in waiting) - (self._ply if current else 0)
            left = round(max(0, positions) * self._pace)
        if not waiting:
            state = "idle"
        elif self.library.settings["paused"]:
            state = "paused"
        else:
            state = "aside" if self._busy_for() > 0 else "working"
        return {
            "state": state, "waiting": len(waiting), "finished": self._finished,
            "stopped": sum(g["status"] in ("stopped", "failed") for g in games),
            "current": {"id": self._current, "opponent": current["opponent"], "move": (self._ply + 1) // 2,
                        "of": (current["moves"] + 1) // 2} if current else None,
            "seconds_left": left, "problem": self._problem,
        }

    async def close(self) -> None:
        """Stop work and quit Stockfish. What's waiting is picked up next time."""
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self._close_engine()

    # ---- the work

    def _catch_up(self) -> None:
        """Save the mistakes that older games were never asked for. It costs nothing once that's done."""
        if not self.library.settings["puzzles"] or (store := self._puzzles()) is None:
            return
        try:
            catch_up(self.library, store)
        except Exception:  # the server has to start, and the analysis to go on, whatever's wrong with an old game
            log.exception("Couldn't make puzzles from the older games")

    def _busy_for(self) -> float:
        """Seconds until the app's own engine has been quiet for long enough (0 or less: it has)."""
        used = self._last_used()
        return 0.0 if used is None else used + self.QUIET - self._now()

    async def _close_engine(self) -> None:
        engine, self._engine = self._engine, None
        if engine is not None:
            await engine.close()

    def _next(self) -> str | None:
        first, self._first = self._first, None
        if first is not None and self.library.status(first) == "waiting":
            return first
        return next(iter(self.library.with_status("waiting")), None)

    async def _run(self) -> None:
        self._finished = 0
        while True:
            if (gid := self._next()) is not None:
                await self._analyse(gid)
                continue
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), self.IDLE_CLOSE)
                if self.library.with_status("waiting"):
                    self._finished = 0
            except TimeoutError:
                await self._close_engine()
                if not self.library.with_status("waiting"):  # none came while it was closing
                    return

    async def _analyse(self, gid: str) -> None:
        """Analyse one game and save it. A crashed engine gets one more try."""
        self._current, self._ply = gid, 0
        try:
            game = self.library.get(gid)
            if game is None:
                raise ValueError("Its file is gone or damaged")
            fen = _set_up(game)
            for attempt in (1, 2):
                try:
                    await self._gate(0)  # no need for an engine yet if it isn't its turn
                    if self._engine is None:
                        self._engine = await self._start_engine()
                    snapshot = await review(
                        self._engine, game["moves"], game["color"], game["result"], fen, self._gate
                    )
                    break
                except (chess.engine.EngineError, OSError) as error:
                    log.warning("Stockfish stopped while analysing game %s (try %d): %s", gid, attempt, error)
                    await self._close_engine()
                    if attempt == 2:
                        self._problem = "Stockfish stopped while looking at a game, so that one was skipped."
                        self.library.set_status([gid], "failed")
                        return
            report = await asyncio.to_thread(game_report, {**game, "snapshot": snapshot})
            self.library.finish(gid, snapshot, report)
            self._finished += 1
            self._problem = None
            self._catch_up()  # that may have been one of them
            if self.library.settings["puzzles"] and (store := self._puzzles()) is not None:
                save_puzzles(self.library, store)
        except _Dropped:
            pass
        except Exception:  # one odd game mustn't stop the rest
            log.exception("Couldn't analyse game %s", gid)
            self._problem = "One game couldn't be analysed, so it was skipped."
            self.library.set_status([gid], "failed")
        finally:
            self._current = None

    async def _gate(self, ply: int) -> None:
        """Before each position: wait while paused or while the app's engine is in use, and stop if the game was
        taken off the queue or another is wanted first."""
        if self._position_started is not None and ply > 0:
            took = self._now() - self._position_started
            self._pace = took if self._pace is None else 0.95 * self._pace + 0.05 * took
        self._ply = ply
        while True:
            if self.library.status(self._current) != "waiting" or self._first not in (None, self._current):
                raise _Dropped
            paused, busy = self.library.settings["paused"], self._busy_for()
            if not paused and busy <= 0:
                break
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), None if paused else busy)
            except TimeoutError:
                pass
        self._position_started = self._now()
