"""Fundamentals: short interactive lessons on what really decides games between beginners.

A lesson is a JSON file in data/lessons/, and order.json there puts them in order, in parts. Each is a line on why
it matters, a few steps, mostly doing and not reading, and a takeaway. A step is one of:

    read     a position and a sentence or two
    squares  tap every square or piece that fits. What fits is a rule (see RULES), worked out by python-chess
    choice   a question with one right answer; an option may be a move, to be shown on the board
    move     find the move, or one of several good ones. The reply may then be played, and the student goes on

Any step can draw on its board what its words say, so a beginner sees it and doesn't have to work it out: `arrows`
("b6f2": a line from the piece on b6 to f2, for "the bishop is aimed at f2") and `marks` (squares picked out). A
line has to be true on the board (see `line_kind`), and never shows the answer.

Written text is checked: tools/check_lessons.py goes through every claim, move and answer with Stockfish and
python-chess, and works out what's wrong with every other legal move, so any wrong answer gets its own reply. Those
replies are in replies.json, along with a fingerprint of each lesson as it was when it passed. A lesson that has
been changed since then fails its test until it's checked again.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import chess

from .facts import PIECE_NAMES
from .grading import PIECE_VALUES
from .storage import fill, iso, opened, read_json, write_json
from .vision import capturable, checking_moves, guarded_by, names, undefended

DATA = Path(__file__).resolve().parents[1] / "data" / "lessons"
STEP_TYPES = frozenset({"read", "squares", "choice", "move"})
COLORS = {"white": chess.WHITE, "black": chess.BLACK}


# ------------------------------------------------------------------------------ what `squares` steps ask for


def exchange(board: chess.Board, move: chess.Move) -> int:
    """What a capture wins or loses, in pawns, if both sides then keep taking on that square for as long as it
    pays: 2 for a knight taken by a pawn that's taken back, -2 for a knight taking a guarded pawn."""
    taken = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
    gain = PIECE_VALUES.get(taken, 0)
    after = board.copy(stack=False)
    after.push(move)
    takes_back = [m for m in after.legal_moves if m.to_square == move.to_square]
    if not takes_back:
        return gain
    cheapest = min(takes_back, key=lambda m: PIECE_VALUES.get(after.piece_type_at(m.from_square), 100))
    return gain - max(0, exchange(after, cheapest))


def in_danger(board: chess.Board, color: chess.Color) -> list[chess.Square]:
    """`color`'s pieces that the other side could take and come out ahead, on that square alone."""
    b = board.copy(stack=False)
    b.turn, b.ep_square = not color, None
    return sorted({m.to_square for m in b.legal_moves if b.is_capture(m) and exchange(b, m) > 0})


def _passed(board: chess.Board, square: chess.Square, color: chess.Color) -> bool:
    file, rank = chess.square_file(square), chess.square_rank(square)
    ahead = range(rank + 1, 8) if color == chess.WHITE else range(rank - 1, -1, -1)
    stoppers = board.pieces(chess.PAWN, not color)
    return not any(chess.square(f, r) in stoppers for f in range(max(0, file - 1), min(7, file + 1) + 1) for r in ahead)


def _isolated(board: chess.Board, square: chess.Square, color: chess.Color) -> bool:
    file = chess.square_file(square)
    return not any(abs(chess.square_file(s) - file) == 1 for s in board.pieces(chess.PAWN, color))


def _pawns(board: chess.Board, color: chess.Color, fits: Callable) -> list[chess.Square]:
    return [s for s in board.pieces(chess.PAWN, color) if fits(board, s, color)]


def _undeveloped(board: chess.Board, color: chess.Color) -> list[chess.Square]:
    home = {chess.KNIGHT: (chess.B1, chess.G1), chess.BISHOP: (chess.C1, chess.F1)}
    squares = ((s if color else chess.square_mirror(s), kind) for kind, at in home.items() for s in at)
    return [s for s, kind in squares if board.piece_at(s) == chess.Piece(kind, color)]


