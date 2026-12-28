"""What the games say: the formulas agree with the page's, a reason is only given when it's on the board, and small
samples say they're small."""

import asyncio
import json
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import chess
import chess.engine
import pytest

from app import insights
from app.background import Depth, LowPriorityStockfish, review
from app.config import find_stockfish
from app.grading import Eval, MoveGrade
from app.insights import (
    TOPICS, accuracy, by_color, by_opening, by_phase, exchange_gain, game_report, motif, move_accuracy, outcome_of,
    overview, top_weaknesses, trend, weaknesses,
)

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

# What frontend/src/review/review.ts gives for the same moves.
MOVE_ACCURACY = {0: 99.9999, 0.5: 97.77822939144723, 2: 91.3961772409771, 5: 79.81704006344076, 10: 63.582619307109724,
                 20: 40.020427005686074, 50: 8.530271914344398, 100: 0}
ACCURACY = [([0, 0, 0], 99.9999), ([0, 3.2, 12.5, 41], 50.376250429201136), ([0, 60, 1, "forced"], 39.390737809460134),
            (["forced"], None), ([100, 100], 0.5)]


def graded(losses):
    return [{"win_loss": 0 if x == "forced" else x, "classification": "forced" if x == "forced" else "good"} for x in losses]


class TestAccuracy:
    def test_worked_examples(self):
        for loss, expected in MOVE_ACCURACY.items():
            assert move_accuracy(loss) == pytest.approx(expected, abs=1e-9)
        for losses, expected in ACCURACY:
            assert accuracy(graded(losses)) == (None if expected is None else pytest.approx(expected, abs=1e-9))

    def test_the_page_still_does_the_same(self):
        """Runs the page's own code, so changing one without the other shows up."""
        source, esbuild = FRONTEND / "src/review/review.ts", FRONTEND / "node_modules/esbuild/lib/main.js"
        if not (shutil.which("node") and source.is_file() and esbuild.is_file()):
            pytest.skip("Needs node and the frontend's packages")
        script = f"""
            import {{ build }} from {json.dumps(str(esbuild))}
            const out = await build({{ entryPoints: [{json.dumps(str(source))}], bundle: true, write: false,
                                       format: 'esm', platform: 'node', jsx: 'automatic' }})
            const m = await import('data:text/javascript;base64,' + Buffer.from(out.outputFiles[0].text).toString('base64'))
            console.log(JSON.stringify([{json.dumps(list(MOVE_ACCURACY))}.map(m.moveAccuracy),
                                        {json.dumps([graded(x) for x, _ in ACCURACY])}.map(m.accuracy)]))"""
        ran = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
        if ran.returncode:
            pytest.skip(f"The page's code doesn't build just now: {ran.stderr[:200]}")
        moves, games = json.loads(ran.stdout)
        assert moves == pytest.approx([move_accuracy(x) for x in MOVE_ACCURACY], abs=1e-9)
        for theirs, (losses, _) in zip(games, ACCURACY, strict=True):
            ours = accuracy(graded(losses))
            assert theirs == (None if ours is None else pytest.approx(ours, abs=1e-9))


# ------------------------------------------------------------------------------- what's on the board

# name: position, the winning line, and the tactic in it (None: nothing that can be proved)
TACTICS = {
    "fork": ("5rk1/pp3ppp/2q5/5N2/8/8/PP3PPP/3R2K1 w - - 0 1", "Ne7+ Kh8 Nxc6", "fork"),
    "pin": ("4k3/8/8/4n3/8/8/5PPP/R5K1 w - - 0 1", "Re1 Kf7 Rxe5", "pin"),
    "skewer": ("8/6pp/8/q3k3/8/8/6P1/5K1R w - - 0 1", "Rh5+ Kd6 Rxa5", "skewer"),
    "discovered attack": ("3q2k1/5p1p/8/8/8/3B4/5PP1/3R2K1 w - - 0 1", "Bxh7+ Kxh7 Rxd8", "discoveredAttack"),
    "back rank": ("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", "Ra8#", "backRankMate"),
    "mate in two": ("7k/8/8/8/8/8/R7/1R4K1 w - - 0 1", "Ra7 Kg8 Rb8#", "mateIn2"),
}


