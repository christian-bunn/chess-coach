"""Finish it off: which positions are found, how a try is judged, and when a drill comes back. No engine needed."""

import json
from datetime import UTC, datetime, timedelta

import chess
import chess.engine
import pytest

from app.background import GameLibrary
from app.engine import Analysis, Line
from app.finish import BUDGET, HOLD, UNTRIED, DrillStore, find, got_away, judge
from app.grading import Eval
from app.puzzles import INTERVALS, MASTERED_STREAK

NOW = datetime(2026, 12, 21, 9, tzinfo=UTC)
# 1.e4 e5 2.Nf3 Nc6 3.Bc4 Nf6 4.d3 Be7
MOVES = "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3 f8e7".split()


def evaluated(cp):
    return vars(Eval.from_white_score(chess.engine.Cp(cp)))


def game(cps, outcome="draw", color="white", moves=MOVES, fen=None, **more):
    """An analysed game, with White's centipawns at the start and after each move."""
    board, plies = chess.Board(fen or chess.STARTING_FEN), []
    for uci in moves:
        plies.append({"uci": uci, "san": board.san_and_push(chess.Move.from_uci(uci)), "grade": None})
    assert len(cps) == len(moves) + 1
    evals = [None if cp is None else evaluated(cp) for cp in cps]
    return {
        "id": "0123456789ab", "source": "pgn", "color": color, "outcome": outcome, "opponent": "Rival",
        "played_at": "2026-12-01T09:00:00+00:00", "helped": False,
        "snapshot": {"plies": plies, "evals": evals, "userColor": color, "result": None, "fen": fen}, **more,
    }


def ply(*args, **more):
    found = got_away(game(*args, **more))
    return found and found[1]


# --- Which position ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("outcome", ["draw", "loss"])
def test_the_last_position_that_was_still_won(outcome):
    # Won from White's second move on, and 4.d3 (the seventh ply) throws it away.
    cps = [0, 0, 500, 500, 600, 550, 500, 50, 0]
    board, at, chance = got_away(game(cps, outcome))
    assert at == 6 and board.turn == chess.WHITE and chance == pytest.approx(86.3, abs=0.1)
    assert ply(cps, "win") is None and ply(cps, None) is None


def test_won_lost_and_won_again():
    assert ply([500, 500, 500, 0, 0, 500, 500, 0, 0]) == 6
    # It never came back on White's own move after the second.
    assert ply([500, 500, 500, 0, 0, 500, 0, 0, 0]) == 2


def test_never_won_and_nearly_won():
    assert ply([0] * 9) is None
    assert ply([350] * 9) is None  # 78%
    assert ply([-500] * 9) is None and ply([-500] * 9, color="black") == 7  # the last with Black to move


def test_still_won_when_it_ended():
    """Their time ran out, say: the last position is where to carry on."""
    found = got_away(game([500] * 9, "loss"))
    assert found[1] == 8


def test_a_position_without_an_evaluation_is_passed_over():
    assert ply([500, 500, 500, 500, 500, 500, None, 0, 0]) == 4


def test_checkmate_in_one_is_nothing_to_play_out():
    fen = "7k/5ppp/8/8/8/8/1P3PPP/R5K1 w - - 0 23"
    # Ra8 is mate on every move here.
    assert ply([600] * 3, moves=["b2b3", "h8g8"], fen=fen) is None
    # With somewhere for the king to go, it's a position to win, from a game that was set up too.
    airy = fen.replace("7k/5ppp", "6k1/5pp1")
    board, at, _ = got_away(game([600] * 3, moves=["b2b3", "g8h7"], fen=airy))
    assert at == 2 and board.fullmove_number == 24


# --- Looking through the library ---------------------------------------------------------------------------------


class Library:
    def __init__(self, *games):
        self.games = {g["id"]: g for g in games}
        self.read = []

    def list(self):
        return [{"id": g["id"], "outcome": g["outcome"], "status": g.get("status", "done")} for g in self.games.values()]

    def get(self, gid):
        self.read.append(gid)
        return self.games[gid]


THROWN = [0, 0, 500, 500, 600, 550, 500, 50, 0]


