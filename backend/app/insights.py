"""What the student's games say about their play: a report on each game, and their weaknesses across all of them.

Everything here is worked out from the engine's review of a game (a MoveGrade for every move) and the rules of
chess. A mistake only gets a reason when that reason can be shown on the board: a piece that really can be won, a
fork that's really there in the engine's line. When nothing can be shown it says so ("quiet"), and when there are
too few games to be sure, it says that too.

A *game* is a dict as background.GameLibrary keeps it: id, color, outcome, clocks, ..., and `snapshot` (the review
the page shows). game_report(game) boils it down to a small *report*, and everything else (weaknesses, openings,
trend) is worked out from a list of reports.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, fields
from statistics import mean, stdev
from typing import Any

import chess

from .coach import material_phrase
from .facts import PIECE_NAMES, Reason, why_bad
from .grading import PIECE_VALUES, Eval, MoveGrade, numbered_san

# Goes up when a report's contents change, so stored ones are worked out again.
REPORT_VERSION = 2

PHASES = ("opening", "middlegame", "endgame")
OPENING_MOVES = 10  # the opening is each side's first ten moves
ENDGAME_PIECES = 6  # the endgame is six or fewer pieces left, both sides together, not counting kings and pawns

CLEAR_MISTAKES = frozenset({"mistake", "miss", "blunder"})
MATE_TO_FIND = 3  # a longer mate is a win the engine sees, not one the student missed
MATE_TO_FEAR = 5  # and a longer one against them isn't what was wrong with a move
WON, NOT_WON = 80.0, 60.0  # winning chances: a won position, and one that isn't any more
TURNING_SWING = 10.0  # a turning point changes the winning chances by at least this much
# A move is quick if it took no longer than this many seconds, in a game with at least that many on the clock.
QUICK = ((600, 5.0), (300, 3.0))
PLENTY_LEFT = 1 / 3  # and there was still this much of the starting time left

# How many games it takes before a pattern is more than a hint.
ENOUGH_GAMES = 10
ENOUGH_TIMES = 3  # and in how many of them it has to turn up
RECENT_GAMES = 50  # weaknesses come from the latest games, so old habits drop off the list
UNDECIDED = (10.0, 90.0)  # winning chances between these: the game is still open


# ------------------------------------------------------------------------------------------- accuracy


def move_accuracy(win_loss: float) -> float:
    """How accurately one move was played, 0-100. The same formula as frontend/src/review/review.ts."""
    return min(100.0, max(0.0, 103.1668 * math.exp(-0.04354 * win_loss) - 3.1669))


def accuracy(grades: Iterable[dict[str, Any]]) -> float | None:
    """Accuracy over some moves: halfway between the plain and the harmonic mean, so bad moves weigh more. Forced
    moves don't count. The same as review.ts, so the page and the reports agree."""
    scores = [move_accuracy(g["win_loss"]) for g in grades if g["classification"] != "forced"]
    if not scores:
        return None
    harmonic = len(scores) / sum(1 / max(s, 1) for s in scores)
    return (mean(scores) + harmonic) / 2


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 1)


def chances(snapshot: dict[str, Any]) -> list[float]:
    """The student's winning chances (0-100) at the start and after every move."""
    found, last = [], 50.0
    evals = snapshot.get("evals") or []
    for i in range(len(snapshot["plies"]) + 1):
        ev = evals[i] if i < len(evals) else None
        if ev:
            last = ev["white_win"] if snapshot["userColor"] == "white" else 100 - ev["white_win"]
        found.append(last)
    return found


# ------------------------------------------------------------------------------- what's on the board


def exchange_gain(board: chess.Board, square: chess.Square) -> int:
    """What the side to move wins (in pawns) by capturing on `square`, if both sides keep taking back there with
    their cheapest piece for as long as it pays. 0 if it can't capture or shouldn't."""
    victim = board.piece_type_at(square)
    if victim is None or victim == chess.KING:
        return 0
    takers = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))
    if not takers:
        return 0
    b = board.copy(stack=False)
    b.push(min(takers, key=lambda m: PIECE_VALUES.get(board.piece_type_at(m.from_square), 100)))
    return max(0, PIECE_VALUES[victim] - exchange_gain(b, square))


def _was_threatened(board: chess.Board, square: chess.Square) -> bool:
    """Whether the opponent was already threatening to win what's on `square`, with the student to move."""
    if board.is_check():  # the student can't pass, so there's no asking what the opponent would do
        return False
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    return exchange_gain(passed, square) >= 1


@dataclass(frozen=True)
class Motif:
    """A tactic shown to be there by the engine's line. `theme` is its tag in the tactics section."""

    theme: str
    text: str  # what it does, after the move: "forks the king on e8 and the rook on a8"


def _back_rank(board: chess.Board) -> bool:
    """Whether the checkmate on `board` is a back-rank one: a rook or queen along the king's own first rank, with the
    squares in front of the king all filled by its own pieces."""
    king = board.king(board.turn)
    home = 0 if board.turn == chess.WHITE else 7
    checkers = list(board.checkers())
    if chess.square_rank(king) != home or len(checkers) != 1 or chess.square_rank(checkers[0]) != home:
        return False
    ahead = [s for s in board.attacks(king) if chess.square_rank(s) != home]
    return all(board.color_at(s) == board.turn for s in ahead)


