"""Board vision: quick drills that build the skill of simply seeing what's on the board.

Eight drills, each with five levels. `question` makes one question from a seeded random generator, so the same seed
always gives the same question, and every answer is worked out by python-chess, never written down. Three drills
need real-looking positions; those come from data/lessons/positions.json, taken from weakened Stockfish playing
itself (tools/check_lessons.py --make-pool). The last drill, Follow the moves, needs a line of moves as well as a
position, so it takes both from the tactics puzzles.

A run lasts a fixed time, or in Follow the moves a fixed number of questions. It scores a point for each right answer and loses one for each wrong answer, so guessing
gets you nowhere. A good run moves the drill up a level and a poor one moves it down (VisionStore.record).
"""

from __future__ import annotations

import json
import random
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import chess

from .activity import local_day
from .facts import PIECE_NAMES
from .grading import numbered_san
from .storage import fill, iso, opened, write_json
from .tactics import load_puzzles

POOL = Path(__file__).resolve().parents[1] / "data" / "lessons" / "positions.json"
LEVELS = 5


@dataclass(frozen=True)
class Drill:
    id: str
    title: str
    why: str
    how: str
    seconds: int  # how long a run lasts (about how long, when it's a number of questions)
    goal: int  # the score that moves you up a level
    questions: int | None = None  # a run of this many questions with no clock, instead of a timed one


DRILLS: tuple[Drill, ...] = (
    Drill("loose", "Loose pieces",
          "A piece that nobody guards is the easiest thing to lose, and to win. Learn to notice them at a glance.",
          "Tap every piece that nothing on its own side is guarding.", 120, 8),
    Drill("checks", "Every check",
          "A check has to be answered, so look at every one before you choose a move.",
          "Play every move that gives check. The position resets after each one.", 120, 8),
    Drill("captures", "What can be taken?",
          "If you see every capture, you won't miss a free piece, or leave one of yours to be taken.",
          "Tap every piece that could be taken right now, whether or not it's a good idea.", 120, 8),
    Drill("knight", "Knight routes",
          "Knights are the hardest piece to see ahead with, and the one that forks you.",
          "Take the knight to the marked square in as few moves as possible. Any shortest route counts.", 120, 10),
    Drill("squares", "Find the square",
          "Knowing the squares by name makes lessons, hints and your own planning much quicker.",
          "Tap the square that's named.", 60, 25),
    Drill("names", "Name the square",
          "The other way round: look at a square and know what it's called, without counting along the edge.",
          "Say which square is marked: its letter, then its number.", 60, 20),
    Drill("colours", "Light or dark?",
          "A bishop only ever sees one colour. Knowing a square's colour without looking helps you plan with it.",
          "Picture the board and answer without looking.", 60, 20),
    Drill("follow", "Follow the moves",
          "Working out a line means seeing a board that isn't there yet. This is practice at holding it in your head.",
          "Play the moves in your head, then answer for the board as it stands after them.", 240, 6, questions=8),
)
DRILLS_BY_ID = {drill.id: drill for drill in DRILLS}


# ------------------------------------------------------------------------------------- what's on the board


def names(squares: Iterable[chess.Square]) -> list[str]:
    return [chess.square_name(s) for s in sorted(squares)]


def undefended(board: chess.Board, color: chess.Color, pawns: bool = False) -> list[chess.Square]:
    """`color`'s pieces that nothing on their own side guards. Never the king; pawns only if asked for."""
    return [
        square for square, piece in board.piece_map().items()
        if piece.color == color
        and piece.piece_type != chess.KING
        and (pawns or piece.piece_type != chess.PAWN)
        and not board.attackers(color, square)
    ]


def capturable(board: chess.Board, color: chess.Color) -> list[chess.Square]:
    """`color`'s pieces that the other side could legally take, if it's their turn (or if it were)."""
    b = board
    if board.turn == color:
        b = board.copy(stack=False)
        b.turn = not color
        b.ep_square = None
    return sorted({m.to_square for m in b.legal_moves if b.is_capture(m) and not b.is_en_passant(m)})


def checking_moves(board: chess.Board) -> list[chess.Move]:
    return [move for move in board.legal_moves if board.gives_check(move)]


