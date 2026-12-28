"""Unit tests for the grading rules, using hand-made engine output (no Stockfish needed)."""

import chess
import chess.engine
import pytest

from app.coach import describe_opponent_move, describe_user_move, look_back
from app import grading
from app.engine import Analysis, Line
from app.grading import classify, grade_move, material_change, win_percent

Cp, Mate, MateGiven = chess.engine.Cp, chess.engine.Mate, chess.engine.MateGiven


def board_after(*sans: str) -> chess.Board:
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board


def fake_analysis(board: chess.Board, *lines: tuple[str, chess.engine.Score]) -> Analysis:
    """Analysis whose lines are (SAN of first move, score for the side to move)."""
    built = tuple(Line(score, (board.parse_san(san),)) for san, score in lines)
    return Analysis(board.turn, built[0].score, built)


def grade(board: chess.Board, san: str, before: Analysis, after_score: chess.engine.Score, reply: str | None = None):
    """`reply`: the continuation after the move, as SAN separated by spaces ("Bxc6 dxc6" for a trade)."""
    move = board.parse_san(san)
    after_board = board.copy()
    after_board.push(move)
    probe, pv = after_board.copy(), []
    for reply_san in reply.split() if reply else []:
        pv.append(probe.parse_san(reply_san))
        probe.push(pv[-1])
    after = Analysis(after_board.turn, after_score, (Line(after_score, tuple(pv)),) if pv else ())
    return grade_move(board, move, before, after)


class TestWinPercent:
    def test_equal_position_is_fifty_fifty(self):
        assert win_percent(Cp(0)) == 50

    def test_symmetric(self):
        assert win_percent(Cp(250)) + win_percent(Cp(-250)) == pytest.approx(100)

    def test_mates(self):
        assert win_percent(Mate(3)) == 100
        assert win_percent(Mate(-2)) == 0
        assert win_percent(MateGiven) == 100
        assert win_percent(Mate(0)) == 0  # side to move is checkmated

    def test_extra_pawn_matters_less_when_already_winning(self):
        equal_gain = win_percent(Cp(100)) - win_percent(Cp(0))
        winning_gain = win_percent(Cp(900)) - win_percent(Cp(800))
        assert equal_gain > 3 * winning_gain


class TestMaterialChange:
    def test_capture_that_is_recaptured_nets_zero(self):
        board = board_after("e4", "d5")
        line = (board.parse_san("exd5"),)
        assert material_change(board, line, chess.WHITE) == 1
        b = board.copy()
        b.push(line[0])
        line += (b.parse_san("Qxd5"),)
        assert material_change(board, line, chess.WHITE) == 0

    def test_horizon_does_not_cut_an_exchange_in_half(self, monkeypatch):
        monkeypatch.setattr(grading, "MATERIAL_HORIZON", 1)
        board = board_after("e4", "d5")
        b = board.copy()
        exd5 = b.parse_san("exd5")
        b.push(exd5)
        # Only exd5 is inside the horizon, but the line continues with Qxd5: don't count the pawn.
        assert material_change(board, (exd5, b.parse_san("Qxd5")), chess.WHITE) == 0


class TestClassify:
    defaults = dict(forced=False, is_best=False, is_great=False, win_before=50.0, win_after=50.0, missed_mate_in=None)

    @pytest.mark.parametrize(
        ("loss", "expected"),
        [(0.5, "excellent"), (3, "good"), (7, "inaccuracy"), (15, "mistake"), (35, "blunder")],
    )
    def test_thresholds(self, loss, expected):
        assert classify(**{**self.defaults, "loss": loss}) == expected

    def test_forced_wins_over_everything(self):
        assert classify(**{**self.defaults, "forced": True, "loss": 50}) == "forced"

    def test_missing_a_winning_shot_without_losing_is_a_miss(self):
        assert classify(**{**self.defaults, "loss": 30, "win_before": 90, "win_after": 55}) == "miss"

    def test_missed_short_mate_is_a_miss_even_if_still_winning(self):
        assert classify(**{**self.defaults, "loss": 0.5, "win_before": 100, "win_after": 99.5, "missed_mate_in": 2}) == "miss"

    def test_missed_long_mate_while_still_winning_is_fine(self):
        assert classify(**{**self.defaults, "loss": 0.5, "win_before": 100, "win_after": 99.5, "missed_mate_in": 6}) == "excellent"

    def test_missed_mate_that_also_loses_is_a_blunder(self):
        assert classify(**{**self.defaults, "loss": 93, "win_before": 100, "win_after": 7, "missed_mate_in": 1}) == "blunder"


