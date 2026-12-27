"""The tactics trainer: real-game puzzles, a rating that moves as they're solved, themes, Survival and Sprint.

The puzzles come from the Lichess puzzle database (public domain), picked and checked by tools/build_tactics.py. Each
is a position before the opponent's move: that move is played for them, then the student finds the rest. `PuzzleSet`
holds them all, sorted by rating, and picks one near a given level. The words about the themes are in
data/tactics/themes.json, and what's said about a single puzzle (`story`) is worked out on its board.

The student has a Glicko-style rating against the puzzles' own: a guess to begin with that moves in big steps, and in
smaller ones as it gets surer. Only the first answer to a rated puzzle seen for the first time moves it. Each theme has
a strength of its own, worked out the same way, from rated and theme puzzles. A puzzle that was missed comes back after
a day, then four, then two weeks. All of it is kept in progress/tactics.json.
"""

from __future__ import annotations

import gzip
import json
import math
import random
from bisect import bisect_left
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

import chess

from .activity import local_day
from .engine import Line
from .facts import PIECE_NAMES
from .grading import EXCELLENT_MAX_LOSS, GOOD_MAX_LOSS, PIECE_VALUES, material_balance, numbered_san, win_percent
from .insights import Motif, exchange_gain, motif
from .puzzles import due_after
from .storage import iso, opened, write_json

DATA = Path(__file__).resolve().parents[1] / "data" / "tactics"


# --- Themes ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Theme:
    tag: str  # the database's name for it: "discoveredAttack"
    name: str  # "Discovered attacks"
    what: str  # one line on what it is
    spot: tuple[str, ...]  # how to notice one
    hint: str  # the idea, as a first hint on a puzzle
    group: str
    weight: str  # how many of them the puzzle set needs: "core", "other" or "pattern"


@dataclass(frozen=True)
class ThemeGroup:
    id: str
    name: str
    about: str
    themes: tuple[Theme, ...]


def _load_themes() -> tuple[ThemeGroup, ...]:
    data = json.loads((DATA / "themes.json").read_text(encoding="utf-8"))
    return tuple(
        ThemeGroup(g["id"], g["name"], g["about"], tuple(
            Theme(**{**t, "spot": tuple(t["spot"])}, group=g["id"]) for t in g["themes"]))
        for g in data["groups"]
    )


GROUPS = _load_themes()
THEMES: dict[str, Theme] = {t.tag: t for g in GROUPS for t in g.themes}
PATTERNS = tuple(t.tag for g in GROUPS if g.id == "patterns" for t in g.themes)
# Tags too broad to be anyone's weak spot, or what a puzzle was "about".
BROAD = frozenset({"opening", "middlegame", "endgame"})
MIX = "mix"  # not a tag: a warm-up with a bit of everything

NUMBERS = {2: "two", 3: "three", 4: "four", 5: "five"}
PROPER = frozenset({"Anastasia's", "Arabian", "Balestra", "Boden's", "Morphy's", "Pillsbury's", "Vuković's"})
# What a puzzle is about, when it has several tags: the first of these it has.
TELLING = (
    *PATTERNS, "mateIn1", "mateIn2", "mateIn3", "mateIn4", "mateIn5",
    "underPromotion", "enPassant", "doubleCheck", "trappedPiece", "skewer", "fork", "discoveredCheck", "discoveredAttack",
    "capturingDefender", "deflection", "attraction", "interference", "intermezzo", "clearance", "xRayAttack", "pin",
    "zugzwang", "promotion", "hangingPiece", "defensiveMove", "quietMove", "sacrifice", "attackingF2F7", "exposedKing",
    "kingsideAttack", "queensideAttack", "advancedPawn", "pawnEndgame", "rookEndgame", "knightEndgame", "bishopEndgame",
    "queenEndgame", "queenRookEndgame", "endgame", "opening", "middlegame",
)


# --- Puzzles -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Puzzle:
    id: str  # the database's, so its page is lichess.org/training/<id>
    fen: str  # before the opponent's move
    moves: tuple[str, ...]  # UCI: the opponent's move, then the student's and the replies in turn
    rating: int
    themes: tuple[str, ...]

    @property
    def side(self) -> Literal["white", "black"]:
        """The student's side."""
        return "black" if self.fen.split(" ", 2)[1] == "w" else "white"

    @property
    def answers(self) -> int:
        """How many moves the student has to find."""
        return len(self.moves) // 2

    @property
    def about(self) -> str:
        """The theme that says most about it."""
        return next(t for t in TELLING if t in self.themes)

    def board(self, answer: int = 0) -> chess.Board:
        """The position in which the student looks for their answer number `answer` (from 0)."""
        board = chess.Board(self.fen)
        for uci in self.moves[: answer * 2 + 1]:
            board.push_uci(uci)
        return board

    def line(self) -> tuple[chess.Move, ...]:
        """The solution, from the student's first move on."""
        return tuple(chess.Move.from_uci(uci) for uci in self.moves[1:])