def knight_distance(start: chess.Square, target: chess.Square, avoid: Iterable[chess.Square] = ()) -> int | None:
    """The fewest knight moves from `start` to `target` without landing on `avoid`; None if there's no way."""
    route = knight_route(start, target, avoid)
    return None if route is None else len(route) - 1


def knight_route(start: chess.Square, target: chess.Square, avoid: Iterable[chess.Square] = ()) -> list[chess.Square] | None:
    """One shortest route, both ends included."""
    came_from: dict[chess.Square, chess.Square | None] = {start: None}
    blocked = set(avoid)
    queue = deque([start])
    while queue:
        square = queue.popleft()
        if square == target:
            route = []
            step: chess.Square | None = square
            while step is not None:
                route.append(step)
                step = came_from[step]
            return route[::-1]
        for following in chess.SquareSet(chess.BB_KNIGHT_ATTACKS[square]):
            if following not in came_from and following not in blocked:
                came_from[following] = square
                queue.append(following)
    return None


def _defence_is_clear(board: chess.Board) -> bool:
    """False if some piece is guarded only by pieces that are pinned and couldn't take back: is it guarded or
    not? The drill leaves those positions out."""
    for square, piece in board.piece_map().items():
        guards = board.attackers(piece.color, square)
        if guards and not any(square in board.pin(piece.color, guard) for guard in guards):
            return False
    return True


# --------------------------------------------------------------------------------------------- questions


@dataclass(frozen=True)
class Question:
    """One question, answer included: the app runs on the student's own computer, and a timed drill can't wait.

    kind says how it's answered, and what `answer` holds:
      square   tap one square                     [the square]
      name     name the marked square (`target`)  [the square]
      choice   pick one of `options`              [the right option]
      route    move the knight square by square   one shortest route, from start to target ("moves" long)
      squares  tap every square that fits         all of them, in any order
      moves    play every move that fits          all of them (UCI), in any order
    """

    drill: str
    level: int
    kind: str
    prompt: str
    answer: tuple[str, ...]
    fen: str | None = None
    side: str = "white"  # whose side of the board the student sees it from
    labels: bool = True  # whether the board shows its files and ranks
    options: tuple[str, ...] = ()
    count: int | None = None  # how many there are to find, when the student is told
    start: str | None = None
    target: str | None = None
    avoid: tuple[str, ...] = ()
    moves: int | None = None  # the fewest moves the route can take
    # Follow the moves only. The answer is about the position after `line`; `fen` is the one before it.
    line: tuple[str, ...] = ()  # UCI
    notation: tuple[str, ...] = ()  # the same moves as they're written: "23...Rxe2", "24.Qf8+", "Kh7"
    ask: str | None = None  # what's asked: see _FOLLOW
    whose: str | None = None  # "white" or "black", when it's about one side's pieces
    told: str = ""  # the answer in words, for afterwards

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Verdict:
    correct: bool
    found: tuple[str, ...]  # right answers given
    missed: tuple[str, ...]
    extra: tuple[str, ...]  # wrong answers given
    message: str


@cache
def pool() -> tuple[str, ...]:
    """The positions that loose pieces, checks and captures draw from (EPD: a FEN without its move counters)."""
    return tuple(json.loads(POOL.read_text(encoding="utf-8"))["positions"])


@dataclass(frozen=True)
class _PositionLevel:
    both: bool = False  # both sides' pieces, not just the opponent's
    pawns: bool = True
    fewest: int = 1  # how many answers there can be
    most: int = 64
    pieces: int = 32  # at most this many on the board
    tell: bool = False  # say how many there are


_POSITION_LEVELS: dict[str, tuple[_PositionLevel, ...]] = {
    "loose": (
        _PositionLevel(pawns=False, most=2, pieces=18, tell=True),
        _PositionLevel(pawns=False, most=3, pieces=24),
        _PositionLevel(fewest=2, most=4),
        _PositionLevel(both=True, pawns=False, fewest=2, most=5),
        _PositionLevel(both=True, fewest=4, most=8),
    ),
    "checks": (
        _PositionLevel(most=1, pieces=20, tell=True),
        _PositionLevel(most=2, tell=True),
        _PositionLevel(fewest=2, most=3),
        _PositionLevel(fewest=3, most=5),
        _PositionLevel(fewest=5),
    ),
    "captures": (
        _PositionLevel(most=2, pieces=20, tell=True),
        _PositionLevel(fewest=2, most=3),
        _PositionLevel(fewest=3, most=5),
        _PositionLevel(both=True, fewest=3, most=5),
        _PositionLevel(both=True, fewest=6),
    ),
}