class TestGradeMove:
    def test_playing_the_top_move_is_best(self):
        board = board_after("e4", "e5")
        before = fake_analysis(board, ("Nf3", Cp(40)), ("Nc3", Cp(30)), ("d4", Cp(25)))
        g = grade(board, "Nf3", before, Cp(-40), reply="Nc6")
        assert g.classification == "best"
        assert g.win_loss == 0
        assert not g.retry_suggested

    def test_only_good_move_is_great(self):
        board = board_after("e4", "e5")
        before = fake_analysis(board, ("Nf3", Cp(40)), ("Nc3", Cp(-150)), ("d4", Cp(-200)))
        assert grade(board, "Nf3", before, Cp(-40), reply="Nc6").classification == "great"

    def test_only_legal_move_is_forced(self):
        board = chess.Board("k7/2K5/8/8/8/8/8/1R6 b - - 0 1")
        before = fake_analysis(board, ("Ka7", Cp(-2000)))
        assert grade(board, "Ka7", before, Cp(2000), reply="Rb8").classification == "forced"

    def test_move_outside_top_lines_uses_the_after_position(self):
        board = board_after("e4", "e5")
        before = fake_analysis(board, ("Nf3", Cp(40)), ("Nc3", Cp(30)), ("d4", Cp(25)))
        g = grade(board, "Qh5", before, Cp(300), reply="Nf6")  # Black is +3 after Qh5
        assert g.win_after < 30
        assert g.classification == "blunder"
        assert g.retry_suggested

    def test_missed_mate_in_one(self):
        board = board_after("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")
        before = fake_analysis(board, ("Qxf7#", Mate(1)), ("Bxf7+", Cp(300)), ("Qf3", Cp(40)))
        g = grade(board, "Qf3", before, Cp(-40), reply="Nd4")
        assert g.missed_mate_in == 1
        assert g.classification == "miss"
        assert g.retry_suggested
        assert "checkmate in one" in describe_user_move(g, board)
        assert "Qxf7" not in describe_user_move(g, board)  # don't give the answer away

    def test_delivering_mate(self):
        board = board_after("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")
        before = fake_analysis(board, ("Qxf7#", Mate(1)), ("Bxf7+", Cp(300)))
        g = grade(board, "Qxf7#", before, Mate(0))
        assert g.delivers_mate
        assert g.classification == "best"
        assert g.eval_after.mate == 0 and g.eval_after.white_win == 100

    def test_allowing_mate(self):
        board = board_after("e4", "e5", "Qh5", "Nc6", "Bc4")
        before = fake_analysis(board, ("g6", Cp(-50)), ("Qe7", Cp(-60)), ("Qf6", Cp(-70)))
        g = grade(board, "Nf6", before, Mate(1), reply="Qxf7#")
        assert g.allows_mate_in == 1
        assert g.classification == "blunder"
        assert "checkmate in one" in describe_user_move(g, board)

    def test_recapture_is_not_described_as_winning_material(self):
        board = board_after("e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Bxc6")
        before = fake_analysis(board, ("dxc6", Cp(0)), ("bxc6", Cp(-10)))
        g = grade(board, "dxc6", before, Cp(0), reply="O-O")
        assert g.classification == "best"
        assert "wins" not in describe_user_move(g, board)


def test_better_moves_come_with_their_number():
    # Numbered ("3.Bb5"), the page can show the move on the board when it's pointed at.
    board = board_after("e4", "e5", "Nf3", "Nc6")
    before = fake_analysis(board, ("Bb5", Cp(40)))
    inaccuracy = grade(board, "d3", before, Cp(40), "d5")
    assert inaccuracy.classification == "inaccuracy"
    assert describe_user_move(inaccuracy, board).endswith(" 3.Bb5 was better.")
    good = grade(board, "d3", before, Cp(-8), "d5")
    assert good.classification == "good"
    assert describe_user_move(good, board) == "Good move. 3.Bb5 was a little stronger."


