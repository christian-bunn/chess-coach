#!/usr/bin/env python3
"""Grow an opening course from a hand-written seed with Stockfish, and check it.

A seed is a PGN file of chapters (one game each) with the moves a person chose: the student's repertoire moves
and the opponent's replies worth knowing. Each chapter's headers say whose repertoire it is and how far to grow
it: Side (white or black), ExpandTo (the last opponent move number that gets the engine's alternatives too) and
EndAt (the student's last move number). This script copies the seed and grows every line:

- At the student's turn, a move the seed gives is checked against the engine's best, with a warning if it gives
  away more than TOLERANCE win%. With none given, the engine's best move goes in.
- At the opponent's turn, the seed's replies are kept as they are (they decide what belongs in the chapter).
  Past them, up to move ExpandTo, the engine's strong replies (within WIDTH win% of its best, at most EXTRA)
  go in; after that, its best reply only.
- A line ends with the student's move, once the student's move number reaches EndAt, the student is clearly
  winning (WINNING win%), or a position comes round again. Where the engine would shuffle back to an earlier
  position, a move nearly as good (within TOLERANCE) that doesn't is preferred.
- An opponent move that gives away MISTAKE win% or more is marked ? (?? from BLUNDER): those are the traps.
- Every move, both sides', gets a comment saying why it's played (app/explain.py), from the board and the
  engine's threat searches before and after it. That's always its last comment. A written note on the move (from
  the seed's own comments, or the notes file: 'moves :: note' lines) comes before it, wherever that move is
  played from that position. A comment before a chapter's first move is the chapter's introduction.

Usage, from backend/:
    .venv/bin/python tools/grow_course.py data/courses/seeds/ponziani.pgn data/courses/ponziani.pgn

Engine results are kept in a cache file (--cache), so growing the course again after editing the seed only
analyses the positions that are new.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import chess
import chess.engine
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import find_stockfish  # noqa: E402
from app.engine import THREAT_DEPTH, Line  # noqa: E402
from app.explain import why  # noqa: E402
from app.grading import win_percent  # noqa: E402

TOLERANCE = 3.0
WIDTH = 6.0
EXTRA = 2  # at most this many engine alternatives per opponent position
WINNING = 85.0
MISTAKE = 10.0
BLUNDER = 20.0


class Analyser:
    def __init__(self, cache: Path | None, depth: int, seconds: float):
        self.engine = chess.engine.SimpleEngine.popen_uci(find_stockfish())
        self.engine.configure({"Threads": max(1, (os.cpu_count() or 2) - 2), "Hash": 1024})
        self.limit = chess.engine.Limit(depth=depth, time=seconds)
        self.cache_path = cache
        self.cache: dict[str, list] = json.loads(cache.read_text()) if cache and cache.is_file() else {}
        self.runs = 0

    def lines(self, board: chess.Board, multipv: int) -> list[tuple[str, float]]:
        """The engine's best moves (UCI) with the win% each leaves the side to move, best first."""
        key = f"{board.epd()}|{multipv}"
        if key not in self.cache:
            infos = self.engine.analyse(board, self.limit, multipv=multipv)
            self.cache[key] = [
                [info["pv"][0].uci(), round(win_percent(info["score"].pov(board.turn)), 1)]
                for info in infos
                if info.get("pv") and "score" in info
            ]
            self.runs += 1
            if self.runs % 25 == 0:
                self.save()
                print(f"  ...{self.runs} positions analysed", flush=True)
        return [(uci, win) for uci, win in self.cache[key]]

    def win_after(self, board: chess.Board, move: chess.Move) -> float:
        """The win% that `move` leaves the side that plays it."""
        after = board.copy(stack=False)
        after.push(move)
        if after.is_checkmate():
            return 100.0
        if after.is_game_over():
            return 50.0
        return 100 - self.lines(after, 1)[0][1]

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
            info = self.engine.analyse(probe, chess.engine.Limit(depth=THREAT_DEPTH, time=self.limit.time))
            pv, score = info.get("pv") or [], info.get("score")
            if not pv or score is None:
                self.cache[key] = None
            else:
                score = score.pov(probe.turn)
                self.cache[key] = {"pv": [m.uci() for m in pv], "mate": score.mate(), "cp": score.score()}
            self.runs += 1
        found = self.cache[key]
        if found is None:
            return None
        score = chess.engine.Mate(found["mate"]) if found["mate"] is not None else chess.engine.Cp(found["cp"])
        return Line(score, tuple(chess.Move.from_uci(u) for u in found["pv"]))

    def save(self) -> None:
        if self.cache_path:
            self.cache_path.write_text(json.dumps(self.cache))

    def close(self) -> None:
        self.save()
        self.engine.quit()