def _found(drill: str, board: chess.Board, rule: _PositionLevel) -> list[str] | None:
    """The right answers in a position for the side to move, or None if it doesn't suit the drill."""
    them, sides = not board.turn, (chess.WHITE, chess.BLACK)
    if drill == "loose":
        if not _defence_is_clear(board):
            return None
        return names(s for c in (sides if rule.both else (them,)) for s in undefended(board, c, rule.pawns))
    if board.has_legal_en_passant() or any(m.promotion for m in board.legal_moves):
        return None  # the taken pawn isn't where the taker lands; four promotions are one move of the hand
    if drill == "checks":
        return sorted(m.uci() for m in checking_moves(board))
    if rule.both and board.is_check():
        return None  # the other side's captures mean nothing while its opponent is in check
    return names({s for c in (sides if rule.both else (them,)) for s in capturable(board, c)})


@cache
def _positions(drill: str, level: int) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Every pool position that suits a drill at a level, with its answers."""
    rule = _POSITION_LEVELS[drill][level - 1]
    suitable = []
    for epd in pool():
        board = chess.Board()
        board.set_epd(epd)
        if len(board.piece_map()) > rule.pieces:
            continue
        found = _found(drill, board, rule)
        if found is not None and rule.fewest <= len(found) <= rule.most:
            suitable.append((board.fen(), tuple(found)))
    return tuple(suitable)


_NUMBERS = {2: "two", 3: "three"}


def _position_question(drill: str, level: int, rng: random.Random) -> Question:
    rule = _POSITION_LEVELS[drill][level - 1]
    fen, answer = rng.choice(_positions(drill, level))
    turn = chess.Board(fen).turn
    me, them = ("White", "Black") if turn == chess.WHITE else ("Black", "White")
    n = len(answer)
    if drill == "checks":
        prompt = (f"{me} to move. Find the only check." if n == 1 else f"{me} to move. Find both checks.") if rule.tell \
            else f"{me} to move. Find every check."
    elif drill == "loose":
        what = ("piece or pawn" if rule.pawns else "piece") + (", White or Black," if rule.both else "")
        whose = "" if rule.both else f"{them} "
        which = "the" if rule.tell and n == 1 else f"the {_NUMBERS[n]}" if rule.tell else "every"
        prompt = f"Tap {which} {whose}{what}{'s' if rule.tell and n > 1 else ''} that nothing is guarding." \
            + ("" if rule.pawns else " (Not pawns.)")
    else:
        prompt = "Tap every piece and pawn, White or Black, that the other side could take." if rule.both \
            else f"{me} to move. Tap the {'only thing' if n == 1 else f'{_NUMBERS[n]} things'} {me} could take." if rule.tell \
            else f"{me} to move. Tap everything {me} could take."
    return Question(
        drill, level, "moves" if drill == "checks" else "squares", prompt, answer, fen=fen,
        side="white" if turn == chess.WHITE else "black", count=n if rule.tell else None,
    )


def _square_question(level: int, rng: random.Random) -> Question:
    square = chess.square_name(rng.randrange(64))
    side = {1: "white", 2: "white", 3: "black", 4: "black"}.get(level) or rng.choice(("white", "black"))
    # Levels 1 and 3 show the letters and numbers round the edge. Level 5 can turn the board round every time.
    return Question("squares", level, "square", f"Tap {square}.", (square,), side=side, labels=level in (1, 3))


def _name_question(level: int, rng: random.Random) -> Question:
    """Find the square, the other way round: the same boards at the same levels."""
    asked = _square_question(level, rng)
    return Question("names", level, "name", "Which square is marked?", asked.answer, side=asked.side,
                    labels=asked.labels, target=asked.answer[0])


def shade(square: chess.Square) -> str:
    return "light" if chess.BB_SQUARES[square] & chess.BB_LIGHT_SQUARES else "dark"


def _colour_question(level: int, rng: random.Random) -> Question:
    if level <= 2:
        # Level 1 keeps to your own half of the board.
        square = rng.randrange(32 if level == 1 else 64)
        name = chess.square_name(square)
        return Question("colours", level, "choice", f"Is {name} light or dark?", (shade(square),), options=("light", "dark"))
    one, two = rng.sample(range(64), 2)
    a, b = chess.square_name(one), chess.square_name(two)
    same = shade(one) == shade(two)
    if level == 3 or (level == 5 and rng.random() < 0.5):
        return Question("colours", level, "choice", f"Are {a} and {b} the same colour?",
                        ("yes" if same else "no",), options=("yes", "no"))
    # On an empty board a bishop gets to every square of its own colour, and to no others.
    return Question("colours", level, "choice", f"Could a bishop on {a} ever get to {b}?",
                    ("yes" if same else "no",), options=("yes", "no"))


_KNIGHT_MOVES = {1: (1, 2), 2: (2, 2), 3: (3, 3), 4: (3, 6), 5: (3, 5)}
_KNIGHT_AVOID = 8


def _knight_question(level: int, rng: random.Random) -> Question:
    fewest, most = _KNIGHT_MOVES[level]
    while True:
        start, target = rng.sample(range(64), 2)
        avoid: list[int] = []
        if level == 5:
            avoid = rng.sample([s for s in range(64) if s not in (start, target)], _KNIGHT_AVOID)
        route = knight_route(start, target, avoid)
        if route is not None and fewest <= len(route) - 1 <= most:
            break
    n = len(route) - 1
    a, b = chess.square_name(start), chess.square_name(target)
    prompt = f"Take the knight from {a} to {b} in as few moves as possible."
    if avoid:
        prompt += " Don't land on the marked squares."
    return Question(
        "knight", level, "route", prompt, tuple(chess.square_name(s) for s in route),
        start=a, target=b, avoid=tuple(names(avoid)), moves=n, count=n if level <= 3 else None,
    )


# Follow the moves: how many moves by either side, and what can be asked after them.
#   piece      where a piece that moved once stands now (it's named by the square it starts on)
#   again      the same for a piece that moved at least twice, or three times at level 5
#   taken      the square of the only capture
#   retaken    the square where something was taken and at once taken back
#   check      the one piece giving check
#   uncovered  the same, when it isn't the piece that moved last
#   attacked   one side's pieces that are attacked and not guarded
#   loose      one side's pieces that nothing is guarding
#   captures   everything the side to move could take
_FOLLOW: dict[int, tuple[int, int, tuple[str, ...]]] = {
    1: (2, 2, ("piece", "taken", "check")),
    2: (3, 4, ("piece", "taken", "check")),
    3: (4, 5, ("again", "again", "retaken", "uncovered", "attacked")),
    4: (6, 7, ("again", "attacked", "loose")),
    5: (8, 10, ("again", "attacked", "loose", "captures")),
}
_SIDES = {chess.WHITE: "white", chess.BLACK: "black"}


@cache
def _long_enough(plies: int) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The puzzles with at least this many moves: a position from a real game, and a line that follows from it."""
    return tuple((p.fen, p.moves) for p in load_puzzles().all if len(p.moves) >= plies)