def _on(board: chess.Board, square: chess.Square) -> str:
    return f"{PIECE_NAMES[board.piece_type_at(square)]} on {chess.square_name(square)}"


def motif(board: chess.Board, line: tuple[chess.Move, ...]) -> Motif | None:
    """The tactic in `line`, which starts with a move by the side to move on `board`, if it can be proved.

    Proved means the line itself carries it out: it ends in checkmate, or the move that comes back two plies later
    takes a piece the first move had forked, pinned, skewered or uncovered an attack on.
    """
    if not line:
        return None
    end = board.copy(stack=False)
    for move in line:
        end.push(move)
    if end.is_checkmate() and end.turn != board.turn:
        n = (len(line) + 1) // 2
        if _back_rank(end):
            return Motif("backRankMate", "mates on the back rank, where the king is shut in by its own pieces")
        return Motif(f"mateIn{min(n, 5)}", f"is checkmate in {n}" if n > 1 else "is checkmate")
    if len(line) < 3:
        return None

    first, answer, second = line[:3]
    after = board.copy(stack=False)
    after.push(first)
    later = after.copy(stack=False)
    later.push(answer)
    target = second.to_square
    # The piece that falls must have been standing there all along, and it must be worth something.
    if answer.to_square == target or not later.is_capture(second) or after.color_at(target) != after.turn:
        return None
    if PIECE_VALUES[after.piece_type_at(target)] < 3:
        return None
    here, mover = first.to_square, after.piece_type_at(first.to_square)
    same_piece = second.from_square == here

    if same_piece:
        hit = [s for s in after.attacks(here) if after.color_at(s) == after.turn and _worth_hitting(after, here, s)]
        if target in hit and len(hit) > 1:
            named = sorted(hit, key=lambda s: -PIECE_VALUES.get(after.piece_type_at(s), 100))[:3]
            names = [f"the {_on(after, s)}" for s in named]
            return Motif("fork", f"forks {', '.join(names[:-1])} and {names[-1]}")
        in_front = answer.from_square
        if mover in (chess.BISHOP, chess.ROOK, chess.QUEEN) and in_front in chess.SquareSet.between(here, target):
            front = after.piece_type_at(in_front)
            if PIECE_VALUES.get(front, 100) >= PIECE_VALUES[after.piece_type_at(target)]:
                return Motif("skewer", f"attacks the {_on(after, in_front)}, with the {_on(after, target)} behind it")
    if after.is_pinned(after.turn, target):
        return Motif("pin", f"wins the {_on(after, target)}, which is pinned to its king")
    if not same_piece:
        slider = after.piece_type_at(second.from_square)
        uncovered = first.from_square in chess.SquareSet.between(second.from_square, target)
        if slider in (chess.BISHOP, chess.ROOK, chess.QUEEN) and uncovered:
            return Motif("discoveredAttack", f"uncovers an attack on the {_on(after, target)}")
    elif (checkers := after.checkers()) and here not in checkers:
        return Motif("discoveredAttack", f"uncovers a check, and then takes the {_on(after, target)}")
    return None


def _worth_hitting(board: chess.Board, by: chess.Square, square: chess.Square) -> bool:
    """Whether the piece on `by` attacking `square` is a real threat: a king, something worth more, or something it
    can win. The side to move on `board` owns the piece on `square`."""
    kind = board.piece_type_at(square)
    if kind == chess.KING or PIECE_VALUES[kind] > PIECE_VALUES.get(board.piece_type_at(by), 100):
        return True
    return PIECE_VALUES[kind] >= 3 and not board.is_attacked_by(board.turn, square)


# ------------------------------------------------------------------------------- why a move was a mistake


@dataclass(frozen=True)
class Why:
    """kind: "hanging" (it left something the opponent can simply take), "threat" (something was already under threat
    and it stayed that way), "free_piece" (a piece there for the taking), "missed_mate", "allowed_mate",
    "missed_tactic", "allowed_tactic", or "quiet" (nothing that can be pointed at on the board)."""

    kind: str
    theme: str | None  # the tactic, when it could be proved
    text: str


def _line(board: chess.Board, sans: list[str]) -> tuple[chess.Move, ...]:
    b, moves = board.copy(stack=False), []
    for san in sans:
        moves.append(b.push_san(san))
    return tuple(moves)


def why_mistake(board: chess.Board, grade: MoveGrade) -> Why:
    """Why the student's move (a mistake, missed win or blunder, played on `board`) went wrong."""
    move = chess.Move.from_uci(grade.uci)
    after = board.copy(stack=False)
    after.push(move)
    best, reply = _line(board, grade.best_line), _line(after, grade.refutation)
    reason = why_bad(board, move, grade, reply)
    lost = _why_lost(board, after, grade, reply, reason)
    missed = _why_missed(board, grade, best)
    # Often it's both. A "miss" still leaves a good position, so there it's what was missed; otherwise, the bigger one.
    more_missed = not grade.allows_mate_in and grade.best_material_change > -grade.material_change
    order = (missed, lost) if grade.classification == "miss" or grade.missed_mate_in or more_missed else (lost, missed)
    return next((why for why in order if why), None) or Why("quiet", None, _quiet(board, grade, best))


