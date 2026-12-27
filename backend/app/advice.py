"""Hints for the student's move, from the engine's best line.

Each level reveals more: the idea behind the move, then the piece to move, then the move itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import chess

from .coach import material_phrase
from .engine import Analysis, Line
from .facts import PIECE_NAMES, THREAT_MIN_MATERIAL, real_threat
from .grading import MATERIAL_HORIZON, PIECE_VALUES, material_balance, material_change, numbered_san
from .insights import exchange_gain

if TYPE_CHECKING:
    from .guide import Plan

HINT_LEVELS = 3


@dataclass(frozen=True)
class Hint:
    """Level 1 is the idea, level 2 the piece to move (highlighted on the board), level 3 the move itself."""

    text: str
    move: str | None  # UCI of the suggested move, only at the last level (for the arrow)
    square: str | None = None  # the piece to move, from level 2 on (for the highlight)


def idea(board: chess.Board, analysis: Analysis, threat: Line | None) -> tuple[str, int]:
    """What the best line is about: ("mate", moves), ("material", points won), ("defend", 0) when it
    parries the opponent's threat, ("concede", points lost) when even the best line can't keep the
    material, or ("position", 0)."""
    mate = analysis.score.mate()
    if mate is not None and mate > 0:
        return "mate", mate
    gain = material_change(board, analysis.best.pv, board.turn)
    if gain >= 1 and gain_holds(board, analysis, gain):
        return "material", gain
    if not real_threat(board, threat):
        # Without a threat, a small loss is usually an exchange still going on where the line was cut off.
        return "position", 0
    return ("concede", -gain) if gain < 0 else ("defend", 0)


def gain_holds(board: chess.Board, analysis: Analysis, gain: int) -> bool:
    """Whether the engine's evaluation backs up a material gain along its best line: the side to move should
    be at least half the gain better off than the material on the board says.

    A capture near the end of the counted moves can look like a gain when the piece is won straight back
    just after them. After 1.f3 d5, the line 2.d4 c5 3.e4 Nc6 4.dxc5 e6 "wins" a pawn that ...Bxc5 takes
    back, and the evaluation (-0.4) shows nothing was won.
    """
    expected = material_balance(board, board.turn) + gain / 2
    return analysis.score.score(mate_score=100_000) >= expected * 100


def threatened(board: chess.Board, threat: Line | None) -> str | None:
    """'pawn on d5' when the opponent's threat starts by capturing one of the student's pieces."""
    if threat is None:
        return None
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    target = passed.piece_at(threat.move.to_square)
    if target is None or target.color != board.turn:
        return None
    return f"{PIECE_NAMES[target.piece_type]} on {chess.square_name(threat.move.to_square)}"


def threat_answer(board: chess.Board, best: chess.Move, threat: Line | None) -> str | None:
    """How the engine's best move meets the opponent's threat: "capture" (take the attacking piece),
    "move" (move the attacked piece away), "mate", "check" (a check first), "block", "defend", or
    "ignore" (something stronger than defending). None when there's no real threat to meet.
    Without this, the coach would say "move the attacked piece" even when the answer is to take the attacker.
    """
    if not real_threat(board, threat):
        return None
    me = board.turn
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    attacker_sq, target_sq = threat.move.from_square, threat.move.to_square
    if passed.piece_at(attacker_sq) is None:
        return None
    target = board.piece_at(target_sq)
    mine = target is not None and target.color == me
    after = board.copy(stack=False)
    after.push(best)
    if best.to_square == attacker_sq:
        return "capture"
    if mine and best.from_square == target_sq:
        return "move"
    if after.is_checkmate():
        return "mate"
    if after.is_check():
        return "check"
    if mine:
        if not after.is_attacked_by(not me, target_sq):
            return "block"
        if len(after.attackers(me, target_sq)) > len(board.attackers(me, target_sq)):
            return "defend"
    return "ignore"


def checkers(board: chess.Board) -> str:
    """The pieces giving check to the side to move: 'knight on e2'."""
    return " and ".join(f"{PIECE_NAMES[board.piece_type_at(s)]} on {chess.square_name(s)}" for s in board.checkers())


def check_answer(board: chess.Board, best: chess.Move) -> str | None:
    """When the side to move is in check, how the engine's best move gets out of it: "capture" (take
    the checking piece), "king" (move the king) or "block". None when not in check."""
    if not board.is_check():
        return None
    if best.to_square in board.checkers():
        return "capture"
    if best.from_square == board.king(board.turn):
        return "king"
    return "block"


def check_text(board: chess.Board, answer: str) -> str:
    """'Your king on g1 is in check from the knight on e2. ...' Naming both squares matters: "you're in
    check from the knight" was once read as the opponent's king being in check."""
    return f"Your king on {chess.square_name(board.king(board.turn))} is in check from the {checkers(board)}. " + (
        "Before you move the king, see whether you can capture the checking piece." if answer == "capture"
        else "Look at every way out: moving the king, blocking, or capturing."
    )