@dataclass(frozen=True)
class _Followed:
    """A line played out, with what happened on the way."""

    start: chess.Board
    end: chess.Board
    line: tuple[chess.Move, ...]
    notation: tuple[str, ...]  # as the line is written: Black's moves carry a number only at its start
    numbered: tuple[str, ...]  # every move with its number, for naming one on its own
    paths: dict[chess.Square, list[chess.Square]]  # each piece still there that moved, by its first square
    captures: tuple[chess.Square | None, ...]  # where each move took something, if it did
    en_passant: bool
    promoted: bool


def _follow(start: chess.Board, line: Iterable[chess.Move]) -> _Followed:
    board, line = start.copy(stack=False), tuple(line)
    notation: list[str] = []
    numbers: list[str] = []
    captures: list[chess.Square | None] = []
    paths = {square: [square] for square in board.piece_map()}  # by the square each piece is on now
    en_passant = promoted = False
    for move in line:
        numbers.append(numbered_san(board, move))
        notation.append(numbers[-1] if board.turn == chess.WHITE or not notation else board.san(move))
        captures.append(move.to_square if board.is_capture(move) else None)
        promoted |= move.promotion is not None
        if board.is_en_passant(move):
            en_passant = True
            del paths[chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))]
        if board.is_castling(move):
            rank, short = chess.square_rank(move.from_square), board.is_kingside_castling(move)
            rook = paths.pop(chess.square(7 if short else 0, rank))
            paths[chess.square(5 if short else 3, rank)] = [*rook, chess.square(5 if short else 3, rank)]
        paths[move.to_square] = [*paths.pop(move.from_square), move.to_square]
        board.push(move)
    moved = {path[0]: path for path in paths.values() if len(path) > 1}
    return _Followed(start, board, line, tuple(notation), tuple(numbers), moved, tuple(captures), en_passant, promoted)


