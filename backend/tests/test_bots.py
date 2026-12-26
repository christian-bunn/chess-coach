import asyncio
import json
import random
from datetime import UTC, datetime, timedelta

import chess
import chess.engine
import pytest

from app import bots, openings
from app.bots import BOTS, BOTS_BY_ID, LEVEL_BOTS, OPENINGS, PlayRating, choose_move, find_bot
from app.config import Settings
from app.engine import EngineService, Line
from app.levels import LEVELS

PEBBLE, WREN, MARLOW, ORRIN = (BOTS_BY_ID[i] for i in ("pebble", "wren", "marlow", "orrin"))


class StubEngine:
    """Knows the lines it's given (SAN, with a score in centipawns for the side to move); all else is `other`."""

    def __init__(self, board, lines, other=0):
        self.lines, self.other = {}, other
        for sans, cp in lines.items():
            b, moves = board.copy(), []
            for san in sans.split():
                moves.append(b.push_san(san))
            self.lines[moves[0]] = Line(chess.engine.Cp(cp), tuple(moves))

    async def look(self, board, depth, moves=None, time=0):
        found = [self.lines.get(m, Line(chess.engine.Cp(self.other), (m,))) for m in (moves or board.legal_moves)]
        return tuple(sorted(found, key=lambda line: line.score, reverse=True))


def played(engine, board, bot, times=80, **kwargs):
    """How often `bot` plays each move (SAN) on `board`, as a share of `times` tries."""
    async def run():
        rng = random.Random(1)
        return [board.san(await choose_move(engine, board, bot, rng, **kwargs)) for _ in range(times)]
    moves = asyncio.run(run())
    return {san: moves.count(san) / times for san in moves}


def after(sans):
    board = chess.Board()
    for san in sans.split():
        board.push_san(san)
    return board


class TestTheBots:
    def test_ladder_is_close_where_the_student_needs_it(self):
        ratings = [bot.rating for bot in BOTS]
        assert ratings == sorted(set(ratings))
        assert ratings[0] <= 400 and ratings[-1] >= 3000
        ladder = [r for r in ratings if r <= 1600]
        assert max(b - a for a, b in zip(ladder, ladder[1:])) <= 150

    def test_each_has_everything_the_page_shows(self):
        assert len({bot.id for bot in BOTS}) == len({bot.name for bot in BOTS}) == len(BOTS)
        for bot in BOTS:
            card = bot.card()
            for field in ("name", "about", "style", "tip", "greeting", "on_win", "on_loss", "on_draw"):
                assert card[field].strip(), f"{bot.id} has no {field}"
                assert "\n" not in card[field]
            assert card["avatar"]["colour"].startswith("#") and len(card["avatar"]["colour"]) == 7
        assert len({bot.colour for bot in BOTS}) == len(BOTS)

    def test_old_level_ids_still_work(self):
        assert LEVEL_BOTS.keys() == {level.id for level in LEVELS}
        for level in LEVELS:
            assert abs(find_bot(level.id).rating - level.elo) <= 100
        assert find_bot("wren") is WREN
        assert find_bot("nobody") is None


