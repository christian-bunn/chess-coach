"""Pick the tactics puzzles from the Lichess puzzle database (public domain, https://database.lichess.org/#puzzles).

    zstd -dc lichess_db_puzzle.csv.zst | .venv/bin/python -I tools/build_tactics.py

Six million puzzles come in and about 30,000 go to data/tactics/puzzles.tsv.gz: liked, played a lot, with a settled
rating, spread over the ratings with the weight on 500-1800, and with enough of every theme at every level. The same
download and seed always give the same file.

Two passes. The first streams the whole database and keeps a few hundred good candidates for each theme in each
hundred points of rating. The second fills each hundred: first a quota of every theme, the rarest first, then
whatever else is there. A puzzle only goes in once `check` has played it through: every move legal, and a mate that
is one. The longer mates are looked at by Stockfish, which has to find a mate that fast too (its answers are kept in
.sandbox/, so a second run is quick).

`--check` goes over the finished file instead, and has Stockfish solve a sample of it.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import heapq
import json
import random
import re
import sys
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import chess  # noqa: E402
import chess.engine  # noqa: E402

from app.config import find_stockfish  # noqa: E402
from app.grading import win_percent  # noqa: E402
from app.tactics import DATA, PATTERNS, THEMES  # noqa: E402

OUT = DATA / "puzzles.tsv.gz"
CACHE = ROOT / ".sandbox" / "tactics-mates.json"
SEED = 20261226
GAME = re.compile(r"lichess\.org/(?:game/)?(\w{8})")

# How many puzzles to take from each hundred points of rating.
BANDS = {
    300: 60, 400: 700, 500: 1300, 600: 1700, 700: 2000, 800: 2200, 900: 2400, 1000: 2400, 1100: 2400, 1200: 2300,
    1300: 2200, 1400: 2000, 1500: 1800, 1600: 1600, 1700: 1300, 1800: 1000, 1900: 800, 2000: 650, 2100: 500, 2200: 400,
    2300: 300, 2400: 250, 2500: 180, 2600: 130, 2700: 100,
}
# How good a puzzle is, best first: (most rating deviation, least popularity, fewest plays). The easiest puzzles and
# the rarest themes have few in the first group, so the others are there to top them up.
TIERS = ((85, 92, 1000), (90, 88, 500), (95, 82, 200), (110, 75, 60))
KEEP = 260  # candidates kept for each theme in each hundred
QUOTA = {"core": 45, "other": 24, "pattern": 18}
MOST_MATE_IN_1 = 0.4  # of a hundred; left alone, the easiest puzzles would be nearly all of these
MOST_MOVES = 5  # that the student has to find


@dataclass(frozen=True)
class Row:
    id: str
    fen: str  # before the opponent's move
    moves: tuple[str, ...]
    rating: int
    themes: tuple[str, ...]
    game: str
    tier: int

    @property
    def band(self) -> int:
        return self.rating // 100 * 100

    @property
    def answers(self) -> int:
        return len(self.moves) // 2


def fits_picture(tag: str, board: chess.Board) -> bool:
    """Whether a checkmate on the board looks the way themes.json says the pattern does. The database's own tags are a
    little looser, and what the app tells the student about a pattern has to be true of every puzzle in it."""
    if not board.is_checkmate():
        return False
    mated = board.turn
    king = board.king(mated)
    checkers = {board.piece_type_at(s): s for s in board.checkers()}
    open_board = board.copy(stack=False)
    open_board.remove_piece_at(king)  # a rook covers the square behind the king too
    around = chess.SquareSet(chess.BB_KING_ATTACKS[king])
    blocked = [s for s in around if board.color_at(s) == mated]
    covers = {
        (open_board.piece_type_at(by), by, s)
        for s in around if s not in blocked for by in open_board.attackers(not mated, s)
    }
    covering = {piece for piece, by, _ in covers if by not in checkers.values()}
    file, rank = chess.square_file(king), chess.square_rank(king)

    def beside(piece: int) -> str | None:
        """How the checking piece touches the king: "straight", "diagonal", or None if it isn't next to it."""
        s = checkers.get(piece)
        if s is None or chess.square_distance(s, king) != 1:
            return None
        return "straight" if chess.square_file(s) == file or chess.square_rank(s) == rank else "diagonal"

    def guards(piece: int) -> set[int]:
        """What protects the checking piece."""
        return {board.piece_type_at(s) for s in board.attackers(not mated, checkers[piece])}

    def far_side(piece: int) -> list[int]:
        """The squares next to the king that a queen beside it can't cover."""
        queen = chess.SquareSet(chess.BB_SQUARES[checkers[piece]])
        reach = open_board.attacks(checkers[piece])
        return [s for s in around if s not in queen and s not in reach and s not in _behind(checkers[piece], king)]

    match tag:
        case "backRankMate":
            along = any(chess.square_rank(s) == rank for p, s in checkers.items() if p in (chess.ROOK, chess.QUEEN))
            return along and rank == (0 if mated == chess.WHITE else 7) and bool(blocked)
        case "smotheredMate":
            return chess.KNIGHT in checkers and len(blocked) == len(around)
        case "operaMate":
            return beside(chess.ROOK) == "straight" and chess.BISHOP in guards(chess.ROOK)
        case "pillsburysMate":
            return chess.ROOK in checkers and any(piece == chess.BISHOP for piece, _, _ in covers)
        case "morphysMate":
            return chess.BISHOP in checkers and chess.ROOK in covering
        case "anastasiaMate":
            return (file in (0, 7) or rank in (0, 7)) and chess.KNIGHT in covering and bool(blocked) and (
                chess.ROOK in checkers or chess.QUEEN in checkers)
        case "arabianMate":
            return (file in (0, 7) and rank in (0, 7) and beside(chess.ROOK) == "straight"
                    and chess.KNIGHT in guards(chess.ROOK) and chess.KNIGHT in covering)
        case "hookMate":
            if beside(chess.ROOK) != "straight":
                return False
            knights = [s for s in board.attackers(not mated, checkers[chess.ROOK]) if board.piece_type_at(s) == chess.KNIGHT]
            return any(board.piece_type_at(p) == chess.PAWN for s in knights for p in board.attackers(not mated, s))
        case "vukovicMate":
            return beside(chess.ROOK) == "straight" and bool(guards(chess.ROOK)) and chess.KNIGHT in covering
        case "cornerMate":
            return chess.KNIGHT in checkers and bool({chess.ROOK, chess.QUEEN} & covering)
        case "epauletteMate":
            s = next((s for p, s in checkers.items() if p in (chess.ROOK, chess.QUEEN)), None)
            if s is None or not (chess.square_file(s) == file or chess.square_rank(s) == rank):
                return False
            pads = (-8, 8) if chess.square_rank(s) == rank else (-1, 1)
            return all(king + step in blocked for step in pads)
        case "dovetailMate" | "swallowstailMate":
            wanted = "diagonal" if tag == "dovetailMate" else "straight"
            return beside(chess.QUEEN) == wanted and bool(guards(chess.QUEEN)) and all(
                s in blocked for s in far_side(chess.QUEEN))
        case "bodenMate" | "doubleBishopMate":
            if chess.BISHOP not in checkers:
                return False
            check = _slope(checkers[chess.BISHOP], king)
            slopes = {_slope(by, s) for piece, by, s in covers if piece == chess.BISHOP and by != checkers[chess.BISHOP]}
            return (check in slopes) if tag == "doubleBishopMate" else any(slope != check for slope in slopes)
        case "balestraMate":
            return chess.BISHOP in checkers and chess.QUEEN in covering
        case "blindSwineMate":
            return beside(chess.ROOK) == "straight" and chess.ROOK in guards(chess.ROOK)
        case "killBoxMate":
            return (chess.ROOK in checkers and chess.QUEEN in covering) or (chess.QUEEN in checkers and chess.ROOK in covering)
        case "triangleMate":
            return beside(chess.QUEEN) == "diagonal" and chess.ROOK in guards(chess.QUEEN) and chess.ROOK in covering
    raise ValueError(f"No picture for {tag!r}")