def _attacked(board: chess.Board, color: chess.Color) -> list[chess.Square] | None:
    """`color`'s pieces that are attacked and not guarded, or None if a check or a pin leaves any doubt about it."""
    if board.is_check() or not _defence_is_clear(board):
        return None
    loose, takes = undefended(board, color), capturable(board, color)
    if any(bool(board.attackers(not color, square)) != (square in takes) for square in loose):
        return None  # attacked, but only by something that's pinned
    return [square for square in loose if square in takes]


def _asked(ask: str, f: _Followed, level: int, rng: random.Random) -> tuple[str, str, list[str], str, str | None] | None:
    """The kind of question, its prompt, answer and explanation, and whose pieces it's about. None if the line doesn't
    suit it, or leaves the answer in doubt."""
    end = f.end
    if ask in ("piece", "again"):
        if f.promoted:
            return None  # "the pawn from b7" would be a queen by now
        suits = (lambda n: n == 1) if ask == "piece" else (lambda n: n >= (3 if level == LEVELS else 2))
        paths = [p for p in f.paths.values() if suits(len(p) - 1) and p[0] != p[-1]]
        if not paths:
            return None
        path = [chess.square_name(s) for s in rng.choice(paths)]
        name = f"the {PIECE_NAMES[end.piece_type_at(chess.parse_square(path[-1]))]} from {path[0]}"
        return "square", f"Where does {name} end up?", [path[-1]], f"T{name[1:]} ends up on {path[-1]}: {' – '.join(path)}.", None
    if ask in ("taken", "retaken"):
        if f.en_passant:
            return None  # the pawn that's taken isn't where the taker lands
        if ask == "taken":
            squares = [s for s in f.captures if s is not None]
            if len(squares) != 1:
                return None
            by = f.numbered[f.captures.index(squares[0])]
            square = chess.square_name(squares[0])
            return "square", "One thing is taken along the way. On which square?", [square], f"The capture is on {square}: {by}.", None
        back = [i for i in range(1, len(f.line)) if f.captures[i] is not None and f.captures[i] == f.captures[i - 1]]
        if len({f.captures[i] for i in back}) != 1:
            return None
        square = chess.square_name(f.captures[back[0]])
        return ("square", "Something is taken and at once taken back. On which square?", [square],
                f"It's on {square}: {f.numbered[back[0] - 1]}, then {f.numbered[back[0]]}.", None)
    if ask in ("check", "uncovered"):
        checkers = list(end.checkers())
        if len(checkers) != 1 or (ask == "uncovered" and checkers[0] == f.line[-1].to_square):
            return None
        square = chess.square_name(checkers[0])
        side = _SIDES[end.turn].capitalize()
        return ("square", f"{side} ends up in check. Where is the piece that's giving it?", [square],
                f"{side}'s king is in check from {_name(end, square)}.", None)
    # The rest are about everything on the board, and have to have changed: otherwise the board in front of the student
    # already shows the answer.
    if ask == "captures":
        color = not end.turn
        found = _found("captures", end, _PositionLevel())
        before, most = names(capturable(f.start, color)), 5
    else:
        color = rng.choice((chess.WHITE, chess.BLACK))
        if ask == "attacked":
            squares = _attacked(end, color)
            was = [s for s in undefended(f.start, color) if f.start.attackers(not color, s)]
        else:
            squares = undefended(end, color) if _defence_is_clear(end) else None
            was = undefended(f.start, color)
        found, before, most = None if squares is None else names(squares), names(was or ()), 4 if ask == "loose" else 3
    if not found or found == before or len(found) > most:
        return None
    whose, them = _SIDES[color], _SIDES[not color].capitalize()
    side, listed = whose.capitalize(), _join([_name(end, s) for s in found])
    if ask == "captures":
        return ("squares", f"It's {them}'s move at the end. Tap everything {them} could take.", found,
                f"{them} could take {listed}.", whose)
    if ask == "loose":
        return ("squares", f"At the end, tap every {side} piece that nothing is guarding. (Not pawns.)", found,
                f"Nothing guards {listed}.", whose)
    if level == 3:
        prompt = f"One of {side}'s pieces ends up attacked and not guarded. Tap it. (Not pawns.)" if len(found) == 1 \
            else f"{_NUMBERS[len(found)].capitalize()} of {side}'s pieces end up attacked and not guarded. Tap them. (Not pawns.)"
    else:
        prompt = f"At the end, tap every {side} piece that's attacked and not guarded. (Not pawns.)"
    return "squares", prompt, found, f"{them} attacks {listed}, and nothing guards {'it' if len(found) == 1 else 'them'}.", whose


