"""Why a move is played, for the courses: what it takes, threatens, meets, develops, opens or pins.

Like the coach's other comments, it only says what's on the board and what the engine worked out. Two null-move
searches (EngineService.threat) say what each side was threatening: the opponent before the move, and the mover
after it. Everything else (captures, development, open lines, pins, squares in the centre) is read off the board.
"""

from __future__ import annotations

import chess

from .advice import threat_answer, threatened
from .coach import material_phrase
from .engine import Line
from .facts import PIECE_NAMES, real_threat
from .grading import PIECE_VALUES, is_recapture, material_balance, material_change

CENTER = (chess.D4, chess.E4, chess.D5, chess.E5)
HOME = {
    chess.WHITE: {chess.B1, chess.G1, chess.C1, chess.F1},
    chess.BLACK: {chess.B8, chess.G8, chess.C8, chess.F8},
}
SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)
# A slider has to gain at least this many squares for the move to count as opening a line for it.
LINE_MIN_SQUARES = 2
MAX_SENTENCES = 3

PLURALS = {"knight": "knights", "bishop": "bishops", "rook": "rooks", "queen": "queens", "pawn": "pawns"}


def _name(board: chess.Board, square: chess.Square) -> str:
    return PIECE_NAMES[board.piece_type_at(square)]


def _captured(board: chess.Board, move: chess.Move) -> chess.PieceType | None:
    if board.is_en_passant(move):
        return chess.PAWN
    return board.piece_type_at(move.to_square) if board.is_capture(move) else None


def _takes_back(board: chess.Board, move: chess.Move) -> bool:
    """Whether `move` recaptures: the opponent's last move was a capture on the same square. (Taking a piece
    that has just moved there without capturing anything isn't taking back.)"""
    if not is_recapture(board, move):
        return False
    earlier = board.copy()
    last = earlier.pop()
    return earlier.is_capture(last)


