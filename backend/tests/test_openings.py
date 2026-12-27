"""Opening theory from Lichess's openings list: names, book moves, and when a theory move isn't "book"."""

import chess
import chess.engine

from app.background import GameLibrary
from app.grading import grade_move
from app.openings import (
    OwnGames, book_move, continuations, featured, in_book, mark_book, opening, practice_moves, search, shortest_line,
)
from tests.test_background import imported, pgn
from tests.test_grading import board_after, fake_analysis

Cp, Mate = chess.engine.Cp, chess.engine.Mate


def test_names_the_deepest_opening_reached():
    assert opening(board_after("e4", "e5", "Nf3", "Nc6", "Bc4")).name == "Italian Game"
    assert opening(board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6")).name == "Italian Game: Two Knights Defense"
    # Leaving theory keeps the last name the game had.
    assert opening(board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "a3", "a6")).name == "Italian Game: Two Knights Defense"
    assert opening(chess.Board()) is None


def test_positions_not_move_orders():
    # 1.Nf3 Nc6 2.e4 e5 3.Bc4 reaches the Italian Game by another route.
    board = board_after("Nf3", "Nc6", "e4", "e5")
    assert book_move(board, board.parse_san("Bc4"))
    board.push_san("Bc4")
    assert opening(board).name == "Italian Game"


def test_book_moves():
    board = board_after("e4", "e5", "Nf3", "Nc6")
    assert book_move(board, board.parse_san("Bc4"))
    assert not book_move(board, board.parse_san("h3"))
    # Once the game has left theory, a later move can't be "book" again.
    off = board_after("e4", "e5", "Nf3", "Nc6", "h3", "a6")
    assert not in_book(off) and not book_move(off, off.parse_san("Bc4"))


def grade(board, san, before_score, after_score):
    move = board.parse_san(san)
    after = board.copy()
    after.push(move)
    return mark_book(grade_move(board, move, fake_analysis(board, (san, before_score)), fake_analysis(after, ("a6", after_score))), board, move)


def test_a_good_theory_move_is_graded_book():
    board = board_after("e4", "e5")
    g = grade(board, "Nf3", Cp(40), Cp(-40))
    assert g.classification == "book" and g.opening == "King's Knight Opening" and g.eco == "C40"


def test_a_blunder_in_the_list_is_still_a_blunder():
    # "Barnes Opening: Fool's Mate" is in the list, but 2.g4 allows mate in one.
    board = board_after("f3", "e5")
    move = board.parse_san("g4")
    after = board.copy()
    after.push(move)
    g = mark_book(grade_move(board, move, fake_analysis(board, ("Nc3", Cp(-50))), fake_analysis(after, ("Qh4#", Mate(1)))), board, move)
    assert book_move(board, move)
    assert g.classification == "blunder" and g.opening == "Barnes Opening"


def test_book_moves_from_a_position_most_lines_first():
    moves = [(c.move, c.leads_to.name) for c in continuations(board_after("e4", "e5", "Nf3"))]
    board = board_after("e4", "e5", "Nf3")
    assert board.san(moves[0][0]) == "Nc6"
    assert (board.parse_san("Nf6"), "Petrov's Defense") in moves
    assert continuations(board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "a3", "a6")) == []


def test_search_and_featured():
    assert search("najdorf")[0].opening.name == "Sicilian Defense: Najdorf Variation"
    assert search("C50")[0].opening.eco == "C50"
    assert search("  ") == []
    groups = {group: (side, [line.opening.name for line in lines]) for group, side, lines in featured()}
    assert groups["For White"][0] == "white" and "Italian Game" in groups["For White"][1]
    assert groups["Against 1.e4"][1][0] == "Sicilian Defense"


def test_practising_an_opening():
    italian = shortest_line("Italian Game").moves  # 1. e4 e5 2. Nf3 Nc6 3. Bc4
    assert practice_moves(italian, ()) == [("e2e4", 1)]  # on the way there: its own next move
    assert practice_moves(italian, ("e2e4", "e7e5")) == [("g1f3", 1)]
    after = practice_moves(italian, italian)  # then every move that continues one of its lines
    assert after[0][0] == "f8c5" and ("g8f6", after[1][1]) in after
    assert practice_moves(italian, ("e2e4", "c7c5")) is None  # off the line
    assert practice_moves(italian, (*italian, "a7a6")) is None