class PuzzleSet:
    """Every puzzle, the easiest first, and the same for each theme."""

    def __init__(self, puzzles: Iterable[Puzzle]):
        self.all = sorted(puzzles, key=lambda p: (p.rating, p.id))
        self.by_id = {p.id: p for p in self.all}
        self.by_theme: dict[str, list[Puzzle]] = {tag: [] for tag in THEMES}
        for p in self.all:
            for tag in p.themes:
                self.by_theme[tag].append(p)

    @classmethod
    def load(cls, path: Path = DATA / "puzzles.tsv.gz") -> PuzzleSet:
        lines = gzip.decompress(path.read_bytes()).decode().splitlines()[1:]
        rows = (line.split("\t") for line in lines)
        return cls(Puzzle(pid, fen, tuple(moves.split()), int(rating), tuple(themes.split()))
                   for pid, fen, moves, rating, themes in rows)

    def get(self, pid: str) -> Puzzle | None:
        return self.by_id.get(pid)

    def near(
        self, level: float, count: int, theme: str | None = None, skip: Collection[str] = (), most_answers: int = 99
    ) -> list[Puzzle]:
        """The `count` puzzles closest to `level`, of a theme or of any, without the ids in `skip`."""
        pool = self.all if theme is None else self.by_theme[theme]
        right = bisect_left(pool, level, key=lambda p: p.rating)
        left = right - 1
        found: list[Puzzle] = []
        while len(found) < count and (left >= 0 or right < len(pool)):
            if right >= len(pool) or (left >= 0 and level - pool[left].rating <= pool[right].rating - level):
                puzzle, left = pool[left], left - 1
            else:
                puzzle, right = pool[right], right + 1
            if puzzle.id not in skip and puzzle.answers <= most_answers:
                found.append(puzzle)
        return found

    def practice(
        self, theme: str, low: int = 0, high: int = 9999, count: int = 1, skip: Collection[str] = (),
        rng: random.Random | None = None,
    ) -> list[Puzzle]:
        """Puzzles of a theme with ratings from `low` to `high`, drawn at random, easiest first. Fewer than `count` if
        there aren't that many. Doesn't touch anything the student has done: for other features' practice."""
        pool = self.by_theme.get(theme, [])
        inside = pool[bisect_left(pool, low, key=lambda p: p.rating):bisect_left(pool, high + 1, key=lambda p: p.rating)]
        inside = [p for p in inside if p.id not in skip]
        chosen = (rng or random).sample(inside, min(count, len(inside)))
        return sorted(chosen, key=lambda p: p.rating)


def run_kind(puzzle: Puzzle) -> str:
    """What a puzzle counts as when a run is mixed: "mate" for any checkmate, or else the first of RUN_KINDS among its
    themes, or "other"."""
    if any("mate" in theme.lower() for theme in puzzle.themes):
        return "mate"
    return next((kind for kind in RUN_KINDS if kind in puzzle.themes), "other")


@cache
def load_puzzles() -> PuzzleSet:
    """The app's puzzle set (read once: it takes a fraction of a second)."""
    return PuzzleSet.load()


# --- What a puzzle was about -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Story:
    theme: str  # the tag that says most about it
    idea: str  # the first hint
    text: tuple[str, ...]  # what it was about, once it's over


def _on(board: chess.Board, square: chess.Square) -> str:
    return f"{PIECE_NAMES[board.piece_type_at(square)]} on {chess.square_name(square)}"


def _lower(text: str) -> str:
    """For the middle of a sentence, where a person's name keeps its capital."""
    return text if text.split()[0] in PROPER else text[0].lower() + text[1:]


def _trapped(board: chess.Board) -> chess.Square | None:
    """A piece (not a pawn) of the side to move that's about to be taken and is lost wherever it goes."""
    if board.is_check():
        return None
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    for square in chess.SquareSet(board.occupied_co[board.turn]):
        kind = board.piece_type_at(square)
        if kind in (chess.PAWN, chess.KING) or exchange_gain(passed, square) < 2:
            continue
        moves = [m for m in board.legal_moves if m.from_square == square]
        if moves and all(_lost_after(board, move) for move in moves):
            return square
    return None


def _lost_after(board: chess.Board, move: chess.Move) -> bool:
    """Whether the piece that `move` moves can still be won where it lands, for more than it took on the way."""
    taken = PIECE_VALUES[board.piece_type_at(move.to_square)] if board.piece_at(move.to_square) else 0
    after = board.copy(stack=False)
    after.push(move)
    return exchange_gain(after, move.to_square) >= taken + 2


def tactic_in(board: chess.Board, line: tuple[chess.Move, ...]) -> Motif | None:
    """The tactic that starts with the first move of `line`, if it can be proved on the board. Its text goes after the
    move: "forks the king on e8 and the rook on a8"."""
    after = board.copy(stack=False)
    after.push(line[0])
    checkers = list(after.checkers())
    if len(checkers) == 2:
        return Motif("doubleCheck", f"gives check twice at once, with the {_on(after, checkers[0])} and the {_on(after, checkers[1])}")
    found = motif(board, line)
    if found is not None and found.theme in ("fork", "skewer", "pin"):
        return found
    if checkers and line[0].to_square not in checkers and not board.is_castling(line[0]) and not line[0].promotion:
        return Motif("discoveredCheck", f"uncovers a check from the {_on(after, checkers[0])}")
    if found is not None and found.theme == "discoveredAttack":
        return found
    if (square := _trapped(after)) is not None and len(line) > 2 and line[2].to_square in (square, line[1].to_square):
        return Motif("trappedPiece", f"leaves the {_on(after, square)} with nowhere safe to go")
    return None