def _quiet(board: chess.Board, grade: MoveGrade, best: tuple[chess.Move, ...]) -> str:
    better = f" The engine liked {numbered_san(board, best[0])} much better." if best else ""
    calm = ", without losing anything straight away" if grade.material_change >= 0 and not grade.allows_mate_in else ""
    return (
        f"{numbered_san(board, chess.Move.from_uci(grade.uci))} took your winning chances from "
        f"{grade.win_before:.0f}% to {grade.win_after:.0f}%{calm}.{better}"
    )


def _why_missed(board: chess.Board, grade: MoveGrade, best: tuple[chess.Move, ...]) -> Why | None:
    """What the engine's move would have won, if it's something you can point at."""
    if not best:
        return None
    start = numbered_san(board, best[0])
    found = motif(board, best)
    mate = grade.missed_mate_in
    if mate is not None and mate <= MATE_TO_FIND:
        theme = "backRankMate" if found and found.theme == "backRankMate" else f"mateIn{mate}"
        return Why("missed_mate", theme, f"You had checkmate in {'one' if mate == 1 else mate}, "
                                         f"{'with' if mate == 1 else 'starting with'} {start}.")
    gain = grade.best_material_change
    if gain < 2 or gain - grade.material_change < 2:
        return None
    square = best[0].to_square
    if board.is_capture(best[0]) and board.piece_type_at(square) not in (None, chess.PAWN):
        won = exchange_gain(board, square)
        if won >= 2 and won * 2 > gain:
            what = PIECE_NAMES[board.piece_type_at(square)]
            return Why("free_piece", None, f"There was a {what} to win on {chess.square_name(square)}, with {start}.")
    if found and not found.theme.startswith("mate"):
        return Why("missed_tactic", found.theme, f"You missed {start}, which {found.text}.")
    return Why("missed_tactic", None, f"There was a way to win {material_phrase(gain)}, starting with {start}.")


def _why_lost(
    board: chess.Board, after: chess.Board, grade: MoveGrade, reply: tuple[chess.Move, ...], reason: Reason | None
) -> Why | None:
    """What the move gave the opponent, if it's something you can point at."""
    if not reply:
        return None
    played, answer = numbered_san(board, chess.Move.from_uci(grade.uci)), numbered_san(after, reply[0])
    found = motif(after, reply)
    mate = grade.allows_mate_in
    if mate is not None:
        if mate > MATE_TO_FEAR:
            return None
        theme = "backRankMate" if found and found.theme == "backRankMate" else f"mateIn{mate}"
        how = f"checkmate you with {answer}" if mate == 1 else f"force checkmate in {mate}, starting with {answer}"
        return Why("allowed_mate", theme, f"{played} lets your opponent {how}.")
    loss = -grade.material_change
    # If the best move would have lost as much, the move didn't cause it.
    if loss < 1 or grade.best_material_change <= grade.material_change:
        return None
    if reason is not None and reason.also is not None:
        reason = reason.also

    # The piece the opponent takes, and whether simply taking it accounts for most of what's lost.
    if reason is not None and reason.square is not None:
        square, said = chess.parse_square(reason.square), reason.coach_text()
    elif after.is_capture(reply[0]) and after.piece_type_at(reply[0].to_square) is not None:
        square = reply[0].to_square
        said = f"After {played}, {answer} wins your {_on(after, square)}."
    else:
        square, said = None, None
    if square is not None:
        taken = exchange_gain(after, square)
        if taken >= 1 and taken * 2 > loss:
            old = reason is not None and reason.kind == "ignored" and _was_threatened(board, square)
            return Why("threat" if old else "hanging", None, said)
    if found and not found.theme.startswith("mate"):
        return Why("allowed_tactic", found.theme, f"{played} allows {answer}, which {found.text}.")
    if loss < 2:
        return None
    return Why("allowed_tactic", None, f"After {played}, your opponent has {answer}, and you lose {material_phrase(loss)}.")


def _seconds_taken(game: dict[str, Any], ply: int) -> tuple[float, float, float] | None:
    """(seconds spent on the move, seconds left after it, starting time) if the game's clocks show it. `ply` counts
    from 1. The first two moves of each side don't count: they're often made before the clock matters."""
    clocks, control = game.get("clocks"), game.get("time_control")
    if not clocks or not control or ply <= 4 or ply > len(clocks):
        return None
    before, now = clocks[ply - 3], clocks[ply - 1]
    if before is None or now is None:
        return None
    base, _, increment = control.partition("+")
    return max(0.0, before - now + int(increment or 0)), now, float(base)