@pytest.fixture
def store(tmp_path):
    now = [NOW]
    s = DrillStore(tmp_path / "finish.json", clock=lambda: now[0])
    s.now = now
    return s


def test_one_drill_a_game_and_each_game_is_read_once(store):
    library = Library(game(THROWN), game([0] * 9, id="b" * 12), game(THROWN, "win", id="c" * 12),
                      game(THROWN, id="d" * 12, status="waiting"))
    assert find(library, store) == 1 and find(library, store) == 0
    assert library.read == ["0123456789ab", "b" * 12]
    [drill] = store.all()
    assert (drill.game, drill.ply, drill.played_san, drill.color, drill.goal) == ("0123456789ab", 6, "d3", "white", "hold")
    assert chess.Board(drill.fen).fullmove_number == 4 and chess.Board(drill.fen).halfmove_clock == 0
    assert (drill.outcome, drill.opponent, drill.bot) == ("draw", "Rival", None)
    assert store.is_due(drill)  # it's from weeks ago
    # Once it's analysed, the last one is looked at too. It's the same position.
    library.games["d" * 12]["status"] = "done"
    assert find(library, store) == 0 and len(store.all()) == 1


def test_a_removed_drill_isnt_found_again(store):
    library = Library(game(THROWN))
    find(library, store)
    assert store.remove(store.all()[0].id) and not store.remove("nope")
    assert find(library, DrillStore(store.path)) == 0 and store.all() == []


def test_the_bot_it_was_against_and_games_with_help(store):
    # A coached game counts: a win that got away even with help is still one to practise.
    coached = DrillStore(store.path.with_name("coached.json"))
    find(Library(game(THROWN, source="app", opponent="Cobbler", helped=True)), coached)
    assert len(coached.all()) == 1
    find(Library(game(THROWN, source="app", opponent="Cobbler", id="b" * 12)), store)
    assert store.all()[0].bot == "cobbler"
    imported = DrillStore(store.path.with_name("other.json"))
    find(Library(game(THROWN, opponent="Cobbler")), imported)
    assert imported.all()[0].bot is None  # somebody else by that name


def test_already_overwhelming_needs_checkmate(store):
    find(Library(game([700] * 7 + [0, 0])), store)
    assert store.all()[0].goal == "mate"


def test_a_game_just_played_waits_until_tomorrow(store):
    find(Library(game(THROWN, played_at=NOW.isoformat())), store)
    assert not store.is_due(store.all()[0])
    store.now[0] += timedelta(days=1)
    assert store.is_due(store.all()[0])


def test_letting_the_same_position_slip_again_starts_it_over(store):
    find(Library(game(THROWN)), store)
    did = store.all()[0].id
    store.record(did, converted=True, clean=True)
    find(Library(game(THROWN, id="b" * 12, played_at="2026-11-01T09:00:00+00:00")), store)  # an older one says nothing
    assert store.get(did).streak == 1 and store.get(did).game == "0123456789ab"
    store.now[0] += timedelta(days=5)
    later = store.now[0].isoformat()
    find(Library(game(THROWN, "loss", id="c" * 12, played_at=later, opponent="Another")), store)
    [drill] = store.all()
    assert (drill.streak, drill.lapses, drill.game, drill.outcome, drill.opponent) == (0, 1, "c" * 12, "loss", "Another")


def test_not_too_many_at_once(store):
    def other(n):
        """A game like THROWN from a position of its own."""
        board = chess.Board()
        board.remove_piece_at(chess.A7 + n % 5)
        if n >= 5:
            board.remove_piece_at(chess.H7)
        return game([500] * 9, id=f"{n:012x}", fen=board.fen(),
                    moves=["g1h3", "g8h6", "h3g1", "h6g8"] * 2)

    library = Library(*(other(n) for n in range(10)), game(THROWN))
    assert find(library, store, most=3) == 3 and find(library, store) == UNTRIED - 3
    assert find(library, store) == 0 and not store.has_seen("0123456789ab")
    store.record(store.all()[0].id, converted=False, clean=False)
    assert find(library, store) == 1


def test_a_game_that_makes_no_sense_is_left_out(store):
    broken = game(THROWN)
    broken["snapshot"]["plies"][3]["uci"] = "a1a8"
    assert find(Library(broken, game(THROWN, id="b" * 12)), store) == 1
    assert store.has_seen("0123456789ab")


