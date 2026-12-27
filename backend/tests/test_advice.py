"""Hints: what each level reveals."""

from dataclasses import replace

import chess
import chess.engine

from app.advice import also_loose, hint, threat_holds, whats_threatened
from app.engine import Analysis, Line
from app.guide import plan
from tests.test_grading import board_after, fake_analysis

Cp, Mate = chess.engine.Cp, chess.engine.Mate
SCHOLARS_SETUP = ("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")  # White to move has Qxf7#


class TestHintLevels:
    board = board_after(*SCHOLARS_SETUP)
    analysis = fake_analysis(board, ("Qxf7#", Mate(1)), ("Bxf7+", Cp(300)))

    def test_level_one_names_only_the_idea(self):
        h = hint(self.board, self.analysis, None, 1)
        assert h.text == "There's checkmate in one here. Look at every check you can give."
        assert h.move is None and h.square is None

    def test_level_two_adds_the_piece(self):
        h = hint(self.board, self.analysis, None, 2)
        assert h.text == "Look at your queen on h5. The move is a capture and a check."
        assert h.square == "h5" and h.move is None

    def test_level_three_gives_the_move(self):
        h = hint(self.board, self.analysis, None, 3)
        assert h.move == "h5f7"
        assert h.text == "The engine's move is 4.Qxf7#. It's checkmate."

    def test_winning_material(self):
        board = board_after("e4", "d5", "Qg4")  # Black can take the queen
        h = hint(board, fake_analysis(board, ("Bxg4", Cp(900))), None, 1)
        assert h.text.startswith("There's a way to win material")
        assert hint(board, fake_analysis(board, ("Bxg4", Cp(900))), None, 3).text == (
            "The engine's move is 2...Bxg4. It wins about 9 points of material."
        )

    def test_defending_against_a_threat(self):
        board = board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "Ng5")  # Black to move; White eyes f7
        passed = board.copy(stack=False)
        passed.push(chess.Move.null())
        threat = Line(Cp(300), tuple(passed.parse_san(s) for s in ("Nxf7",)))
        h = hint(board, fake_analysis(board, ("d5", Cp(0))), threat, 1)
        assert h.text.startswith("Your opponent is threatening something")

    def test_conceding_material_when_the_threat_cant_be_parried(self):
        board = board_after("e4", "d5", "exd5", "Nf6")  # White is a pawn up, but d5 will fall
        analysis = fake_analysis(board, ("Nf3", Cp(20)))
        best = analysis.best
        reply = board.copy()
        reply.push(best.move)
        line = (best.move, reply.parse_san("Nxd5"))
        analysis = Analysis(board.turn, Cp(20), (Line(Cp(20), line),))
        passed = board.copy(stack=False)
        passed.push(chess.Move.null())
        threat = Line(Cp(100), (passed.parse_san("Nxd5"),))  # Black threatens to take the pawn back
        h = hint(board, analysis, threat, 1)
        assert h.text.startswith("You can't hold on to everything here.")

    def test_quiet_position(self):
        board = chess.Board()
        h = hint(board, fake_analysis(board, ("e4", Cp(30))), None, 1)
        assert h.text.startswith("There's no immediate tactic")


def test_quiet_hint_follows_the_coachs_plan():
    board = board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "d3", "Nf6", "Nc3", "d6")
    analysis = fake_analysis(board, ("O-O", Cp(30)))
    h = hint(board, analysis, None, 1, plan(board, analysis, None))
    assert h.text == "Your king is still in the center. This is a good moment to castle and keep it safe."


def test_a_pawn_won_back_straight_away_is_not_a_gain():
    # From a real game: after 1.f3 d5 the engine's line takes a pawn with 4.dxc5 that ...Bxc5 wins back just
    # after the counted moves. The coach called it "a chance to win material"; the evaluation is -0.38.
    board = board_after("f3", "d5")
    line, b = [], board.copy()
    for san in "d4 c5 e4 Nc6 dxc5 e6 Be3 d4".split():
        line.append(b.parse_san(san))
        b.push(line[-1])
    analysis = Analysis(board.turn, Cp(-38), (Line(Cp(-38), tuple(line)),))
    assert hint(board, analysis, None, 1).text.startswith("There's no immediate tactic")
    assert plan(board, analysis, None).topic == "center"


def threat_on(board, score, *sans):
    """The opponent's threat, as EngineService.threat gives it: its line if the side to move on `board` passed."""
    b = board.copy(stack=False)
    b.push(chess.Move.null())
    line = []
    for san in sans:
        line.append(b.parse_san(san))
        b.push(line[-1])
    return Line(score, tuple(line))