def _hurried(game: dict[str, Any], ply: int) -> bool | None:
    """Whether the move was made in a hurry with plenty of time left. None when there wasn't plenty (or we can't
    tell), so it says nothing about how the student uses their time."""
    timed = _seconds_taken(game, ply)
    if timed is None:
        return None
    spent, left, base = timed
    quick = next((limit for at_least, limit in QUICK if base >= at_least), None)
    return None if quick is None or left < base * PLENTY_LEFT else spent <= quick


# ------------------------------------------------------------------------------- one game


@dataclass(frozen=True)
class Topic:
    """Something to work on: a kind of mistake, what to do about it, and where to practise it."""

    title: str
    advice: str
    practice: str  # a page in the app


def _theme(theme: str) -> str:
    return f"/tactics/theme/{theme}"


TOPICS: dict[str, Topic] = {
    "hanging": Topic(
        "Leaving pieces where they can be taken",
        "Before you let go of a piece, check that it's safe where it lands, and that nothing was relying on it.",
        _theme("hangingPiece"),
    ),
    "threat": Topic(
        "Not seeing what your opponent is threatening",
        "After every move your opponent makes, ask what it attacks before you think about your own plans.",
        _theme("hangingPiece"),
    ),
    "free_piece": Topic(
        "Missing pieces you can take",
        "On every move, look at all the captures you have, even the odd-looking ones.",
        _theme("hangingPiece"),
    ),
    "missed_mate": Topic(
        "Missing checkmate", "When you're attacking the king, look at every check first.", _theme("mateIn1")
    ),
    "allowed_mate": Topic(
        "Walking into checkmate",
        "Before you move, look at the checks your opponent will have, above all when your king has few squares.",
        _theme("mateIn1"),
    ),
    "fork": Topic(
        "Forks", "A fork is one piece attacking two at once. Look for squares where a piece hits two targets.",
        _theme("fork"),
    ),
    "pin": Topic(
        "Pins", "A pinned piece can't move without exposing its king. Look for pieces lined up with their king.",
        _theme("pin"),
    ),
    "skewer": Topic(
        "Skewers", "A skewer attacks a big piece with another one behind it. Look for pieces standing in a line.",
        _theme("skewer"),
    ),
    "discoveredAttack": Topic(
        "Discovered attacks",
        "Moving one piece can uncover an attack by the piece behind it. Check what's behind the piece that moves.",
        _theme("discoveredAttack"),
    ),
    "backRankMate": Topic(
        "Back-rank checkmates",
        "A king shut in by its own pawns can be mated by a rook or queen along the edge. Give yours a way out early.",
        _theme("backRankMate"),
    ),
    "tactic": Topic(
        "Tactics that win material", "Look at checks, captures and threats, in that order, before anything else.",
        "/tactics/rated",
    ),
    "won_position": Topic(
        "Letting won games slip",
        "When you're well ahead, slow down: keep your pieces safe, swap pieces off, and don't rush.",
        "/tactics/finish",
    ),
    "too_fast": Topic(
        "Moving too fast",
        "You have the time, so use it: before you let go of a piece, look once more at what your opponent could do.",
        "/play/new",
    ),
    "quiet": Topic(
        "Moves with no obvious problem",
        "Nothing was lost straight away, so these are hard to feel. Go over the position again and look for a better plan.",
        "/tactics/mistakes",
    ),
}


def topic_of(mistake: dict[str, Any]) -> str:
    """Which of TOPICS a report's mistake belongs to."""
    theme = mistake["theme"]
    if theme in TOPICS:
        return theme
    return "tactic" if mistake["kind"] in ("missed_tactic", "allowed_tactic") else mistake["kind"]


def _practice(topic: str, mistakes: list[dict[str, Any]]) -> str:
    """Where to practise `topic`. For checkmates, the length that came up most (up to 3 moves)."""
    lengths = [int(m["theme"][-1]) for m in mistakes if (m["theme"] or "").startswith("mateIn")]
    if topic in ("missed_mate", "allowed_mate") and lengths:
        return _theme(f"mateIn{min(3, max(set(lengths), key=lambda n: (lengths.count(n), -n)))}")
    return TOPICS[topic].practice


def _pieces(board: chess.Board) -> int:
    """Pieces on the board, both sides together, without kings and pawns."""
    return chess.popcount(board.occupied & ~board.pawns & ~board.kings)


def _grade(data: dict[str, Any]) -> MoveGrade:
    names = {f.name for f in fields(MoveGrade)}
    return MoveGrade(**{k: v for k, v in data.items() if k in names} | {"eval_after": Eval(**data["eval_after"])})


def outcome_of(result: str | None) -> str | None:
    """The student's result ("win", "loss", "draw") from the sentence the app ends a game with."""
    text = (result or "").lower()
    if "draw" in text:
        return "draw"
    if "you win" in text or "you won" in text:
        return "win"
    return "loss" if "opponent win" in text or "opponent won" in text else None


