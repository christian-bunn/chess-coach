"""Bringing in games: what's read from each site and from a PGN, and not trusting any of it. No test goes online:
the fixtures are handmade in the sites' own formats, with made-up players."""

import json
from pathlib import Path

import chess
import pytest

from app import imports
from app.imports import HttpProblem, ImportProblem, import_chesscom, import_lichess, import_pgn

FIXTURES = Path(__file__).parent / "fixtures"
PGN = (FIXTURES / "games.pgn").read_text()


class Site:
    """Stands in for the internet, and remembers what was asked for."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, url, accept):
        self.asked.append(url)
        answer = next((a for end, a in self.answers.items() if end in url), HttpProblem(404))
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()


def chesscom():
    return Site({
        "/games/archives": {"archives": [f"https://api.chess.com/pub/player/pat_learner/games/2026/{m}" for m in ("10", "11")]},
        "/games/2026/11": (FIXTURES / "chesscom_2026_11.json").read_bytes(),
        "/games/2026/10": (FIXTURES / "chesscom_2026_10.json").read_bytes(),
    })


def lichess():
    return Site({"lichess.org": (FIXTURES / "lichess.ndjson").read_bytes()})


class TestChessCom:
    def test_games_come_from_the_students_side_newest_first(self):
        site = chesscom()
        found = import_chesscom("Pat_Learner", fetch=site)
        assert [(g.opponent, g.color, g.outcome, g.ended) for g in found.games] == [
            ("sam-knight", "black", "loss", "time"),
            ("rook_robin", "white", "win", "checkmate"),
            ("slow.and.steady", "white", "draw", "agreement"),
        ]
        assert found.skipped == {"variant": 1, "unreadable": 1}  # Chess960, and one without its moves
        assert {g.player.lower() for g in found.games} == {"pat_learner"}  # the name on the student's side is kept
        latest, mate, daily = found.games
        assert latest.result == "You ran out of time. Your opponent wins." and latest.speed == "blitz"
        assert (latest.rating, latest.opponent_rating, latest.time_control) == (948, 905, "180+2")
        assert latest.clocks[:4] == [181, 180, 180.5, 178]
        assert mate.url == "https://www.chess.com/game/live/101" and mate.played_at == "2026-11-02T09:30:00+00:00"
        assert mate.moves[-1] == "h5f7" and mate.opening == "King's Pawn Game: Wayward Queen Attack" and mate.eco == "C20"
        # A clock that counts days says nothing about hurrying.
        assert daily.speed == "daily" and daily.clocks is None and daily.time_control is None

    def test_it_asks_only_for_what_it_needs(self):
        site = chesscom()
        found = import_chesscom("Pat_Learner", limit=2, fetch=site)
        assert len(found.games) == 2
        assert site.asked == [
            "https://api.chess.com/pub/player/pat_learner/games/archives",
            "https://api.chess.com/pub/player/pat_learner/games/2026/11",
        ]

    def test_time_controls_and_duplicates(self):
        first = import_chesscom("pat_learner", speeds=["rapid"], fetch=chesscom())
        assert [g.opponent for g in first.games] == ["rook_robin"]
        again = import_chesscom("pat_learner", known={g.id for g in first.games}, fetch=chesscom())
        assert again.duplicates == 1 and len(again.games) == 2
        assert "2 new games." in again.text() and "1 game you already had." in again.text()

    def test_the_list_of_months_cant_send_us_elsewhere(self):
        site = Site({"/games/archives": {"archives": ["https://evil.example/pub/2026/11", "../../2026/11", 7, "nonsense"]},
                     "/games/2026/11": {"games": []}})
        with pytest.raises(ImportProblem):
            import_chesscom("pat", fetch=site)
        assert all(url.startswith("https://api.chess.com/pub/player/pat/games/") for url in site.asked)


class TestLichess:
    def test_games(self):
        site = lichess()
        found = import_lichess("pat_learner", limit=20, speeds=["blitz", "rapid"], fetch=site)
        assert [(g.opponent, g.color, g.outcome, g.ended, g.url) for g in found.games] == [
            ("rook_robin", "black", "win", "resignation", "https://lichess.org/AbCd1234"),
            ("sam-knight", "white", "loss", "time", "https://lichess.org/EfGh5678"),
        ]
        assert found.skipped == {"variant": 1, "unfinished": 1}
        assert len(site.asked) == 1 and "max=20&perfType=blitz,rapid&" in site.asked[0]

    def test_the_same_game_pasted_is_a_duplicate(self):
        found = import_lichess("pat_learner", fetch=lichess())
        pgns = "\n".join(json.loads(line)["pgn"] for line in (FIXTURES / "lichess.ndjson").read_text().splitlines()[:2])
        assert import_pgn(pgns, me=["PAT_LEARNER"], known={g.id for g in found.games}).duplicates == 2


# Black to move at move 14, and White gives the queen away at move 17.
SET_UP = "r4rk1/ppp2ppp/2n2n2/3q4/3P4/2N2N2/PP3PPP/R2Q1RK1 b - - 0 14"
FROM_SET_UP = "14... Qd6 15. Qb3 b6 16. Qb5 a6 17. Qh5 Nxh5 18. Ne5 Nxe5 0-1"


def from_position(fen=SET_UP, moves=FROM_SET_UP, more='[SetUp "1"]'):
    return f'[White "Me"]\n[Black "Rival"]\n[UTCDate "2026.11.05"]\n[Result "0-1"]\n{more}\n[FEN "{fen}"]\n\n{moves}\n'


class TestFromASetPosition:
    @pytest.mark.parametrize("more", [
        '[SetUp "1"]', '[Variant "Standard"]', '[Variant "Chess"]', '[Variant "From Position"]\n[SetUp "1"]', '[Round "1"]',
    ])
    def test_it_is_played_from_there(self, more):
        [game] = import_pgn(from_position(more=more), me=["me"]).games
        assert game.fen == SET_UP and game.moves[:3] == ["d5d6", "d1b3", "b7b6"] and len(game.moves) == 9
        assert game.outcome == "loss" and game.opening is None and game.eco is None

    def test_an_opening_isnt_named(self):
        fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
        [game] = import_pgn(from_position(fen, "1... c5 2. Nf3 d6 3. d4 0-1"), me=["me"]).games
        assert game.fen == fen and game.opening is None

    @pytest.mark.parametrize("variant", ["Chess960", "Fischerandom", "Atomic", "Three-check"])
    def test_other_kinds_of_chess_are_still_left_out(self, variant):
        found = import_pgn(from_position(more=f'[Variant "{variant}"]'), me=["me"])
        assert found.games == [] and found.skipped == {"variant": 1}

    @pytest.mark.parametrize("fen", [
        "8/8/8/8/8/8/8/8 w - - 0 1", "nonsense", "4k3/8/8/8/8/8/8/4K2R w KQkq - 0 1", "4k3/4R3/8/8/8/8/8/4K3 w - - 0 1",
    ])
    def test_an_impossible_position(self, fen):
        found = import_pgn(from_position(fen, "1. Rh2 Kd7 2. Rh3 Kd6 0-1"), me=["me"])
        assert found.games == []
        assert found.text() == "No new games. Left out: 1 from a position that can't come up in a game."

    def test_the_moves_must_fit_the_position(self):
        found = import_pgn(from_position(moves="1. e4 e5 2. Nf3 Nc6 0-1") + "\n" + from_position(), me=["me"])
        assert len(found.games) == 1 and found.skipped == {"unreadable": 1}

    def test_the_same_moves_from_elsewhere_are_another_game(self):
        [one] = import_pgn(from_position(), me=["me"]).games
        elsewhere = from_position(SET_UP.replace("/PP3PPP/", "/P4PPP/"), FROM_SET_UP)
        assert import_pgn(elsewhere, me=["me"], known={one.id}).duplicates == 0
        assert import_pgn(from_position(more='[Variant "From Position"]'), me=["me"], known={one.id}).duplicates == 1

    def test_the_normal_start_written_out_is_an_ordinary_game(self):
        moves = "1. e4 c5 2. Nf3 d6 0-1"
        [game] = import_pgn(from_position(chess.STARTING_FEN, moves), me=["me"]).games
        [plain] = import_pgn(from_position(moves=moves).replace(f'[FEN "{SET_UP}"]\n', ""), me=["me"]).games
        assert game.fen is None and game.id == plain.id and game.opening.startswith("Sicilian")

    def test_a_long_position_is_kept_whole(self):
        fen = "r1b1k1r1/1p1p1p1p/p1n1p1p1/bn1P1q2/P1p1P1P1/1N1Q1N1B/1P1P1P1P/R1B1K1R1 w Qq - 10 100"
        assert len(fen) > imports.MAX_TEXT
        [game] = import_pgn(from_position(fen, "100. Kf1 Kf8 101. Ke1 Ke8 0-1"), me=["me"]).games
        assert game.fen == fen

    def test_a_quick_mate_is_a_whole_game(self):
        fen = "6k1/5ppp/8/8/8/8/5PPP/R5K1 b - - 0 23"
        assert import_pgn(from_position(fen, "23... Kh8 24. Ra8# 1-0"), me=["me"]).games[0].ended == "checkmate"
        found = import_pgn(from_position(fen, "23... h5 24. Ra7 0-1") + "\n" + from_position(), me=["me"])
        assert found.skipped == {"short": 1}

    def test_from_the_sites(self):
        pgn = from_position(more='[Variant "From Position"]\n[TimeControl "600"]').replace("Qd6 ", "Qd6 {[%clk 0:09:50]} ")
        lines = [{"variant": v, "status": "resign", "speed": "rapid", "pgn": pgn} for v in ("fromPosition", "chess960")]
        found = import_lichess("Me_", fetch=Site({"lichess.org": "\n".join(json.dumps(
            {**line, "pgn": pgn.replace('"Me"', '"Me_"')}) for line in lines).encode()}))
        assert [g.fen for g in found.games] == [SET_UP] and found.skipped == {"variant": 1}
        assert found.games[0].clocks[:2] == [590, None]
        found = import_chesscom("Me_", fetch=Site({
            "/archives": {"archives": ["https://api.chess.com/pub/player/me_/games/2026/11"]},
            "/2026/11": {"games": [{"rules": "chess", "time_class": "rapid", "pgn": from_position().replace('"Me"', '"Me_"')}]},
        }))
        assert [g.fen for g in found.games] == [SET_UP]


class TestPgn:
    def test_many_games(self):
        found = import_pgn(PGN)  # nobody said who "me" is, but one player is in all of them
        assert [(g.opponent, g.color, g.outcome) for g in found.games] == [
            ("Odd Start", "white", "win"), ("Club Friend", "black", "draw"), ("Club Friend", "white", "win"),
        ]
        assert found.skipped == {"unreadable": 1, "short": 1}
        won = found.games[2]
        assert won.fen is None and found.games[0].fen == "4k3/8/8/8/8/8/8/4K2R w - - 0 1"
        assert len(won.moves) == 7 and won.clocks is None  # only the moves played, not the notes' variations
        assert won.result == "Checkmate. You win!" and won.time_control is None

    def test_whose_game_it_was(self):
        one = PGN.split("\n\n[Event")[0]
        unclear = import_pgn(one)
        assert unclear.games == [] and vars(unclear.unclear[0])["white"] == "Pat Learner"
        assert "which side you were" in unclear.text()
        assert import_pgn(one, color="black").games[0].outcome == "loss"
        assert import_pgn(one, me=["pat learner "]).games[0].color == "white"

    def test_bare_moves(self):
        [game] = import_pgn("1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7#", color="white").games
        # The board shows who won, even with no headers.
        assert game.outcome == "win" and game.opponent == "Unknown" and game.played_at is None

    def test_the_board_beats_the_header(self):
        [game] = import_pgn('[Result "0-1"]\n\n1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 0-1', color="white").games
        assert game.outcome == "win" and game.ended == "checkmate"

    @pytest.mark.parametrize("text", ["", "  \n ", "hello there", "x" * 100, '[White "a"]\n\n', "1. e4"])
    def test_not_a_game(self, text):
        with pytest.raises(ImportProblem):
            import_pgn(text)

    def test_limits(self, monkeypatch):
        with pytest.raises(ImportProblem, match="too much"):
            import_pgn("1. e4 e5 " + " " * imports.MAX_PGN_CHARS)
        found = import_pgn(PGN, me=["Pat Learner"], limit=1)
        assert len(found.games) == 1 and "1 new game at a time" in found.note and "again" in found.note
        monkeypatch.setattr(imports, "MAX_PLIES", 6)
        assert import_pgn(PGN, me=["Pat Learner"]).skipped["unreadable"] == 2  # the 7-ply game too

    def test_sending_a_long_file_again_brings_the_rest(self):
        # The same moves on five days, with one that can't be used at the front, and one that's in there twice.
        game = '[White "Me"]\n[Black "Rival"]\n[UTCDate "2026.11.{:02d}"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n\n'
        text = '[Variant "Atomic"]\n\n1. e4 e5 1-0\n\n' + "".join(game.format(day) for day in (1, 1, 2, 3, 4, 5))
        known, brought = set(), []
        for _ in range(3):
            found = import_pgn(text, me=["me"], known=known, limit=2)
            brought.append((len(found.games), found.note is not None))
            known |= {g.id for g in found.games}
        assert brought == [(2, True), (2, True), (1, False)] and len(known) == 5

    def test_names_and_addresses_are_only_text(self):
        hostile = (
            '[White "../../etc/passwd\x07"]\n[Black "<img src=x onerror=alert(1)>' + "y" * 500 + '"]\n'
            '[Site "javascript:alert(1)"]\n[Link "https://evil.example/www.chess.com/game/live/1"]\n[UTCDate "9999.99.99"]\n'
            '[WhiteElo "99999999999999999999"]\n[TimeControl "1e9"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0'
        )
        [game] = import_pgn(hostile, color="black").games
        assert game.opponent == "../../etc/passwd" and game.url is None and game.played_at is None
        assert game.opponent_rating is None and game.time_control is None
        assert len(game.id) == 12 and set(game.id) <= set("0123456789abcdef")  # what its file is called
        assert len(import_pgn(hostile, color="white").games[0].opponent) == imports.MAX_TEXT

    def test_a_player_called_resign_can_win_on_time(self):
        pgn = '[White "resign50"]\n[Black "b"]\n[Result "1-0"]\n[Termination "resign50 won on time"]\n\n1. e4 e5 2. Nf3 Nc6 1-0'
        assert import_pgn(pgn, color="white").games[0].ended == "time"

    def test_every_move_kept_is_legal(self):
        for game in import_pgn(PGN).games:
            board = chess.Board(game.fen or chess.STARTING_FEN)
            for uci in game.moves:
                board.push(board.parse_uci(uci))


class TestProblems:
    @pytest.mark.parametrize("name", ["", "a", "../x", "a/b", "a b", "a?b=c", "x" * 31, "nom\n", "é" * 5, "a.b"])
    def test_only_safe_usernames(self, name):
        site = Site({})
        if name == "nom\n":
            name = "nom\nnom"
        for bring in (import_chesscom, import_lichess):
            with pytest.raises(ImportProblem, match="username"):
                bring(name, fetch=site)
        assert site.asked == []

    @pytest.mark.parametrize("answer, words", [
        (HttpProblem(404), "no player called"), (HttpProblem(403), "won't share"), (HttpProblem(410), "won't share"),
        (HttpProblem(429), "slow down"), (HttpProblem(500), "having trouble"), (HttpProblem(302), "having trouble"),
        (ImportProblem("We couldn't reach the site."), "couldn't reach"),
    ])
    def test_errors_are_in_plain_words(self, answer, words):
        for bring in (import_chesscom, import_lichess):
            with pytest.raises(ImportProblem, match=words):
                bring("pat", fetch=Site({"http": answer}))

    def test_nothing_there(self):
        with pytest.raises(ImportProblem, match="hasn't played"):
            import_chesscom("pat", fetch=Site({"archives": {"archives": []}}))
        with pytest.raises(ImportProblem, match="no games like that"):
            import_lichess("pat", fetch=Site({"lichess": b""}))

    @pytest.mark.parametrize("body", [b"<html>", b"[]", b'{"archives": 5}'[:8], b"[" * 100_000])
    def test_nonsense_from_the_site(self, body):
        with pytest.raises(ImportProblem):
            import_chesscom("pat", fetch=Site({"archives": body}))
        assert import_lichess("pat", fetch=Site({"lichess": body})).skipped["unreadable"] == 1

    def test_no_connection(self, monkeypatch):
        def refuse(*args, **kwargs):
            raise OSError("no route to host")
        monkeypatch.setattr("socket.create_connection", refuse)
        with pytest.raises(ImportProblem, match="internet connection"):
            import_lichess("pat")