def _shown(puzzle: Puzzle) -> tuple[int, Motif] | None:
    """The first tactic in the solution that can be proved, and which of its moves starts it (from 0)."""
    board, line = puzzle.board(), puzzle.line()
    for i in range(0, len(line), 2):
        if (found := tactic_in(board, line[i:])) is not None:
            return i, found
        for move in line[i:i + 2]:
            board.push(move)
    return None


def _mate_text(puzzle: Puzzle) -> list[str]:
    board, line = puzzle.board(), puzzle.line()
    first, last = numbered_san(board, line[0]).rstrip("#+"), ""
    for move in line:
        last = numbered_san(board, move).rstrip("#")
        board.push(move)
    text = [f"{last} is checkmate." if len(line) == 1 else
            f"{first} forces checkmate in {puzzle.answers}, ending with {last}."]
    pattern = next((t for t in PATTERNS if t in puzzle.themes), None)
    if pattern:
        text.append(f"It's a well-known picture, {_lower(THEMES[pattern].name)}. {THEMES[pattern].what}")
        return text
    text.append(mate_reason(board))
    return text


def mate_reason(board: chess.Board) -> str:
    """Why the checkmate on `board` is one, as far as the board shows it."""
    king, checkers = board.king(board.turn), list(board.checkers())
    if len(checkers) == 2:
        return "Two pieces give check at once, so the king would have to move, and it has nowhere to go."
    if chess.square_distance(king, checkers[0]) == 1:
        guard = min(board.attackers(not board.turn, checkers[0]), key=lambda s: PIECE_VALUES.get(board.piece_type_at(s), 100))
        return f"The king can't take the {_on(board, checkers[0])}, because the {_on(board, guard)} protects it."
    return "The king has no safe square, and nothing can block the check or take the piece that gives it."


def _pieces(counts: Counter[int]) -> str:
    """"a rook and two pawns"."""
    words = [
        f"a {PIECE_NAMES[kind]}" if n == 1 else f"{NUMBERS.get(n, n)} {PIECE_NAMES[kind]}s"
        for kind, n in sorted(counts.items(), reverse=True)
    ]
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]]))


def _won(puzzle: Puzzle) -> str | None:
    """What the student is up by at the end, counting from before the opponent's move: "a knight for a pawn". None if
    that's nothing, or isn't settled yet because the opponent still has something to take."""
    board = chess.Board(puzzle.fen)
    student = not board.turn

    def count(side: chess.Color) -> Counter[int]:
        return Counter({kind: len(board.pieces(kind, side)) for kind in PIECE_VALUES})

    mine, theirs, before = count(student), count(not student), material_balance(board, student)
    for uci in puzzle.moves:
        board.push_uci(uci)
    if material_balance(board, student) <= before or any(
            exchange_gain(board, square) for square in chess.SquareSet(board.occupied_co[student])):
        return None
    won, lost = Counter(theirs), Counter(mine)
    won.subtract(count(not student))
    lost.subtract(count(student))
    if min(won.values()) < 0:  # the opponent has made a new piece, and it gets too long to explain
        return None
    # A new queen of the student's own: the pawn it was isn't lost.
    new = Counter({kind: -n for kind, n in lost.items() if n < 0})
    lost[chess.PAWN] -= new.total()
    lost += Counter()  # only what's above zero
    even = won & lost
    won, lost = won - even, lost - even
    minor = min(won[chess.KNIGHT] + won[chess.BISHOP], lost[chess.KNIGHT] + lost[chess.BISHOP])
    for side in (won, lost):  # a knight for a bishop is an even trade
        for _ in range(minor):
            side[chess.KNIGHT if side[chess.KNIGHT] else chess.BISHOP] -= 1
    won, lost = +won, +lost
    gained = " and ".join(filter(None, [_pieces(won) if won else "", f"{_pieces(new)}".replace("a ", "a new ", 1) if new else ""]))
    return f"{gained} for {_pieces(lost)}" if lost and gained else gained or None


def settled(puzzle: Puzzle) -> bool:
    """Whether the story says how the puzzle ends: in checkmate, or with something won."""
    return any(t.startswith("mateIn") for t in puzzle.themes) or _won(puzzle) is not None


def _takes_loose(board: chess.Board, move: chess.Move) -> str | None:
    """The piece `move` takes, if nothing was protecting it."""
    taken = board.piece_type_at(move.to_square)
    if taken in (None, chess.PAWN) or board.is_attacked_by(not board.turn, move.to_square):
        return None
    after = board.copy(stack=False)
    after.push(move)
    return None if exchange_gain(after, move.to_square) else PIECE_NAMES[taken]