class TestOpenings:
    @pytest.mark.parametrize("key", OPENINGS)
    def test_line_is_legal_and_named_right(self, key):
        name, sans = OPENINGS[key]
        board = after(sans)
        names = []
        while board.move_stack:
            found = openings.opening(board)
            names.append(found.name if found else "")
            board.pop()
        assert any(n.startswith(name) for n in names), names

    def test_every_line_is_used_by_the_right_side(self):
        used = {key for bot in BOTS for key in bot.white + bot.black}
        assert used == OPENINGS.keys()

    def test_wren_lets_you_play_the_ponziani(self):
        engine = StubEngine(chess.Board(), {})
        assert played(engine, after("e4"), WREN, 30) == {"e5": 1}
        assert played(engine, after("e4 e5 Nf3"), WREN, 30) == {"Nc6": 1}
        replies = played(engine, after("e4 e5 Nf3 Nc6 c3"), WREN)
        assert replies.keys() == {"Nf6", "d5", "Bc5"}

    def test_games_vary(self):
        assert len(played(StubEngine(chess.Board(), {}), chess.Board(), MARLOW)) >= 3

    @pytest.mark.parametrize("bot", BOTS, ids=lambda bot: bot.id)
    def test_any_bot_can_be_steered_into_an_opening(self, bot):
        line = [m.uci() for m in after("e4 e5 Nf3 Nc6 c3 d5 Qa4 f6").move_stack]
        board = chess.Board()
        for uci in line:
            move = asyncio.run(choose_move(None, board, bot, random.Random(2), opening=line))
            assert move.uci() == uci
            board.push(move)

    def test_steering_stops_when_the_student_leaves_the_line(self):
        line = [m.uci() for m in after("e4 e5 Nf3 Nc6 c3 d5").move_stack]
        assert bots._book_moves(after("e4 e5 Nf3 Nc6 h3"), PEBBLE, line) == []

    def test_openings_to_practise(self):
        found = bots.practice_openings()
        assert len({o["id"] for o in found}) == len(found)
        assert found[0]["name"] == "Ponziani Opening" and found[0]["side"] == "white"
        for o in found:
            board = chess.Board()
            for uci in o["moves"]:
                board.push_uci(uci)

    def test_no_opening_moves_in_a_set_up_position(self):
        assert bots._book_moves(chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"), WREN, None) == []


# Black's queen on d5 can simply be taken by the knight on c3.
FREE_QUEEN = chess.Board("rnb1kbnr/ppp1pppp/8/3q4/8/2N2N2/PPPP1PPP/R1BQKB1R w KQkq - 0 4")
# White mates with Re8.
BACK_RANK = chess.Board("6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1")


class TestChoosing:
    def test_same_seed_same_move(self):
        board = after("e4 e5 Nf3 Nc6 Bc4 Bc5 O-O")
        engine = StubEngine(board, {"Nf6 d3": 0, "d6 h3": 5})
        moves = {asyncio.run(choose_move(engine, board, WREN, random.Random(9))) for _ in range(5)}
        assert len(moves) == 1

    def test_even_the_weakest_usually_takes_a_free_queen(self):
        engine = StubEngine(FREE_QUEEN, {"Nxd5 e6": 900}, other=0)
        assert played(engine, FREE_QUEEN, PEBBLE)["Nxd5"] >= 0.65
        assert played(engine, FREE_QUEEN, MARLOW)["Nxd5"] >= 0.98

    def test_even_the_weakest_usually_sees_mate_in_one(self):
        engine = StubEngine(BACK_RANK, {}, other=500)
        assert played(engine, BACK_RANK, PEBBLE)["Re8#"] >= 0.6
        assert played(engine, BACK_RANK, ORRIN)["Re8#"] >= 0.98

    def test_overlooks_an_attack_on_its_piece_less_as_it_gets_stronger(self):
        # Black has just played ...b5: White's bishop on c4 is attacked by the pawn.
        board = after("e4 e5 Nf3 a6 Bc4 b5")
        safe = {"Bb3 d6": 40, "Bd5 c6": 40, "Be2 d6": 40, "Bxf7+ Kxf7": -250}
        hung = {f"{board.san(m)} bxc4": -280 for m in board.legal_moves if board.san(m)[0] != "B"}
        engine = StubEngine(board, safe | hung, other=-300)

        def hangs(bot):
            return sum(share for san, share in played(engine, board, bot).items() if san[0] != "B")

        pebble, wren, marlow = hangs(PEBBLE), hangs(WREN), hangs(MARLOW)
        assert pebble > wren > marlow
        assert pebble >= 0.3 and marlow <= 0.05

    def test_misses_a_fork_more_often_than_a_direct_attack(self):
        rng = random.Random(4)

        def misses(difficulty):
            return sum(not bots._Eyes(BOTS_BY_ID["cobbler"], 0, rng).see(("x",), difficulty) for _ in range(500))
        assert misses(bots.SEE_LOSS_LATER[0]) > 2 * misses(bots.SEE_IGNORED)

    def test_misses_more_in_a_sharp_position(self):
        def misses(busy):
            rng = random.Random(4)
            return sum(not bots._Eyes(WREN, busy, rng).see(("x",), 300) for _ in range(500))
        assert misses(12) > misses(2) * 1.2

    def test_makes_up_its_mind_once_about_each_thing(self):
        eyes = bots._Eyes(WREN, 0, random.Random(3))
        assert len({eyes.see(("ignored", chess.C4), 650) for _ in range(50)}) == 1

    def test_only_natural_moves_when_nothing_is_wrong(self):
        # With every move as good as any other, taste decides: no king walks or rook shuffles.
        board = after("e4 e5 Nf3 Nc6 Bc4 Bc5 d3 Nf6")
        for bot in (PEBBLE, WREN, MARLOW):
            shares = played(StubEngine(board, {}), board, bot)
            odd = sum(shares.get(san, 0) for san in ("Ke2", "Kf1", "Rf1", "Rg1", "Ng1"))
            assert odd <= 0.03, bot.id
            assert shares.get("O-O", 0) >= 0.2, bot.id

    def test_plays_the_only_legal_move_without_the_engine(self):
        board = chess.Board("k7/8/8/8/8/8/1r6/K7 w - - 0 1")
        board.set_fen("7k/8/8/8/8/8/1r6/K6r w - - 0 1")
        assert board.legal_moves.count() == 1
        assert asyncio.run(choose_move(None, board, PEBBLE)) in board.legal_moves

    def test_styles_show(self):
        # Knights can be swapped on e5, or White can carry on.
        board = after("e4 e5 Nf3 Nc6 Nc3 Nf6 Bb5 Nd4")
        engine = StubEngine(board, {"Nxd4 exd4": 0})
        trader, attacker = (played(engine, board, BOTS_BY_ID[i]).get("Nxd4", 0) for i in ("cobbler", "kestrel"))
        assert trader > attacker + 0.2


class TestExchange:
    @pytest.mark.parametrize("fen, square, wins", [
        ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "d5", 1),  # free
        ("4k3/8/2p5/3p4/4P3/8/8/4K3 w - - 0 1", "d5", 0),  # guarded: an even swap
        ("4k3/8/2p5/3p4/8/2N5/8/4K3 w - - 0 1", "d5", 0),  # not worth a knight, so it isn't taken
        ("4k3/8/2p5/3r4/8/2N5/8/4K3 w - - 0 1", "d5", 2),  # knight for rook
        ("3rk3/8/8/3p4/8/8/3R4/3RK3 w - - 0 1", "d5", 1),  # two attackers, one behind the other
        ("4k3/8/8/3p4/1b6/2N5/8/4K3 w - - 0 1", "d5", 0),  # the knight is pinned
    ])
    def test_what_a_capture_wins(self, fen, square, wins):
        assert bots._exchange(chess.Board(fen), chess.parse_square(square), chess.WHITE) == wins


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 26, 9, tzinfo=UTC)

    def __call__(self):
        self.now += timedelta(minutes=20)
        return self.now