def hint(board: chess.Board, analysis: Analysis, threat: Line | None, level: int, focus: Plan | None = None) -> Hint:
    """A hint for the side to move (the student). Higher levels reveal more. `focus` is the coach's
    plan for the position (guide.plan): in quiet positions the hint points to the same priority."""
    best = analysis.best
    kind, amount = idea(board, analysis, threat)
    quiet_focus = kind == "position" and focus is not None and not focus.urgent
    answer = threat_answer(board, best.move, threat)
    in_check = check_answer(board, best.move)

    text = focus.text if quiet_focus else {
        "mate": ("There's checkmate in one here. Look at every check you can give." if amount == 1
                 else f"There's a forced checkmate in {amount} here. Start by looking at every check you can give."),
        "material": "There's a way to win material here. Look for captures, checks, and pieces you can attack twice.",
        "defend": "Your opponent is threatening something. Work out what it is before you look for your own ideas.",
        "concede": "You can't hold on to everything here. Rather than defending at all costs, look for the move "
                   "that develops a piece or improves your position the most.",
        "position": "There's no immediate tactic here. Find your least active piece and give it a better square.",
    }[kind]
    if answer == "capture" and not quiet_focus:
        text = "Something of yours is under attack. Before you move it away, see whether you can capture the attacker."
    if in_check and kind != "mate":
        text = check_text(board, in_check)

    if level >= 2:
        piece = board.piece_at(best.move.from_square)
        where = chess.square_name(best.move.from_square)
        kinds = [k for k, yes in (("a capture", board.is_capture(best.move)), ("a check", board.gives_check(best.move))) if yes]
        text = (
            "Think about castling." if board.is_castling(best.move)
            else f"Look at your {PIECE_NAMES[piece.piece_type]} on {where}."
            + (f" The move is {' and '.join(kinds)}." if kinds else "")
        )

    move = None
    square = chess.square_name(best.move.from_square) if level >= 2 else None
    if level >= HINT_LEVELS:
        move = best.move.uci()
        why = {
            "mate": f" It forces checkmate in {amount}." if amount > 1 else " It's checkmate.",
            "material": f" It wins about {amount} point{'s' if amount != 1 else ''} of material.",
            "defend": " It deals with your opponent's threat.",
            "concede": " It gives some material back, but improves your position the most.",
            "position": " It's the best way to improve your position.",
        }[kind]
        if in_check == "capture" and kind != "mate":
            why = " It gets you out of check by taking the checking piece."
        elif answer == "capture" and kind in ("defend", "position"):
            why = " It takes the piece that was attacking you."
        text = f"The engine's move is {numbered_san(board, best.move)}.{why}"

    return Hint(text, move, square)


# ------------------------------------------------------------- "what does that threaten?", asked in a coached game

# A checkmate further off than this isn't something to find in a few seconds.
LONGEST_MATE = 3
TIMES = {1: "once", 2: "twice", 3: "three times", 4: "four times"}


@dataclass(frozen=True)
class Threatened:
    """Something the opponent would do if the student did nothing, and what counts as having seen it."""

    uci: str  # the opponent's move
    san: str  # "24...Qxh2#"
    text: str  # what it does, as a fact: "24...Qxh2 would be checkmate."
    squares: tuple[str, ...]  # where the student's pieces at risk stand now, and any other square that's a fair answer
    mate: bool
    gain: int  # what it wins, in pawns (0 for a mate)


@dataclass(frozen=True)
class _Loss:
    """One of the student's pieces that the opponent takes in the threat's line without paying for it."""

    at: int  # which move of the line takes it
    stood: chess.Square  # where it stands now, before the line begins
    taken: chess.Square
    piece: str
    san: str


def _settled(
    passed: chess.Board, line: tuple[chess.Move, ...], horizon: int = MATERIAL_HORIZON
) -> tuple[chess.Move, ...]:
    """The part of `line` that material_change counts: up to its last quiet point."""
    b, end = passed.copy(stack=False), 0
    for i, move in enumerate(line[:horizon]):
        b.push(move)
        if i + 1 == len(line) or not b.is_capture(line[i + 1]):
            end = i + 1
    return line[:end]