class TestWhatsThreatened:
    def test_mate_is_against_the_king_or_the_square_its_given_on(self):
        board = board_after("e4", "e5", "Bc4", "Nc6", "Qh5")
        found = whats_threatened(board, threat_on(board, Mate(1), "Qxf7#"))
        assert found.squares == ("f7", "e8") and found.mate
        assert found.text == "4.Qxf7 would be checkmate."

    def test_a_loose_piece(self):
        board = board_after("e4", "e5", "Nf3")
        found = whats_threatened(board, threat_on(board, Cp(150), "Nxe5"))
        assert found.squares == ("e5",) and not found.mate and found.gain == 1
        assert found.text == "the pawn on e5 is attacked and nothing guards it."

    def test_attacked_by_something_cheaper(self):
        board = board_after("e4", "e5", "Qh5", "Nf6")
        found = whats_threatened(board, threat_on(board, Cp(800), "Nxh5"))
        assert found.text == "the queen on h5 is attacked by the knight on f6, which is worth less."

    def test_more_attackers_than_guards(self):
        board = chess.Board("4k3/8/8/8/3n2b1/5N2/6P1/6K1 w - - 0 24")
        found = whats_threatened(board, threat_on(board, Cp(200), "Nxf3+", "gxf3", "Bxf3"))
        assert found.text == "the knight on f3 is attacked twice and guarded once."

    def test_either_half_of_a_fork(self):
        # Black's knight goes to c2, with check, and takes the rook next.
        board = chess.Board("4k3/8/8/8/1n6/8/PP3PPP/R3K3 w - - 0 20")
        found = whats_threatened(board, threat_on(board, Cp(400), "Nc2+", "Kd2", "Nxa1"))
        assert found.squares == ("a1", "e1")
        assert found.text == "20...Nc2+ would attack the king on e1 and the rook on a1 at once."

    def test_an_even_trade_first_is_said_and_isnt_the_loss(self):
        board = board_after(*"e4 e5 Nc3 Nf6 Bb5 c6 Ba4 a5 d4 d5 dxe5 Nfd7 Nf3 dxe4 Bg5 Be7 Nxe4 Nb6".split())
        found = whats_threatened(board, threat_on(board, Cp(300), "Qxd1+", "Rxd1", "Nxa4"))
        assert set(found.squares) == {"a4", "d1"}  # d1 is where the arrow points
        assert found.text == "10...Qxd1+ would come first, and then 11...Nxa4 takes the bishop on a4."

    def test_a_new_queen(self):
        board = chess.Board("8/8/8/8/8/6K1/4p3/k7 w - - 0 50")
        found = whats_threatened(board, threat_on(board, Cp(900), "e1=Q+"))
        assert found.squares == ("e1", "e2") and found.text == "50...e1=Q+ would make a new queen."

    def test_a_piece_taken_after_it_has_moved(self):
        board = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 b - - 0 9")
        found = whats_threatened(board, threat_on(board, Cp(300), "Kd2", "d4", "Kd3", "Ke7", "Kxd4"))
        assert found.squares == ("d5",)  # where the pawn is now, not where it's taken
        assert found.text == "10.Kd2 would come first, and then 12.Kxd4 takes the pawn."

    def test_a_trade_the_student_begins_isnt_a_loss(self):
        board = board_after("e4", "e5", "f4", "Bc5", "fxe5", "d6", "Nc3")
        board.push(chess.Move.null())  # so that it's White, a pawn on e5, to answer ...d6
        found = whats_threatened(board, threat_on(board, Cp(50), "dxe5", "Bb5+", "Bd7", "Bxd7+", "Nxd7"))
        assert found.squares == ("e5",)

    def test_a_long_mate_isnt_asked_about(self):
        board = board_after("e4", "e5", "Bc4", "Nc6", "Qh5")
        assert whats_threatened(board, threat_on(board, Mate(3), "Qxf7#")).mate
        assert whats_threatened(board, threat_on(board, Mate(6), "Nc3")) is None

    def test_nothing_real(self):
        board = board_after("e4", "e5")
        assert whats_threatened(board, threat_on(board, Cp(0), "Nc6")) is None
        assert whats_threatened(board, None) is None

    def test_a_gain_the_evaluation_doesnt_back_up(self):
        board = board_after("e4", "e5", "Nf3")
        assert threat_holds(board, threat_on(board, Cp(150), "Nxe5"))
        # The pawn is won back, one move after the counting stops.
        given_back = threat_on(board, Cp(-20), "Nxe5", "Nc6", "Nf3", "Nf6", "Nc3", "Be7", "a3", "Nxe4", "Be2", "Nxc3")
        assert not threat_holds(board, given_back)
        # Far behind, but the pawn does go.
        assert threat_holds(board, threat_on(board, Cp(-900), "Nxe5"))
        assert threat_holds(board, threat_on(board, Mate(3), "Nxe5"))
        # Losing to a checkmate a long way off, a loose piece is still there to take. Not when it's next move.
        board = chess.Board("7k/7p/7P/8/1p6/2N5/5K2/6R1 w - - 0 41")
        assert threat_holds(board, threat_on(board, Mate(-9), "bxc3"))
        assert not threat_holds(board, threat_on(board, Mate(-1), "bxc3"))

    def test_another_piece_worth_as_much(self):
        # Both knights are loose: the engine takes one, and either is a fair answer.
        board = chess.Board("q3k2q/8/8/8/N6N/8/8/4K3 w - - 0 30")
        found = whats_threatened(board, threat_on(board, Cp(2000), "Qxa4"))
        assert found.squares == ("a4",)
        [captures] = also_loose(board, found)
        assert [chess.square_name(m.to_square) for m in captures] == ["h4"]
        # Nothing's as big as a checkmate, and a pawn isn't as big as a knight.
        assert also_loose(board, replace(found, mate=True)) == [] == also_loose(board, replace(found, gain=4))