def _follow_question(level: int, rng: random.Random) -> Question:
    shortest, longest, asks = _FOLLOW[level]
    ask = rng.choice(asks)  # chosen first, so the rarer questions come up as often as the others
    while True:
        plies = rng.randint(shortest, longest)
        fen, moves = rng.choice(_long_enough(plies))
        skip = rng.randint(0, len(moves) - plies)
        start = chess.Board(fen)
        for uci in moves[:skip]:
            start.push_uci(uci)
        start.clear_stack()
        followed = _follow(start, (chess.Move.from_uci(uci) for uci in moves[skip:skip + plies]))
        asked = _asked(ask, followed, level, rng)
        if asked is not None:
            break
    kind, prompt, answer, told, whose = asked
    return Question(
        "follow", level, kind, prompt, tuple(answer), fen=start.fen(), side=_SIDES[start.turn],
        count=len(answer) if ask == "attacked" and level == 3 else None,
        line=tuple(m.uci() for m in followed.line), notation=followed.notation, ask=ask, whose=whose, told=told,
    )


def final_board(q: Question) -> chess.Board:
    """The position a question is about: after its line, if it has one."""
    board = chess.Board(q.fen)
    for uci in q.line:
        board.push_uci(uci)
    return board


def question(drill: str, level: int, rng: random.Random) -> Question:
    """A question for a drill at a level (1 to 5), from a seeded random generator."""
    if drill not in DRILLS_BY_ID:
        raise ValueError(f"Unknown drill {drill!r}")
    if not 1 <= level <= LEVELS:
        raise ValueError(f"There's no level {level}")
    make: Callable[[int, random.Random], Question] | None = {
        "squares": _square_question, "names": _name_question, "colours": _colour_question, "knight": _knight_question,
        "follow": _follow_question,
    }.get(drill)
    return make(level, rng) if make else _position_question(drill, level, rng)


def questions(drill: str, level: int, rng: random.Random, n: int = 40) -> list[Question]:
    """Enough different questions for a run (fewer than `n` only if there aren't that many)."""
    made: dict[tuple, Question] = {}
    for _ in range(n * 20):
        q = question(drill, level, rng)
        made.setdefault((q.prompt, q.fen, q.side, q.target, q.avoid), q)
        if len(made) == n:
            break
    return list(made.values())


# ----------------------------------------------------------------------------------------------- answers


def _name(board: chess.Board, square: str) -> str:
    piece = board.piece_at(chess.parse_square(square))
    return f"the {PIECE_NAMES[piece.piece_type]} on {square}" if piece else square


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def guarded_by(board: chess.Board, square: str) -> str | None:
    """'the pawn on g7': something guarding the piece on `square`, the least valuable first."""
    piece = board.piece_at(chess.parse_square(square))
    guards = board.attackers(piece.color, chess.parse_square(square)) if piece else ()
    if not guards:
        return None
    return _name(board, chess.square_name(min(guards, key=lambda s: board.piece_type_at(s))))


