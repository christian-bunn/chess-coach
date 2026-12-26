"""Why a move is played, for the courses: what it takes, threatens, meets, develops, opens or pins.

Like the coach's other comments, it only says what's on the board and what the engine worked out. Two null-move
searches (EngineService.threat) say what each side was threatening: the opponent before the move, and the mover
after it. Everything else (captures, development, open lines, pins, squares in the centre) is read off the board.

It's for a beginner, beside a written note on the plan, so it keeps to what the move itself does, in a sentence or
two, and leaves out what's true but beside the point: a threat that was there before the move, a quiet move that
might win something later, a pawn the move doesn't mind losing.
"""

from __future__ import annotations

import chess

from .advice import threat_answer, threatened
from .coach import material_phrase
from .engine import Line
from .facts import PIECE_NAMES, real_threat
from .grading import PIECE_VALUES, is_recapture, material_balance, material_change

CENTRE = (chess.D4, chess.E4, chess.D5, chess.E5)
HOME = {
    chess.WHITE: {chess.B1, chess.G1, chess.C1, chess.F1},
    chess.BLACK: {chess.B8, chess.G8, chess.C8, chess.F8},
}
SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)
# A slider has to gain at least this many squares for the move to count as opening a line for it.
LINE_MIN_SQUARES = 2
MAX_SENTENCES = 2

PLURALS = {"knight": "knights", "bishop": "bishops", "rook": "rooks", "queen": "queens", "pawn": "pawns"}


def _name(board: chess.Board, square: chess.Square) -> str:
    return PIECE_NAMES[board.piece_type_at(square)]


def _working(board: chess.Board, color: chess.Color, square: chess.Square) -> set[chess.Square]:
    """`color`'s pieces that could really take on `square`: not the ones pinned to their king by something else."""
    return {s for s in board.attackers(color, square) if not board.is_pinned(color, s) or square in board.pin(color, s)}


def _captured(board: chess.Board, move: chess.Move) -> chess.PieceType | None:
    if board.is_en_passant(move):
        return chess.PAWN
    return board.piece_type_at(move.to_square) if board.is_capture(move) else None


def takes_back(board: chess.Board, move: chess.Move) -> bool:
    """Whether `move` gets back what the opponent has just taken on the same square. Taking a piece that has moved
    there without capturing isn't taking back, and nor is taking once more when the trade so far is even."""
    if not is_recapture(board, move):
        return False
    earlier = board.copy()
    while earlier.move_stack:
        last = earlier.pop()
        if last.to_square != move.to_square or not earlier.is_capture(last):
            earlier.push(last)
            break
    return material_balance(board, board.turn) < material_balance(earlier, board.turn)