def line(board, sans):
    b, moves = board.copy(), []
    for san in sans.split():
        moves.append(b.push_san(san))
    return tuple(moves)


class TestMotif:
    @pytest.mark.parametrize("name", TACTICS)
    def test_named(self, name):
        fen, sans, theme = TACTICS[name]
        board = chess.Board(fen)
        assert motif(board, line(board, sans)).theme == theme

    def test_what_it_says(self):
        said = {}
        for name, (fen, sans, _) in TACTICS.items():
            board = chess.Board(fen)
            said[name] = motif(board, line(board, sans)).text
        assert said["fork"] == "forks the king on g8 and the queen on c6"
        assert said["pin"] == "wins the knight on e5, which is pinned to its king"
        assert said["skewer"] == "attacks the king on e5, with the queen on a5 behind it"
        assert said["discovered attack"] == "uncovers an attack on the queen on d8"

    @pytest.mark.parametrize("fen, sans", [
        ("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "Nc7+ Kd7"),  # the line never gets as far as winning anything
        ("4k3/8/8/3r4/8/8/8/R3K3 w - - 0 1", "Ra8+ Kd7 Ra7+"),  # checks, and nothing falls
        ("4k3/8/2p5/3n4/8/8/8/3RK3 w - - 0 1", "Rd4 Ke7 Rxd5"),  # one attack, on one piece
        ("4k3/8/8/8/8/8/8/4K3 w - - 0 1", ""),
        ("4k3/p6p/8/3N4/8/8/8/4K3 w - - 0 1", "Nb6 Kf7 Nd7"),
    ])
    def test_nothing_is_claimed_without_proof(self, fen, sans):
        board = chess.Board(fen)
        assert motif(board, line(board, sans)) is None

    def test_a_back_rank_mate_needs_the_kings_own_pieces_in_the_way(self):
        board = chess.Board("6k1/8/6K1/8/8/8/8/R7 w - - 0 1")  # the other king guards the squares
        assert motif(board, line(board, "Ra8#")).theme == "mateIn1"

    def test_taking_back_counts(self):
        square = chess.D5
        for fen, gain in [
            ("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1", 3),  # free
            ("4k3/8/4p3/3n4/8/8/8/3RK3 w - - 0 1", 0),  # guarded by a pawn: a rook for a knight
            ("4k3/8/4p3/3n4/4P3/8/8/3RK3 w - - 0 1", 3),  # the pawn takes first: a knight for a pawn, and the rook takes back
            ("4k3/8/8/8/8/8/8/3RK3 w - - 0 1", 0),
        ]:
            assert exchange_gain(chess.Board(fen), square) == gain, fen


# ------------------------------------------------------------------------------- with Stockfish

# (moves, the student's side, ply of the mistake, kind, theme, words in the explanation)
MISTAKES = [
    ("e4 d5 Qg4 Bxg4", "white", 3, "hanging", None, "2.Qg4 puts your queen on g4, and 2...Bxg4 takes it"),
    ("e4 e5 Qh5 Nf6 d3 Nxh5", "white", 5, "threat", None, "Your queen on h5 was already under attack, and 3.d3 didn't deal"),
    ("e4 e5 Nf3 Qg5 d3 Qd8", "white", 5, "free_piece", None, "There was a queen to win on g5, with 3.Nxg5"),
    ("e4 e5 Qh5 Nc6 Bc4 Nf6 Nf3 Nxh5", "white", 7, "missed_mate", "mateIn1", "You had checkmate in one, with 4.Qxf7#"),
    ("e4 e5 Qh5 Nc6 Bc4 Nf6 Qxf7#", "black", 6, "allowed_mate", "mateIn1", "3...Nf6 lets your opponent checkmate you with 4.Qxf7#"),
]


@pytest.fixture(scope="module")
def stockfish():
    try:
        return find_stockfish()
    except RuntimeError:
        pytest.skip("Stockfish is not installed")


def engine_review(path, sans, color, fen=None):
    board = chess.Board(fen) if fen else chess.Board()
    moves = [board.push_san(san).uci() for san in sans.split()]

    async def go():
        engine = await LowPriorityStockfish.start(path, Depth(depth=12, time=3))
        try:
            return await review(engine, moves, color, None, fen)
        finally:
            await engine.close()
    return asyncio.run(go())


class TestWithTheEngine:
    def test_the_tactics_are_what_the_engine_plays(self, stockfish):
        """The lines above aren't only legal: what Stockfish itself plays there has the same tactic in it."""
        async def go():
            engine = await LowPriorityStockfish.start(stockfish, Depth(depth=12, time=3))
            try:
                return {n: await engine.analyse(chess.Board(fen)) for n, (fen, _, _) in TACTICS.items()}
            finally:
                await engine.close()
        for name, found in asyncio.run(go()).items():
            fen, _, theme = TACTICS[name]
            assert motif(chess.Board(fen), found.best.pv).theme == theme, name

    @pytest.mark.parametrize("sans, color, ply, kind, theme, words", MISTAKES)
    def test_why(self, stockfish, sans, color, ply, kind, theme, words):
        report = game_report({"color": color, "snapshot": engine_review(stockfish, sans, color)})
        found = next(m for m in report["mistakes"] if m["ply"] == ply)
        assert (found["kind"], found["theme"]) == (kind, theme), found["text"]
        assert words in found["text"]

    def test_a_missed_fork_and_one_allowed(self, stockfish):
        fen, _, _ = TACTICS["fork"]
        report = game_report({"color": "white", "snapshot": engine_review(stockfish, "h3 g6", "white", fen)})
        [missed] = report["mistakes"]
        assert (missed["kind"], missed["theme"]) == ("missed_tactic", "fork")
        assert report["set_position"] and report["phases"]["opening"]["moves"] == 0
        assert missed["text"].startswith("You missed 1.Ne7+, which forks the king on g8 and the queen on c6.")
        assert report["focus"]["practice"] == "/tactics/theme/fork" and report["focus"]["id"] == "fork"
        # The same fork from the other side, when Black had a move to stop it.
        fen = fen.replace(" w ", " b ")
        report = game_report({"color": "black", "snapshot": engine_review(stockfish, "a6 Ne7+ Kh8 Nxc6", "black", fen)})
        allowed = report["mistakes"][0]
        assert (allowed["kind"], allowed["theme"]) == ("allowed_tactic", "fork")
        assert "1...a6 allows 2.Ne7+, which forks the king on g8 and the queen on c6" in allowed["text"]


# ------------------------------------------------------------------------------- made-up games

QUIET = "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O Re1 a6 Bb3 Ba7 h3 h6 Nbd2 Be6 Nf1 Bxb3 Qxb3 Qd7 Be3 Bxe3"


def made(chances, color="white", sans=QUIET, **game):
    """A game whose evaluations are `chances` (White's, one more than the moves), with grades to match."""
    board, plies = chess.Board(), []
    for i, san in enumerate(sans.split()[: len(chances) - 1]):
        white = board.turn == chess.WHITE
        before, after = (c if white else 100 - c for c in chances[i: i + 2])
        loss = max(0.0, before - after)
        kind = "blunder" if loss >= 20 else "mistake" if loss >= 10 else "good" if loss else "best"
        move = board.parse_san(san)
        grade = MoveGrade(
            ply=i + 1, color="white" if white else "black", uci=move.uci(), san=san, classification=kind, win_before=before,
            win_after=after, win_loss=loss, eval_after=Eval(0, None, chances[i + 1]), best_move=None, best_san=None,
            best_line=[], refutation=[], material_change=0, best_material_change=0, missed_mate_in=None,
            allows_mate_in=None, delivers_mate=False, retry_suggested=False,
        )
        plies.append({"uci": move.uci(), "san": san, "grade": asdict(grade)})
        board.push(move)
    evals = [asdict(Eval(0, None, c)) for c in chances]
    return {"id": "made", "color": color, "outcome": None, **game,
            "snapshot": {"plies": plies, "evals": evals, "userColor": color, "result": None}}


class TestTurningPoint:
    def turn(self, chances, **game):
        return game_report(made(chances, **game))["turning_point"]

    def test_the_move_that_lost_it(self):
        # Level, a small slip, then the blunder. An earlier wobble that was won back doesn't count.
        found = self.turn([50, 50, 50, 30, 60, 52, 52, 44, 45, 45, 45, 12, 12], outcome="loss")
        assert (found["ply"], found["move"], found["by"], found["before"], found["after"]) == (11, "6.O-O", "you", 45, 12)
        assert found["text"] == "The game turned on your 6.O-O: your winning chances went from 45% to 12%."

    def test_the_opponents_mistake(self):
        found = self.turn([50, 50, 48, 48, 85, 85, 90], outcome="win")
        assert found["ply"] == 4 and found["by"] == "opponent" and "your opponent's 2...Nc6" in found["text"]

    def test_as_black(self):
        found = self.turn([50, 50, 80, 80, 90], color="black", outcome="loss")
        assert (found["ply"], found["by"], found["before"], found["after"]) == (2, "you", 50, 20)

    def test_none_when_the_board_didnt_decide_it(self):
        assert self.turn([50, 52, 55, 60, 62], outcome="loss") is None  # lost on time while better
        assert self.turn([50, 46, 42, 38, 34, 30, 26, 22, 18], outcome="loss") is None  # little by little
        assert self.turn([50, 50, 52, 50], outcome="draw") is None

    def test_a_win_let_go(self):
        assert self.turn([50, 50, 85, 84, 84, 50, 50], outcome="draw")["ply"] == 5


class TestReport:
    def test_phases(self):
        report = game_report(made([50] * 27))
        assert {p: x["moves"] for p, x in report["phases"].items()} == {"opening": 10, "middlegame": 3, "endgame": 0}
        assert report["phases"]["endgame"]["accuracy"] is None and report["accuracy"] == 100.0

    def test_the_other_sides_phases(self):
        theirs = game_report(made([50] * 27))["opponent_phases"]
        assert {p: x["moves"] for p, x in theirs.items()} == {"opening": 10, "middlegame": 3, "endgame": 0}
        assert theirs["opening"]["accuracy"] == 100.0 and theirs["endgame"]["accuracy"] is None

    def test_a_decided_game_doesnt_count_towards_a_phase(self):
        x = game_report(made([97, 97, 97, 90, 90, 80, 80]))["phases"]["opening"]
        assert x["moves"] == 3 and x["open_moves"] == 1 and x["lost"] == 10

    def test_nothing_to_point_at_is_said_plainly(self):
        report = game_report(made([50, 50, 50, 35]))
        [m] = report["mistakes"]
        assert m["kind"] == "quiet" and m["text"] == (
            "2.Nf3 took your winning chances from 50% to 35%, without losing anything straight away."
        )

    def test_a_clean_game(self):
        focus = game_report(made([50] * 10))["focus"]
        assert focus["id"] == "clean" and focus["practice"].startswith("/tactics")

    def test_won_positions_and_hurrying(self):
        clocks = [600, 600, 590, 590, 588, 580, 540, 570, 539, 560]
        report = game_report(made([50, 50, 50, 50, 50, 85, 85, 85, 85, 50], clocks=clocks, time_control="600"))
        [m] = report["mistakes"]
        assert m["also"] == ["won_position", "too_fast"] and m["seconds"] == 1
        assert m["text"].endswith("You were winning before it. You took 1 second over it, with 9 minutes left.")
        assert report["pace"] == {"quick": 2, "quick_bad": 1, "calm": 1, "calm_bad": 0}

    def test_no_hurry_without_the_time_to_spare(self):
        chances, slow = [50, 50, 50, 50, 50, 50, 50, 50, 50, 20], [600, 600, 300, 590, 150, 580, 100, 570, 99, 560]
        for clocks, control in [(slow, "600"), (None, "600"), ([60 - i for i in range(10)], "60"), ([None] * 10, "600")]:
            [m] = game_report(made(chances, clocks=clocks, time_control=control))["mistakes"]
            assert m["also"] == [] and m["seconds"] is None

    def test_every_grade_missing(self):
        game = made([50] * 5)
        for ply in game["snapshot"]["plies"]:
            ply["grade"] = None
        report = game_report(game)
        assert report["accuracy"] is None and report["mistakes"] == [] and report["turning_point"] is None

    @pytest.mark.parametrize("result, outcome", [
        ("Checkmate. You win!", "win"), ("Checkmate. Your opponent wins this one.", "loss"),
        ("You resigned. Your opponent wins this one.", "loss"), ("Stalemate. The game is a draw.", "draw"),
        ("Draw by the 50-move rule.", "draw"), ("Your opponent ran out of time. You win!", "win"),
        ("You ran out of time. Your opponent wins.", "loss"), (None, None),
        ("You ran out of time, but your opponent can't checkmate: it's a draw.", "draw"),
    ])
    def test_outcome(self, result, outcome):
        assert outcome_of(result) == outcome


# ------------------------------------------------------------------------------- across games


def report(n=0, kinds=(), **changes):
    """A report on game `n` with mistakes of these (kind, theme, cost)."""
    mistakes = [{"ply": 9, "move": "5.d3", "grade": "blunder", "phase": "opening", "kind": k, "theme": t, "also": [],
                 "cost": c, "before": 60, "after": 60 - c, "seconds": None, "text": f"{k} in game {n}"} for k, t, c in kinds]
    phase = {"accuracy": 80.0, "moves": 10, "open_moves": 10, "lost": 20.0, "lost_sq": 80.0}
    return {
        "version": 1, "id": f"game{n:03}", "source": "pgn", "played_at": f"2026-{1 + n // 28:02}-{1 + n % 28:02}T10:00:00+00:00",
        "color": "white", "outcome": "win", "opponent": "Rival", "opening": "Italian Game: Two Knights Defense", "eco": "C55",
        "speed": "rapid", "helped": False, "accuracy": 80.0, "opponent_accuracy": 75.0, "moves": 30,
        "pace": {"quick": 0, "quick_bad": 0, "calm": 0, "calm_bad": 0}, "turning_point": None, "focus": None,
        "phases": {"opening": phase, "middlegame": phase, "endgame": phase}, "mistakes": mistakes, **changes,
    }


HANG, FORK, GAVE_FORK = ("hanging", None, 30), ("missed_tactic", "fork", 40), ("allowed_tactic", "fork", 25)


class TestWeaknesses:
    def test_worst_first_with_how_often_and_where(self):
        games = [report(n, [HANG, FORK] if n % 3 == 0 else [GAVE_FORK] if n % 3 == 1 else []) for n in range(12)]
        found = weaknesses(games)
        assert found["enough"] and found["note"] is None and found["games"] == 12
        forks, hanging = found["weaknesses"]
        assert (forks["id"], forks["times"], forks["games"], forks["of"], forks["cost"]) == ("fork", 8, 8, 12, 21.7)
        assert forks["text"] == ("8 times, in 8 of your last 12 games: you missed your own chance 4 times, and gave your "
                                 "opponent one 4 times.")
        assert forks["certain"] and forks["practice"] == "/tactics/theme/fork"
        assert forks["example"] == {"game": "game009", "ply": 9, "move": "5.d3", "opponent": "Rival",
                                    "played_at": report(9)["played_at"], "text": "missed_tactic in game 9"}
        assert hanging["id"] == "hanging" and hanging["cost"] == 10
        # Every one of them can be opened, the newest first.
        assert len(forks["examples"]) == 8 and forks["example"] in forks["examples"]
        assert [e["game"] for e in forks["examples"][:3]] == ["game010", "game009", "game007"]

    def test_two_weaknesses_show_two_examples(self):
        games = [report(n, [HANG]) for n in range(12)]
        for r in games:
            r["mistakes"][0]["also"] = ["won_position"]
        first, second = weaknesses(games)["weaknesses"]
        assert first["example"]["game"] != second["example"]["game"]

    def test_few_games_say_so(self):
        found = weaknesses([report(n, [HANG]) for n in range(4)])
        assert not found["enough"] and "from 4 games, which isn't enough to be sure" in found["note"]
        assert not found["weaknesses"][0]["certain"] and found["weaknesses"][0]["text"].endswith("too few to be sure yet.")
        assert weaknesses([])["weaknesses"] == [] and "no reviewed games yet" in weaknesses([])["note"]

    def test_once_isnt_a_pattern_and_twice_isnt_certain(self):
        games = [report(n) for n in range(18)] + [report(18, [HANG]), report(19, [FORK]), report(20, [FORK])]
        [fork] = weaknesses(games)["weaknesses"]
        assert fork["id"] == "fork" and not fork["certain"] and fork["text"].startswith("Twice, in 2 of your last 21 games")

    def test_old_habits_drop_off(self):
        games = [report(n, [HANG]) for n in range(10)] + [report(n) for n in range(10, 60)]
        assert weaknesses(games)["weaknesses"] == [] and weaknesses(games)["games"] == 50

    def test_quiet_mistakes_are_counted_not_named(self):
        found = weaknesses([report(n, [("quiet", None, 15)]) for n in range(12)])
        assert found["quiet"] == 12 and found["weaknesses"] == []

    def test_mates_link_to_the_length_that_comes_up(self):
        games = [report(n, [("missed_mate", "mateIn2" if n % 3 else "mateIn1", 20)]) for n in range(12)]
        assert weaknesses(games)["weaknesses"][0]["practice"] == "/tactics/theme/mateIn2"

    def test_hurrying_only_counts_if_it_makes_things_worse(self):
        def games(quick_bad, calm_bad):
            made = [report(n, [HANG], pace={"quick": 10, "quick_bad": quick_bad, "calm": 20, "calm_bad": calm_bad})
                    for n in range(12)]
            for r in made:
                r["mistakes"][0]["also"] = ["too_fast"]
            return {w["id"]: w for w in weaknesses(made)["weaknesses"]}
        assert "too_fast" not in games(1, 2)  # one in ten either way
        found = games(3, 2)["too_fast"]
        assert found["text"] == "30% of the moves you rushed were mistakes, against 10% of the others, over 12 games."
        assert found["certain"] and found["cost"] == 20.0  # two thirds of what those moves cost

    def test_for_the_daily_plan(self):
        games = [report(n, [HANG] if n < 4 else []) for n in range(12)] + [report(n, [("free_piece", None, 90)]) for n in (12, 13)]
        top = top_weaknesses(games, limit=2)
        assert [w["id"] for w in top] == ["hanging", "free_piece"]  # what's certain comes first
        assert set(top[0]) == {"id", "title", "text", "practice", "certain"}


class TestResults:
    def test_by_opening_and_colour(self):
        games = [report(n, outcome="win" if n < 6 else "loss" if n < 9 else "draw") for n in range(10)]
        games += [report(20, opening="Italian Game", color="white"), report(21, opening=None, color="black", outcome=None),
                  report(22, helped=True)]
        italian, other = by_opening(games)
        assert (italian["name"], italian["color"], italian["games"], italian["wins"], italian["draws"], italian["losses"]) == (
            "Italian Game", "white", 11, 7, 1, 3)  # the coached game doesn't count
        assert italian["score"] == 68.2 and italian["certain"] and italian["accuracy"] == 80
        assert other["name"] == "No named opening" and other["score"] is None and not other["certain"]
        colours = by_color(games)
        assert colours["white"]["games"] == 11 and colours["black"]["games"] == 1 and by_color([])["white"]["accuracy"] is None

    def test_the_weakest_phase_has_to_stand_out(self):
        def games(lost, n=12):
            phase = {"accuracy": 70.0, "moves": 10, "open_moves": 10, "lost": lost, "lost_sq": lost**2 / 5}
            made = [report(i) for i in range(n)]
            for r in made:
                r["phases"] = {**r["phases"], "endgame": phase}
            return by_phase(made)
        assert games(80)["weakest"] == "endgame"
        assert "The endgame is where you give away the most." in games(80)["text"] and "8.0%" in games(80)["text"]
        assert games(22)["weakest"] is None and "No part of the game stands out" in games(22)["text"]
        assert games(80, 3)["weakest"] is None and "aren't enough games" in games(80, 3)["text"]

    def test_trend(self):
        def over(scores):
            return trend([report(n, accuracy=s) for n, s in enumerate(scores)])
        up = over([60, 62, 58, 61, 59] * 3 + [75, 77, 73, 76, 74] * 3)
        assert up["clear"] and up["change"] == 15 and "up 15 points" in up["text"]
        assert [g["accuracy"] for g in up["games"]][:2] == [60, 62] and up["games"][0]["average"] == 60
        noisy = over([40, 90, 55, 80, 60, 70, 45, 85, 50, 75] + [44, 92, 57, 83, 60, 72, 47, 88, 52, 77])
        assert not noisy["clear"] and "about the same" in noisy["text"]
        assert over([60] * 12)["text"] == "It takes about 20 games to see a trend. You have 12."

    def test_coached_games_are_counted_apart(self):
        said = overview([report(n, [HANG], helped=n < 3) for n in range(4)])
        assert said["coached"] == 3 and said["results"]["white"]["games"] == 1 and said["weaknesses"][0]["times"] == 4

    def test_games_from_a_set_position_say_nothing_about_results(self):
        games = [report(n, [HANG], set_position=n < 3) for n in range(4)]
        said = overview(games)
        assert (said["set_positions"], said["coached"]) == (3, 0)
        assert said["results"]["white"]["games"] == said["openings"][0]["games"] == 1
        assert said["phases"]["phases"]["endgame"]["games"] == len(said["trend"]["games"]) == 1
        assert said["weaknesses"][0]["times"] == 4  # a mistake is a mistake wherever it's made

    def test_overview_is_ready_to_send(self):
        for games in ([], [report(1, [HANG])], [report(n, [HANG, FORK]) for n in range(30)]):
            sent = json.loads(json.dumps(overview(games)))
            assert set(sent) == {"games", "enough", "note", "quiet", "weaknesses", "results", "openings", "phases", "trend",
                                 "coached", "set_positions"}


def test_every_topic_has_somewhere_to_practise():
    from app.tactics import THEMES

    linked = {t.practice.removeprefix("/tactics/theme/") for t in TOPICS.values() if "/theme/" in t.practice}
    assert linked | {"mateIn1", "mateIn2", "mateIn3"} <= set(THEMES)
    pages = ("/tactics/theme/", "/tactics/rated", "/tactics/mistakes", "/tactics/finish", "/play/new")
    for topic in TOPICS.values():
        assert topic.practice.startswith(pages) and topic.advice.endswith(".")
    assert insights.REPORT_VERSION == 2