def test_from_a_real_library(tmp_path, store):
    library = GameLibrary(tmp_path / "games")
    g = game(THROWN)["snapshot"] | {"result": "The game was a draw."}
    for p, cp in zip(g["plies"], THROWN[1:], strict=True):
        p["grade"] = None
    gid = library.add_played(g, opponent="Cobbler", opponent_rating=1000, mode="graded")
    assert find(library, store) == 0  # it hasn't been analysed
    library.finish(gid, g, {"accuracy": 80.0, "opponent_accuracy": 80.0})
    assert find(library, store) == 1 and store.all()[0].bot == "cobbler"


# --- The schedule and the file -----------------------------------------------------------------------------------


def test_it_comes_back_later_each_time_and_is_mastered(store):
    find(Library(game(THROWN)), store)
    did = store.all()[0].id
    for n in range(1, MASTERED_STREAK + 1):
        drill = store.record(did, converted=True, clean=True)
        assert drill.streak == n and store.summary()["due"] == 0
        assert datetime.fromisoformat(drill.due) == store.now[0] + timedelta(days=INTERVALS[n], hours=-6)
        assert store.record(did, converted=True, clean=True).streak == n  # again the same day is only practice
        store.now[0] += timedelta(days=INTERVALS[n])
    assert store.summary() == {"total": 1, "due": 1, "mastered": 1, "next_due": None}
    helped = store.record(did, converted=True, clean=False)
    assert (helped.streak, helped.lapses, helped.wins) == (0, 1, 2 * MASTERED_STREAK + 1)
    assert datetime.fromisoformat(helped.due) == store.now[0] + timedelta(hours=18)
    assert store.record(did, converted=False, clean=False).lapses == 2
    assert store.record("nope", converted=True, clean=True) is None


def test_the_file(store, tmp_path):
    assert DrillStore(tmp_path / "none.json").summary() == {"total": 0, "due": 0, "mastered": 0, "next_due": None}
    find(Library(game(THROWN)), store)
    assert DrillStore(store.path).all() == store.all()
    # A newer version's extra field is let go, and a damaged file is set aside, not lost.
    data = json.loads(store.path.read_text())
    data["drills"][0]["later"] = 1
    store.path.write_text(json.dumps(data))
    assert DrillStore(store.path).all() == store.all()
    store.path.write_text('{"drills": [{')
    assert DrillStore(store.path).all() == [] and list(tmp_path.glob("finish.json.damaged-*"))


# --- Judging a move ----------------------------------------------------------------------------------------------


def says(board, cp, *line, mate=None):
    """An analysis with the student's score (White's), and the best line."""
    white = chess.engine.Mate(mate) if mate else chess.engine.Cp(cp)
    score = white if board.turn else -white
    pv = tuple(chess.Move.from_uci(u) for u in line)
    return Analysis(board.turn, score, (Line(score, pv),) if pv else ())


ROOK = "6k1/5pp1/8/8/8/8/1P3PPP/R5K1 w - - 0 23"


def after(*moves, fen=ROOK):
    board = chess.Board(fen)
    for uci in moves:
        board.push_uci(uci)
    return board


def test_a_move_that_keeps_the_win():
    board = after("b2b4")
    verdict = judge("hold", board, says(board, 500, "g8f8"), 0, says(after(), 520, "b2b4"))
    assert (verdict.status, verdict.moves_made, verdict.chance) == ("on_track", 1, 86)
    # Less than it was, but still more than NOT_WON.
    assert judge("hold", board, says(board, 150, "g8f8"), 0, says(after(), 520, "a1a5")).status == "on_track"