def game_report(game: dict[str, Any]) -> dict[str, Any]:
    """What one reviewed game says, small enough to keep hundreds of them:

    accuracy, opponent_accuracy; phases {opening|middlegame|endgame: {accuracy, moves, open_moves, lost, lost_sq}};
    opponent_phases {opening|middlegame|endgame: {accuracy, moves}}, the other side's play in the same three parts;
    turning_point {ply, move, by "you"|"opponent", before, after, text} or None; mistakes [{ply, move, grade, phase,
    kind, theme, also [..], cost, before, after, seconds, text}], in order; focus {id, title, text, advice, practice,
    ply}, the one thing to work on; pace {quick, quick_bad, calm, calm_bad}, how many moves were rushed and how many
    weren't, with the mistakes among each; set_position, whether it began from a position that was set up; plus the
    game's id, source, played_at, color, outcome, opponent, opening, eco, speed and helped.
    """
    snapshot = game["snapshot"]
    plies, side = snapshot["plies"], game["color"]
    set_position = bool(snapshot.get("fen"))
    board = chess.Board(snapshot["fen"]) if set_position else chess.Board()
    mine: list[dict[str, Any]] = []
    theirs: list[dict[str, Any]] = []
    by_phase: dict[str, list[dict[str, Any]]] = {p: [] for p in PHASES}
    their_phase: dict[str, list[dict[str, Any]]] = {p: [] for p in PHASES}
    mistakes, labels, phase = [], [], "opening"
    pace = {"quick": 0, "quick_bad": 0, "calm": 0, "calm_bad": 0}
    for i, played in enumerate(plies):
        if phase != "endgame":  # once it's an endgame it stays one, even with a new queen on the board
            phase = ("endgame" if _pieces(board) <= ENDGAME_PIECES else
                     # A position that was set up has its opening behind it, whatever its moves are numbered.
                     "opening" if i < 2 * OPENING_MOVES and not set_position else "middlegame")
        move, grade = chess.Move.from_uci(played["uci"]), played.get("grade")
        labels.append(numbered_san(board, move))
        if grade:
            is_mine = grade["color"] == side
            (mine if is_mine else theirs).append(grade)
            if is_mine:
                by_phase[phase].append(grade)
                bad, hurried = grade["classification"] in CLEAR_MISTAKES, _hurried(game, i + 1)
                if hurried is not None and grade["classification"] != "forced":
                    pace["quick" if hurried else "calm"] += 1
                    pace["quick_bad" if hurried else "calm_bad"] += bad
                if bad:
                    mistakes.append(_mistake(game, board, _grade(grade), i + 1, phase))
            else:
                their_phase[phase].append(grade)
        board.push(move)
    return {
        "version": REPORT_VERSION,
        **{k: game.get(k) for k in ("id", "source", "played_at", "color", "outcome", "opponent", "opening", "eco",
                                    "speed")},
        "helped": bool(game.get("helped")),
        "set_position": set_position,
        "pace": pace,
        "moves": (len(plies) + 1) // 2,
        "accuracy": _round(accuracy(mine)),
        "opponent_accuracy": _round(accuracy(theirs)),
        "phases": {p: _phase(grades) for p, grades in by_phase.items()},
        "opponent_phases": {p: {"accuracy": _round(accuracy(grades)), "moves": len(grades)}
                            for p, grades in their_phase.items()},
        "turning_point": _turning_point(game, labels),
        "mistakes": mistakes,
        "focus": _focus(mistakes),
    }


def _phase(grades: list[dict[str, Any]]) -> dict[str, Any]:
    """Accuracy in one phase, and what the moves gave away while the game was still open (`lost` is a sum of win%,
    `lost_sq` the sum of its squares, for comparing phases fairly: moves in a decided game cost nothing)."""
    lost = [g["win_loss"] for g in grades
            if g["classification"] != "forced" and UNDECIDED[0] <= g["win_before"] <= UNDECIDED[1]]
    return {
        "accuracy": _round(accuracy(grades)),
        "moves": len(grades),
        "open_moves": len(lost),
        "lost": round(sum(lost), 1),
        "lost_sq": round(sum(x * x for x in lost), 1),
    }


def _mistake(game: dict[str, Any], board: chess.Board, grade: MoveGrade, ply: int, phase: str) -> dict[str, Any]:
    why, also = why_mistake(board, grade), []
    seconds = _seconds_taken(game, ply)[0] if _hurried(game, ply) else None
    text = why.text
    if grade.win_before >= WON and grade.win_after <= NOT_WON:
        also.append("won_position")
        text += " You were winning before it."
    if seconds is not None:
        also.append("too_fast")
        text += f" You took {_time(seconds)} over it, with {_time(game['clocks'][ply - 1])} left."
    return {
        "ply": ply, "move": numbered_san(board, chess.Move.from_uci(grade.uci)), "grade": grade.classification,
        "phase": phase, "kind": why.kind, "theme": why.theme, "also": also, "cost": grade.win_loss,
        "before": grade.win_before, "after": grade.win_after,
        "seconds": None if seconds is None else round(seconds, 1), "text": text,
    }


def _time(seconds: float) -> str:
    if seconds < 1:
        return "less than a second"
    if seconds < 90:
        return f"{seconds:.0f} second{'' if round(seconds) == 1 else 's'}"
    return f"{seconds / 60:.0f} minutes"


