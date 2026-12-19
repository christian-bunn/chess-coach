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


def test_develops_and_threatens():
    assert explain(position("e4", "e5"), "Nf3", after=["Nxe5"]) == "Develops the knight. Threatens Nxe5, winning the pawn on e5."


def test_defends_what_was_attacked():
    board = position("e4", "e5", "Nf3")
    assert explain(board, "Nc6", before=["Nxe5"]) == "Defends the pawn on e5. Develops the knight."


def test_a_threat_that_isnt_real_isnt_mentioned():
    # The engine's best move after a pass that wins nothing is just a plan, not a threat. The attack on the
    # undefended pawn is still there on the board.
    assert explain(position("e4", "e5"), "Nf3", after=["Bc4"]) == "Develops the knight. Attacks the pawn on e5."


def test_attacks_an_undefended_pawn():
    assert explain(position("e4", "e5", "Nf3", "Nc6", "c3"), "Nf6") == "Develops the knight. Attacks the pawn on e4."


def test_escapes_an_attack_the_board_shows():
    # Even when the engine's threat search found something else, a knight attacked by a pawn that steps away
    # is getting out of the attack.
    board = position(*MAIN_LINE[:9])
    assert explain(board, "Ne7", before=["Qe2"]) == "Gets the knight on c6 out of the attack."


def test_names_the_piece_won_only_if_it_stays_won():
    # After 7.Qe2 the threat is Nxg6 hxg6 Qxe4+: the knight won is the one on e4, not the one taken first.
    board = position(*MAIN_LINE[:12])
    assert "Threatens Nxg6, winning a piece." in explain(board, "Qe2", after=["Nxg6", "hxg6", "Qxe4+"])


QA4_LINE = ["e4", "e5", "Nf3", "Nc6", "c3", "d5", "Qa4", "Qd6", "d3", "Bd7", "exd5"]


def test_uncovers_an_attack():
    # The knight isn't out of the attack on d4 (c3 hits it there): what matters is the bishop now hitting a4.
    board = position(*QA4_LINE)
    assert explain(board, "Nd4") == (
        "Uncovers an attack on the queen on a4 by the bishop on d7. Challenges the knight on f3."
    )


def test_saves_one_piece_and_defends_another():
    board = position(*QA4_LINE, "Nd4")
    assert explain(board, "Qd1", before=["Nxf3+", "gxf3", "Bxa4"]) == (
        "Gets the queen on a4 out of the attack. Defends the knight on f3."
    )


def test_a_quiet_threat_is_a_plan():
    board = position(*MAIN_LINE[:8])
    assert explain(board, "d5", after=["Qe2", "f5", "dxc6"]) == (
        "Attacks the knight on c6. Claims space in the center."
    )


def test_prepares_d4_and_opens_the_queens_line():
    assert explain(position("e4", "e5", "Nf3", "Nc6"), "c3") == (
        "Takes control of d4, so the d-pawn can go there. Opens a line for the queen."
    )


def test_attacks_a_piece_in_the_center():
    board = position(*MAIN_LINE[:8])
    assert explain(board, "d5", after=["dxc6"]) == "Threatens dxc6, winning the knight on c6. Claims space in the center."


def test_moves_the_attacked_piece_away():
    board = position(*MAIN_LINE[:9])
    assert explain(board, "Ne7", before=["dxc6"]) == "Gets the knight on c6 out of the attack."


def test_wins_back_a_pawn():
    board = position(*MAIN_LINE[:10])
    assert explain(board, "Nxe5").startswith("Takes the pawn on e5, winning back material.")


def test_challenges_a_piece_of_the_same_kind():
    assert explain(position(*MAIN_LINE[:11]), "Ng6") == "Challenges the knight on e5."


def test_trades_and_takes_back():
    assert explain(position(*MAIN_LINE[:12]), "Nxg6") == "Trades knights."
    assert explain(position(*MAIN_LINE), "hxg6") == "Takes back on g6. Opens a line for the rook on h8."


def test_castles():
    board = position("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5")
    assert explain(board, "O-O").startswith("Castles: the king gets to safety and the rook comes into play.")


def test_checkmate():
    assert explain(position("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"), "Qxf7#") == "Checkmate."


def test_threatens_mate():
    board = position("e4", "e5", "Bc4", "Nc6")
    assert explain(board, "Qh5", after=["Qxf7#"]) == "Threatens mate with Qxf7#."
    after = position("e4", "e5", "Bc4", "Nc6", "Qh5")
    assert why(board, board.parse_san("Qh5"), None, threat(after, "Bxf7+", mate=3)) == (
        "Threatens a forced mate, starting with Bxf7+."
    )


def test_pins_a_piece():
    board = position("e4", "e5", "Nf3", "d6", "d4", "Nc6")
    assert "Pins the knight on c6 to the king." in explain(board, "Bb5")