def test_a_move_that_lets_it_slip():
    board = after("a1a7", fen="1b4k1/5pp1/8/8/8/8/1P3PPP/R5K1 w - - 0 23")
    before = says(after(fen=board.root().fen()), 520, "a1a5")
    verdict = judge("hold", board, says(board, 0, "b8a7"), 0, before)
    assert (verdict.status, verdict.reason, verdict.reply, verdict.better) == ("slipped", "engine", "Bxa7", "Ra5")
    assert verdict.message == ("23.Ra7 lets the win slip: after 23...Bxa7 you lose your rook. "
                               "Your winning chances go from 87% to 50%.")
    quiet = judge("hold", board, says(board, 0, "g8f8"), 0, before)
    assert quiet.message.startswith("23.Ra7 lets the win slip: they have 23...Kf8.")
    mated = judge("hold", board, says(board, 0, "b8a7", mate=-3), 0, before)
    assert mated.message == "23.Ra7 lets them force checkmate in 3, starting with 23...Bxa7."


def test_a_slip_that_isnt_the_moves_fault():
    board = after("b2b4")
    gone = judge("hold", board, says(board, 0, "g8f8"), 0, says(after(), 50, "a1a5"))
    assert (gone.status, gone.reason, gone.better) == ("slipped", "already", None)
    assert judge("hold", board, says(board, 0, "g8f8"), 0, says(after(), 200, "b2b4")).reason == "already"
    replied = after("b2b4", "g8f8")
    late = judge("hold", replied, says(replied, 0, "b4b5"))
    assert (late.status, late.reason) == ("slipped", "engine") and "After 23...Kf8" in late.message


def test_what_converts_it():
    mate = after("a1a8", fen="6k1/5ppp/8/8/8/8/1P3PPP/R5K1 w - - 0 23")
    for goal in ("mate", "hold"):
        won = judge(goal, mate, Analysis(chess.BLACK, chess.engine.Mate(0), ()))
        assert (won.status, won.reason, won.message) == ("reached", "mate", "Checkmate, in 1 move.")
    board = after("b2b4")
    assert judge("hold", board, says(board, 900, "g8f8"), HOLD - 1).status == "on_track"
    assert judge("hold", board, says(board, 900, "g8f8"), HOLD).reason == "held"
    assert judge("mate", board, says(board, 900, "g8f8"), HOLD).status == "on_track"


def test_draws_are_failed_tries():
    stuck = after("g5g6", fen="7k/8/8/6Q1/8/8/8/K7 w - - 0 60")
    over = Analysis(chess.BLACK, chess.engine.Cp(0), ())
    verdict = judge("mate", stuck, over)
    assert (verdict.status, verdict.reason, verdict.chance) == ("drawn", "stalemate", 50)
    round_and_round = after(*["a1b1", "g8f8", "b1a1", "f8g8"] * 2)
    assert judge("hold", round_and_round, says(round_and_round, 900, "b2b4"), HOLD).reason == "repetition"
    fifty = after("a1b1", fen=ROOK.replace("0 23", "99 80"))
    assert judge("hold", fifty, says(fifty, 900, "g8f8"), HOLD).reason == "fifty"
    bare = after("g8h8", "g1h1", fen="6k1/8/8/8/8/8/8/6K1 b - - 0 60")
    assert judge("hold", bare, Analysis(bare.turn, chess.engine.Cp(0), ())).reason == "bare"


def test_being_mated_and_running_out_of_moves():
    lost = after("b2b4", "a2a1", fen="6k1/5pp1/8/8/8/8/rP3PPP/6K1 w - - 0 23")
    assert judge("hold", lost, Analysis(chess.WHITE, chess.engine.Mate(0), ())).status == "lost"
    # Forty moves of a rook and two kings going about, without a third time in any one place.
    board, seen = chess.Board("6k1/5pp1/8/8/8/8/5PPP/R5K1 w - - 0 23"), 0
    rook = [chess.square(f, r) for r in (0, 1, 2, 3, 4) for f in (range(5) if r % 2 == 0 else range(4, -1, -1))]
    for at in range(1, BUDGET + 1):
        i = at if at < len(rook) else 2 * len(rook) - 2 - at
        board.push(chess.Move(board.pieces(chess.ROOK, chess.WHITE).pop(), rook[i]))
        seen = judge("mate", board, says(board, 500, "g8f8"))
        assert seen.status == ("on_track" if at < BUDGET else "out_of_moves"), (at, seen)
        if at < BUDGET:
            king = board.king(chess.BLACK)
            board.push(chess.Move(king, chess.G8 if king == chess.H7 else chess.H7))
    assert "You're still winning: your winning chances are 86%." in seen.message