def past(bot, result, rated=True):
    return bots.PlayedGame("x", "2026-12-25T10:00:00+00:00", bot, 1000, result, "white", "graded", rated, 1000, 1000)


class TestPlayRating:
    def rating(self, tmp_path):
        return PlayRating(tmp_path / "play.json", Clock())

    def play(self, mine, bot, result, mode="graded", **kwargs):
        return mine.record(f"game-{len(mine.games)}", BOTS_BY_ID[bot], result, "white", mode, **kwargs)

    def test_only_games_without_help_from_the_start_count(self, tmp_path):
        mine = self.rating(tmp_path)
        assert not self.play(mine, "wren", "win", "coached").rated
        assert not self.play(mine, "wren", "win", "graded", set_position=True).rated
        assert mine.rating == bots.START_RATING and mine.summary()["games"] == 0
        assert self.play(mine, "wren", "win", "unassisted").rated
        assert mine.rating > bots.START_RATING and mine.summary()["games"] == 1
        # All three are on the student's record against the bot.
        assert mine.against("wren") == {"wins": 3, "losses": 0, "draws": 0}

    def test_a_set_up_position_isnt_on_the_record(self, tmp_path):
        mine = self.rating(tmp_path)
        assert not self.play(mine, "wren", "win", set_position=True, counted=False).rated
        assert mine.against("wren")["wins"] == 0 and mine.rating == bots.START_RATING
        # It stays that way, and games kept before there were any still count.
        stored = json.loads((tmp_path / "play.json").read_text())
        old = {k: v for k, v in stored["games"][0].items() if k != "counted"}
        (tmp_path / "play.json").write_text(json.dumps(stored | {"games": [*stored["games"], old | {"id": "older"}]}))
        assert self.rating(tmp_path).against("wren")["wins"] == 1

    def test_the_same_game_is_only_recorded_once(self, tmp_path):
        mine = self.rating(tmp_path)
        first = mine.record("abc", WREN, "win", "white", "graded")
        assert mine.record("abc", WREN, "win", "white", "graded") == first
        assert len(mine.games) == 1 and mine.rating == first.after

    def test_moves_fast_at_first_then_settles(self, tmp_path):
        mine = self.rating(tmp_path)
        first = self.play(mine, "wren", "win")
        assert first.before == 800 and first.after > 900
        assert not mine.settled
        for i in range(20):
            self.play(mine, "wren", "win" if i % 2 else "loss")
        last = mine.games[-1]
        assert abs(last.after - last.before) < 30
        assert mine.settled
        assert abs(mine.rating - WREN.rating) < 60  # an even score against a bot means its rating

    def test_beating_a_stronger_bot_gains_more(self, tmp_path):
        gains = [self.play(PlayRating(tmp_path / f"{b}.json", Clock()), b, "win").after
                 for b in ("pebble", "wren", "marlow")]
        assert gains == sorted(gains) and gains[0] < gains[2]

    def test_a_loss_and_a_draw(self, tmp_path):
        mine = self.rating(tmp_path)
        assert self.play(mine, "wren", "loss").after < 800
        before = mine.rating
        assert self.play(mine, "marlow", "draw").after > before

    def test_is_kept(self, tmp_path):
        mine = self.rating(tmp_path)
        self.play(mine, "kestrel", "win")
        self.play(mine, "wren", "loss", "coached")
        again = PlayRating(tmp_path / "play.json", Clock())
        assert again.summary() == mine.summary()
        assert again.games == mine.games

    @pytest.mark.parametrize("damage", ['{"games": [', '{"games": [{"id": "a"}]}', '[]', '{"rating": "high"}'])
    def test_a_damaged_file_is_set_aside(self, tmp_path, damage):
        (tmp_path / "play.json").write_text(damage)
        assert self.rating(tmp_path).rating == bots.START_RATING
        assert [p.read_text() for p in tmp_path.glob("play.json.damaged-*")] == [damage]

    def test_a_file_from_a_newer_version_still_opens(self, tmp_path):
        mine = self.rating(tmp_path)
        self.play(mine, "wren", "win")
        data = json.loads((tmp_path / "play.json").read_text())
        data["games"][0]["something_new"] = 1
        (tmp_path / "play.json").write_text(json.dumps(data))
        assert self.rating(tmp_path).games == mine.games

    def test_starting_level_only_before_the_first_rated_game(self, tmp_path):
        mine = self.rating(tmp_path)
        self.play(mine, "wren", "win", "coached")
        assert mine.start_at(1100) and mine.rating == 1100
        assert PlayRating(tmp_path / "play.json").rating == 1100
        self.play(mine, "ember", "win")
        rating = mine.rating
        assert not mine.start_at(500) and mine.rating == rating

    def test_suggests_an_even_match(self, tmp_path):
        mine = self.rating(tmp_path)
        mine.start_at(1010)
        assert mine.suggest().bot.id == "cobbler"
        assert 0.4 <= mine.suggest().chance <= 0.6

    def test_steps_up_after_a_win_and_down_after_two_losses(self, tmp_path):
        mine = self.rating(tmp_path)
        mine._rating = 1000.0
        even = mine.suggest().bot.rating
        mine.games = [past("cobbler", "win")]
        mine._rating = 1030.0
        assert mine.suggest().bot.rating > even
        mine.games = [past("cobbler", "loss"), past("ember", "loss")]
        mine._rating = 970.0
        assert mine.suggest().bot.rating < even

    def test_doesnt_suggest_the_same_bot_for_ever(self, tmp_path):
        mine = self.rating(tmp_path)
        mine.start_at(930)
        mine.games = [past("wren", "draw", rated=False)] * 2
        assert mine.suggest().bot.id != "wren"