def _turning_point(game: dict[str, Any], labels: list[str]) -> dict[str, Any] | None:
    """The move that decided the game: of those after which the eventual loser never had an even game again, the one
    that changed the winning chances most. In a draw, the biggest chance the student let go of.

    None when no single move did it, or when the clock or a resignation decided it and not the board.
    """
    snapshot = game["snapshot"]
    c = chances(snapshot)
    if len(c) < 2:
        return None
    outcome = game.get("outcome") or ("win" if c[-1] >= WON else "loss" if c[-1] <= 100 - WON else "draw")
    if outcome == "draw":
        found = max(range(1, len(c)), key=lambda i: c[i - 1] - c[i])
        swing = c[found - 1] - c[found] if c[found - 1] >= NOT_WON else 0
    else:
        sign = 1 if outcome == "win" else -1
        still_even = [i for i, chance in enumerate(c) if sign * (chance - 50) <= 0]
        start = still_even[-1] if still_even else 0
        if start == len(c) - 1:
            return None
        found = max(range(start + 1, len(c)), key=lambda i: sign * (c[i] - c[i - 1]))
        swing = sign * (c[found] - c[found - 1])
    if swing < TURNING_SWING:
        return None
    first = snapshot.get("fen", None)
    white_first = first is None or first.split()[1] == "w"
    by_white = (found % 2 == 1) == white_first
    by = "you" if by_white == (game["color"] == "white") else "opponent"
    who = "your" if by == "you" else "your opponent's"
    before, after = round(c[found - 1]), round(c[found])
    return {
        "ply": found, "move": labels[found - 1], "by": by, "before": before, "after": after,
        "text": f"The game turned on {who} {labels[found - 1]}: your winning chances went from {before}% to {after}%.",
    }