def _slope(a: chess.Square, b: chess.Square) -> bool:
    """Which way a diagonal runs: up to the right, or up to the left."""
    return (chess.square_file(a) - chess.square_file(b)) * (chess.square_rank(a) - chess.square_rank(b)) > 0


def _behind(a: chess.Square, king: chess.Square) -> set[chess.Square]:
    """The square on the other side of the king from `a`, next to it."""
    file, rank = 2 * chess.square_file(king) - chess.square_file(a), 2 * chess.square_rank(king) - chess.square_rank(a)
    return {chess.square(file, rank)} if 0 <= file < 8 and 0 <= rank < 8 else set()


def tier_of(deviation: int, popularity: int, plays: int) -> int | None:
    return next((i for i, (d, p, n) in enumerate(TIERS) if deviation <= d and popularity >= p and plays >= n), None)


def read(lines: Iterable[str]) -> Iterator[Row]:
    """The database's rows that are good enough to consider."""
    rows = csv.reader(lines)
    column = {name: i for i, name in enumerate(next(rows))}
    pid, fen, moves, rating, deviation, popularity, plays, themes, game = (
        column[name] for name in
        ("PuzzleId", "FEN", "Moves", "Rating", "RatingDeviation", "Popularity", "NbPlays", "Themes", "GameUrl")
    )
    for row in rows:
        tier = tier_of(int(row[deviation]), int(row[popularity]), int(row[plays]))
        if tier is None or int(row[rating]) // 100 * 100 not in BANDS:
            continue
        line = tuple(row[moves].split())
        if len(line) % 2 or len(line) // 2 > MOST_MOVES:
            continue
        source = GAME.search(row[game])  # one puzzle a game is enough
        tags = tuple(t for t in row[themes].split() if t in THEMES)
        if tags:
            yield Row(row[pid], row[fen], line, int(row[rating]), tags, source[1] if source else row[pid], tier)