@pytest.fixture(scope="module")
def loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="module")
def stockfish(loop):
    engines = EngineService(Settings.from_env())
    loop.run_until_complete(engines.start_player(threads=1, hash_mb=16))
    yield engines
    loop.run_until_complete(engines.stop())


class TestWithStockfish:
    def test_look_covers_the_moves_asked_for_best_first(self, stockfish, loop):
        lines = loop.run_until_complete(stockfish.look(FREE_QUEEN, 6))
        assert {line.move for line in lines} == set(FREE_QUEEN.legal_moves)
        assert FREE_QUEEN.san(lines[0].move) == "Nxd5"
        assert [line.score for line in lines] == sorted((line.score for line in lines), reverse=True)
        some = [FREE_QUEEN.parse_san(san) for san in ("d4", "Be2")]
        assert {line.move for line in loop.run_until_complete(stockfish.look(FREE_QUEEN, 6, some))} == set(some)

    def test_carries_on_if_stockfish_dies(self, stockfish, loop):
        async def kill_and_ask():
            stockfish._player.transport.get_extra_info("subprocess").kill()
            await stockfish._player.returncode
            return await stockfish.look(FREE_QUEEN, 4)
        assert FREE_QUEEN.san(loop.run_until_complete(kill_and_ask())[0].move) == "Nxd5"

    def test_every_bot_can_play(self, stockfish, loop):
        board = after("e4 e5 Nf3 Nc6 Bc4 Bc5 b4 Bxb4 c3 Ba5 d4 exd4 O-O d3")
        for bot in BOTS[:-2]:
            assert loop.run_until_complete(choose_move(stockfish, board, bot, random.Random(5))) in board.legal_moves

    def test_a_strong_bot_beats_a_weak_one(self, stockfish, loop):
        async def game():
            board, rng = chess.Board(), random.Random(11)
            while not board.is_game_over(claim_draw=True) and board.ply() < 90:
                bot = MARLOW if board.turn == chess.WHITE else PEBBLE
                board.push(await choose_move(stockfish, board, bot, rng))
            return board
        board = loop.run_until_complete(game())
        assert board.is_checkmate() and board.turn == chess.BLACK or bots.material_balance(board, chess.WHITE) >= 5

    def test_no_opening_leaves_a_bot_badly_off(self, stockfish, loop):
        for key, (_, sans) in OPENINGS.items():
            board = after(sans)
            # Given all the time it needs: with the usual cap, a busy machine stops it short and the score wobbles.
            best = loop.run_until_complete(stockfish.look(board, 6, time=20))[0]
            white = chess.engine.PovScore(best.score, board.turn).white().score(mate_score=10000)
            if any(key in bot.white for bot in BOTS):
                assert white >= -120, key
            if any(key in bot.black for bot in BOTS):
                assert white <= 160, key
