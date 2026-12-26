"""Why a solution works: what's said about each move, and that nothing is said the engine didn't find."""

import asyncio

import chess
import chess.engine
import pytest

from app.engine import Line
from app.solution import _moves, _squares, _tempting, walk
from app.tactics import load_puzzles


@pytest.fixture(scope="module")
def puzzles():
    return load_puzzles()


def cp(n):
    return chess.engine.Cp(n)


def mate(n):
    return chess.engine.Mate(n)


class Told:
    """An engine that says what it's told. `weighs`: a score and the moves that follow, by move (only at move number
    `at`, if that's given). `threats`: what's threatened in a position (by the side that has just moved), by the
    position's FEN."""

    def __init__(self, weighs=None, threats=None, at=None):
        self.weighs, self.threats, self.at, self.asked = weighs or {}, threats or {}, at, []

    async def threat(self, board):
        return self.threats.get(board.fen())

    async def weigh(self, board, moves=None):
        self.asked.append(None if moves is None else [m.uci() for m in moves])
        if self.at is not None and board.fullmove_number != self.at:
            return ()
        wanted = list(board.legal_moves) if moves is None else moves
        lines = [
            Line(score, (chess.Move.from_uci(uci), *(chess.Move.from_uci(r) for r in rest)))
            for uci, (score, *rest) in self.weighs.items() if chess.Move.from_uci(uci) in wanted
        ]
        return tuple(sorted(lines, key=lambda line: line.score, reverse=True))


def explained(puzzle, engine=None, **options):
    board = chess.Board(puzzle.fen)
    line = [chess.Move.from_uci(uci) for uci in puzzle.moves]
    return asyncio.run(walk(board, line, not board.turn, engine or Told(), **options))


def test_every_move_of_the_line_gets_a_step(puzzles):
    found = explained(puzzles.get("TSrBE"))
    assert [step.uci for step in found.steps] == list(puzzles.get("TSrBE").moves)
    assert [step.mine for step in found.steps] == [False, True, False, True]
    assert [step.san for step in found.steps] == ["61...Ke6", "62.f8=N+", "62...Kf5", "63.Nxh7"]
    assert all(step.text.endswith(".") for step in found.steps)


def test_a_tactic_the_line_carries_out_is_named_once(puzzles):
    fork = explained(puzzles.get("TSrBE")).steps[1]
    assert fork.text.startswith("Makes a new knight. Forks the king on e6 and the queen on h7.")
    assert "Gives check" not in fork.text  # forking the king says so
    assert fork.squares[:2] == ("e6", "h7")


def test_checkmate_says_why_it_is_one(puzzles):
    last = explained(puzzles.get("cz2l3")).steps[-1]
    assert last.text == "Checkmate. The king can't take the queen on g2, because the bishop on e4 protects it."
    assert last.squares == ("g2", "e4") and last.aside is None


def test_what_the_board_shows_about_a_capture(puzzles):
    pinned = explained(puzzles.get("cz2l3")).steps[1]
    assert pinned.text == "Takes the pawn on h3: the pawn on g2 is pinned, so it can't take back. Gives check."
    # The rook that guarded b6 was lured to c1 by the move before.
    lured = explained(puzzles.get("aYNbv")).steps
    assert lured[1].text == "Takes the bishop on c1. Gives check. It leaves the rook to be taken."
    assert lured[2].text == "Takes the rook that gives check."
    assert lured[3].text == "Takes the rook on b6. Nothing guards it now: the rook that did has gone to c1."


def test_a_move_that_gets_out_of_the_way(puzzles):
    # The knight leaves h4, where the rook gives checkmate next move.
    assert "Makes room for 29.Rh4#." in explained(puzzles.get("LUbgB")).steps[1].text
    # Trading queens on e5 opens the d-file for the rook.
    assert "Clears the way for 30.Rd8+." in explained(puzzles.get("u6kTW")).steps[3].text


def test_a_passed_pawn_and_a_new_queen(puzzles):
    race = explained(puzzles.get("WDwDg")).steps
    assert race[3].text == "Pushes the passed pawn, two steps from queening."
    assert race[4].text == "Pushes the passed pawn, three steps from queening."  # the opponent's own
    assert race[7].text.startswith("Makes a new queen.")