def luck(seed: int, pid: str) -> int:
    """A puzzle's place in the draw: random, but always the same for the same seed."""
    return zlib.crc32(f"{seed}:{pid}".encode())


def shortlist(rows: Iterable[Row], seed: int) -> dict[tuple[int, str], list[Row]]:
    """The best KEEP candidates for every theme in every hundred, best first."""
    kept: dict[tuple[int, str], list[tuple[int, int, str, Row]]] = {}
    for row in rows:
        place = (-row.tier, -luck(seed, row.id), row.id)
        for theme in (*row.themes, "any"):
            heap = kept.setdefault((row.band, theme), [])
            size = KEEP * 12 if theme == "any" else KEEP
            if len(heap) < size:
                heapq.heappush(heap, (*place, row))
            elif place > heap[0][:3]:
                heapq.heapreplace(heap, (*place, row))
    return {key: [entry[3] for entry in sorted(heap, reverse=True)] for key, heap in kept.items()}


def mates_now(board: chess.Board) -> bool:
    """Whether the side to move has checkmate in one."""
    for move in board.generate_legal_moves():
        # Only a check can be mate, and asking that first is much quicker.
        if board.gives_check(move):
            board.push(move)
            mate = board.is_checkmate()
            board.pop()
            if mate:
                return True
    return False


def forces_mate_in_2(board: chess.Board, first: chess.Move) -> bool:
    """Whether every answer to `first` allows checkmate in one."""
    after = board.copy(stack=False)
    after.push(first)
    replies = list(after.legal_moves)
    for reply in replies:
        after.push(reply)
        mate = mates_now(after)
        after.pop()
        if not mate:
            return False
    return bool(replies)