def _explain(q: Question, missed: list[str], extra: list[str]) -> str:
    """One specific thing about a wrong answer to a position question."""
    board = final_board(q)
    if q.drill == "follow" and extra:
        return _explain_followed(q, board, extra[0])
    if q.drill == "checks":
        if extra:
            move = chess.Move.from_uci(extra[0])
            return f"{board.san(move)} isn't check." if move in board.legal_moves else "That move isn't legal."
        return f"You missed {_join([board.san(chess.Move.from_uci(u)) for u in missed])}."
    if extra:
        piece = board.piece_at(chess.parse_square(extra[0]))
        name = _name(board, extra[0])
        if piece is None:
            return f"There's nothing on {extra[0]}."
        if q.drill == "captures":
            return f"Nothing can take {name}."
        if piece.piece_type == chess.KING:
            return "Kings don't count here: they can't be taken."
        guard = guarded_by(board, extra[0])
        if guard is None:
            return f"{name[0].upper()}{name[1:]} doesn't count here."
        return f"{name[0].upper()}{name[1:]} is guarded by {guard}."
    return f"You missed {_join([_name(board, s) for s in missed])}."


def _explain_followed(q: Question, end: chess.Board, square: str) -> str:
    """Why a square isn't an answer once the moves have been played."""
    piece, name = end.piece_at(chess.parse_square(square)), _name(end, square)
    if piece is None:
        return f"There's nothing on {square} at the end."
    if _SIDES[piece.color] != q.whose:
        return f"{name[0].upper()}{name[1:]} is {_SIDES[piece.color].capitalize()}'s."
    if q.ask == "captures":
        return f"Nothing can take {name}."
    if piece.piece_type == chess.KING:
        return "Kings don't count here: they can't be taken."
    if piece.piece_type == chess.PAWN:
        return "Pawns don't count here."
    guard = guarded_by(end, square)
    return f"{name[0].upper()}{name[1:]} is guarded by {guard}." if guard else f"Nothing attacks {name}."


def check(q: Question, given: Iterable[str]) -> Verdict:
    """Mark an answer: a list of what was tapped, picked or played (see Question)."""
    answers = list(dict.fromkeys(given))
    if q.kind == "route":
        return _check_route(q, list(given) if not isinstance(given, list) else given)
    found = tuple(a for a in q.answer if a in answers)
    missed = [a for a in q.answer if a not in answers]
    extra = [a for a in answers if a not in q.answer]
    if not missed and not extra:
        message = "Right."
    elif q.kind in ("squares", "moves"):
        message = _explain(q, missed, extra)
    elif q.kind == "square":
        message = f"That's {extra[0]}." if extra else "No square tapped."
        if q.told:
            message = f"{message} {q.told}"
    elif q.kind == "name":
        message = f"It's {q.answer[0]}."
    else:
        message = f"No, it's {q.answer[0]}." if q.level <= 2 else f"No, the answer is {q.answer[0]}. {_shades(q.prompt)}"
    return Verdict(not missed and not extra, found, tuple(missed), tuple(extra), message)


def notes(q: Question) -> dict[str, str]:
    """For a position question answered by tapping: what to say about each piece that isn't an answer. Sent along
    with the question, so a wrong tap is explained at once. After a line of moves an empty square needs a word too: the
    student can't see that it's empty."""
    if q.kind != "squares":
        return {}
    squares = chess.SQUARE_NAMES if q.line else names(chess.Board(q.fen).piece_map())
    return {s: _explain(q, [], [s]) for s in squares if s not in q.answer}


def _shades(prompt: str) -> str:
    """'a1 is dark and h7 is light.', for the two squares a question names."""
    one, two = [w.strip("?,.") for w in prompt.split() if w.strip("?,.") in chess.SQUARE_NAMES]
    return f"{one} is {shade(chess.parse_square(one))} and {two} is {shade(chess.parse_square(two))}."


def _check_route(q: Question, squares: list[str]) -> Verdict:
    """A route may start with the knight's own square or its first stop."""
    route = squares if squares[:1] == [q.start] else [q.start, *squares]
    steps = [chess.parse_square(s) for s in route]

    def wrong(message: str) -> Verdict:
        return Verdict(False, (), q.answer, tuple(squares), message)

    for a, b in zip(steps, steps[1:]):
        if b not in chess.SquareSet(chess.BB_KNIGHT_ATTACKS[a]):
            return wrong(f"A knight can't go from {chess.square_name(a)} to {chess.square_name(b)}.")
        if chess.square_name(b) in q.avoid:
            return wrong(f"{chess.square_name(b)} is one of the squares to stay off.")
    if route[-1] != q.target:
        return wrong(f"That stops on {route[-1]}, not {q.target}.")
    taken = len(steps) - 1
    if taken > q.moves:
        return wrong(f"That gets there in {taken}, but it can be done in {q.moves}: {' - '.join(q.answer)}.")
    return Verdict(True, tuple(route), (), (), "Right.")