class TestOpponentComments:
    """The opponent's bad moves are explained too: what they missed by name, but not the move that punishes them."""

    def test_allowing_mate(self):
        board = board_after("e4", "e5", "Qh5", "Nc6", "Bc4")
        before = fake_analysis(board, ("g6", Cp(-50)))
        g = grade(board, "Nf6", before, Mate(1), reply="Qxf7#")
        text = describe_opponent_move(g, board)
        assert text == "Blunder by your opponent! 3...Nf6 lets you checkmate in one. Can you find it?"

    def test_hanging_a_piece(self):
        board = board_after("e4", "d5")
        g = grade(board, "Qg4", fake_analysis(board, ("exd5", Cp(50))), Cp(700), "Bxg4")
        text = describe_opponent_move(g, board)
        assert text == "Blunder by your opponent! 2.Qg4 puts their queen on g4 where you can win it. Can you find how?"
        assert "Bxg4" not in text  # finding it is left to the student

    def test_ignoring_an_attacked_piece(self):
        board = board_after("e4", "e5", "Qh5", "Nf6")
        g = grade(board, "d3", fake_analysis(board, ("Qe2", Cp(0))), Cp(700), "Nxh5")
        assert describe_opponent_move(g, board) == (
            "Blunder by your opponent! Their queen on h5 was already under attack, and 3.d3 didn't deal with it. "
            "Can you win it?"
        )

    def test_missed_mate_is_named(self):
        board = board_after("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")
        before = fake_analysis(board, ("Qxf7#", Mate(1)), ("Bxf7+", Cp(300)), ("Qf3", Cp(40)))
        g = grade(board, "Qf3", before, Cp(-40), reply="Nd4")
        assert describe_opponent_move(g, board) == "Your opponent missed a chance! They had checkmate in one with 4.Qxf7#."

    def test_a_positional_mistake_says_where_the_game_stood_and_what_they_needed(self):
        # Nothing is won outright, so the only honest facts are the swing and their better move. Saying the
        # game *was* level is the point: "you're better now" alone doesn't tell you the move cost anything.
        board = board_after("e4", "e5", "Nf3", "Nc6")
        g = grade(board, "a3", fake_analysis(board, ("Bb5", Cp(40))), Cp(150), "d5")
        assert g.classification == "mistake"
        assert describe_opponent_move(g, board) == (
            "Mistake by your opponent. The game was level, and 3.a3 gives you the better position. "
            "3.Bb5 was much stronger for them. Can you find the best move? It's a quiet one."
        )

    def test_where_you_stood_is_left_out_when_you_were_winning_anyway(self):
        board = board_after("e4", "e5", "Nf3", "Nc6")
        g = grade(board, "a3", fake_analysis(board, ("Bb5", Cp(-500))), Cp(900), "d5")
        assert g.classification == "mistake"
        text = describe_opponent_move(g, board)
        assert text.startswith("Mistake by your opponent. 3.a3 gives you a winning position.")
        assert "level" not in text and "You were" not in text

    def test_the_move_that_punishes_it_is_a_capture(self):
        # A trade nets nothing, so there is no material reason to give: the move is just bad.
        board = board_after("e4", "e5", "Nf3", "Nc6", "Bb5")
        g = grade(board, "a6", fake_analysis(board, ("Nf6", Cp(-20))), Cp(150), "Bxc6 dxc6")
        assert g.material_change == 0
        text = describe_opponent_move(g, board)
        assert text.endswith("Can you find the best move? It's a capture.")
        assert "Bxc6" not in text  # which capture is still the student's to find

    def test_the_move_that_punishes_it_is_a_check(self):
        board = board_after("f4", "e5")
        g = grade(board, "a3", fake_analysis(board, ("fxe5", Cp(30))), Cp(300), "Qh4+")
        assert describe_opponent_move(g, board).endswith("Can you find the best move? It's a check.")

    def test_an_inaccuracy_names_their_better_move(self):
        board = board_after("e4", "e5", "Nf3", "Nc6")
        g = grade(board, "d3", fake_analysis(board, ("Bb5", Cp(40))), Cp(40), "d5")
        assert describe_opponent_move(g, board) == "Inaccuracy by your opponent. 3.Bb5 was better for them."

    def test_good_moves_get_no_comment(self):
        board = board_after("e4", "e5")
        g = grade(board, "Nf3", fake_analysis(board, ("Nf3", Cp(40))), Cp(-40), "Nc6")
        assert describe_opponent_move(g, board) is None