def path_of(node: chess.pgn.GameNode) -> str:
    return chess.Board().variation_san(node.board().move_stack)


class Grower:
    def __init__(self, analyser: Analyser, student: chess.Color, chapter: str):
        self.a = analyser
        self.student = student
        self.chapter = chapter
        self.warnings: list[str] = []
        self.leaf_wins: list[float] = []

    def warn(self, node: chess.pgn.GameNode, text: str) -> None:
        self.warnings.append(f"{path_of(node)}: {text}")

    def grow(self, node: chess.pgn.GameNode, expand_to: int, end_at: int) -> None:
        board = node.board()
        if board.is_game_over():
            return
        if board.turn == self.student:
            self.student_turn(node, board, expand_to, end_at)
        else:
            self.opponent_turn(node, board, expand_to, end_at)

    def student_turn(self, node: chess.pgn.GameNode, board: chess.Board, expand_to: int, end_at: int) -> None:
        if len(node.variations) > 1:
            self.warn(node, f"{len(node.variations)} student moves given; keeping the first")
            for extra in node.variations[1:]:
                node.remove_variation(extra)
        best_uci, best_win = self.a.lines(board, 1)[0]
        if node.variations:
            move = node.variations[0].move
            mine = best_win if move.uci() == best_uci else self.a.win_after(board, move)
            if best_win - mine > TOLERANCE:
                best_san = board.san(chess.Move.from_uci(best_uci))
                self.warn(node, f"{board.san(move)} gives away {best_win - mine:.1f}% (engine prefers {best_san})")
        else:
            node.add_variation(chess.Move.from_uci(self.fresh_move(board)))
        self.grow(node.variations[0], expand_to, end_at)

    def fresh_move(self, board: chess.Board) -> str:
        """The engine's best move, or one nearly as good that doesn't go back to a position already on the board
        (an engine is happy to shuffle when nothing is better, which is nothing to learn)."""
        candidates = self.a.lines(board, 3)
        best_win = candidates[0][1]
        for uci, win in candidates:
            after = board.copy()
            after.push_uci(uci)
            if best_win - win <= TOLERANCE and not after.is_repetition(2):
                return uci
        return candidates[0][0]

    def opponent_turn(self, node: chess.pgn.GameNode, board: chess.Board, expand_to: int, end_at: int) -> None:
        given = [v.move for v in node.variations]
        last_student_move = board.fullmove_number if self.student == chess.WHITE else board.fullmove_number - 1
        # Where the seed gives the replies, they're the ones that belong in this chapter: alternatives only go in
        # past the seed's moves.
        expand = not given and board.fullmove_number <= expand_to
        lines = self.a.lines(board, 4 if expand else 1)
        best_win = lines[0][1]
        if not given and (last_student_move >= end_at or 100 - best_win >= WINNING or board.is_repetition(2)):
            self.leaf_wins.append(100 - best_win)
            return  # the line ends with the student's move
        if expand:
            new = [uci for uci, win in lines if best_win - win <= WIDTH and chess.Move.from_uci(uci) not in given]
        else:
            new = [] if given else [lines[0][0]]
        for uci in new[:EXTRA]:
            node.add_variation(chess.Move.from_uci(uci))
        for child in node.variations:
            loss = best_win - self.a.win_after(board, child.move)
            child.nags -= {chess.pgn.NAG_MISTAKE, chess.pgn.NAG_BLUNDER}
            if loss >= BLUNDER:
                child.nags.add(chess.pgn.NAG_BLUNDER)
            elif loss >= MISTAKE:
                child.nags.add(chess.pgn.NAG_MISTAKE)
            self.grow(child, expand_to, end_at)


NoteKey = tuple[str, str]  # (the position before the move, as EPD; the move, UCI)