class Checker:
    """Plays a puzzle through, and drops it if anything about it isn't so."""

    def __init__(self, cache: Path = CACHE):
        self.path = cache
        self.known: dict[str, bool] = json.loads(cache.read_text()) if cache.is_file() else {}
        self.engine: chess.engine.SimpleEngine | None = None
        self.why: Counter[str] = Counter()

    def close(self) -> None:
        if self.engine is not None:
            self.engine.quit()
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.known))

    def _engine_mates(self, pid: str, board: chess.Board, n: int) -> bool:
        if pid not in self.known:
            if self.engine is None:
                self.engine = chess.engine.SimpleEngine.popen_uci(find_stockfish())
                self.engine.configure({"Threads": 1, "Hash": 64})
            limit = chess.engine.Limit(mate=n, nodes=3_000_000, time=5)
            mate = self.engine.analyse(board, limit)["score"].pov(board.turn).mate()
            self.known[pid] = mate is not None and 0 < mate <= n
            if len(self.known) % 200 == 0:
                self.save()  # so a run that's stopped half way isn't wasted
        return self.known[pid]

    def ok(self, row: Row) -> bool:
        reason = self._wrong(row)
        if reason:
            self.why[reason] += 1
        return reason is None

    def _wrong(self, row: Row) -> str | None:
        board = chess.Board(row.fen)
        if not board.is_valid():
            return "not a possible position"
        start = None
        for i, uci in enumerate(row.moves):
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                return "an illegal move"
            board.push(move)
            if i == 0:
                start = board.copy(stack=False)
            if board.is_game_over() and i < len(row.moves) - 1:
                return "over before the end"
        tagged = next((int(t[-1]) for t in row.themes if t.startswith("mateIn")), None)
        is_mate = board.is_checkmate()
        if is_mate != (tagged is not None):
            return "tagged as a mate and isn't, or the other way round"
        if board.is_game_over() and not is_mate:
            return "ends in a draw"
        if tagged is not None:
            if tagged != row.answers:
                return "a mate of another length"
            first = chess.Move.from_uci(row.moves[1])
            # One move that is checkmate needs no more proof than that.
            if (tagged == 2 and not forces_mate_in_2(start, first)) or (
                tagged > 2 and not self._engine_mates(row.id, start, tagged)
            ):
                return "a mate that isn't forced"
        return None


def pick(candidates: dict[tuple[int, str], list[Row]], checker: Checker) -> list[Row]:
    """Fill every hundred: a quota of each theme, the rarest first, then anything."""
    chosen: dict[str, Row] = {}
    games: set[str] = set()
    refused: set[str] = set()

    def take(row: Row) -> Row | None:
        """Choose a puzzle if it's sound, without any pattern its checkmate doesn't show."""
        if row.id in chosen or row.id in refused or row.game in games:
            return None
        if not checker.ok(row):
            refused.add(row.id)
            return None
        end = chess.Board(row.fen)
        for uci in row.moves:
            end.push_uci(uci)
        dropped = {t for t in row.themes if t in PATTERNS and not fits_picture(t, end)}
        checker.why.update(f"(tag only) {t}" for t in dropped)
        row = replace(row, themes=tuple(t for t in row.themes if t not in dropped))
        if not row.themes:
            return None
        chosen[row.id] = row
        games.add(row.game)
        return row

    for band, wanted in BANDS.items():
        print(f"{band}...", file=sys.stderr, flush=True)
        have: Counter[str] = Counter()
        total = 0
        # How much of its quota each theme gets: all of it where a hundred has thousands, less where it has few.
        scale = min(1.0, wanted / 1500)
        rarest_first = sorted(THEMES, key=lambda t: len(candidates.get((band, t), ())))
        for theme in rarest_first:
            quota = max(3, round(QUOTA[THEMES[theme].weight] * scale))
            for row in candidates.get((band, theme), ()):
                if have[theme] >= quota or total >= wanted:
                    break
                if taken := take(row):
                    have.update(taken.themes)
                    total += 1
        for row in candidates.get((band, "any"), ()):
            if total >= wanted:
                break
            if "mateIn1" in row.themes and have["mateIn1"] >= wanted * MOST_MATE_IN_1:
                continue
            if taken := take(row):
                have.update(taken.themes)
                total += 1
    return sorted(chosen.values(), key=lambda r: (r.rating, r.id))