def _about(puzzle: Puzzle) -> str:
    """What to call the puzzle's idea, for a hint about the first move: not something that only comes later."""
    board, first = puzzle.board(), puzzle.line()[0]
    later = set()
    if not board.is_en_passant(first):
        later.add("enPassant")
    if board.is_capture(first) or board.gives_check(first):
        later.add("quietMove")
    return next((t for t in TELLING if t in puzzle.themes and t not in later), puzzle.about)


def story(puzzle: Puzzle) -> Story:
    """What to say about a puzzle: only what its tags and its own board show."""
    length = next((t for t in puzzle.themes if t.startswith("mateIn")), None)
    if length:
        idea, about = THEMES[length].hint, puzzle.about
        if about in PATTERNS:
            idea += f" {THEMES[about].hint}" if puzzle.answers == 1 else f" To finish: {_lower(THEMES[about].hint)}"
        return Story(about, idea, tuple(_mate_text(puzzle)))

    about, text = _about(puzzle), []
    board, first = puzzle.board(), puzzle.line()[0]
    if (found := _shown(puzzle)) is not None:
        i, shown = found
        text.append(f"{numbered_san(puzzle.board(i // 2), puzzle.line()[i])} {shown.text}.")
        if shown.theme in puzzle.themes:
            about = shown.theme
    elif loose := _takes_loose(board, first):
        text.append(f"{numbered_san(board, first)} takes a {loose} that nothing was protecting.")
    elif about in BROAD or about.endswith("Endgame"):
        text.append(f"{numbered_san(board, first)} is the move that does it.")
    else:
        text.append(f"{numbered_san(board, first)} starts it off. The idea is {_lower(THEMES[about].name)}: {_lower(THEMES[about].what)}")
    if won := _won(puzzle):
        text.append(f"All in all, you win {won}.")
    return Story(about, THEMES[about].hint, tuple(text))


@dataclass(frozen=True)
class Example:
    """A theme on the board, for the page that explains it."""

    puzzle: str
    side: str
    fen: str
    move: str
    played: bool  # whether `move` has been made on the board already; if not, it's the one to make
    squares: tuple[str, ...]  # the ones the caption talks about
    caption: str


# Themes that are clearest just after the move, when the board shows them.
ON_THE_BOARD = frozenset({"fork", "pin", "skewer", "discoveredAttack", "discoveredCheck", "doubleCheck", "trappedPiece"})