def test_the_opponents_replies(puzzles):
    forced = explained(puzzles.get("AFYtT")).steps
    assert forced[0].text == "Takes the knight on f7."
    assert forced[2].text == "The only legal move."
    king = explained(puzzles.get("TSrBE")).steps[2]
    assert king.text == "The only legal move."
    blocked = explained(puzzles.get("u6kTW")).steps
    assert blocked[2].text == "Blocks the check." and blocked[4].text == "Takes the queen that gives check."


def test_a_threat_is_only_what_the_engine_found(puzzles):
    puzzle = puzzles.get("TSrBE")
    board = chess.Board(puzzle.fen)
    board.push_uci(puzzle.moves[0])
    quiet = explained(puzzle).steps[0]
    assert quiet.text == "The move just played." and quiet.arrows == ()
    # With the engine's line for White passing: the queen takes on f7, and it's checkmate soon after.
    threat = Line(mate(3), (chess.Move.from_uci("h7f7"), chess.Move.from_uci("e8d8")))
    told = explained(puzzle, Told(threats={board.fen(): threat})).steps[0]
    assert told.text == "Threatens Qxf7+, which leads to checkmate." and told.arrows == (("h7", "f7"),)


def test_the_natural_move_and_what_is_wrong_with_it(puzzles):
    puzzle = puzzles.get("AFYtT")
    board = puzzle.board()
    assert _tempting(board, chess.Move.from_uci("b7b8")) == chess.Move.from_uci("b7f7")  # taking back the knight
    engine = Told({"b7b8": (mate(2), "f7f8", "b8f8"), "b7f7": (cp(0), "b8b3", "h3h4")})
    aside = explained(puzzle, engine).steps[1].aside
    assert aside.text == "Taking back with 37.Rxf7 looks natural, but 37...Rxb3+ leaves the game level."
    assert (aside.at, aside.moves) == (1, ("b7f7", "b8b3"))
    assert engine.asked[0] == ["b7b8", "b7f7"]  # only the two it's about


def test_nothing_is_said_against_a_move_that_is_as_good(puzzles):
    puzzle = puzzles.get("AFYtT")
    close = Told({"b7b8": (cp(600), "f7f8"), "b7f7": (cp(560), "b8b3", "h3h4")})
    assert explained(puzzle, close).steps[1].aside is None
    # And nothing at all when the answer is checkmate, or when it's turned off.
    assert explained(puzzle, Told({"b8f8": (mate(1),), "b8b5": (cp(0), "a5b5")})).steps[3].aside is None
    off = Told({"b7b8": (mate(2), "f7f8", "b8f8"), "b7f7": (cp(0), "b8b3", "h3h4")})
    assert explained(puzzle, off, alternatives=False).steps[1].aside is None


def test_the_next_best_move_when_nothing_looks_natural(puzzles):
    puzzle = puzzles.get("TSrBE")
    engine = Told({"f7f8n": (cp(900), "e6f5", "f8h7"), "e8d8": (cp(-700), "h7f7", "d8c8"), "e5f4": (cp(-900), "h7f7")})
    aside = explained(puzzle, engine).steps[1].aside
    assert aside.text == "Nothing else does as well. After the next best move, 62.Kd8, 62...Qxf7 leaves you worse."
    assert engine.asked[0] is None  # every move was weighed
    # Only for the first answer.
    assert explained(puzzle, engine).steps[3].aside is None


def test_what_happens_if_the_piece_is_taken(puzzles):
    puzzle = puzzles.get("rE08h")  # 38...Rc1 pins the rook on d1: taking it lets the pawn take back and queen
    engine = Told({"d1c1": (cp(-900), "d2c1q", "g1f2")})
    reply = explained(puzzle, engine).steps[2]
    assert reply.aside.text == "If White takes the rook with 39.Rxc1, 39...dxc1=Q+ takes the rook."
    assert (reply.aside.at, reply.aside.moves) == (2, ("d1c1", "d2c1q"))
    # Not when the engine's line for it comes to nothing.
    assert explained(puzzle, Told({"d1c1": (cp(0), "f7e6")})).steps[2].aside is None