def _destinations(board: chess.Board, square: chess.Square) -> list[chess.Square]:
    """Where the piece on `square` can legally go, whoever's turn it is."""
    b = board.copy(stack=False)
    b.turn = board.color_at(square)
    return sorted({m.to_square for m in b.legal_moves if m.from_square == square})


def _forks(board: chess.Board, square: chess.Square) -> list[chess.Square]:
    """Where the piece on `square` can go to attack the king and the queen or a rook at once."""
    color, found = board.color_at(square), []
    for to in _destinations(board, square):
        b = board.copy(stack=False)
        b.turn = color
        b.push(chess.Move(square, to))
        hit = {b.piece_type_at(s) for s in b.attacks(to) if b.color_at(s) == (not color)}
        if chess.KING in hit and hit & {chess.QUEEN, chess.ROOK}:
            found.append(to)
    return found


def _uncovers(board: chess.Board) -> set[chess.Square]:
    found = set()
    for move in checking_moves(board):
        b = board.copy(stack=False)
        b.push(move)
        if any(s != move.to_square for s in b.checkers()):
            found.add(move.from_square)
    return found


def _open_files(board: chess.Board) -> set[int]:
    return set(range(8)) - {chess.square_file(s) for s in board.pieces(chess.PAWN, True) | board.pieces(chess.PAWN, False)}


def _shield(board: chess.Board, color: chess.Color) -> list[chess.Square]:
    """The pawns on the two ranks in front of the king, on its own file and the files next to it."""
    king = board.king(color)
    step = 1 if color == chess.WHITE else -1
    return [
        s for s in board.pieces(chess.PAWN, color)
        if abs(chess.square_file(s) - chess.square_file(king)) <= 1
        and (chess.square_rank(s) - chess.square_rank(king)) * step in (1, 2)
    ]


def _on_colour_of(board: chess.Board, square: chess.Square) -> list[chess.Square]:
    """The pawns of the bishop's own side that stand on the colour it moves on."""
    mine = chess.BB_LIGHT_SQUARES if chess.BB_SQUARES[square] & chess.BB_LIGHT_SQUARES else chess.BB_DARK_SQUARES
    return [s for s in board.pieces(chess.PAWN, board.color_at(square)) if chess.BB_SQUARES[s] & mine]


_C, _S = COLORS.__getitem__, chess.parse_square

# What a `squares` step can ask for. A rule is written "name" or "name:argument:argument", e.g. "attackers:white:e5".
RULES: dict[str, Callable[..., Any]] = {
    "undefended": lambda b, c: undefended(b, _C(c)),
    "undefended_all": lambda b, c: undefended(b, _C(c), pawns=True),
    "attackers": lambda b, c, s: b.attackers(_C(c), _S(s)),  # the pieces of a colour that guard or attack a square
    "capturable": lambda b, c: capturable(b, _C(c)),
    "in_danger": lambda b, c: in_danger(b, _C(c)),
    "destinations": lambda b, s: _destinations(b, _S(s)),
    "forks": lambda b, s: _forks(b, _S(s)),
    "pinned": lambda b, c: [s for s in b.piece_map() if b.color_at(s) == _C(c) and b.is_pinned(_C(c), s)],
    "checks": lambda b: {m.to_square for m in checking_moves(b)},
    "checkers": lambda b: {m.from_square for m in checking_moves(b)},  # the pieces that could give check
    "uncovers": lambda b: _uncovers(b),  # the pieces that could move and leave a check from the piece behind
    "undeveloped": lambda b, c: _undeveloped(b, _C(c)),
    "worth_more": lambda b, c, v: [
        s for s, p in b.piece_map().items() if p.color == _C(c) and PIECE_VALUES.get(p.piece_type, 0) > int(v)
    ],
    "passed": lambda b, c: _pawns(b, _C(c), _passed),
    "isolated": lambda b, c: _pawns(b, _C(c), _isolated),
    "shield": lambda b, c: _shield(b, _C(c)),
    "colour_of": lambda b, s: _on_colour_of(b, _S(s)),
    "rooks_on_open_files": lambda b, c: [
        s for s in b.pieces(chess.ROOK, _C(c)) if chess.square_file(s) in _open_files(b)
    ],
    "open_file_squares": lambda b: [s for s in range(64) if chess.square_file(s) in _open_files(b)],
    "centre": lambda b: [chess.D4, chess.E4, chess.D5, chess.E5],
}