def _losses(
    passed: chess.Board, line: tuple[chess.Move, ...]
) -> tuple[list[_Loss], list[tuple[int, str, set[chess.Square]]]]:
    """What the student loses along `line`, which the opponent starts, and the pawns the opponent promotes in it
    (which move, how it's written, and the squares the pawn is on now and will be on). A piece that's traded for one
    worth as much isn't a loss, whoever takes first."""
    them = passed.turn
    b = passed.copy(stack=False)
    came_from: dict[chess.Square, chess.Square] = {}
    losses, promoted = [], []
    won: tuple[chess.Square, int] | None = None  # what the student's last move took, and where
    for i, move in enumerate(line):
        san, start = numbered_san(b, move), came_from.pop(move.from_square, move.from_square)
        if b.turn == them:
            if b.is_capture(move):
                taken = move.to_square
                if b.is_en_passant(move):
                    taken = chess.square(chess.square_file(taken), chess.square_rank(move.from_square))
                victim, taker = b.piece_type_at(taken), b.piece_type_at(move.from_square)
                after = b.copy(stack=False)
                after.push(move)
                back = i + 1 < len(line) and line[i + 1].to_square == move.to_square and after.is_capture(line[i + 1])
                # A king can't be taken back, so what it takes is lost.
                paid = won is not None and won[0] == taken and won[1] >= PIECE_VALUES[victim]
                if not paid and (not back or PIECE_VALUES.get(taker, 100) < PIECE_VALUES[victim]):
                    losses.append(_Loss(i, came_from.pop(taken, taken), taken, PIECE_NAMES[victim], san))
            if move.promotion:
                promoted.append((i, san, {start, move.to_square}))
            won = None
        elif b.is_capture(move):
            won = move.to_square, PIECE_VALUES.get(b.piece_type_at(move.to_square), 1)  # (in passing: a pawn)
        else:
            won = None
        if b.is_castling(move):
            rank, short = chess.square_rank(move.from_square), b.is_kingside_castling(move)
            came_from[chess.square(5 if short else 3, rank)] = chess.square(7 if short else 0, rank)
        came_from[move.to_square] = start
        b.push(move)
    return losses, promoted


def _hits(passed: chess.Board, move: chess.Move) -> list[chess.Square]:
    """The student's pieces that `move` attacks and could then take at a profit, and the king if it gives check."""
    after = passed.copy(stack=False)
    after.push(move)
    student, found = after.turn, []
    again = after.copy(stack=False)
    again.push(chess.Move.null())  # only to count what could be taken next, so a check doesn't matter here
    for square in after.attacks(move.to_square):
        if after.color_at(square) != student:
            continue
        if after.piece_type_at(square) == chess.KING or exchange_gain(again, square) >= 1:
            found.append(square)
    return sorted(found, key=lambda s: -PIECE_VALUES.get(after.piece_type_at(s), 100))


def _able(board: chess.Board, color: chess.Color, square: chess.Square) -> list[chess.Square]:
    """`color`'s pieces that attack or guard `square`, leaving out any pinned to their king by something else."""
    return [s for s in board.attackers(color, square) if square in board.pin(color, s)]


def _on(board: chess.Board, square: chess.Square) -> str:
    return f"the {PIECE_NAMES[board.piece_type_at(square)]} on {chess.square_name(square)}"


def _why_loose(passed: chess.Board, move: chess.Move) -> str | None:
    """Why what `move` takes can be taken, when counting the attackers and the guards says it."""
    square, them = move.to_square, passed.turn
    victim = passed.piece_type_at(square)
    if victim is None:
        return None
    what = _on(passed, square)
    attackers, guards = _able(passed, them, square), _able(passed, not them, square)
    taker = passed.piece_type_at(move.from_square)
    if PIECE_VALUES.get(taker, 100) < PIECE_VALUES[victim]:
        return f"{what} is attacked by {_on(passed, move.from_square)}, which is worth less."
    if not guards:
        return f"{what} is attacked and nothing guards it."
    if len(guards) < len(attackers) <= max(TIMES):
        return f"{what} is attacked {TIMES[len(attackers)]} and guarded {TIMES[len(guards)]}."
    return None


