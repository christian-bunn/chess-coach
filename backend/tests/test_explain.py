"""Why a move is played: made-up threat searches stand in for the engine's, so these run without Stockfish."""

import chess
import chess.engine

from app.engine import Line
from app.explain import why

MAIN_LINE = ["e4", "e5", "Nf3", "Nc6", "c3", "Nf6", "d4", "Nxe4", "d5", "Ne7", "Nxe5", "Ng6", "Nxg6"]


def position(*sans):
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board


def threat(board, *sans, cp=200, mate=None):
    """What the side that just moved on `board` would play if it could move again (as EngineService.threat)."""
    passed = board.copy()
    passed.push(chess.Move.null())
    moves = []
    for san in sans:
        moves.append(passed.parse_san(san))
        passed.push(moves[-1])
    return Line(chess.engine.Mate(mate) if mate else chess.engine.Cp(cp), tuple(moves))


def explain(board, san, before=(), after=()):
    """`why` for `san` on `board`, with the threats before and after it given as SAN lines."""
    move = board.parse_san(san)
    later = board.copy()
    later.push(move)
    return why(board, move, threat(board, *before) if before else None, threat(later, *after) if after else None)


# ------------------------------------------------------------------------------------ attacking and threatening


def test_attacks_an_undefended_pawn():
    assert explain(position("e4", "e5", "Nf3", "Nc6", "c3"), "Nf6") == "Develops the knight. Attacks the pawn on e4."


def test_a_threat_to_take_what_it_attacks_is_said_once():
    attacks = "Develops the knight. Attacks the pawn on e5."
    assert explain(position("e4", "e5"), "Nf3", after=["Nxe5"]) == attacks
    assert explain(position("e4", "e5"), "Nf3", after=["Bc4"]) == attacks  # and a quiet plan isn't a threat


def test_threatens_something_defended():
    # The knight on c6 defends e5, but the rook makes it two attackers against one.
    board = position("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3", "O-O", "O-O", "d5", "exd5", "Nxd5")
    assert explain(board, "Re1", after=["Nxe5"]) == "Threatens Nxe5, winning the pawn on e5."


def test_a_threat_that_was_there_before_isnt_the_point():
    # White could take on e5 before 3.d3 as well as after it.
    board = position("e4", "e5", "Nf3", "h6")
    assert "Nxe5" not in explain(board, "d3", after=["Nxe5"])
    # Pinning the knight that defends e5 is another matter.
    board = position("e4", "e5", "Nf3", "Nc6", "c3", "d5", "d3", "h6")
    assert explain(board, "Qa4", after=["Nxe5"]) == "Pins the knight on c6 to the king. Threatens Nxe5, winning the pawn on e5."


def test_what_might_come_later_is_left_out():
    # After 5.d5 the engine's plan is a quiet move, Qe2, that would win something.
    assert explain(position(*MAIN_LINE[:8]), "d5", after=["Qe2", "f5", "dxc6"]) == (
        "Attacks the knight on c6. Claims space in the centre."
    )
    # A piece that's about to be taken back threatens nothing.
    board = position("e4", "e5", "Nf3", "Nc6", "d4", "exd4", "Nxd4", "Bc5")
    assert explain(board, "Nxc6", after=["Nxd8"]) == "Trades knights."


def test_a_fork():
    board = position("e4", "e5", "Nf3", "Nc6", "Nc3", "Nf6", "Bc4", "Nxe4", "Nxe4")
    assert explain(board, "d5", after=["dxe4"]).startswith(
        "Attacks the bishop on c4 and the knight on e4 at the same time."
    )


def test_a_check_that_attacks_something_too():
    board = position("e4", "e5", "Nf3", "Nc6", "Bc4", "Nd4", "Nxd4", "exd4", "O-O", "Bc5", "Bxf7+", "Kxf7")
    assert explain(board, "Qh5+") == "Gives check, and attacks the bishop on c5 too."


def test_a_traded_piece_can_still_attack_a_queen():
    # Black can trade the pawn on d4, but the bishop has to move or be taken all the same.
    board = position("e4", "e5", "Nf3", "Nc6", "c3", "Bc5")
    assert explain(board, "d4", after=["dxc5"]) == "Attacks the bishop on c5. Claims space in the centre."


def test_threatens_mate():
    board = position("e4", "e5", "Bc4", "Nc6")
    assert explain(board, "Qh5", after=["Qxf7#"]) == "Threatens checkmate with Qxf7#."
    after = position("e4", "e5", "Bc4", "Nc6", "Qh5")
    assert why(board, board.parse_san("Qh5"), None, threat(after, "Bxf7+", mate=3)) == (
        "Threatens Bxf7+, which leads to checkmate."
    )


def test_checkmate():
    assert explain(position("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"), "Qxf7#") == "Checkmate."


# ------------------------------------------------------------------------------------------ defending


def test_defends_what_was_attacked():
    board = position("e4", "e5", "Nf3")
    defends = "Defends the pawn on e5. Develops the knight."
    assert explain(board, "Nc6", before=["Nxe5"]) == defends
    assert explain(board, "Nc6", before=["d4"]) == defends  # the board shows it even if the engine prefers another plan


