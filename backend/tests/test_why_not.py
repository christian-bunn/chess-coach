"""Why not this move?: each kind of answer, from an engine that says what it's told."""

import asyncio

import chess
import chess.engine
import pytest

from app.engine import Analysis, Line
from app.why_not import _drawn, judge, why_not
from tests.test_solution import Told, cp, mate


class Weighing(Told):
    """Told, which also gives the first of what it was told as its look at the position."""

    async def analyse(self, board):
        lines = await self.weigh(board)
        return Analysis(board.turn, lines[0].score, lines[:1])

    async def weigh(self, board, moves=None, depth=14, time=1.0):
        return await super().weigh(board, moves)


def ask(fen, uci, told, threats=None, played=()):
    board = chess.Board(fen)
    for move in played:
        board.push_uci(move)
    return asyncio.run(why_not(board, chess.Move.from_uci(uci), Weighing(told, threats)))


def words(answer):
    return [point.text for point in answer.points]


OPEN = "rnbqkb1r/pppp1ppp/5n2/4p3/4P3/2N5/PPPP1PPP/R1BQKBNR w KQkq - 2 3"


def test_a_piece_put_where_it_can_be_taken():
    answer = ask(OPEN, "d1h5", {
        "g1f3": (cp(20), "b8c6", "f1b5"), "d1h5": (cp(-900), "f6h5", "g1f3", "h5f4"),
    })
    assert answer.verdict == "clear" and answer.title == "3.Qh5 is clearly worse"
    assert words(answer) == [
        "3.Qh5 puts the queen where 3...Nxh5 takes it for nothing.",
        "The game was about level, and now White is losing.",
        "The engine would play 3.Nf3. It attacks the pawn on e5. It develops the knight.",
    ]
    assert [m.san for m in answer.line] == ["3.Qh5", "3...Nxh5", "4.Nf3", "4...Nf4"]
    assert [m.san for m in answer.better] == ["3.Nf3", "3...Nc6", "4.Bb5"]
    first, *_, last = answer.points
    assert (first.line, first.at, first.squares) == ("asked", 2, ("h5",)) and (last.line, last.at) == ("better", 1)


def test_a_move_that_allows_checkmate():
    # The rook leaves the back rank.
    fen = "3r2k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    answer = ask(fen, "d1a1", {"d1d8": (mate(1),), "d1a1": (mate(-2), "d8d1", "a1d1")})
    assert answer.verdict == "clear"
    assert words(answer)[0] == "1.Ra1 runs into 1...Rd1+, and it's checkmate in 2."
    assert words(answer)[-1].startswith("1.Rxd8# is checkmate.") and len(words(answer)) == 2
    at_once = ask("3r2k1/5ppp/8/8/8/8/R4PPP/6K1 w - - 0 1", "a2a7", {"h2h3": (cp(0), "g7g6", "a2a7"), "a2a7": (mate(-1), "d8d1")})
    assert words(at_once)[0].startswith("1.Ra7 runs into 1...Rd1#, and that's checkmate. The king has no safe square")
    long = ask("3r2k1/5ppp/8/8/8/8/R4PPP/6K1 w - - 0 1", "a2a7", {"h2h3": (cp(0), "g7g6", "a2a7"), "a2a7": (mate(-7), "d8d2", "a7a8")})
    assert words(long)[0] == "After 1.Ra7 Black can force checkmate, though it takes 7 moves. It starts with 1...Rd2."


def test_a_pawn_lost_because_the_piece_guarding_it_is_pinned():
    # The knight on c3 is pinned to the king by the bishop on b4, so nothing takes back on e4.
    fen = "rnbqk2r/pppp1ppp/4pn2/8/1b1PP3/2N5/PPP2PPP/R1BQKBNR w KQkq - 1 4"
    answer = ask(fen, "a2a3", {"e4e5": (cp(30), "f6d5", "c1d2"), "a2a3": (cp(-110), "f6e4", "g1e2", "b4e7")})
    assert answer.verdict == "clear"
    assert words(answer)[0] == (
        "The pawn on e4 was already under attack, and 4.a3 leaves it there: 4...Nxe4 takes it. "
        "The knight on c3 is pinned, so it can't take back.")
    assert answer.points[0].squares == ("e4", "c3")


def test_a_piece_that_was_guarding_something():
    fen = "4r1k1/5ppp/8/8/4B3/5N2/3R1PPP/6K1 w - - 0 1"
    # The rook on e8 attacks the bishop, and the knight's check on nothing in particular doesn't guard it.
    answer = ask(fen.replace("3R1PPP", "4RPPP"), "e2a2", {"g2g3": (cp(300), "g7g6", "g1g2"), "e2a2": (cp(-20), "e8e4", "h2h3", "h7h6")})
    assert words(answer)[0] == "1.Ra2 takes the rook away from guarding the bishop on e4, and 1...Rxe4 takes it."


def test_what_the_trades_add_up_to():
    answer = ask(OPEN, "c3d5", {"g1f3": (cp(20), "b8c6", "f1b5"), "c3d5": (cp(-120), "f6e4", "g1f3", "f8c5")})
    assert words(answer)[0] == "3.Nd5 takes the knight away from guarding the pawn on e4, and 3...Nxe4 takes it."
    taken = ask("4k3/8/2p5/3p4/8/2N5/8/4K3 w - - 0 1", "c3d5", {"e1d2": (cp(200), "e8d7", "d2d3"), "c3d5": (cp(-300), "c6d5", "e1d2", "e8d7")})
    assert words(taken)[:2] == ["1.Nxd5 takes a pawn, but 1...cxd5 takes the knight.", "That's a knight for a pawn."]