def whats_threatened(board: chess.Board, threat: Line | None) -> Threatened | None:
    """What the opponent's threat (EngineService.threat, with the student to move on `board`) is against, for asking
    the student to point at it. None when it isn't a real one.

    What's a right answer comes from the engine's line and the board. For a checkmate: the king, or the square it's
    given on. (One more than LONGEST_MATE moves off counts only for what it wins on the way.) For material: what the
    first move takes, or if that wins nothing, whatever of the student's is lost further along the line; and either
    way, if more is lost, everything the first move attacks and could go on to take (either half of a fork, and the
    king if it's a check). For a new queen: the pawn, or the square it queens on.
    """
    if threat is None or not real_threat(board, threat):
        return None
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    move, me = threat.move, board.turn
    san = numbered_san(passed, move)
    says = san.rstrip("#")
    mate = threat.score.mate()
    squares: set[chess.Square] = set()
    if board.color_at(move.to_square) == me:
        squares.add(move.to_square)

    if mate is not None and 0 < mate <= LONGEST_MATE:
        losses, _ = _losses(passed, threat.pv)
        end = passed.copy(stack=False)
        for step in threat.pv:
            end.push(step)
        if end.is_checkmate():
            squares.add(threat.pv[-1].to_square)
        squares |= {board.king(me), move.to_square, *(loss.stood for loss in losses)}
        text = f"{says} would be checkmate." if mate == 1 else f"{says} would lead to checkmate."
        return Threatened(move.uci(), san, text, _names(squares), True, 0)

    gain = material_change(passed, threat.pv, passed.turn)
    if gain < THREAT_MIN_MATERIAL:
        return None
    losses, promoted = _losses(passed, _settled(passed, threat.pv))
    # Taking on one square until it pays is one threat, against what stands there now.
    here = any(loss.at == 0 for loss in losses) or exchange_gain(passed, move.to_square) >= 1
    later = [loss for loss in losses if loss.at > 0]
    traded = len(threat.pv) > 1 and threat.pv[1].to_square == move.to_square  # then it isn't there to take anything
    hits = _hits(passed, move) if later and not traded else []
    squares |= set(hits)
    if here:
        # What else goes wrong once a piece is lost isn't what's threatened now.
        squares |= {loss.stood for loss in losses if loss.at == 0}
    else:
        squares |= {loss.stood for loss in later}
        for _, _, pawn in promoted:
            squares |= pawn
    if not squares:
        return None  # nothing to point at, so nothing to ask

    text = None
    after = passed.copy(stack=False)
    after.push(move)
    took = PIECE_VALUES.get(passed.piece_type_at(move.to_square), 0)
    if len(hits) >= 2 and PIECE_VALUES.get(after.piece_type_at(hits[0]), 100) > took:
        text = f"{says} would attack {_on(after, hits[0])} and {_on(after, hits[1])} at once."
    elif here:
        text = _why_loose(passed, move)
    elif promoted and promoted[0][0] == 0:
        text = f"{says} would make a new {PIECE_NAMES[move.promotion]}."
    elif later:
        loss = later[0]
        where = f" on {chess.square_name(loss.taken)}" if loss.stood == loss.taken else ""
        text = f"{says} would come first, and then {loss.san.rstrip('#')} takes the {loss.piece}{where}."
    return Threatened(
        move.uci(), san, text or f"{says} would win {material_phrase(gain)}.", _names(squares), False, gain
    )


def _names(squares: set[chess.Square]) -> tuple[str, ...]:
    return tuple(chess.square_name(s) for s in sorted(squares))


def threat_holds(board: chess.Board, threat: Line) -> bool:
    """Whether the opponent really comes out ahead by a threat that wins material, so that the student isn't asked to
    find one that comes to nothing a move after the counting stops (see gain_holds): the evaluation backs it up, or it
    takes a loose piece, or the gain is still there at the end of the engine's whole line. The evaluation alone won't
    do: in a game that's as good as lost it's far below the material, and a queen can still be hanging."""
    mate = threat.score.mate()
    if mate is not None and mate > 0:
        return True
    if mate is not None and -mate <= LONGEST_MATE:
        return False  # the student is about to give checkmate, whatever they lose on the way
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    them = passed.turn
    gain = material_change(passed, threat.pv, them)
    if gain_holds(passed, Analysis(them, threat.score, (threat,)), gain):
        return True
    # A loose pawn may be taken back some other way, but a loose piece is simply there to take.
    if passed.is_capture(threat.move) and exchange_gain(passed, threat.move.to_square) >= 2:
        return True
    end = passed.copy(stack=False)
    for move in _settled(passed, threat.pv, len(threat.pv)):
        end.push(move)
    return material_balance(end, them) - material_balance(passed, them) >= THREAT_MIN_MATERIAL


def also_loose(board: chess.Board, found: Threatened) -> list[list[chess.Move]]:
    """The opponent's captures of pieces that `found` doesn't cover, a list for each piece, when counting the
    exchanges says it's worth as much: with two knights hanging, either is a fair answer. The engine has to agree
    (EngineService.weigh) before one counts. Nothing's as big as a checkmate, so then there are none."""
    if found.mate:
        return []
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    return [
        [m for m in passed.legal_moves if m.to_square == square]
        for square in chess.SquareSet(passed.occupied_co[board.turn])
        if chess.square_name(square) not in found.squares and exchange_gain(passed, square) >= max(1, found.gain)
    ]