def test_leaving_a_pawn_isnt_explained_as_a_threat_ignored():
    board = position("e4", "e5", "Nf3", "Nc6", "c3", "Nf6")
    assert explain(board, "d4", before=["Nxe4"]) == (
        "Claims space in the centre. Opens lines for the queen and the bishop on c1."
    )


def test_escapes_an_attack():
    board = position(*MAIN_LINE[:9])
    escapes = "Gets the knight on c6 out of the attack."
    assert explain(board, "Ne7", before=["dxc6"]) == escapes
    # Even when the engine's threat search found something else, a knight attacked by a pawn that steps away
    # is getting out of the attack.
    assert explain(board, "Ne7", before=["Qe2"]) == escapes


def test_a_piece_doesnt_defend_the_square_it_left():
    board = position("e4", "e5", "Nf3", "Nc6", "c3", "Nf6", "d4", "exd4", "e5", "Ne4", "Qe2")
    assert explain(board, "Nc5") == "Gets the knight on e4 out of the attack."


QA4_LINE = ["e4", "e5", "Nf3", "Nc6", "c3", "d5", "Qa4", "Qd6", "d3", "Bd7", "exd5"]


def test_saves_one_piece_and_defends_another():
    board = position(*QA4_LINE, "Nd4")
    assert explain(board, "Qd1", before=["Nxf3+", "gxf3", "Bxa4"]) == (
        "Gets the queen on a4 out of the attack. Defends the knight on f3."
    )


def test_answers_a_check():
    board = position("e4", "e5", "Nf3", "Nc6", "c3", "Bc5", "d4", "exd4", "cxd4", "Bb4+")
    assert explain(board, "Bd2") == "Blocks the check. Develops the bishop."
    board = position("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "Ng5", "Bc5", "Bxf7+")
    assert explain(board, "Ke7") == "Moves the king out of check."


# --------------------------------------------------------------------------------------------- lines and pins


def test_uncovers_an_attack():
    # The knight isn't out of the attack on d4 (c3 hits it there): what matters is the bishop now hitting a4.
    board = position(*QA4_LINE)
    assert explain(board, "Nd4").startswith("Uncovers an attack on the queen on a4 by the bishop on d7.")


def test_pins_to_the_king_and_to_the_queen():
    board = position("e4", "e5", "Nf3", "d6", "d4", "Nc6")
    assert explain(board, "Bb5") == "Develops the bishop. Pins the knight on c6 to the king."
    board = position("e4", "e5", "Nf3", "d6", "d4")
    assert explain(board, "Bg4") == "Develops the bishop. Pins the knight on f3 to the queen."


def test_breaks_a_pin():
    board = position("e4", "e5", "Nf3", "d6", "d4", "Bg4")
    assert explain(board, "Be2") == "Breaks the pin on the knight on f3. Develops the bishop."


def test_prepares_d4_and_opens_the_queens_line():
    assert explain(position("e4", "e5", "Nf3", "Nc6"), "c3") == (
        "Takes control of d4, so the d-pawn can go there. Opens a line for the queen."
    )


# --------------------------------------------------------------------------------------------- taking


def test_wins_back_a_pawn():
    board = position(*MAIN_LINE[:10])
    assert explain(board, "Nxe5").startswith("Takes the pawn on e5, winning back material.")


def test_takes_what_a_pinned_piece_cant_defend():
    board = position("e4", "e5", "Nf3", "Nc6", "c3", "d5", "Qa4", "Nf6")
    assert explain(board, "Nxe5") == "Takes the pawn on e5: the knight on c6 is pinned, so it can't take back."


def test_trades_and_takes_back():
    assert explain(position(*MAIN_LINE[:12]), "Nxg6") == "Trades knights."
    assert explain(position(*MAIN_LINE), "hxg6") == "Takes back on g6. Opens a line for the rook on h8."
    # Taking once more after an even trade isn't taking back.
    board = position("d4", "d5", "c4", "e6", "Nc3", "Nf6", "Bg5", "Nbd7", "cxd5", "exd5")
    assert explain(board, "Nxd5").startswith("Takes the pawn on d5.")


def test_en_passant():
    board = position("e4", "e6", "e5", "d5")
    assert explain(board, "exd6").startswith("Takes the d-pawn en passant")


# --------------------------------------------------------------------------------------------- quiet moves


def test_challenges_a_piece_of_the_same_kind():
    assert explain(position(*MAIN_LINE[:11]), "Ng6") == "Challenges the knight on e5."
    board = position("d4", "d5", "Bf4", "Nf6", "e3", "e6", "Nf3", "Bd6")
    assert explain(board, "Bg3") == "Still faces the bishop on d6."


def test_castles():
    board = position("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5")
    assert explain(board, "O-O").startswith("Castles: the king gets to safety and the rook comes into play.")


def test_pawns_and_the_centre():
    assert explain(position("e4", "e5", "Nf3", "Nc6", "c3"), "d6").startswith("Backs up the pawn on e5.")
    assert explain(position("d4", "d5", "Bf4"), "c5").startswith("Challenges the pawn on d4.")


def test_small_moves_say_what_theyre_for():
    assert explain(position("d4", "Nf6", "Bf4"), "g6") == "Makes room for the bishop on g7."
    board = position("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "d3", "Be7", "O-O", "O-O")
    assert explain(board, "h3") == "Keeps pieces off g4."
    assert explain(board, "Re1") == "Puts the rook behind the e-pawn."