def _focus(mistakes: list[dict[str, Any]]) -> dict[str, Any]:
    """The one thing to work on after a game: the kind of mistake that cost the most, and where to practise it."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for m in mistakes:
        groups.setdefault(topic_of(m), []).append(m)
    # Something that can be pointed at teaches more than a quiet move, unless there's nothing else.
    named = {t: ms for t, ms in groups.items() if t != "quiet"} or groups
    if not named:
        return {
            "id": "clean", "title": "No big mistakes", "ply": None, "practice": "/tactics/rated",
            "text": "Nothing went badly wrong in this one.", "advice": "Keep your eye in with some tactics.",
        }
    topic, made = max(named.items(), key=lambda item: sum(m["cost"] for m in item[1]))
    worst = max(made, key=lambda m: m["cost"])
    return {
        "id": topic, "title": TOPICS[topic].title, "ply": worst["ply"], "practice": _practice(topic, made),
        "text": worst["text"], "advice": TOPICS[topic].advice,
    }


# ------------------------------------------------------------------------------- across games


def _newest(reports: Iterable[dict[str, Any]], limit: int | None = None) -> list[dict[str, Any]]:
    return sorted(reports, key=lambda r: r["played_at"] or "", reverse=True)[:limit]


def _games(n: int) -> str:
    return f"{n} game{'' if n == 1 else 's'}"


def _times(n: int) -> str:
    return {1: "once", 2: "twice"}.get(n, f"{n} times")


def weaknesses(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """What costs the student most over their latest games, the worst first:

    {games, enough, note, quiet, weaknesses: [{id, title, times, missed, allowed, games, of, cost, certain, text,
    advice, practice, example {game, ply, move, opponent, played_at, text}, examples [every one, the newest first]}]}.

    `cost` is the winning chance (in %) it gave away per game. A pattern has to turn up twice to be listed, and it's
    only `certain` in 3 or more of at least 10 games. Moving too fast is only listed when the student's rushed moves
    really do go wrong more often than their others. `quiet` counts mistakes with no reason we can show.
    """
    recent = _newest(reports, RECENT_GAMES)
    enough = len(recent) >= ENOUGH_GAMES
    found: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for report in recent:
        for m in report["mistakes"]:
            for topic in (topic_of(m), *m["also"]):
                found.setdefault(topic, []).append((report, m))
    quiet, rushed = len(found.pop("quiet", [])), found.pop("too_fast", [])
    listed = [_weakness(topic, seen, len(recent), enough) for topic, seen in found.items() if len(seen) >= 2]
    if (too_fast := _too_fast(rushed, recent)) is not None:
        listed.append(too_fast)
    listed.sort(key=lambda w: -w["cost"])
    # One mistake can be an example of two things (a piece left hanging in a won game). Show another where there is one.
    shown: set[tuple[str, int]] = set()
    for item in listed:
        seen = rushed if item["id"] == "too_fast" else found[item["id"]]
        item["example"] = _example(seen, shown)
        shown.add((item["example"]["game"], item["example"]["ply"]))
    return {"games": len(recent), "enough": enough, "note": _sample_note(len(recent)), "quiet": quiet,
            "weaknesses": listed}


def _sample_note(n: int) -> str | None:
    if n == 0:
        return "There are no reviewed games yet. Play or import some, and your patterns will show up here."
    if n < ENOUGH_GAMES:
        return (f"This is from {_games(n)}, which isn't enough to be sure. Take it as a first hint: "
                f"it gets reliable from about {ENOUGH_GAMES} games.")
    return None


def _weakness(
    topic: str, seen: list[tuple[dict[str, Any], dict[str, Any]]], of: int, enough: bool
) -> dict[str, Any]:
    """One item of weaknesses(): `seen` is every (report, mistake) of that kind in the last `of` games, newest first."""
    in_games = len({r["id"] for r, _ in seen})
    made = [m for _, m in seen]
    missed = sum(m["kind"] in ("missed_tactic", "missed_mate") for m in made)
    allowed = sum(m["kind"] in ("allowed_tactic", "allowed_mate") for m in made)
    certain = enough and in_games >= ENOUGH_TIMES
    text = f"{_times(len(seen)).capitalize()}, in {in_games} of your last {_games(of)}"
    if missed and allowed and topic != "won_position":
        text += f": you missed your own chance {_times(missed)}, and gave your opponent one {_times(allowed)}"
    text += "." if certain else ". That's too few to be sure yet."
    return {
        "id": topic, "title": TOPICS[topic].title, "times": len(seen), "missed": missed, "allowed": allowed,
        "games": in_games, "of": of, "cost": round(sum(m["cost"] for m in made) / of, 1), "certain": certain,
        "text": text, "advice": TOPICS[topic].advice, "practice": _practice(topic, made),
        "examples": [_shown(r, m) for r, m in seen],
    }


def _shown(report: dict[str, Any], mistake: dict[str, Any]) -> dict[str, Any]:
    """A mistake as the page shows it, with the game to open."""
    return {"game": report["id"], "ply": mistake["ply"], "move": mistake["move"], "opponent": report["opponent"],
            "played_at": report["played_at"], "text": mistake["text"]}


def _example(seen: list[tuple[dict[str, Any], dict[str, Any]]], shown: set[tuple[str, int]]) -> dict[str, Any]:
    """The mistake that cost the most (the latest, of equals), but not one that's been `shown` if there's another."""
    fresh = [(r, m) for r, m in seen if (r["id"], m["ply"]) not in shown]
    report, worst = max(fresh or seen, key=lambda pair: pair[1]["cost"])
    return _shown(report, worst)


def _too_fast(
    seen: list[tuple[dict[str, Any], dict[str, Any]]], recent: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Moving too fast as a weakness, but only if rushed moves go wrong clearly more often than the others."""
    timed = [r for r in recent if r["pace"]["quick"] + r["pace"]["calm"]]
    n, bad, m, others = (sum(r["pace"][k] for r in timed) for k in ("quick", "quick_bad", "calm", "calm_bad"))
    if len(seen) < 2 or not n or not m:
        return None
    rushed, calm, both = bad / n, others / m, (bad + others) / (n + m)
    if rushed - calm <= 2 * math.sqrt(both * (1 - both) * (1 / n + 1 / m)):
        return None
    item = _weakness("too_fast", seen, len(timed), len(timed) >= ENOUGH_GAMES)
    text = f"{rushed:.0%} of the moves you rushed were mistakes, against {calm:.0%} of the others"
    return {
        **item,
        # Some of those would have gone wrong anyway, at the rate the others do.
        "cost": round(item["cost"] * (1 - calm / rushed), 1),
        "text": text + (f", over {_games(len(timed))}." if item["certain"] else ". That's from too few games to be sure yet."),
    }