def rule_squares(rule: str, board: chess.Board) -> list[str]:
    """The squares that fit a rule in a position."""
    name, *args = rule.split(":")
    return names(RULES[name](board, *args))


def _named(board: chess.Board, square: str) -> str:
    piece = board.piece_at(_S(square))
    return f"the {PIECE_NAMES[piece.piece_type]} on {square}" if piece else square


def _why_not(rule: str, board: chess.Board, square: str) -> str:
    """Why a tapped square doesn't fit the rule, in a sentence."""
    name, *args = rule.split(":")
    piece, what = board.piece_at(_S(square)), _named(board, square)
    What = what[0].upper() + what[1:]
    on_pieces = name not in ("destinations", "forks", "checks", "centre", "open_file_squares")
    if on_pieces and piece is None:
        return f"There's nothing on {square}."
    if on_pieces and args and args[0] in COLORS and piece.color != _C(args[0]):
        return f"{What} is {'White' if piece.color else 'Black'}'s. Look for {args[0].capitalize()}'s."
    if name.startswith("undefended"):
        guard = guarded_by(board, square)
        if piece.piece_type == chess.KING:
            return "The king can't be taken, so it doesn't count."
        return f"{What} is guarded by {guard}." if guard else f"{What} is a pawn. Only pieces count here."
    if name == "attackers":
        return f"{What} doesn't reach {args[1]}."
    if name == "capturable":
        return f"Nothing can take {what}."
    if name == "in_danger":
        if piece.piece_type == chess.KING:
            return "The king can't be taken, so it doesn't count."
        if _S(square) not in capturable(board, piece.color):
            return f"Nothing is attacking {what}."
        return f"{What} can be taken, but whoever takes it loses at least as much when it's taken back."
    if name in ("destinations", "forks"):
        mover = _named(board, args[0])
        if _S(square) not in _destinations(board, _S(args[0])):
            return f"{mover[0].upper()}{mover[1:]} can't go to {square}."
        return f"From {square} it doesn't attack both."
    if name == "pinned":
        return f"{What} isn't pinned to its king: it's free to move."
    if name == "uncovers":
        return f"Moving {what} doesn't uncover a check."
    if name in ("checks", "checkers"):
        return f"There's no check {'to' if name == 'checks' else 'from'} {square}."
    if name == "undeveloped":
        minor = piece.piece_type in (chess.KNIGHT, chess.BISHOP)
        return f"{What} has already moved." if minor else "Only knights and bishops count here."
    if name == "worth_more":
        return f"A {PIECE_NAMES[piece.piece_type]} isn't worth more than that."
    if piece is not None and name in ("passed", "isolated", "shield", "colour_of") and piece.piece_type != chess.PAWN:
        return "Only pawns count here."
    if name == "passed":
        return f"An enemy pawn can still block or take {what}."
    if name == "isolated":
        return f"{What} has a friendly pawn on the file next to it."
    if name == "shield":
        return f"{What} is too far from the king to shelter it."
    if name == "colour_of":
        return f"{What} is on the other colour." if piece.color == board.color_at(_S(args[0])) else f"{What} is the other side's."
    if name == "rooks_on_open_files":
        return f"There's a pawn on the {square[0]}-file, so it isn't open." if piece.piece_type == chess.ROOK else "Only rooks count here."
    if name == "open_file_squares":
        return f"There's a pawn on the {square[0]}-file."
    return f"{square} isn't one of them."


# ---------------------------------------------------------------------------------------------- lessons


@dataclass(frozen=True)
class Turn:
    """One move the student has to find. The moves are UCI."""

    accept: tuple[str, ...]
    prompt: str
    hint: str
    right: str  # said when it's found
    reply: str | None = None  # the opponent's answer, played straight after
    wrong: dict[str, str] = field(default_factory=dict)  # written replies to likely wrong moves