def _capture_sentence(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    victim = _captured(board, move)
    if victim is None:
        return None
    me = board.turn
    piece = board.piece_type_at(move.from_square)
    victim_name, where = PIECE_NAMES[victim], chess.square_name(move.to_square)
    if board.is_en_passant(move):
        return f"Takes the {where[0]}-pawn en passant, as if it had moved only one square."
    if takes_back(board, move):
        return f"Takes back on {where}."
    takes = f"Takes the {victim_name} on {where}"
    guards, working = after.attackers(not me, move.to_square), _working(after, not me, move.to_square)
    if guards and not working:
        guard = min(guards)
        return f"{takes}: the {_name(after, guard)} on {chess.square_name(guard)} is pinned, so it can't take back."
    if material_balance(board, me) < 0 and material_balance(after, me) <= 0:
        return f"{takes}, winning back material."
    if working and victim == piece:
        return f"Trades {PLURALS[PIECE_NAMES[piece]]}."
    if PIECE_VALUES[victim] > PIECE_VALUES.get(piece, 100):
        return f"Wins the {victim_name} on {where}."
    return f"{takes}." if working else f"{takes}, which isn't defended."


def _was_there(board: chess.Board, after: chess.Board, capture: chess.Move) -> bool:
    """Whether the mover could make this capture just as well before the move: nothing has joined in attacking the
    square, and nothing that defended it has gone or been pinned."""
    me, square = board.turn, capture.to_square
    before, now = _working(board, me, square), _working(after, me, square)
    return (
        board.piece_at(square) == after.piece_at(square)
        and capture.from_square in before
        and not now - before
        and not _working(board, not me, square) - _working(after, not me, square)
    )


def _threat_sentence(board: chess.Board, after: chess.Board, threat: Line | None) -> str | None:
    """What the mover threatens now (`after` has the opponent to move), if it's real (mate or material), direct (a
    capture or a check) and new."""
    if threat is None:
        return None
    passed = after.copy(stack=False)
    passed.push(chess.Move.null())
    san = passed.san(threat.move)
    mate = threat.score.mate()
    if san.endswith("#") or mate == 1:
        return f"Threatens checkmate with {san}."
    if mate is not None and mate > 0:
        return f"Threatens {san}, which leads to checkmate."
    if not real_threat(after, threat) or not (passed.is_capture(threat.move) or passed.gives_check(threat.move)):
        return None
    if board.is_capture(move := after.peek()) and _cheaply_taken(after, move.to_square):
        return None  # it's about to be taken back, so what it could do next isn't the point
    if passed.is_capture(threat.move) and _was_there(board, after, threat.move):
        return None
    gain = material_change(passed, threat.pv, passed.turn)
    if gain < 2 and not passed.is_capture(threat.move):
        return None  # a check that picks up a pawn somewhere: true, but nobody plays a move for that
    won = material_phrase(gain) if gain >= 1 else "material"
    target = threatened(after, threat)
    # The piece taken first is the one won only if it isn't simply taken back.
    taken_back = len(threat.pv) > 1 and threat.pv[1].to_square == threat.move.to_square
    if target and not taken_back and gain >= PIECE_VALUES[after.piece_type_at(threat.move.to_square)]:
        return f"Threatens {san}, winning the {target}."
    return f"Threatens {san}, winning {won}."


def _cheaply_taken(after: chess.Board, square: chess.Square) -> bool:
    """Whether the piece on `square` can be taken by something worth no more than it, so it's only there to trade."""
    piece = after.piece_at(square)
    value = PIECE_VALUES.get(piece.piece_type, 100)
    return any(PIECE_VALUES.get(after.piece_type_at(s), 100) <= value for s in after.attackers(not piece.color, square))


def _attacks(board: chess.Board, move: chess.Move, after: chess.Board) -> list[tuple[chess.Square, str]]:
    """Opponent pieces the moved piece now attacks that it could win: worth more than it, or undefended. If the moved
    piece can itself be traded, only what's worth more than it counts, and only if the trade would be even: the moved
    piece is guarded, and nothing cheaper can take it."""
    me, them = board.turn, not board.turn
    piece = after.piece_type_at(move.to_square)
    value = PIECE_VALUES.get(piece, 100)
    takers = [PIECE_VALUES.get(after.piece_type_at(s), 100) for s in after.attackers(them, move.to_square)]
    tradeable = any(t <= value for t in takers)
    if tradeable and (min(takers) < value or not after.attackers(me, move.to_square)):
        return []
    found = []
    for square in after.attacks(move.to_square):
        victim = after.piece_at(square)
        if victim is None or victim.color != them or victim.piece_type == chess.KING:
            continue
        if square in board.attacks(move.from_square) and board.piece_at(move.from_square) == chess.Piece(piece, me):
            continue  # it attacked this already
        if PIECE_VALUES[victim.piece_type] > value or not (tradeable or after.attackers(them, square)):
            found.append((square, f"{PIECE_NAMES[victim.piece_type]} on {chess.square_name(square)}"))
    return sorted(found, key=lambda f: -PIECE_VALUES[after.piece_type_at(f[0])])


def _challenges(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """'Challenges the knight on e5': the piece that moved and an opponent piece of the same kind now attack
    each other, so one of them can be traded for the other. Or a knight attacks a bishop."""
    piece = after.piece_type_at(move.to_square)
    them = not after.piece_at(move.to_square).color
    for square in after.attackers(them, move.to_square):
        if after.piece_type_at(square) == piece and square in after.attacks(move.to_square):
            if piece == chess.QUEEN:
                return "Offers to trade queens."
            facing = square in board.attacks(move.from_square)
            return f"{'Still faces' if facing else 'Challenges'} the {PIECE_NAMES[piece]} on {chess.square_name(square)}."
    if piece == chess.KNIGHT:
        for square in after.attacks(move.to_square):
            if after.piece_at(square) == chess.Piece(chess.BISHOP, them):
                return f"Goes after the bishop on {chess.square_name(square)}."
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
                if victim is None or victim.color != them or victim.piece_type in (chess.KING, chess.PAWN):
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
        "block": f"Blocks the attack on the {target}.",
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


def _pinned(board: chess.Board, color: chess.Color) -> dict[chess.Square, tuple[chess.Square, str]]:
    """`color`'s pieces that are pinned, with what pins each and to what: to the king, so the piece can't move at all,
    or by a bishop or rook to the queen, so moving it would cost her. (Pawns are left out: they seldom mind.)"""
    found = {}
    for what, targets in (("king", board.pieces(chess.KING, color)), ("queen", board.pieces(chess.QUEEN, color))):
        for target in targets:
            for piece in SLIDERS if what == "king" else (chess.BISHOP, chess.ROOK):
                for pinner in board.pieces(piece, not color):
                    between = [s for s in chess.SquareSet.between(pinner, target) if board.piece_at(s)]
                    if len(between) != 1 or board.color_at(between[0]) != color or between[0] in found:
                        continue
                    kind = board.piece_type_at(between[0])
                    # The slider has to move along this line, and pinning its own kind is only an offer to trade.
                    if between[0] in board.attacks(pinner) and kind not in (chess.PAWN, piece):
                        found[between[0]] = (pinner, what)
    return found


def _pins(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """'Pins the knight on c6 to the king.'"""
    them = not board.turn
    before = _pinned(board, them)
    for square, (pinner, what) in _pinned(after, them).items():
        if square not in before and not (pinner == move.to_square and _cheaply_taken(after, pinner)):
            return f"Pins the {_name(after, square)} on {chess.square_name(square)} to the {what}."
    return None


def _breaks_pin(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """'Breaks the pin on the knight on c6.'"""
    now = _pinned(after, board.turn)
    for square in _pinned(board, board.turn):
        if square != move.from_square and square not in now:
            return f"Breaks the pin on the {_name(board, square)} on {chess.square_name(square)}."
    return None


def _covers(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """'Defends the pawn on e5.' when the piece that moved guards something that was attacked and had no guard."""
    me = board.turn
    for square in after.attacks(move.to_square):
        if after.color_at(square) != me or after.piece_type_at(square) == chess.KING:
            continue
        if board.is_attacked_by(not me, square) and not board.attackers(me, square):
            return f"Defends the {_name(board, square)} on {chess.square_name(square)}."
    return None


def _answers_check(board: chess.Board, move: chess.Move) -> str | None:
    if not board.is_check() or board.is_capture(move):
        return None
    return "Moves the king out of check." if board.piece_type_at(move.from_square) == chess.KING else "Blocks the check."


def _rook_file(move: chess.Move, after: chess.Board) -> str | None:
    """'Puts the rook on the open e-file.' (or half-open: none of its own pawns in the way)."""
    if after.piece_type_at(move.to_square) != chess.ROOK or chess.square_file(move.to_square) == chess.square_file(move.from_square):
        return None
    pawns = after.pieces_mask(chess.PAWN, chess.WHITE), after.pieces_mask(chess.PAWN, chess.BLACK)
    file = chess.BB_FILES[chess.square_file(move.to_square)]
    name = chess.FILE_NAMES[chess.square_file(move.to_square)]
    mine, theirs = pawns if after.piece_at(move.to_square).color == chess.WHITE else pawns[::-1]
    if mine & file:
        return f"Puts the rook behind the {name}-pawn."
    return f"Puts the rook on the {'half-open' if theirs & file else 'open'} {name}-file."


def _makes_room(move: chess.Move, after: chess.Board) -> str | None:
    """'Makes room for the bishop on g7.' when a knight's pawn steps up in front of a bishop still at home."""
    if after.piece_type_at(move.to_square) != chess.PAWN or chess.square_file(move.to_square) not in (1, 6):
        return None
    if chess.square_distance(move.from_square, move.to_square) != 1 or after.piece_at(move.from_square) is not None:
        return None
    me = after.color_at(move.to_square)
    home = chess.square(2 if chess.square_file(move.to_square) == 1 else 5, 0 if me == chess.WHITE else 7)
    if after.piece_at(home) != chess.Piece(chess.BISHOP, me):
        return None
    return f"Makes room for the bishop on {chess.square_name(move.from_square)}."


def _advances(move: chess.Move, after: chess.Board) -> str | None:
    """'Pushes into Black's half of the board.'"""
    if after.piece_type_at(move.to_square) != chess.PAWN:
        return None
    rank, them = chess.square_rank(move.to_square), "Black" if after.color_at(move.to_square) == chess.WHITE else "White"
    return f"Pushes into {them}'s half of the board." if (rank >= 4) == (them == "Black") else None


def _guards(move: chess.Move, after: chess.Board) -> str | None:
    """'Keeps pieces off g4.' for a small step by a rook's pawn (h3, ...a6)."""
    if after.piece_type_at(move.to_square) != chess.PAWN or chess.square_file(move.to_square) not in (0, 7):
        return None
    if chess.square_distance(move.from_square, move.to_square) != 1:
        return None
    [square] = after.attacks(move.to_square)
    return f"Keeps pieces off {chess.square_name(square)}." if after.piece_at(square) is None else None


def _centre(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """For a pawn move: 'Takes control of d4, so the d-pawn can go there' or 'Claims space in the centre'."""
    if board.piece_type_at(move.from_square) != chess.PAWN or board.is_capture(move):
        return None
    me = board.turn
    if move.to_square in CENTRE:
        return "Claims space in the centre."
    covered = [s for s in CENTRE if s in after.attacks(move.to_square) and s not in board.attacks(move.from_square)]
    if not covered:
        return None
    square = covered[0]
    name = chess.square_name(square)
    if after.color_at(square) == me:
        return f"Backs up the {_name(after, square)} on {name}."
    if after.piece_at(square) == chess.Piece(chess.PAWN, not me):
        return f"Challenges the pawn on {name}."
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


# The kinds of thing `reasons` says that aren't about winning something now: what an opening move is for.
POSITIONAL = frozenset({"develop", "centre", "lines", "quiet"})


def reasons(
    board: chess.Board, move: chess.Move, threat_before: Line | None, threat_after: Line | None
) -> list[tuple[str, str]]:
    """Everything worth saying about why `move`, played on `board`, is played, the most important first: each a kind
    ("capture", "check", "fork", "threat", "develop" and so on) and a sentence.

    `threat_before` is what the opponent would play if the mover passed (EngineService.threat on `board`), and
    `threat_after` what the mover would play next if the opponent passed (EngineService.threat after the move).
    """
    after = board.copy()
    after.push(move)
    if after.is_checkmate():
        return [("mate", "Checkmate.")]
    me = board.turn
    piece = board.piece_type_at(move.from_square)
    found: list[tuple[str, str]] = []

    if board.is_castling(move):
        found.append(("castle", "Castles: the king gets to safety and the rook comes into play."))
    capture = _capture_sentence(board, move, after)
    if capture:
        found.append(("capture", capture))
    if answer := _answers_check(board, move):
        found.append(("answer", answer))
    attacks = _attacks(board, move, after)
    if after.is_check():
        # A check that also hits something is played for that.
        found.append(("check", f"Gives check, and attacks the {attacks.pop(0)[1]} too." if attacks else "Gives check."))
    elif len(attacks) > 1 and all(after.piece_type_at(square) != chess.PAWN for square, _ in attacks[:2]):
        found.append(("fork", f"Attacks the {attacks[0][1]} and the {attacks[1][1]} at the same time."))
        attacks = []
    if not capture:
        meets, escapes = _meets_threat(board, move, threat_before), _escapes(board, move, after)
        # Both, when the move saves one piece and covers another (7.Qd1 takes the queen out of an attack
        # and defends the knight on f3).
        if escapes:
            found.append(("escape", escapes))
        if meets and not (escapes and "out of the attack" in meets):
            found.append(("meet", meets))
        elif covers := _covers(board, move, after):
            found.append(("meet", covers))
        if unpins := _breaks_pin(board, move, after):
            found.append(("unpin", unpins))
    if discovered := _discovers(board, move, after):
        found.append(("discover", discovered))
    if piece in (chess.KNIGHT, chess.BISHOP) and move.from_square in HOME[me] and not capture:
        found.append(("develop", f"Develops the {PIECE_NAMES[piece]}."))
    if pin := _pins(board, move, after):
        found.append(("pin", pin))
    hit = {square for square, _ in _attacks(board, move, after)}
    threat = _threat_sentence(board, after, threat_after)
    if threat and threat_after.move.from_square == move.to_square and threat_after.move.to_square in hit:
        # If the threat is just to take something the piece now attacks, "attacks" says it all.
        threat = threat if "checkmate" in threat else None
    attacked = [name for _, name in attacks]
    if attacked:
        found.append(("attack", f"Attacks the {' and the '.join(attacked[:2])}."))
    elif not capture and piece != chess.PAWN and (challenge := _challenges(board, move, after)):
        found.append(("attack", challenge))
    if threat:
        found.append(("threat", threat))
    centre = _centre(board, move, after)
    if centre and not any(said.endswith(centre.split()[-1]) for _, said in found):  # not the same pawn twice
        found.append(("centre", centre))
    if piece == chess.KNIGHT and move.to_square in CENTRE and not capture:
        found.append(("centre", "Puts the knight in the centre."))
    # Opening lines is what a pawn move is often for; after a piece move it's a side effect.
    lines = _opens_lines(board, move, after)
    if lines and (piece == chess.PAWN or not found):
        found.append(("lines", lines))
    if not found:
        found.append(("quiet", _rook_file(move, after) or _makes_room(move, after) or _guards(move, after) or _advances(move, after)
                      or ("A quiet pawn move." if piece == chess.PAWN else f"Moves the {PIECE_NAMES[piece]} to {chess.square_name(move.to_square)}.")))
    return found


def why(board: chess.Board, move: chess.Move, threat_before: Line | None, threat_after: Line | None) -> str:
    """Why `move`, played on `board`, is played, in a short sentence or two, the most important first (see
    `reasons` for the two threats)."""
    return " ".join(text for _, text in reasons(board, move, threat_before, threat_after)[:MAX_SENTENCES])