def write(rows: list[Row], path: Path = OUT) -> None:
    lines = ["id\tfen\tmoves\trating\tthemes"]
    lines += [f"{r.id}\t{r.fen}\t{' '.join(r.moves)}\t{r.rating}\t{' '.join(r.themes)}" for r in rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    # No time or name in the header, so the same puzzles are the same bytes.
    path.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode(), 9, mtime=0))


def load_rows(path: Path = OUT) -> list[Row]:
    lines = gzip.decompress(path.read_bytes()).decode().splitlines()[1:]
    return [
        Row(pid, fen, tuple(moves.split()), int(rating), tuple(themes.split()), "", 0)
        for pid, fen, moves, rating, themes in (line.split("\t") for line in lines)
    ]


def report(rows: list[Row]) -> None:
    print(f"{len(rows)} puzzles")
    bands = Counter(r.band for r in rows)
    print("by rating: " + ", ".join(f"{band}: {bands[band]}" for band in sorted(bands)))
    print("by length: " + ", ".join(f"{n}: {c}" for n, c in sorted(Counter(r.answers for r in rows).items())))
    print("by quality: " + ", ".join(f"{t + 1}: {c}" for t, c in sorted(Counter(r.tier for r in rows).items())))
    parts = ((0, 800), (800, 1200), (1200, 1600), (1600, 2000), (2000, 3000))
    print(f"{'theme':20}{'all':>7}" + "".join(f"{f'{low}-{high}':>11}" for low, high in parts))
    for theme in THEMES:
        ratings = [r.rating for r in rows if theme in r.themes]
        print(f"{theme:20}{len(ratings):>7}" + "".join(f"{sum(low <= x < high for x in ratings):>11}" for low, high in parts))


def check(rows: list[Row], sample: int, seed: int) -> bool:
    """Go over the finished file: every puzzle played through, and a sample solved by Stockfish."""
    checker = Checker()
    try:
        bad = [r.id for r in rows if not checker.ok(r)]
    finally:
        checker.close()
    print(f"played through: {len(rows)}, wrong: {len(bad)} {dict(checker.why)} {bad[:10]}")
    unlike = Counter()
    for row in rows:
        end = chess.Board(row.fen)
        for uci in row.moves:
            end.push_uci(uci)
        unlike.update(t for t in row.themes if t in PATTERNS and not fits_picture(t, end))
    print(f"checkmates that don't look like their pattern: {dict(unlike) or 0}")
    engine = chess.engine.SimpleEngine.popen_uci(find_stockfish())
    engine.configure({"Threads": 1, "Hash": 64})
    same = as_good = 0
    worse = []
    try:
        chosen = random.Random(seed).sample([r for r in rows if "mate" not in " ".join(r.themes)], sample)
        for row in chosen:
            board = chess.Board(row.fen)
            board.push_uci(row.moves[0])
            answer = chess.Move.from_uci(row.moves[1])
            best = engine.analyse(board, chess.engine.Limit(depth=16, time=2))
            if best["pv"][0] == answer:
                same += 1
                continue
            told = engine.analyse(board, chess.engine.Limit(depth=16, time=2), root_moves=[answer])
            loss = win_percent(best["score"].pov(board.turn)) - win_percent(told["score"].pov(board.turn))
            if loss < 3:
                as_good += 1
            else:
                worse.append((row.id, round(loss, 1)))
    finally:
        engine.quit()
    print(f"Stockfish (depth 16) on {sample} of the others: {same} the same move, {as_good} as good, {len(worse)} worse {worse}")
    return not bad and not unlike


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--check", action="store_true", help="go over the finished file instead of making it")
    parser.add_argument("--sample", type=int, default=300, help="with --check: how many Stockfish solves")
    args = parser.parse_args()
    if args.check:
        rows = load_rows()
        report(rows)
        sys.exit(0 if check(rows, args.sample, args.seed) else 1)
    candidates = shortlist(read(sys.stdin), args.seed)
    print(f"{len({r.id for rows in candidates.values() for r in rows})} candidates", file=sys.stderr)
    checker = Checker()
    try:
        rows = pick(candidates, checker)
    finally:
        checker.close()
    write(rows)
    print(f"left out: {dict(checker.why)}")
    report(rows)
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