@dataclass(frozen=True)
class Option:
    text: str
    reply: str
    move: str | None = None  # UCI, when the option is a move


@dataclass(frozen=True)
class Step:
    type: str
    fen: str
    side: str  # whose side of the board the student sees it from
    text: str = ""  # `read`: what it says. Otherwise the question
    arrows: tuple[str, ...] = ()  # "e2e4"
    marks: tuple[str, ...] = ()  # highlighted squares
    hint: str = ""
    right: str = ""
    rule: str | None = None
    answer: tuple[str, ...] = ()  # `squares`: the squares. `choice`: the right option's number, as text
    options: tuple[Option, ...] = ()
    turns: tuple[Turn, ...] = ()


@dataclass(frozen=True)
class Lesson:
    id: str
    title: str
    why: str
    minutes: int
    takeaway: str
    part: str
    steps: tuple[Step, ...]
    themes: tuple[str, ...] = ()  # tactics themes (Lichess tag names) the lesson teaches


@dataclass(frozen=True)
class StepResult:
    correct: bool
    done: bool  # the step is finished; if correct and not done, there's another move to find
    message: str
    fen: str  # the position to show now
    played: tuple[str, ...] = ()  # `move`: every move from the step's position to `fen` (UCI)
    prompt: str | None = None  # the next move's question and hint, if there's another to find
    hint: str | None = None
    refutation: str | None = None  # after a wrong move: the opponent's best answer (UCI, on the board after it)
    found: tuple[str, ...] = ()  # `squares`: right ones tapped, ones not tapped, and wrong ones tapped
    missed: int = 0
    extra: tuple[str, ...] = ()


def _step(data: dict[str, Any], where: str) -> Step:
    if data["type"] not in STEP_TYPES:
        raise ValueError(f"{where}: unknown step type {data['type']!r}")
    board = chess.Board(data["fen"])
    turns = []
    line = board.copy(stack=False)
    for t in data.get("turns", []):
        accept = tuple(line.parse_san(san).uci() for san in t["accept"])
        wrong = {line.parse_san(san).uci(): text for san, text in t.get("wrong", {}).items()}
        line.push_uci(accept[0])
        reply = line.push_san(t["reply"]).uci() if t.get("reply") else None
        turns.append(Turn(accept, t["prompt"], t["hint"], t["right"], reply, wrong))
    options = tuple(
        Option(o["text"], o["reply"], board.parse_san(o["move"]).uci() if "move" in o else None)
        for o in data.get("options", [])
    )
    answer = data.get("answer", ())
    return Step(
        type=data["type"], fen=data["fen"],
        side=data.get("side", "white" if board.turn == chess.WHITE else "black"),
        text=data.get("text", turns[0].prompt if turns else ""),
        arrows=tuple(data.get("arrows", ())), marks=tuple(data.get("marks", ())),
        hint=data.get("hint", turns[0].hint if turns else ""), right=data.get("right", ""), rule=data.get("rule"),
        answer=(str(answer),) if isinstance(answer, int) else tuple(answer), options=options, turns=tuple(turns),
    )


def parse(data: dict[str, Any], part: str = "") -> Lesson:
    return Lesson(
        id=data["id"], title=data["title"], why=data["why"], minutes=data["minutes"], takeaway=data["takeaway"], part=part,
        steps=tuple(_step(s, f"{data['id']} step {i + 1}") for i, s in enumerate(data["steps"])),
        themes=tuple(data.get("themes", ())),
    )


@cache
def lessons() -> tuple[Lesson, ...]:
    """Every lesson, in the order they're meant to be done."""
    parts = json.loads((DATA / "order.json").read_text(encoding="utf-8"))["parts"]
    return tuple(
        parse(json.loads((DATA / f"{i}.json").read_text(encoding="utf-8")), part["title"])
        for part in parts for i in part["lessons"]
    )


def lesson(lid: str) -> Lesson | None:
    return next((x for x in lessons() if x.id == lid), None)