def test_the_other_way_out_of_a_check(puzzles):
    puzzle = puzzles.get("u6kTW")  # 28.Qd4+: the queen blocks on e5 in the solution, and the rook could
    engine = Told({"e8e5": (mate(-2), "d4d8", "c7d8", "d1d8")})
    assert explained(puzzle, engine).steps[2].aside.text == "If Black plays 28...Re5 instead, 29.Qd8+ forces checkmate in 2."
    # A reply that's answered the same way as in the solution isn't worth showing.
    same = Told({"h8g8": (cp(-900), "d1d8", "e5e8")}, at=29)
    assert explained(puzzle, same).steps[4].aside is None


def test_how_it_stands_at_the_end(puzzles):
    puzzle = puzzles.get("WDwDg")  # Black has just made a queen
    assert explained(puzzle, result=False).result is None
    assert explained(puzzle, Told({"g6g7": (cp(-900), "f1f6")})).result == "The engine has you winning from here."
    assert explained(puzzle, Told({"g6g7": (mate(-2), "f1f6")})).result == "Whatever White plays, it's checkmate in 2."
    assert explained(puzzle, Told({"g6g7": (cp(0), "f1f6")})).result == "That holds the balance."
    won = Told({"h6h7": (cp(-900), "f1f7", "h7h8", "f7g6", "h2h4", "g6g4")})
    assert explained(puzzle, won).result == "The engine's line is 52.Kh7 Qf7+ 53.Kh8 Qxg6, and you win a pawn."
    # A puzzle that ends in checkmate needs nothing more.
    assert explained(puzzles.get("AFYtT")).result is None


def test_a_waiting_move(puzzles):
    puzzle = puzzles.get("ehwG2")  # 53.a4: Black is fine if allowed to pass, and lost when it has to move
    board = chess.Board(puzzle.fen)
    for uci in puzzle.moves:
        board.push_uci(uci)
    passing = {board.fen(): Line(cp(0), (chess.Move.from_uci("e3d2"),))}
    stuck = Told({"d5c4": (cp(-800), "e3e4")}, passing)
    assert explained(puzzle, stuck).steps[-1].text == \
        "The pawn goes to a4. Now Black has to move, and every move there is makes things worse."
    fine = Told({"d5c4": (cp(-30), "e3e4")}, passing)
    assert explained(puzzle, fine).steps[-1].text == "The pawn goes to a4."


def test_a_threat_that_is_still_there_is_not_new():
    # White threatens Qxb7# move after move.
    board = chess.Board("1k2r2r/pp4p1/8/3B4/8/8/2Q2PPP/6K1 w - - 0 1")
    line = [chess.Move.from_uci(uci) for uci in ("c2b3", "h8h7", "g2g3")]
    threats = {}
    probe = board.copy()
    for move in line:
        probe.push(move)
        if probe.turn == chess.BLACK:
            threats[probe.fen()] = Line(mate(1), (chess.Move.from_uci("b3b7"),))
    steps = asyncio.run(walk(board, line, chess.WHITE, Told(threats=threats), result=False)).steps
    assert steps[0].text == "Threatens checkmate with Qxb7#."
    assert steps[2].text == "Still threatens checkmate with Qxb7#."


def test_an_opening_move_says_what_it_is_for():
    board = chess.Board()
    line = [chess.Move.from_uci("g1f3")]
    plain = asyncio.run(walk(board, line, chess.WHITE, Told(), result=False)).steps[0]
    assert plain.text == "Develops the knight."
    # The reply that punished the move played in the game is shown not to work now.
    board = chess.Board("rnbqkbnr/ppp2ppp/8/3pp3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3")
    line = [chess.Move.from_uci(uci) for uci in ("f3e5", "d5e4", "d2d4")]
    punished = chess.Move.from_uci("d8g5")
    engine = Told({"d8g5": (cp(-300), "d2d4", "g5g2")})
    reply = asyncio.run(walk(board, line, chess.WHITE, engine, alternatives=False, punished=punished, result=False)).steps[1]
    assert reply.aside.text == "3...Qg5, which punished your move in the game, doesn't hurt now: the engine still has you clearly better."


def test_squares_and_lines_as_they_are_written():
    assert _squares("Takes the pawn on h3: the pawn on g2 is pinned. Threatens f4, and 12...f5 too.") == ("h3", "g2")
    board = chess.Board("4k3/8/8/8/8/8/4P3/4K3 b - - 0 17")
    line = [chess.Move.from_uci(uci) for uci in ("e8d7", "e2e4", "d7d6", "e4e5")]
    assert _moves(board, line) == "17...Kd7 18.e4 Kd6 19.e5+"