def _example_from(puzzle: Puzzle, theme: str) -> Example | None:
    board, line = puzzle.board(), puzzle.line()
    mate = any(t.startswith("mateIn") for t in puzzle.themes)
    if theme in PATTERNS or theme.startswith("mateIn"):
        if not mate:
            return None
        for move in line[:-1]:
            board.push(move)
        caption = f"{numbered_san(board, line[-1]).rstrip('#')} is checkmate."
        squares = (chess.square_name(board.king(not board.turn)),)
        board.push(line[-1])
        # A pattern is clearest when it's what the puzzle is known for, with one piece giving the check.
        if theme in PATTERNS and (puzzle.about != theme or len(board.checkers()) > 1):
            return None
        return Example(puzzle.id, puzzle.side, board.fen(), line[-1].uci(), True, squares, caption)
    if mate:
        return None
    if theme in ON_THE_BOARD:
        found = _shown(puzzle)
        if found is None or found[1].theme != theme:
            return None
        i, shown = found
        board = puzzle.board(i // 2)
        caption = f"{numbered_san(board, line[i])} {shown.text}."
        board.push(line[i])
        words = shown.text.replace(",", " ").split()
        return Example(puzzle.id, puzzle.side, board.fen(), line[i].uci(), True,
                       tuple(w for w in words if w in chess.SQUARE_NAMES), caption)
    if _about(puzzle) != theme and theme not in BROAD:
        return None
    side, first, won = puzzle.side.capitalize(), numbered_san(board, line[0]), _won(puzzle)
    if theme == "hangingPiece":
        loose = _takes_loose(board, line[0])
        caption = f"Nothing protects the {_on(board, line[0].to_square)}, so {side} can take it with {first}." if loose else None
    elif theme == "enPassant":
        caption = f"The {_on(board, line[0].to_square + (-8 if board.turn else 8))} has just moved two squares, so {side} can take it with {first}."
    else:
        caption = f"{side} plays {first}, and all in all wins {won}." if won else None
        if theme == "defensiveMove" and not won:
            caption = f"{side} plays {first} here, and holds on."
    if caption is None:
        return None
    return Example(puzzle.id, puzzle.side, board.fen(), line[0].uci(), False, (), caption)


def example(puzzles: PuzzleSet, theme: str) -> Example | None:
    """An easy puzzle of the theme that shows it clearly: always the same one."""
    pool = puzzles.by_theme.get(theme, [])
    easy = pool[bisect_left(pool, 700, key=lambda p: p.rating):] or pool
    for puzzle in sorted(easy[:400], key=lambda p: p.answers):
        if (found := _example_from(puzzle, theme)) is not None:
            return found
    return None


# --- Checking a move ---------------------------------------------------------------------------------------------

Look = Callable[..., Awaitable[tuple[Line, ...]]]  # EngineService.look
LOOK_DEPTH = 14
LOOK_TIME = 0.6


@dataclass(frozen=True)
class Verdict:
    """right: the puzzle's move, or one just as good. close: good, but the puzzle wants better, so it isn't counted
    as a miss. wrong: anything else."""

    result: Literal["right", "close", "wrong"]
    text: str = ""
    reply: str | None = None  # after a wrong move, the opponent's best answer (UCI)


async def judge(puzzle: Puzzle, answer: int, move: chess.Move, look: Look) -> Verdict:
    """Whether `move` will do as the student's answer number `answer` (from 0). The engine is only asked about a move
    that isn't in the solution and doesn't end the game, and only to compare it with the one that is."""
    board = puzzle.board(answer)
    wanted = puzzle.line()[answer * 2]
    after = board.copy()
    after.push(move)
    if move == wanted or after.is_checkmate():
        return Verdict("right")
    lines = {line.move: line for line in await look(board, LOOK_DEPTH, [wanted, move], LOOK_TIME)}
    if wanted not in lines or move not in lines:
        return Verdict("wrong", "Not this one.")
    best, tried = lines[wanted].score, lines[move].score
    loss = win_percent(best) - win_percent(tried)
    # A checkmate beats any amount of material, and the quickest one is what a mate puzzle is after.
    mate, slower = best.mate(), tried.mate()
    if mate is not None and mate > 0:
        if slower is not None and slower > 0:
            if slower <= mate:
                return Verdict("right", f"{board.san(move)} is just as good.")
            return Verdict("close", "That works too, but there's a faster checkmate.")
    elif loss < EXCELLENT_MAX_LOSS:
        return Verdict("right", f"{board.san(move)} is just as good.")
    if loss < GOOD_MAX_LOSS and win_percent(tried) >= 85:
        return Verdict("close", "That's good for you too, but there's something even better.")
    return _why_wrong(board, after, move, lines[move])


def _why_wrong(board: chess.Board, after: chess.Board, move: chess.Move, line: Line) -> Verdict:
    reply = line.pv[1] if len(line.pv) > 1 else None
    if reply is None:
        return Verdict("wrong", "Not this one: that lets your opponent off." if after.is_game_over() else "Not this one.")
    answer = numbered_san(after, reply)
    lost = exchange_gain(after, reply.to_square) if after.is_capture(reply) else 0
    mate = line.score.mate()
    if mate is not None and mate < 0:
        text = f"Careful: {answer} is checkmate." if mate == -1 else f"Careful: after {answer} you're the one getting mated."
    elif lost >= 2:
        text = f"Not this one: {answer} takes your {PIECE_NAMES[after.piece_type_at(reply.to_square)]}."
    elif win_percent(line.score) >= 70:
        text = f"You'd still be doing well after {answer}, but there's something much stronger."
    else:
        text = f"Not this one. Your opponent answers {answer}."
    return Verdict("wrong", text, reply.uci())


# --- Rating ------------------------------------------------------------------------------------------------------

# Glicko (Mark Glickman's system): a rating, and a deviation that says how unsure it is. A sure rating moves less.
Q = math.log(10) / 400
START_DEVIATION = 300.0
LEAST_DEVIATION = 50.0  # it never stops moving altogether
PUZZLE_DEVIATION = 75.0  # the puzzles' own ratings are settled
REST = 10.0  # how fast it gets unsure again: deviation, times the square root of the days off
SETTLED = 85.0  # surer than this, and the rating means something


@dataclass(frozen=True)
class Strength:
    rating: float
    deviation: float


def _weight(deviation: float) -> float:
    return 1 / math.sqrt(1 + 3 * (Q * deviation / math.pi) ** 2)


def expected(rating: float, puzzle_rating: float) -> float:
    """The chance (0 to 1) of solving a puzzle, by the ratings."""
    return 1 / (1 + 10 ** (-_weight(PUZZLE_DEVIATION) * (rating - puzzle_rating) / 400))


def rested(strength: Strength, days: float) -> Strength:
    """After some days off, less sure than it was."""
    return Strength(strength.rating, min(START_DEVIATION, math.hypot(strength.deviation, REST * math.sqrt(max(0.0, days)))))


def after_puzzle(strength: Strength, puzzle_rating: float, score: float) -> Strength:
    """The strength after a puzzle. `score`: 1 for solving it, 0 for a miss, a half with a hint."""
    g, chance = _weight(PUZZLE_DEVIATION), expected(strength.rating, puzzle_rating)
    sureness = 1 / strength.deviation**2 + (Q * g) ** 2 * chance * (1 - chance)
    rating = strength.rating + Q / sureness * g * (score - chance)
    return Strength(max(100.0, rating), max(LEAST_DEVIATION, math.sqrt(1 / sureness)))


# --- The student's record ----------------------------------------------------------------------------------------

Mode = Literal["rated", "theme", "survival", "sprint"]
RUNS = ("survival", "sprint")

Level = Literal["easier", "normal", "harder"]
LEVELS: dict[str, int] = {"easier": -300, "normal": 0, "harder": 300}  # what the student can ask of rated puzzles

EASIER = 50  # rated puzzles are aimed this far under the student's rating: a bit more often solved than not
WARM_UP = 200  # and a warm-up this far
SPREAD = 60  # they vary by about this much
POOL = 40  # and are drawn from this many
LONGEST = ((900, 2), (1200, 3), (1500, 4))  # under this level, the most moves to find in a rated puzzle
THEME_DEVIATION = 200.0  # a theme starts at the student's own rating, more or less
ENOUGH = 8  # puzzles of a theme before its strength means something
LATELY = 20  # the last results a theme's success is counted over
WEAK_BY = 0.8  # a theme is a weak spot when it's this many deviations under the student's rating
COMES_BACK = (1, 4, 14)  # days until a missed puzzle comes back, by how often it has been solved since
BETWEEN_REPEATS = 3  # new puzzles between two old ones
HISTORY = 3000  # rating points kept in full; older ones are thinned to one a day

# Survival and Sprint are the same climb every time, whatever the student's rating, so scores can be compared.
CLIMB = {"survival": (450, 25), "sprint": (400, 22)}  # the first puzzle's rating, and how much harder each one is
RUN_LENGTH = 100
# A run is mixed by what its puzzles are about. Below about 800 most of the puzzles there are end in checkmate, and a run
# drawn from them as they come is one checkmate after another: so a checkmate is one kind, whatever its pattern, and
# only one puzzle in this many is one.
A_MATE_EVERY = 3
RUN_KINDS = (
    "fork", "pin", "skewer", "discoveredAttack", "doubleCheck", "hangingPiece", "trappedPiece", "deflection",
    "attraction", "capturingDefender", "intermezzo", "xRayAttack", "promotion", "advancedPawn", "sacrifice",
    "defensiveMove", "quietMove",
)
RUN_WIDER = 4  # how many times further to look for a kind that hasn't just been
DAILY = (1000, 1500)  # the ratings the puzzle of the day is drawn from
DAILY_ANSWERS = 3  # and the most moves there are to find in it
HARDEST = 2700


@dataclass(frozen=True)
class Shown:
    """A puzzle to do now."""

    puzzle: Puzzle
    again: bool  # it was missed before and has come back, so the rating stays out of it


@dataclass(frozen=True)
class Recorded:
    rating: int
    change: int | None  # None if the puzzle didn't count for the rating
    settled: bool
    back_in: int | None  # days until the puzzle comes back, if it was missed


@dataclass(frozen=True)
class ThemeRecord:
    tag: str
    done: int
    solved: int  # at the first try
    success: float | None  # over the last ones, 0 to 1; None until there are ENOUGH
    rating: int | None  # the same
    weak: bool


@dataclass(frozen=True)
class TacticsSummary:
    """For Home."""

    rating: int | None  # None before the first rated puzzle
    done_today: int
    weak_themes: tuple[ThemeRecord, ...]  # weakest first
    best_survival: int | None
    best_sprint: int | None


class TacticsStore:
    """What the student has done with the puzzles. `start` says where their rating begins."""

    def __init__(
        self, path: Path, puzzles: PuzzleSet, start: Callable[[], int] = lambda: 1000,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC), rng: random.Random | None = None,
    ):
        self.path, self.puzzles, self.start, self.clock = path, puzzles, start, clock
        self.rng = rng or random.Random()
        # Puzzles the student has met in another feature, which sets this (Is there a tactic shows their solutions).
        # They're passed over like the ones done here, so that none of them comes up as new.
        self.met_elsewhere: Callable[[], Collection[str]] = tuple
        empty: dict[str, Any] = {
            "version": 1,
            "rating": None,  # {"value", "deviation", "at", "done"} once there is one
            "history": [],  # [[ISO time, rating], ...] after each rated puzzle, oldest first
            "themes": {},  # tag: {"value", "deviation", "at", "done", "solved", "last": "1011"}
            "seen": {},  # puzzle: the day it was last answered
            "again": {},  # missed puzzle: {"due": ISO time, "solved": times since}
            "days": {},  # day: [answered, solved at the first try]
            "runs": [],  # {"at", "mode", "score", "seconds"}
            # What's being solved, so that a reload shows the same puzzle: "rated", "rated:harder" or tags: puzzle
            "current": {},
            "since_repeat": 0,
        }

        def whole(stored: dict[str, Any]) -> dict[str, Any]:
            for key, value in empty.items():
                if value is not None and not isinstance(stored.get(key, value), type(value)):
                    raise ValueError(f"{key!r} isn't what it should be")
            return {**empty, **stored}

        self.data = opened(path, {}, whole)
        self._lately: deque[str] = deque(maxlen=5)  # what the last puzzles were about, for variety

    def _save(self) -> None:
        write_json(self.path, self.data)

    def _today(self) -> str:
        return local_day(iso(self.clock())).isoformat()

    def _days_since(self, at: str) -> float:
        return (self.clock() - datetime.fromisoformat(at)).total_seconds() / 86400

    # The rating

    def _strength(self) -> Strength:
        kept = self.data["rating"]
        if kept is None:
            return Strength(float(self.start()), START_DEVIATION)
        return rested(Strength(kept["value"], kept["deviation"]), self._days_since(kept["at"]))

    @property
    def rating(self) -> int:
        """The student's rating, or the guess it starts from."""
        return round(self._strength().rating)

    @property
    def rated(self) -> bool:
        return self.data["rating"] is not None

    @property
    def settled(self) -> bool:
        return self.rated and self._strength().deviation <= SETTLED

    def history(self) -> list[tuple[str, int]]:
        """(ISO time, rating) after each rated puzzle, oldest first."""
        return [(at, rating) for at, rating in self.data["history"]]

    def _theme_strength(self, tag: str) -> Strength:
        kept = self.data["themes"].get(tag)
        if kept is None:
            return Strength(self._strength().rating, THEME_DEVIATION)
        return rested(Strength(kept["value"], kept["deviation"]), self._days_since(kept["at"]))

    # Choosing puzzles

    def next(self, tags: Sequence[str] = (), level: Level = "normal") -> Shown | None:
        """The puzzle to do now: a rated one, or with `tags` one of those themes (or of anything, for "mix"). It stays
        the same until it's answered. `level` is for rated ones, and each level has its own puzzle waiting. None if
        there are no puzzles at all."""
        key = "+".join(tags) or ("rated" if level == "normal" else f"rated:{level}")
        current = self.puzzles.get(self.data["current"].get(key, ""))
        if current is None:
            current = self._choose(tags, 0 if tags else LEVELS[level])
            if current is None:
                return None
            self._lately.append(current.about)
            self.data["current"][key] = current.id
            self._save()
        return Shown(current, self.answered(current.id))

    def _choose(self, tags: Sequence[str], offset: int = 0) -> Puzzle | None:
        themes = [t for t in tags if t in THEMES]
        if self.data["since_repeat"] >= BETWEEN_REPEATS:
            back = [p for p in self.missed() if not themes or any(t in p.themes for t in themes)]
            if back:
                return back[0]
        theme = self.rng.choice(themes) if themes else None
        if theme is not None:
            level = self._theme_strength(theme).rating - EASIER
        else:
            level = self._strength().rating - (WARM_UP if MIX in tags else EASIER) + offset
        # Some long solutions have a low rating, because each step is simple. They're still a lot for a newer player.
        most = 99 if theme is not None else next((n for below, n in LONGEST if level < below), 99)
        pool = self._fresh(self.rng.gauss(level, SPREAD), POOL, theme, most)
        if not pool:
            return None
        # A few at random, and the one least like what came just before.
        return min(self.rng.sample(pool, min(4, len(pool))), key=lambda p: self._lately.count(p.about))

    def _fresh(self, level: float, count: int, theme: str | None = None, most_answers: int = 99,
               skip: Collection[str] = ()) -> list[Puzzle]:
        """Puzzles near a level that haven't been done, or if there are none left, any."""
        unseen = {*self.data["seen"], *skip, *self.data["current"].values(), *self.met_elsewhere()}
        return (self.puzzles.near(level, count, theme, unseen, most_answers)
                or self.puzzles.near(level, count, theme, skip, most_answers))

    def daily(self) -> Puzzle | None:
        """The puzzle of the day: the same one all day, whatever has been solved."""
        low, high = DAILY
        pool = [p for p in self.puzzles.all if low <= p.rating <= high and p.answers <= DAILY_ANSWERS] or self.puzzles.all
        return random.Random(self._today()).choice(pool) if pool else None

    def missed(self) -> list[Puzzle]:
        """The missed puzzles that are due again, the longest due first."""
        now = iso(self.clock())
        due = sorted((again["due"], pid) for pid, again in self.data["again"].items() if again["due"] <= now)
        return [self.puzzles.by_id[pid] for _, pid in due if pid in self.puzzles.by_id]

    def run(self, mode: str) -> list[Puzzle]:
        """The puzzles for a Survival or Sprint, each harder than the last, and a mix of kinds: one in three a
        checkmate, and the others about something the last couple weren't, where there's one to be had."""
        start, step = CLIMB[mode]
        chosen: dict[str, Puzzle] = {}
        lately: deque[str] = deque(maxlen=2)  # what the last puzzles that weren't checkmates were about
        for i in range(RUN_LENGTH):
            # Sprint is about speed, so its puzzles are short: two moves to find at most, and its first checkmates are
            # in one. (Hardly anything but a checkmate is over in one move, so the others get their two from the start.)
            most = 99 if mode == "survival" else 2
            level = min(HARDEST, start + step * i)
            pool = self._fresh(level, POOL, most_answers=most, skip=chosen)
            if not pool:
                break
            mate = i % A_MATE_EVERY == A_MATE_EVERY - 1
            in_one = mate and mode == "sprint" and i < 8

            def right_kind(found: list[Puzzle], new: bool) -> list[Puzzle]:
                return [p for p in found if (run_kind(p) == "mate") == mate and not (new and run_kind(p) in lately)
                        and (p.answers == 1 or not in_one)]

            fits = right_kind(pool, True)
            if not fits:
                wider = self._fresh(level, POOL * RUN_WIDER, most_answers=most, skip=chosen)
                fits = right_kind(wider, True) or right_kind(wider, False)
            puzzle = self.rng.choice(fits or pool)
            chosen[puzzle.id] = puzzle
            if run_kind(puzzle) != "mate":
                lately.append(run_kind(puzzle))
        return sorted(chosen.values(), key=lambda p: p.rating)

    # Recording

    def answered(self, pid: str) -> bool:
        """Whether the student has answered this puzzle before, so that another go isn't a first try."""
        return pid in self.data["seen"]

    def answered_today(self, pid: str) -> bool:
        return self.data["seen"].get(pid) == self._today()

    def owed(self, pid: str) -> bool:
        """Whether it was missed, and hasn't been solved often enough since."""
        return pid in self.data["again"]

    def record(self, pid: str, mode: Mode, solved: bool, hinted: bool = False) -> Recorded:
        """The first answer to a puzzle, which is the one that counts. `solved`: every move right at the first try."""
        puzzle, now = self.puzzles.by_id[pid], iso(self.clock())
        first_time, clean = not self.answered(pid), solved and not hinted
        score = 0.0 if not solved else 0.5 if hinted else 1.0
        change = None
        if first_time and mode in ("rated", "theme"):
            for tag in puzzle.themes:
                self._record_theme(tag, puzzle, score, now)
        if first_time and mode == "rated":
            before = self.rating
            after = after_puzzle(self._strength(), puzzle.rating, score)
            done = (self.data["rating"] or {"done": 0})["done"] + 1
            self.data["rating"] = {"value": after.rating, "deviation": after.deviation, "at": now, "done": done}
            self.data["history"].append([now, round(after.rating)])
            self._thin_history()
            change = self.rating - before

        again = self.data["again"].get(pid)
        if not clean:
            self.data["again"][pid] = {"due": due_after(self.clock(), COMES_BACK[0]), "solved": 0}
        elif again is not None and again["due"] <= now:
            again["solved"] += 1
            if again["solved"] == len(COMES_BACK):
                del self.data["again"][pid]
            else:
                again["due"] = due_after(self.clock(), COMES_BACK[again["solved"]])
        if mode in ("rated", "theme"):
            self.data["since_repeat"] = self.data["since_repeat"] + 1 if first_time else 0

        today = self._today()
        self.data["seen"][pid] = today
        answered, right = self.data["days"].get(today, (0, 0))
        self.data["days"][today] = [answered + 1, right + (clean and first_time)]
        self.data["current"] = {key: p for key, p in self.data["current"].items() if p != pid}
        self._save()
        return Recorded(self.rating, change, self.settled, None if clean else COMES_BACK[0])

    def _record_theme(self, tag: str, puzzle: Puzzle, score: float, now: str) -> None:
        after = after_puzzle(self._theme_strength(tag), puzzle.rating, score)
        kept = self.data["themes"].get(tag, {"done": 0, "solved": 0, "last": ""})
        self.data["themes"][tag] = {
            "value": after.rating, "deviation": after.deviation, "at": now, "done": kept["done"] + 1,
            "solved": kept["solved"] + (score == 1), "last": (kept["last"] + "01"[score == 1])[-LATELY:],
        }

    def _thin_history(self) -> None:
        history = self.data["history"]
        if len(history) > HISTORY * 1.2:
            by_day = {local_day(at): [at, rating] for at, rating in history[:-HISTORY]}
            self.data["history"] = [*by_day.values(), *history[-HISTORY:]]

    def finish_run(self, mode: str, score: int, seconds: float | None = None) -> bool:
        """Record a finished Survival or Sprint. Whether it's a new best."""
        best = self.best(mode)
        self.data["runs"].append({"at": iso(self.clock()), "mode": mode, "score": score, "seconds": seconds})
        self._save()
        return score > (best or 0)

    # Looking back

    def runs(self, mode: str) -> list[dict[str, Any]]:
        return [r for r in self.data["runs"] if r["mode"] == mode]

    def best(self, mode: str) -> int | None:
        return max((r["score"] for r in self.runs(mode)), default=None)

    def today(self) -> tuple[int, int]:
        """How many puzzles were answered today, and how many of them were solved at the first try. Another go at one
        that was answered before is work done, but not a first try."""
        answered, solved = self.data["days"].get(self._today(), (0, 0))
        return answered, solved

    def theme(self, tag: str) -> ThemeRecord:
        kept = self.data["themes"].get(tag)
        if kept is None:
            return ThemeRecord(tag, 0, 0, None, None, False)
        if kept["done"] < ENOUGH:
            return ThemeRecord(tag, kept["done"], kept["solved"], None, None, False)
        success = kept["last"].count("1") / len(kept["last"])
        weak = self._strength().rating - kept["value"] >= WEAK_BY * kept["deviation"]
        return ThemeRecord(
            tag, kept["done"], kept["solved"], round(success, 2), round(kept["value"]), weak and tag not in BROAD,
        )

    def weak_themes(self, most: int = 5) -> list[ThemeRecord]:
        """The themes the student is worst at, compared with the rest of their puzzles. Weakest first."""
        weak = [record for tag in THEMES if (record := self.theme(tag)).weak]
        return sorted(weak, key=lambda r: (r.rating, r.tag))[:most]

    def summary(self) -> TacticsSummary:
        return TacticsSummary(
            self.rating if self.rated else None, self.today()[0], tuple(self.weak_themes()),
            self.best("survival"), self.best("sprint"),
        )