def lesson_for_theme(theme: str) -> Lesson | None:
    """The lesson that teaches a tactics theme ("fork", "pin", "backRankMate", ...), if one does."""
    return next((x for x in lessons() if theme in x.themes), None)


def line_kind(board: chess.Board, arrow: str) -> str | None:
    """What a line drawn on a step's board shows, or None when it shows nothing that's true there.

    "attacks"  the piece it starts from attacks that square, or the enemy piece on it
    "guards"   it guards the piece of its own side that stands there
    "moves"    it could move there, were it that side's turn: a pawn's step forward, castling
    "through"  a rook, bishop or queen looks that way, past whatever stands between: a pin, a skewer
    "heads"    a pawn's way up its own file, however far: where a passed pawn is going
    """
    if len(arrow) != 4:
        return None
    start, end = chess.parse_square(arrow[:2]), chess.parse_square(arrow[2:])
    piece = board.piece_at(start)
    if piece is None or start == end:
        return None
    if end in board.attacks(start):
        there = board.piece_at(end)
        return "guards" if there is not None and there.color == piece.color else "attacks"
    mover = board.copy(stack=False)
    mover.turn = piece.color
    if any(m.from_square == start and m.to_square == end for m in mover.legal_moves):
        return "moves"
    alone = chess.Board(None)
    alone.set_piece_at(start, piece)
    if piece.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN) and end in alone.attacks(start):
        return "through"
    forward = (chess.square_rank(end) - chess.square_rank(start)) * (1 if piece.color else -1)
    if piece.piece_type == chess.PAWN and chess.square_file(start) == chess.square_file(end) and forward > 0:
        return "heads"
    return None


def public_step(step: Step) -> dict[str, Any]:
    """A step as the page gets it: everything but the answer."""
    data = {"type": step.type, "fen": step.fen, "side": step.side, "text": step.text, "arrows": list(step.arrows),
            "marks": list(step.marks), "hint": step.hint}
    if step.type == "squares":
        data["count"] = len(step.answer)
    elif step.type == "choice":
        data["options"] = [{"text": o.text, "move": o.move} for o in step.options]
    elif step.type == "move":
        data["moves"] = len(step.turns)
    return data


# ---------------------------------------------------------------------------------------------- answers


def fingerprint(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:16]


@cache
def _replies() -> dict[str, dict[str, list[str | None]]]:
    """What to say to each wrong move: "lesson/step/turn" -> {move: [the opponent's answer, what to say]}."""
    return read_json(DATA / "replies.json", {}).get("replies", {})


def _check_move(step: Step, moves: list[str], key: str) -> StepResult:
    if not 0 < len(moves) <= len(step.turns):
        raise ValueError("Expected the moves made in this step so far, ending with the new one")
    board, played = chess.Board(step.fen), []
    for i, uci in enumerate(moves):
        turn, last = step.turns[i], i == len(moves) - 1
        if chess.Move.from_uci(uci) not in board.legal_moves:
            raise ValueError(f"{uci} isn't legal here")
        if uci not in turn.accept:
            if not last:
                raise ValueError(f"{uci} wasn't the right move")
            refutation, said = _replies().get(f"{key}/{i}", {}).get(uci, (None, None))
            message = turn.wrong.get(uci) or said or "There's something better. Look again."
            return StepResult(False, False, message, board.fen(), tuple(played), turn.prompt, turn.hint, refutation)
        for move in (uci, turn.reply):
            if move is not None:
                board.push_uci(move)
                played.append(move)
    if len(moves) == len(step.turns):
        return StepResult(True, True, turn.right, board.fen(), tuple(played))
    following = step.turns[len(moves)]
    return StepResult(True, False, turn.right, board.fen(), tuple(played), following.prompt, following.hint)