def read_notes(path: Path) -> dict[NoteKey, str]:
    """Written notes, one per line: the moves from the start, then '::', then the note on the last move.
    Blank lines and lines starting with # are skipped."""
    notes: dict[NoteKey, str] = {}
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        text = text.strip()
        if not text or text.startswith("#"):
            continue
        moves, sep, note = text.partition("::")
        if not sep or not note.strip():
            raise SystemExit(f"{path.name}:{number}: expected 'moves :: note'")
        board = chess.Board()
        # Move numbers ("3.", "3...") are optional and skipped.
        sans = [t for t in moves.replace(".", ". ").split() if t.strip(".") and not t.strip(".").isdigit()]
        try:
            for san in sans[:-1]:
                board.push_san(san)
            last = board.parse_san(sans[-1])
        except (ValueError, IndexError) as e:
            raise SystemExit(f"{path.name}:{number}: {e}")
        notes[(board.epd(), last.uci())] = " ".join(note.split())
    return notes


def take_seed_notes(node: chess.pgn.GameNode, notes: dict[NoteKey, str]) -> None:
    """Move the comments on the seed's moves into `notes` (so they go wherever the same move is played), and
    clear them: the explanation step writes every move's comments afresh."""
    board = node.board()
    for child in node.variations:
        if child.comments:
            notes[(board.epd(), child.move.uci())] = " ".join(" ".join(child.comments).split())
            child.comments = []
        take_seed_notes(child, notes)


def explain(analyser: Analyser, node: chess.pgn.GameNode, notes: dict[NoteKey, str], used: set[NoteKey]) -> None:
    """Give each move after `node` its comments: the written note for it, if there is one, then why it's played
    (app/explain.py). The engine's explanation is always the last comment."""
    board = node.board()
    before = analyser.threat(board)
    for child in node.variations:
        after = board.copy()
        after.push(child.move)
        reason = why(board, child.move, before, analyser.threat(after))
        key = (board.epd(), child.move.uci())
        if key in notes:
            used.add(key)
            child.comments = [notes[key], reason]
        else:
            child.comments = [reason]
        explain(analyser, child, notes, used)


def leaves(node: chess.pgn.GameNode) -> int:
    return 1 if not node.variations else sum(leaves(child) for child in node.variations)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("seed", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--depth", type=int, default=20)
    parser.add_argument("--seconds", type=float, default=0.8, help="time cap per position")
    parser.add_argument("--cache", type=Path, default=None, help="JSON file to keep engine results in")
    parser.add_argument("--notes", type=Path, default=None,
                        help="written notes ('moves :: note' lines); by default the seed's .notes.txt, if there is one")
    args = parser.parse_args()

    games = []
    with args.seed.open(encoding="utf-8") as file:
        while (game := chess.pgn.read_game(file)) is not None:
            if game.errors:
                raise SystemExit(f"{game.headers.get('Event')}: {game.errors}")
            games.append(game)
    notes_path = args.notes or args.seed.with_suffix(".notes.txt")
    notes = read_notes(notes_path) if notes_path.is_file() else {}
    for game in games:
        take_seed_notes(game, notes)
    used: set[NoteKey] = set()

    analyser = Analyser(args.cache, args.depth, args.seconds)
    total = 0
    try:
        for game in games:
            chapter = game.headers["Event"]
            student = chess.WHITE if game.headers.get("Side", "white") == "white" else chess.BLACK
            grower = Grower(analyser, student, chapter)
            grower.grow(game, int(game.headers.get("ExpandTo", 0)), int(game.headers["EndAt"]))
            explain(analyser, game, notes, used)
            n = leaves(game)
            total += n
            wins = grower.leaf_wins
            spread = f"student's win% at the ends {min(wins):.0f}-{max(wins):.0f}" if wins else ""
            print(f"{chapter}: {n} lines. {spread}", flush=True)
            for warning in grower.warnings:
                print(f"  ! {warning}", flush=True)
    finally:
        analyser.close()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as file:
        for game in games:
            print(game, file=file, end="\n\n")
    print(f"{total} lines in {len(games)} chapters, {len(used)} written notes -> {args.out}")
    for key in notes.keys() - used:
        print(f"  ! a written note matches no move in the course: {notes[key][:60]}...")


if __name__ == "__main__":
    main()