class TestLookingBack:
    """Once the game is over nothing is held back: a move that had a better one hears which, and nobody is asked
    to find anything."""

    def test_a_missed_mate_is_named(self):
        board = board_after("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")
        before = fake_analysis(board, ("Qxf7#", Mate(1)), ("Bxf7+", Cp(300)), ("Qf3", Cp(40)))
        g = grade(board, "Qf3", before, Cp(-40), reply="Nd4")
        assert g.classification == "miss"
        assert look_back(g, board, mine=True) == "You missed checkmate in one: 4.Qxf7#. Now the game is about level."
        assert look_back(g, board, mine=False) == "They had checkmate in one with 4.Qxf7#."
        # While the game was on, the same move kept the answer for the student to find.
        assert "Qxf7" not in describe_user_move(g, board)

    def test_a_miss_says_what_the_missed_move_wins(self):
        board = board_after("e4", "e5", "Nf3", "Ba3")
        g = grade(board, "d4", fake_analysis(board, ("bxa3", Cp(350)), ("Nxa3", Cp(340))), Cp(-20), reply="Bb4+")
        assert g.classification == "miss" and g.best_material_change == 3
        assert look_back(g, board, mine=True) == "You missed 3.bxa3, which wins a piece. Now the game is about level."

    def test_a_miss_that_wins_nothing_says_how_things_would_have_stood(self):
        board = board_after("e4", "e5", "Nf3", "Nc6")
        g = grade(board, "a3", fake_analysis(board, ("Bb5", Cp(600))), Cp(-150), "d5")
        assert g.classification == "miss" and g.best_material_change == 0
        assert look_back(g, board, mine=True) == (
            "You missed 3.Bb5, which would have left you winning. You're still better, but by less."
        )

    def test_a_blunder_says_what_it_cost_and_what_was_best(self):
        board = board_after("e4", "d5")
        g = grade(board, "Qg4", fake_analysis(board, ("exd5", Cp(50))), Cp(700), "Bxg4")
        assert look_back(g, board, mine=True) == (
            "2.Qg4 puts your queen on g4, and 2...Bxg4 takes it. The best move was 2.exd5, which wins a pawn."
        )
        # Of the opponent's, what it gave the student, and no question after it.
        assert look_back(g, board, mine=False) == "2.Qg4 puts their queen on g4 where you can win it."

    def test_it_only_says_the_opponent_is_better_when_they_are(self):
        board = board_after("e4", "e5", "Nf3", "Nc6")
        level = grade(board, "d3", fake_analysis(board, ("Bb5", Cp(40))), Cp(40), "d5")
        assert look_back(level, board, mine=True) == "After 3...d5 the game is about level. 3.Bb5 was better."
        worse = grade(board, "a3", fake_analysis(board, ("Bb5", Cp(40))), Cp(150), "d5")
        assert look_back(worse, board, mine=True) == "After 3...d5 your opponent is better. The best move was 3.Bb5."
        assert look_back(worse, board, mine=False) == (
            "The game was level, and 3.a3 gives you the better position. 3.Bb5 was much stronger for them."
        )

    def test_allowing_mate(self):
        board = board_after("e4", "e5", "Qh5", "Nc6", "Bc4")
        g = grade(board, "Nf6", fake_analysis(board, ("g6", Cp(-50))), Mate(1), reply="Qxf7#")
        assert look_back(g, board, mine=True) == "It allows checkmate in one. The best move was 3...g6."
        assert look_back(g, board, mine=False) == "3...Nf6 lets you checkmate in one."

    def test_good_moves(self):
        board = board_after("e4", "e5", "Nf3", "Nc6")
        best = grade(board, "Bb5", fake_analysis(board, ("Bb5", Cp(40))), Cp(-40), "a6")
        assert look_back(best, board, mine=True) == "The engine would play it too."
        excellent = grade(board, "Bc4", fake_analysis(board, ("Bb5", Cp(40)), ("Bc4", Cp(35))), Cp(-35), "Bc5")
        assert look_back(excellent, board, mine=True) == "Nearly as good as the engine's move, 3.Bb5."
        good = grade(board, "d3", fake_analysis(board, ("Bb5", Cp(40))), Cp(-8), "d5")
        assert look_back(good, board, mine=True) == "3.Bb5 was a little stronger."
        # Of the opponent's good moves there's nothing to say.
        assert all(look_back(g, board, mine=False) is None for g in (best, excellent, good))

    def test_taking_back_is_not_winning(self):
        board = board_after("e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Bxc6")
        g = grade(board, "dxc6", fake_analysis(board, ("dxc6", Cp(0)), ("bxc6", Cp(-10))), Cp(0), reply="O-O")
        assert g.material_change == 3 and look_back(g, board, mine=True) == "The engine would play it too."