def _check_squares(step: Step, tapped: list[str]) -> StepResult:
    board = chess.Board(step.fen)
    found = tuple(s for s in step.answer if s in tapped)
    extra = tuple(s for s in dict.fromkeys(tapped) if s not in step.answer)
    missed = len(step.answer) - len(found)
    if extra:
        message = _why_not(step.rule, board, extra[0])
    elif missed:
        message = f"Good so far. There {'is one' if missed == 1 else f'are {missed}'} more."
    else:
        message = step.right
    done = not extra and not missed
    return StepResult(done, done, message, step.fen, found=found, missed=missed, extra=extra)


def check(lesson: Lesson, index: int, answer: Any) -> StepResult:
    """Mark an answer to a step.

    read     anything: it's done
    squares  a list of the squares tapped
    choice   the option's number, from 0
    move     a list of the student's own moves in this step so far (UCI), ending with the new one
    """
    if not 0 <= index < len(lesson.steps):
        raise ValueError(f"{lesson.id} has no step {index}")
    step = lesson.steps[index]
    if step.type == "read":
        return StepResult(True, True, "", step.fen)
    if step.type == "squares":
        return _check_squares(step, [chess.square_name(chess.parse_square(s)) for s in answer])
    if step.type == "choice":
        if not isinstance(answer, int) or not 0 <= answer < len(step.options):
            raise ValueError("Expected the number of an option")
        right = str(answer) in step.answer
        return StepResult(right, right, step.options[answer].reply, step.fen)
    return _check_move(step, list(answer), f"{lesson.id}/{index}")


def solution(lesson: Lesson, index: int, turn: int = 0) -> list[str]:
    """The answer, for "show me": squares, the option's number as text, or the moves that count (UCI)."""
    step = lesson.steps[index]
    return list(step.turns[turn].accept) if step.type == "move" else list(step.answer)


# --------------------------------------------------------------------------------------------- progress


@dataclass
class LessonProgress:
    step: int = 0  # where to pick it up again
    finished: str | None = None  # ISO times, UTC: the first time it was finished, and the last time it was opened
    last: str | None = None
    runs: int = 0  # times finished
    best: int | None = None  # the most steps right at the first try, in one run


class LessonStore:
    """The student's place in the lessons, in progress/lessons.json."""

    def __init__(self, path: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        self.lessons: dict[str, LessonProgress] = opened(
            path, {}, lambda data: {i: fill(LessonProgress, p) for i, p in data.get("lessons", {}).items()}
        )

    def _save(self) -> None:
        write_json(self.path, {"version": 1, "lessons": {i: asdict(p) for i, p in self.lessons.items()}})

    def progress(self, lid: str) -> LessonProgress:
        return self.lessons.get(lid) or LessonProgress()

    def at(self, lid: str, step: int) -> LessonProgress:
        """Remember the step a lesson has got to."""
        found = lesson(lid)
        if found is None or not 0 <= step < len(found.steps):
            raise ValueError(f"No step {step} in lesson {lid!r}")
        p = self.lessons.setdefault(lid, LessonProgress())
        p.step, p.last = step, iso(self.clock())
        self._save()
        return p

    def finish(self, lid: str, first_try: int | None = None) -> LessonProgress:
        """Record a finished lesson. `first_try`: how many steps were right at the first try."""
        if lesson(lid) is None:
            raise ValueError(f"No lesson {lid!r}")
        p = self.lessons.setdefault(lid, LessonProgress())
        p.step, p.last, p.runs = 0, iso(self.clock()), p.runs + 1
        p.finished = p.finished or p.last
        if first_try is not None:
            p.best = max(first_try, p.best or 0)
        self._save()
        return p

    def summary(self) -> list[dict[str, Any]]:
        """Every lesson in order, without its steps, with where the student is up to."""
        return [
            {"id": x.id, "title": x.title, "why": x.why, "minutes": x.minutes, "part": x.part,
             "steps": len(x.steps), "progress": asdict(self.progress(x.id))}
            for x in lessons()
        ]


def next_lesson(store: LessonStore) -> dict[str, Any] | None:
    """The first lesson that isn't finished, or None when they all are."""
    for x in lessons():
        if store.progress(x.id).finished is None:
            return {"id": x.id, "title": x.title, "why": x.why, "minutes": x.minutes}
    return None