def _capture_sentence(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    victim = _captured(board, move)
    if victim is None:
        return None
    me = board.turn
    piece = board.piece_type_at(move.from_square)
    victim_name, where = PIECE_NAMES[victim], chess.square_name(move.to_square)
    if _takes_back(board, move):
        return f"Takes back on {where}."
    defended = after.is_attacked_by(not me, move.to_square)
    if defended and victim == piece:
        return f"Trades {PLURALS[PIECE_NAMES[piece]]}."
    if material_balance(board, me) < 0 and material_balance(after, me) <= 0:
        return f"Takes the {victim_name} on {where}, winning back material."
    if not defended or PIECE_VALUES[victim] > PIECE_VALUES.get(piece, 0):
        return f"Wins the {victim_name} on {where}."
    return f"Takes the {victim_name} on {where}."


def _threat_sentence(after: chess.Board, threat: Line | None) -> str | None:
    """What the mover threatens now (`after` has the opponent to move), if it's real: mate or material."""
    if threat is None:
        return None
    passed = after.copy(stack=False)
    passed.push(chess.Move.null())
    san = passed.san(threat.move)
    mate = threat.score.mate()
    if san.endswith("#") or mate == 1:
        return f"Threatens mate with {san}."
    if mate is not None and mate > 0:
        return f"Threatens a forced mate, starting with {san}."
    if not real_threat(after, threat):
        return None
    gain = material_change(passed, threat.pv, passed.turn)
    won = material_phrase(gain) if gain >= 1 else "material"
    if not passed.is_capture(threat.move) and not passed.gives_check(threat.move):
        return f"Prepares {san}, which would win {won}."
    target = threatened(after, threat)
    # The piece taken first is the one won only if it isn't simply taken back.
    taken_back = len(threat.pv) > 1 and threat.pv[1].to_square == threat.move.to_square
    if target and not taken_back and gain >= PIECE_VALUES[after.piece_type_at(threat.move.to_square)]:
        return f"Threatens {san}, winning the {target}."
    return f"Threatens {san}, winning {won}."


def _attacks(board: chess.Board, move: chess.Move, after: chess.Board) -> list[tuple[chess.Square, str]]:
    """Opponent pieces the moved piece now attacks that it could win: worth more than it, or undefended. None if
    the moved piece can itself be taken by something no more valuable (it's a trade, not an attack)."""
    me, them = board.turn, not board.turn
    piece = after.piece_type_at(move.to_square)
    value = PIECE_VALUES.get(piece, 100)
    if any(PIECE_VALUES.get(after.piece_type_at(s), 100) <= value for s in after.attackers(them, move.to_square)):
        return []
    found = []
    for square in after.attacks(move.to_square):
        victim = after.piece_at(square)
        if victim is None or victim.color != them or victim.piece_type == chess.KING:
            continue
        if square in board.attacks(move.from_square) and board.piece_at(move.from_square) == chess.Piece(piece, me):
            continue  # it attacked this already
        if PIECE_VALUES[victim.piece_type] > value or not after.attackers(them, square):
            found.append((square, f"{PIECE_NAMES[victim.piece_type]} on {chess.square_name(square)}"))
    return sorted(found, key=lambda f: -PIECE_VALUES[after.piece_type_at(f[0])])


def _challenges(move: chess.Move, after: chess.Board) -> str | None:
    """'Challenges the knight on e5': the piece that moved and an opponent piece of the same kind now attack
    each other, so one of them can be traded for the other."""
    piece = after.piece_type_at(move.to_square)
    them = not after.piece_at(move.to_square).color
    for square in after.attackers(them, move.to_square):
        if after.piece_type_at(square) == piece and square in after.attacks(move.to_square):
            return f"Challenges the {PIECE_NAMES[piece]} on {chess.square_name(square)}."
    return None


def _discovers(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """'Uncovers an attack on the queen on a4 by the bishop on d7': moving out of the way lets another piece
    attack something it could win (worth more than it, or undefended)."""
    me, them = board.turn, not board.turn
    for piece in SLIDERS:
        for square in after.pieces(piece, me):
            if square == move.to_square:
                continue
            for target in after.attacks(square):
                victim = after.piece_at(target)
                if victim is None or victim.color != them or victim.piece_type == chess.KING:
                    continue
                if target in board.attacks(square):
                    continue
                if PIECE_VALUES[victim.piece_type] > PIECE_VALUES[piece] or not after.attackers(them, target):
                    return (f"Uncovers an attack on the {PIECE_NAMES[victim.piece_type]} on "
                            f"{chess.square_name(target)} by the {PIECE_NAMES[piece]} on {chess.square_name(square)}.")
    return None


def _escapes(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """'Gets the knight on c6 out of the attack': the piece that moved was there to be won (attacked by
    something worth less, or attacked and undefended), and isn't where it went."""

    def en_prise(b: chess.Board, square: chess.Square, color: chess.Color) -> bool:
        value = PIECE_VALUES.get(b.piece_type_at(square), 100)
        attackers = b.attackers(not color, square)
        cheaper = any(PIECE_VALUES.get(b.piece_type_at(s), 100) < value for s in attackers)
        return cheaper or (bool(attackers) and not b.attackers(color, square))

    me = board.turn
    piece = board.piece_type_at(move.from_square)
    if piece in (chess.KING, chess.PAWN) or not en_prise(board, move.from_square, me):
        return None
    if en_prise(after, move.to_square, me):
        return None
    return f"Gets the {PIECE_NAMES[piece]} on {chess.square_name(move.from_square)} out of the attack."


def _meets_threat(board: chess.Board, move: chess.Move, threat: Line | None) -> str | None:
    """How the move answers what the opponent was threatening, if anything real."""
    answer = threat_answer(board, move, threat)
    target = threatened(board, threat)
    if answer is None or target is None:
        return None
    return {
        "move": f"Gets the {target} out of the attack.",
        "defend": f"Defends the {target}.",
        "block": f"Shuts out the attack on the {target}.",
        "ignore": f"Leaves the {target} to be taken: the engine finds this worth more.",
    }.get(answer)


def _reach(board: chess.Board, color: chess.Color) -> dict[chess.Square, int]:
    """How many squares each of `color`'s bishops, rooks and queens attacks."""
    return {s: len(board.attacks(s)) for p in SLIDERS for s in board.pieces(p, color)}


def _opens_lines(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """'Opens lines for the queen and the bishop on f1': sliders (not the one that moved) that see further."""
    me = board.turn
    before, now = _reach(board, me), _reach(after, me)
    opened = [s for s, n in now.items() if s != move.to_square and n - before.get(s, n) >= LINE_MIN_SQUARES]
    if not opened:
        return None
    names = []
    for s in sorted(opened, key=lambda s: -PIECE_VALUES[after.piece_type_at(s)]):
        name = _name(after, s)
        alone = len(after.pieces(after.piece_type_at(s), me)) == 1
        names.append(f"the {name}" if alone else f"the {name} on {chess.square_name(s)}")
    return f"Opens {'a line' if len(names) == 1 else 'lines'} for {' and '.join(names[:2])}."


def _pins(board: chess.Board, after: chess.Board) -> str | None:
    """'Pins the knight on c6 to the king': an opponent piece that can't move now without exposing its king."""
    them = not board.turn
    for square in chess.SQUARES:
        piece = after.piece_at(square)
        if piece and piece.color == them and piece.piece_type not in (chess.KING, chess.PAWN):
            if after.is_pinned(them, square) and not board.is_pinned(them, square):
                return f"Pins the {PIECE_NAMES[piece.piece_type]} on {chess.square_name(square)} to the king."
    return None


def _center(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """For a pawn move: 'Takes control of d4, ready for d4' or 'Claims space in the center'."""
    if board.piece_type_at(move.from_square) != chess.PAWN or board.is_capture(move):
        return None
    me = board.turn
    if move.to_square in CENTER:
        return "Claims space in the center."
    covered = [s for s in CENTER if s in after.attacks(move.to_square) and s not in board.attacks(move.from_square)]
    if not covered:
        return None
    square = covered[0]
    name = chess.square_name(square)
    if after.piece_at(square) is None and _pawn_can_reach(after, me, square):
        return f"Takes control of {name}, so the {name[0]}-pawn can go there."
    return f"Takes control of {name}."


def _pawn_can_reach(board: chess.Board, color: chess.Color, square: chess.Square) -> bool:
    """Whether one of `color`'s pawns can step straight onto the empty `square` next move."""
    step = -8 if color == chess.WHITE else 8
    pawn = chess.Piece(chess.PAWN, color)
    one = square + step
    if 0 <= one < 64 and board.piece_at(one) == pawn:
        return True
    two = square + 2 * step
    home_rank = 1 if color == chess.WHITE else 6
    return (0 <= two < 64 and board.piece_at(two) == pawn and chess.square_rank(two) == home_rank
            and board.piece_at(one) is None)


def why(board: chess.Board, move: chess.Move, threat_before: Line | None, threat_after: Line | None) -> str:
    """Why `move`, played on `board`, is played, in up to three short sentences, the most important first.

    `threat_before` is what the opponent would play if the mover passed (EngineService.threat on `board`), and
    `threat_after` what the mover would play next if the opponent passed (EngineService.threat after the move).
    """
    after = board.copy()
    after.push(move)
    if after.is_checkmate():
        return "Checkmate."
    me = board.turn
    piece = board.piece_type_at(move.from_square)
    found: list[str] = []

    if board.is_castling(move):
        found.append("Castles: the king gets to safety and the rook comes into play.")
    capture = _capture_sentence(board, move, after)
    if capture:
        found.append(capture)
    if after.is_check():
        found.append("Gives check.")
    if not capture:
        meets, escapes = _meets_threat(board, move, threat_before), _escapes(board, move, after)
        # Both, when the move saves one piece and covers another (7.Qd1 takes the queen out of an attack
        # and defends the knight on f3).
        if escapes:
            found.append(escapes)
        if meets and not (escapes and "out of the attack" in meets):
            found.append(meets)
    discovered = _discovers(board, move, after)
    if discovered:
        found.append(discovered)
    if piece in (chess.KNIGHT, chess.BISHOP) and move.from_square in HOME[me] and not capture:
        found.append(f"Develops the {PIECE_NAMES[piece]}.")
    threat = _threat_sentence(after, threat_after)
    attacked = [name for _, name in _attacks(board, move, after) if not (threat and name in threat)]
    if attacked:
        found.append(f"Attacks the {' and the '.join(attacked[:2])}.")
    elif not capture and piece != chess.PAWN and (challenge := _challenges(move, after)):
        found.append(challenge)
    # A quiet threat ("Prepares ...") matters less than a piece attacked outright.
    if threat and not (attacked and threat.startswith("Prepares")):
        found.append(threat)
    for extra in (_pins(board, after), _center(board, move, after)):
        if extra:
            found.append(extra)
    # Opening lines is what a pawn move is often for; after a piece move it's a side effect.
    lines = _opens_lines(board, move, after)
    if lines and (piece == chess.PAWN or not found):
        found.append(lines)
    if not found:
        found.append(f"Improves the {PIECE_NAMES[piece]}." if piece != chess.PAWN else "A useful pawn move.")
    return " ".join(found[:MAX_SENTENCES])