def test_a_pawn_won_back_later_is_not_called_lost():
    answer = ask(OPEN, "f2f4", {
        "g1f3": (cp(60), "b8c6", "f1b5"), "f2f4": (cp(-10), "e5f4", "d2d4", "d7d6", "c1f4", "a7a6", "h2h3", "h7h6"),
    })
    assert answer.verdict == "little" and "for nothing" not in words(answer)[0]
    assert words(answer)[0].startswith("The engine answers 3.f4 with 3...exf4. It takes the pawn on f4")


def test_just_as_good():
    told = {"g1f3": (cp(20), "b8c6", "f1b5"), "f1c4": (cp(15), "f6e4", "c3e4", "d7d5"), "d2d3": (cp(-10), "f8b4", "g1f3")}
    answer = ask(OPEN, "f1c4", told)
    assert (answer.verdict, answer.title) == ("equal", "3.Bc4 is fine")
    assert words(answer) == [
        "That's as good as anything: the engine's first choice is 3.Nf3, and there's nothing between them.",
        "Either way, the game is about level.",
    ]
    assert "very little between them" in words(ask(OPEN, "d2d3", told))[0]


def test_the_best_move():
    answer = ask(OPEN, "g1f3", {"g1f3": (cp(20), "b8c6", "f1b5")})
    assert (answer.verdict, answer.title, answer.better) == ("best", "3.Nf3 is the engine's choice", ())
    assert words(answer) == ["It attacks the pawn on e5. It develops the knight.", "After it, the game is about level."]
    mates = ask("6k1/5ppp/8/8/8/8/8/K2R4 w - - 0 1", "d1d8", {})
    assert (mates.verdict, mates.title) == ("best", "1.Rd8# is checkmate") and mates.points[0].text.startswith("It ends the game.")


def test_a_little_worse():
    answer = ask(OPEN, "a2a3", {"g1f3": (cp(60), "b8c6", "f1b5"), "a2a3": (cp(-20), "d7d5", "e4d5", "f6d5")})
    assert (answer.verdict, answer.title) == ("little", "3.a3 is a little worse")
    assert words(answer)[0].startswith("The engine answers 3.a3 with 3...d5.")


def test_worse_but_still_winning():
    fen = "6k1/5ppp/8/8/8/8/5PPP/QR4K1 w - - 0 1"
    slower = ask(fen, "a1a7", {"b1b8": (mate(1),), "a1a7": (mate(3), "g7g6", "b1b8")})
    assert (slower.verdict, slower.title) == ("still", "1.Qa7 still wins")
    assert words(slower)[0] == "It forces checkmate too, in 3 moves, only more slowly."
    missed = ask(fen, "h2h3", {"b1b8": (mate(1),), "h2h3": (cp(900), "g7g6", "a1a7")})
    assert missed.verdict == "still" and words(missed)[0] == "White is still winning after it, but it lets a checkmate go."
    less = ask(fen, "a1g7", {"a1a7": (cp(1000), "g7g6", "b1b8"), "a1g7": (cp(480), "g8g7", "h2h3", "h7h6")})
    assert less.verdict == "still" and "White is still winning after it, but by less." in words(less)


def test_worse_but_lost_already():
    answer = ask(OPEN, "a2a3", {"g1f3": (cp(-600), "b8c6", "f1b5"), "a2a3": (mate(-5), "d7d5", "e4d5", "f6d5")})
    assert answer.verdict == "lost" and "White was losing already, so it changes less than it looks." in words(answer)
    mated = ask(OPEN, "a2a3", {"g1f3": (mate(-6), "b8c6", "f1b5"), "a2a3": (mate(-2), "d7d5", "e4d5", "f6d5")})
    assert "It's checkmate whatever White plays. 3.Nf3 holds out longest, for 6 moves." in words(mated)


def test_the_only_legal_move():
    fen = "7k/8/8/8/8/8/1r6/K6r w - - 0 1"
    board = chess.Board(fen)
    [only] = board.legal_moves
    answer = ask(fen, only.uci(), {only.uci(): (cp(0), "h1h2", "b2b1")})
    assert answer.verdict == "only" and answer.title == f"{chess.Board(fen).fullmove_number}.{board.san(only)} is the only legal move"
    assert words(answer)[0].startswith("There's nothing else White can play here.")


def test_stalemate_and_a_third_time():
    fen = "7k/8/5K2/6Q1/8/8/8/8 w - - 0 1"
    answer = ask(fen, "g5g6", {"g5g7": (mate(1),), "g5g6": (cp(0),)})
    assert answer.verdict == "clear"
    assert words(answer)[0] == "That's stalemate: Black has no legal move and isn't in check, so the game is a draw."
    shuffle = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    board = chess.Board()
    for uci in shuffle:
        board.push_uci(uci)
    assert _drawn(board) == "That brings the same position up for the third time, so it's a draw."


@pytest.mark.parametrize("best, mine, verdict", [
    (cp(20), cp(20), "equal"), (cp(20), cp(-30), "equal"), (cp(20), cp(-60), "little"), (cp(20), cp(-200), "clear"),
    (cp(900), cp(500), "still"), (mate(2), cp(100), "clear"), (mate(2), mate(4), "still"), (cp(-500), cp(-900), "lost"),
    (cp(-900), cp(-950), "equal"), (cp(-900), mate(-3), "lost"), (cp(0), mate(-3), "clear"), (mate(-5), mate(-2), "lost"),
])
def test_the_verdicts(best, mine, verdict):
    assert judge(Line(best, (chess.Move.from_uci("e2e4"),)), Line(mine, (chess.Move.from_uci("d2d4"),))) == verdict