# ---------------------------------------------------------------------------------------------- progress


@dataclass
class DrillProgress:
    level: int = 1  # the level the next run is played at
    best: dict[str, int] = field(default_factory=dict)  # level (as text, for JSON) -> best score
    runs: int = 0
    last: str | None = None  # ISO time, UTC


@dataclass(frozen=True)
class RunResult:
    drill: str
    level: int  # the level that was played
    right: int
    wrong: int
    score: int
    best: int  # the best score at this level, this run included
    new_best: bool
    next_level: int
    message: str


def next_level(drill: Drill, current: int, played: int, right: int, wrong: int) -> int:
    """The level for the next run. Reaching the drill's goal at your level (or a harder one) moves you up;
    getting fewer than six in ten right moves you down. Playing an easier level for fun changes nothing."""
    answered = right + wrong
    if played >= current and right - wrong >= drill.goal:
        return min(LEVELS, played + 1)
    if played == current and answered >= 5 and right < 0.6 * answered:
        return max(1, current - 1)
    return current


class VisionStore:
    """The student's levels and best scores, in progress/vision.json."""

    def __init__(self, path: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        # Drills this version doesn't have (a newer one wrote them) stay in the file as they are.
        self._others: dict[str, Any] = {}
        self.drills: dict[str, DrillProgress] = opened(path, {}, self._read)

    def _read(self, data: dict[str, Any]) -> dict[str, DrillProgress]:
        drills = data.get("drills", {})
        known = {i: fill(DrillProgress, d) for i, d in drills.items() if i in DRILLS_BY_ID}
        self._others = {i: d for i, d in drills.items() if i not in DRILLS_BY_ID}
        return known

    def progress(self, drill: str) -> DrillProgress:
        return self.drills.get(drill) or DrillProgress()

    def record(self, drill: str, level: int, right: int, wrong: int) -> RunResult:
        """Save a finished run: its score, whether it's a best, and the level for next time."""
        if drill not in DRILLS_BY_ID or not 1 <= level <= LEVELS or right < 0 or wrong < 0:
            raise ValueError("That isn't a run of a drill")
        d, p = DRILLS_BY_ID[drill], self.drills.setdefault(drill, DrillProgress())
        score = max(0, right - wrong)
        before = p.best.get(str(level))
        new_best = score > 0 and (before is None or score > before)
        p.best[str(level)] = max(score, before or 0)
        current, p.level = p.level, next_level(d, p.level, level, right, wrong)
        p.runs += 1
        p.last = iso(self.clock())
        drills = self._others | {i: asdict(x) for i, x in self.drills.items()}
        write_json(self.path, {"version": 1, "drills": drills})
        if p.level > current:
            message = f"You reached the goal, so you're ready for level {p.level}."
        elif p.level < current:
            message = f"Back to level {p.level} for now. Take your time: right answers count more than quick ones."
        elif level == LEVELS and score >= d.goal:
            message = "That's the top level, and you've got it."
        elif level < current:
            message = f"You're on level {current} for this one."
        else:
            message = f"{d.goal} points moves you up a level." if level < LEVELS else f"The goal here is {d.goal} points."
        return RunResult(drill, level, right, wrong, score, p.best[str(level)], new_best, p.level, message)

    def summary(self) -> list[dict[str, Any]]:
        """Every drill with where the student is up to, for the drills page."""
        return [asdict(d) | asdict(self.progress(d.id)) for d in DRILLS]


def suggested_drill(store: VisionStore) -> dict[str, Any]:
    """The drill to do next: one that hasn't been tried, in the order above, then the one left longest (by day),
    the lowest level first."""
    def order(drill: Drill):
        p = store.progress(drill.id)
        return (p.last is not None, local_day(p.last).isoformat() if p.last else "", p.level)

    drill = min(DRILLS, key=order)
    minutes = max(1, round(drill.seconds / 60))
    return {"id": drill.id, "title": drill.title, "why": drill.why, "minutes": minutes,
            "level": store.progress(drill.id).level}