def top_weaknesses(reports: Iterable[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    """For the daily plan: the worst few, as [{id, title, text, practice, certain}], the certain ones first."""
    listed = sorted(weaknesses(reports)["weaknesses"], key=lambda w: not w["certain"])
    return [{k: w[k] for k in ("id", "title", "text", "practice", "certain")} for w in listed[:limit]]


def _record(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Results and accuracy over some games. `score` is the percentage of points: a win is 1, a draw a half."""
    count = {o: sum(r["outcome"] == o for r in reports) for o in ("win", "draw", "loss")}
    finished = sum(count.values())
    scored = [r["accuracy"] for r in reports if r["accuracy"] is not None]
    return {
        "games": len(reports), "wins": count["win"], "draws": count["draw"], "losses": count["loss"],
        "score": _round(100 * (count["win"] + count["draw"] / 2) / finished) if finished else None,
        "accuracy": _round(mean(scored)) if scored else None,
        "certain": len(reports) >= ENOUGH_GAMES,
    }


def opening_family(name: str | None) -> str:
    """"Italian Game: Two Knights Defense" -> "Italian Game", so an opening's variations count together."""
    return (name or "").split(":")[0].split(",")[0].strip() or "No named opening"


def by_opening(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Results and accuracy for each opening and side, the most played first: {name, color, games, wins, draws,
    losses, score, accuracy, opening_accuracy, certain}."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in _comparable(reports):
        groups.setdefault((opening_family(r["opening"]), r["color"]), []).append(r)
    listed = []
    for (name, color), games in groups.items():
        starts = [a for r in games if (a := r["phases"]["opening"]["accuracy"]) is not None]
        listed.append({"name": name, "color": color, **_record(games),
                       "opening_accuracy": _round(mean(starts)) if starts else None})
    return sorted(listed, key=lambda o: (-o["games"], o["name"], o["color"]))


def by_color(reports: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Results and accuracy as White and as Black (see _record)."""
    own = _comparable(reports)
    return {color: _record([r for r in own if r["color"] == color]) for color in ("white", "black")}


def by_phase(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """How the student plays each phase: {phases: {opening: {accuracy, games, moves, lost}, ...}, weakest, text}.

    `lost` is the winning chance (in %) a move gives away on average while the game is still open. Accuracy alone
    would flatter endgames, where most games are already decided. `weakest` is only named when the difference is
    bigger than chance would explain.
    """
    own = _comparable(reports)
    phases, spread = {}, {}
    for p in PHASES:
        parts = [r["phases"][p] for r in own if r["phases"][p]["moves"]]
        scored = [x["accuracy"] for x in parts if x["accuracy"] is not None]
        n, total = sum(x["open_moves"] for x in parts), sum(x["lost"] for x in parts)
        average = total / n if n else None
        phases[p] = {"accuracy": _round(mean(scored)) if scored else None, "games": len(parts),
                     "moves": sum(x["moves"] for x in parts), "lost": _round(average)}
        if n >= 60 and len(parts) >= ENOUGH_GAMES:
            variance = max(0.0, sum(x["lost_sq"] for x in parts) / n - average**2)
            spread[p] = (average, variance / n)
    ranked = sorted(spread, key=lambda p: -spread[p][0])
    weakest = None
    if len(ranked) > 1:
        (worst, e1), (next_worst, e2) = spread[ranked[0]], spread[ranked[1]]
        if worst - next_worst > 2 * math.sqrt(e1 + e2):
            weakest = ranked[0]
    if weakest:
        # In numbers, because accuracy (which the page shows too) can look the same.
        gives = {p: f"{spread[p][0]:.1f}%" for p in ranked}
        text = (f"The {weakest} is where you give away the most. While the game is still open, a move there costs you "
                f"{gives[weakest]} of your winning chances on average, against {gives[ranked[1]]} in the {ranked[1]}.")
    elif len(ranked) > 1:
        text = "No part of the game stands out as weaker than the rest."
    else:
        text = "There aren't enough games yet to compare the parts of the game."
    return {"phases": phases, "weakest": weakest, "text": text}


def trend(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Accuracy over time: {games: [{id, played_at, accuracy, average}], before, now, change, clear, text}, the
    oldest first. `average` runs over the last 10 games. It compares the latest half (at most 20 games) with as many
    before it, and is only `clear` when the change is bigger than the usual ups and downs."""
    games = [r for r in reversed(_newest(_comparable(reports))) if r["accuracy"] is not None and r["played_at"]]
    scores = [r["accuracy"] for r in games]
    points = [{"id": r["id"], "played_at": r["played_at"], "accuracy": r["accuracy"],
               "average": _round(mean(scores[max(0, i - 9): i + 1]))} for i, r in enumerate(games)]
    half = min(20, len(scores) // 2)
    if half < ENOUGH_GAMES:
        return {"games": points, "before": None, "now": None, "change": None, "clear": False,
                "text": f"It takes about {2 * ENOUGH_GAMES} games to see a trend. You have {len(scores)}."}
    earlier, latest = scores[-2 * half: -half], scores[-half:]
    change = mean(latest) - mean(earlier)
    clear = abs(change) > 2 * math.sqrt(stdev(earlier) ** 2 / half + stdev(latest) ** 2 / half)
    if clear:
        way = "up" if change > 0 else "down"
        text = f"Your accuracy is {way} {abs(change):.0f} points over your last {half} games."
    else:
        text = f"Your accuracy over your last {half} games is about the same as before."
    return {"games": points, "before": _round(mean(earlier)), "now": _round(mean(latest)), "change": _round(change),
            "clear": clear, "text": text}


def _comparable(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The games whose numbers can be compared: played without the coach's hints and take-backs, and not from a position
    that was set up, which may have been won or lost before it began. (Older reports don't say: there were none.)"""
    return [r for r in reports if not r["helped"] and not r.get("set_position")]


def overview(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Everything about the student's play at once, for the page: weaknesses(), plus `results` by colour, `openings`,
    `phases` and `trend`. Those leave out the `coached` games (played with hints and take-backs) and the ones from
    `set_positions`; the weaknesses don't, as a mistake is a mistake wherever it's made. (A game that's both is only in
    `coached`.)"""
    reports = list(reports)
    return {**weaknesses(reports), "results": by_color(reports), "openings": by_opening(reports),
            "phases": by_phase(reports), "trend": trend(reports), "coached": sum(bool(r["helped"]) for r in reports),
            "set_positions": sum(bool(r.get("set_position")) and not r["helped"] for r in reports)}