def test_practising_a_line_that_goes_past_the_book():
    # The student's own line: its moves one at a time, then it's complete.
    own = ("e2e4", "e7e5", "h2h4", "a7a5")
    assert practice_moves(own, own[:3]) == [("a7a5", 1)]
    assert practice_moves(own, own) is None


def own_library(tmp_path):
    library = GameLibrary(tmp_path)
    library.add(imported(
        pgn("1. e4 e5 2. Nf3 Nc6", 1, "1-0"), pgn("1. Nf3 Nc6 2. e4 e5 3. Bc4", 2, "0-1"), pgn("1. e4 c5 2. Nf3 d6", 3, "1/2-1/2"),
        '[White "Rival"]\n[Black "Me"]\n[Result "0-1"]\n\n1. e4 c5 2. Nf3 d6 0-1\n',
    ))
    return library


def test_the_students_own_games_by_position(tmp_path):
    library, own = own_library(tmp_path), OwnGames()
    start = own.at(library, chess.Board(), "white")
    assert (start["games"], start["wins"], start["draws"], start["losses"]) == (3, 1, 1, 1)
    assert start["moves"] == [
        {"uci": "e2e4", "san": "e4", "games": 2, "wins": 1, "draws": 1, "losses": 0},
        {"uci": "g1f3", "san": "Nf3", "games": 1, "wins": 0, "draws": 0, "losses": 1},
    ]
    assert [g["opponent"] for g in start["recent"]] == ["Rival 3", "Rival 2", "Rival 1"]  # the latest first
    # Two move orders to one position; one of the games ended there.
    here = own.at(library, board_after("e4", "e5", "Nf3", "Nc6"), "white")
    assert here["games"] == 2 and [(m["san"], m["games"]) for m in here["moves"]] == [("Bc4", 1)]
    assert here["recent"][0]["ply"] == 4
    # As Black it's the other game, and it was won.
    assert own.at(library, board_after("e4"), "black")["wins"] == 1
    nowhere = own.at(library, board_after("a4"), "white")
    assert nowhere["games"] == 0 and nowhere["moves"] == [] and nowhere["recent"] == [] and nowhere["counted"]


def test_a_game_from_a_set_position_isnt_among_them(tmp_path):
    library = own_library(tmp_path)
    fen = board_after("e4", "e5").fen()
    library.add_played(
        {"plies": [{"uci": "g1f3", "san": "Nf3", "grade": None}], "evals": [], "userColor": "white", "result": "You win!",
         "fen": fen}, opponent="Wren", opponent_rating=850, mode="graded",
    )
    assert OwnGames().at(library, board_after("e4", "e5"), "white")["games"] == 1


def test_own_games_follow_the_library(tmp_path):
    library, own = own_library(tmp_path / "one"), OwnGames()
    gid = own.at(library, chess.Board(), "white")["recent"][0]["id"]
    library.remove(gid)
    assert own.at(library, chess.Board(), "white")["games"] == 2
    library.add(imported(pgn("1. d4 d5 2. c4 e6", 9, "1-0")))
    assert own.at(library, chess.Board(), "white")["wins"] == 2
    assert own.at(GameLibrary(tmp_path / "two"), chess.Board(), "white")["games"] == 0  # another library altogether


def test_own_games_can_be_only_some_of_them(tmp_path):
    library, own = own_library(tmp_path), OwnGames()
    found = own.at(library, chess.Board(), "white", among=lambda game: game["outcome"] == "win")
    assert found["games"] == 1 and [(m["san"], m["games"]) for m in found["moves"]] == [("e4", 1)]
    assert [g["opponent"] for g in found["recent"]] == ["Rival 1"]
    assert own.at(library, chess.Board(), "white")["games"] == 3  # it's only for that one look


def test_a_position_repeated_in_a_game_counts_once(tmp_path):
    library = GameLibrary(tmp_path)
    library.add(imported(pgn("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6", 1, "1/2-1/2")))
    start = OwnGames().at(library, chess.Board(), "white")
    assert start["games"] == 1 and start["draws"] == 1 and [m["games"] for m in start["moves"]] == [1]
    assert start["recent"][0]["ply"] == 0
