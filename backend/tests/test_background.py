"""The library of games, and analysing them in the background (with a stand-in for Stockfish, except once)."""

import asyncio
import json
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from pathlib import Path

import chess
import chess.engine
import pytest

from app.background import (
    PUZZLES_PER_GAME, SUMMARY_FIELDS, Analyser, Depth, GameLibrary, LowPriorityStockfish, catch_up, clearest_mistakes,
    looked_back_on, review, save_puzzles,
)
from app.config import find_stockfish
from app.engine import Analysis, Line
from app.grading import MoveGrade, material_balance
from app.imports import import_pgn
from app.openings import OwnGames
from app.puzzles import PuzzleStore

HANGS_QUEEN = "1. e4 d5 2. Qg4 Bxg4 3. d4 dxe4"
SCHOLARS = "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7#"


def pgn(moves, n=1, result="0-1"):
    return f'[White "Me"]\n[Black "Rival {n}"]\n[UTCDate "2026.11.{n:02d}"]\n[Result "{result}"]\n\n{moves} {result}\n'


# White is a pawn short and it's Black's move, number 14. Then White gives the queen away.
SET_UP = "rnbqkbnr/pppppppp/8/8/4P3/8/1PPP1PPP/RNBQKBNR b KQkq - 0 14"


def from_set_up():
    return pgn("14... d5 15. Qg4 Bxg4 16. d4 dxe4").replace("\n\n", f'\n[SetUp "1"]\n[FEN "{SET_UP}"]\n\n')


def imported(*texts):
    return import_pgn("\n".join(texts), me=["me"]).games


class CountingEngine:
    """Only counts material, one move ahead: enough to see a queen left hanging."""

    def __init__(self, crash_at=None, stuck_at=None):
        self.looked_at, self.closed, self.on_look = [], False, None
        self.crash_at, self.stuck_at = crash_at, stuck_at

    async def analyse(self, board):
        await asyncio.sleep(0)
        if self.crash_at is not None and len(self.looked_at) == self.crash_at:
            raise chess.engine.EngineTerminatedError("gone")
        self.looked_at.append(board.fen())
        if len(self.looked_at) == self.stuck_at:
            await asyncio.Event().wait()
        if self.on_look:
            self.on_look(len(self.looked_at))
        if board.is_game_over():
            return Analysis(board.turn, chess.engine.Mate(0) if board.is_checkmate() else chess.engine.Cp(0), ())
        scored = []
        for move in board.legal_moves:
            b = board.copy(stack=False)
            b.push(move)
            score = chess.engine.MateGiven if b.is_checkmate() else chess.engine.Cp(100 * material_balance(b, board.turn))
            scored.append(Line(score, (move,)))
        scored.sort(key=lambda line: line.score, reverse=True)
        return Analysis(board.turn, scored[0].score, tuple(scored[:2]))

    async def close(self):
        self.closed = True


def analyser(library, *engines, **options):
    """An Analyser that starts each of `engines` in turn."""
    waiting = list(engines) or [CountingEngine()]

    async def start():
        return waiting.pop(0) if len(waiting) > 1 else waiting[0]

    return Analyser(library, start, **options)


async def until(condition, seconds=10):
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.001)


def run_all(library, *engines, **options):
    async def go():
        a = analyser(library, *engines, **options)
        a.wake()
        await until(lambda: not library.with_status("waiting") and a.progress()["current"] is None)
        progress = a.progress()
        await a.close()
        return progress
    return asyncio.run(go())


class TestReview:
    def test_it_is_the_snapshot_the_page_takes(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN)))
        run_all(library)
        [listed] = library.list()
        game = library.get(listed["id"])
        snapshot = game["snapshot"]
        assert set(snapshot) == {"plies", "evals", "userColor", "result"}
        assert snapshot["userColor"] == "white" and snapshot["result"] == "Your opponent won this one."
        assert len(snapshot["evals"]) == len(snapshot["plies"]) + 1 == 7
        assert all(set(e) == {"cp", "mate", "white_win"} for e in snapshot["evals"])
        for ply in snapshot["plies"]:
            assert set(ply) == {"uci", "san", "grade"} and set(ply["grade"]) == {f.name for f in fields(MoveGrade)}
        blunder = snapshot["plies"][2]["grade"]
        assert blunder["classification"] == "blunder" and "queen on g4" in blunder["message"]
        assert snapshot["plies"][0]["grade"]["classification"] == "book"  # openings.mark_book
        json.dumps(snapshot)

    def test_a_position_to_start_from(self):
        fen = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
        found = asyncio.run(review(CountingEngine(), ["a1a8"], "white", None, fen))
        assert found["fen"] == fen and found["plies"][0]["grade"]["delivers_mate"]


class TestLibrary:
    def test_the_list_is_light_and_lasts(self, tmp_path):
        library = GameLibrary(tmp_path)
        assert library.add(imported(pgn(HANGS_QUEEN, 1), pgn(SCHOLARS, 2, "1-0"))) == 2
        assert library.add(imported(pgn(HANGS_QUEEN, 1))) == 0  # the same game
        run_all(library)
        again = GameLibrary(tmp_path)
        assert again.list() == library.list() and again.reports() == library.reports()
        assert [g["opponent"] for g in again.list()] == ["Rival 2", "Rival 1"]  # the latest played first
        assert set(again.list()[0]) == {*SUMMARY_FIELDS, "moves"} and again.list()[0]["moves"] == 7
        assert again.list()[0]["accuracy"] is not None and again.list()[0]["status"] == "done"

    def test_a_list_from_before_the_players_name_was_kept_still_loads(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN, 1), pgn(SCHOLARS, 2, "1-0")))
        run_all(library)
        listed = library.list()
        assert all(g["player"] for g in listed)
        index = json.loads((tmp_path / "index.json").read_text())
        for game in index["games"]:
            del game["player"]
        (tmp_path / "index.json").write_text(json.dumps(index))
        for path in tmp_path.glob("*.json"):  # nothing is read again from the games themselves
            if path.name not in ("index.json", "reports.json"):
                path.write_text("{}")
        old = GameLibrary(tmp_path)
        assert old.list() == [{**g, "player": None} for g in listed]

    def test_the_index_and_reports_can_be_rebuilt(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN, 1), pgn(SCHOLARS, 2, "1-0")))
        run_all(library)
        listed, reports = library.list(), sorted(library.reports(), key=lambda r: r["id"])
        (tmp_path / "index.json").write_text("{half a fi")
        (tmp_path / "reports.json").unlink()
        rebuilt = GameLibrary(tmp_path)
        assert rebuilt.list() == listed
        assert sorted(rebuilt.reports(), key=lambda r: r["id"]) == reports

    def test_one_damaged_game_doesnt_lose_the_rest(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN, 1), pgn(SCHOLARS, 2)))
        (tmp_path / "index.json").unlink()
        (tmp_path / f"{library.list()[0]['id']}.json").write_text("nonsense")
        assert [g["opponent"] for g in GameLibrary(tmp_path).list()] == ["Rival 1"]

    def test_a_bad_entry_in_the_index_is_rebuilt_and_the_settings_are_kept(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN, 1), pgn(SCHOLARS, 2, "1-0")))
        run_all(library)
        library.set(paused=True)
        listed, path = library.list(), tmp_path / "index.json"
        index = json.loads(path.read_text())
        del index["games"][0]["id"], index["games"][1]["status"]
        path.write_text(json.dumps({**index, "games": [*index["games"], 7]}))
        again = GameLibrary(tmp_path)
        assert again.list() == listed and again.settings["paused"] is True

    @pytest.mark.parametrize("damaged", ["", "[]", '{"games": 5, "reports": 5, "settings": 5}', '{"games": {}, "reports": {}}'])
    def test_an_index_or_reports_that_make_no_sense_are_rebuilt(self, tmp_path, damaged):
        library = GameLibrary(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN)))
        run_all(library)
        (tmp_path / "index.json").write_text(damaged)
        (tmp_path / "reports.json").write_text(damaged)
        again = GameLibrary(tmp_path)
        assert again.list() == library.list() and again.reports() == library.reports()

    @pytest.mark.parametrize("damaged", ["{half a fi", "[]", "{}", None])
    def test_a_damaged_game_isnt_there(self, tmp_path, damaged):
        library = GameLibrary(tmp_path)
        games = imported(pgn(HANGS_QUEEN))
        library.add(games)
        gid = games[0].id
        path = tmp_path / f"{gid}.json"
        path.unlink() if damaged is None else path.write_text(damaged)
        assert library.get(gid) is None
        library.mark_puzzled(gid, [3])
        assert library.set_status([gid], "stopped") == 0 and library.list() == []
        assert library.add(games) == 1 and library.get(gid)["moves"]  # so it can be brought in again

    def test_ids_from_outside_cant_be_paths(self, tmp_path):
        library = GameLibrary(tmp_path / "games")
        (tmp_path / "secret.json").write_text("{}")
        for gid in ("../secret", "index", "", "x" * 12):
            assert library.get(gid) is None and library.report(gid) is None and not library.remove(gid)
        assert (tmp_path / "secret.json").exists()

    def test_remove(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN)))
        gid = library.list()[0]["id"]
        run_all(library)
        assert library.remove(gid) and not library.remove(gid)
        assert library.list() == [] and library.reports() == [] and GameLibrary(tmp_path).list() == []


def snapshot_of(library):
    return library.get(library.list()[0]["id"])["snapshot"]


class TestPlayedGames:
    def reviewed(self, tmp_path, moves=HANGS_QUEEN):
        library = GameLibrary(tmp_path / "other")
        library.add(imported(pgn(moves)))
        run_all(library)
        return snapshot_of(library) | {"result": "You resigned. Your opponent wins this one."}

    def test_a_finished_game_has_its_review_already(self, tmp_path):
        library = GameLibrary(tmp_path / "games")
        gid = library.add_played(
            self.reviewed(tmp_path), opponent="Biscuit", opponent_rating=700, mode="graded", seconds=312.5
        )
        [game] = library.list()
        assert (game["id"], game["source"], game["status"], game["outcome"]) == (gid, "app", "done", "loss")
        assert (game["opponent"], game["opponent_rating"], game["mode"]) == ("Biscuit", 700, "graded")
        assert game["opening"].startswith("Scandinavian") and game["accuracy"] is not None
        assert library.report(gid)["helped"] is False and len(library.reports()) == 1

    def test_a_timed_game_says_how_long_the_moves_took(self, tmp_path):
        library, snapshot = GameLibrary(tmp_path / "games"), self.reviewed(tmp_path, "1. e4 d5 2. d4 dxe4 3. Qg4 Bxg4")
        play = dict(opponent="Biscuit", opponent_rating=700, mode="graded")
        quick = [590.0 - n for n in range(len(snapshot["plies"]))]
        gid = library.add_played(snapshot, **play, time_control="600", clocks=quick)
        [game] = library.list()
        assert (game["time_control"], game["speed"]) == ("600", "rapid") and library.get(gid)["clocks"] == quick
        hung = next(m for m in library.report(gid)["mistakes"] if m["ply"] == 5)
        assert hung["seconds"] == 2.0 and "too_fast" in hung["also"]

    def test_clocks_that_dont_go_with_the_moves_are_left_out(self, tmp_path):
        library, snapshot = GameLibrary(tmp_path / "games"), self.reviewed(tmp_path)
        play = dict(opponent="Biscuit", opponent_rating=700, mode="graded")
        gid = library.add_played(snapshot, **play, time_control="180+2", clocks=[170.0])
        assert library.get(gid)["clocks"] is None and library.get(gid)["speed"] == "blitz"

    def test_the_same_game_twice_in_a_row_is_one_game(self, tmp_path):
        now = datetime(2026, 12, 1, tzinfo=UTC)
        library, snapshot = GameLibrary(tmp_path / "games", lambda: now), self.reviewed(tmp_path)
        play = dict(opponent="Biscuit", opponent_rating=700, mode="coached")
        first = library.add_played(snapshot, **play)
        assert library.add_played(snapshot, **play) == first
        now += timedelta(hours=1)
        assert library.add_played(snapshot, **play) != first
        assert all(r["helped"] for r in library.reports())

    def test_moves_that_were_never_graded_get_graded(self, tmp_path):
        library, snapshot = GameLibrary(tmp_path / "games"), self.reviewed(tmp_path)
        snapshot["plies"][3]["grade"] = None
        gid = library.add_played(snapshot, opponent="Biscuit", opponent_rating=700, mode="unassisted")
        assert library.status(gid) == "waiting" and library.get(gid)["snapshot"]
        run_all(library)
        assert library.status(gid) == "done" and all(p["grade"] for p in library.get(gid)["snapshot"]["plies"])
        assert library.get(gid)["snapshot"]["result"] == snapshot["result"]

    def test_a_set_position_isnt_the_students_doing(self, tmp_path):
        library, snapshot = GameLibrary(tmp_path / "games"), self.reviewed(tmp_path)
        for ply in snapshot["plies"][:4]:  # the queen was already lost when they took over
            ply["grade"] = None
        gid = library.add_played(snapshot, opponent="Biscuit", opponent_rating=700, mode="graded")
        assert library.status(gid) == "done" and library.report(gid)["mistakes"] == []

    def test_the_moves_it_began_with_can_be_given_their_grades(self, tmp_path):
        library, snapshot = GameLibrary(tmp_path / "games"), self.reviewed(tmp_path)
        grades = [ply["grade"] for ply in snapshot["plies"]]
        for ply in snapshot["plies"][:4]:
            ply["grade"] = None
        gid = library.add_played(snapshot, opponent="Biscuit", opponent_rating=700, mode="graded")
        before = library.report(gid)
        # Only the moves that came without a grade take one, in order from the first.
        assert library.keep_given(gid, grades) == 4
        plies = library.get(gid)["snapshot"]["plies"]
        assert [p["given"] for p in plies[:4]] == grades[:4] and all(p["grade"] is None for p in plies[:4])
        assert all("given" not in p and p["grade"] for p in plies[4:])
        # Nothing that counts the game's moves counts them: its report is what it was, after a restart too.
        assert library.report(gid) == before == GameLibrary(tmp_path / "games").report(gid)
        assert library.summary(gid)["accuracy"] == before["accuracy"]
        # Grades of other moves aren't taken, and a game that isn't here has nowhere to keep them.
        assert library.keep_given(gid, grades[1:]) == 0
        with pytest.raises(KeyError):
            library.keep_given("0" * 12, grades)

    def test_a_kept_review_is_put_into_words_for_looking_back(self, tmp_path):
        snapshot = self.reviewed(tmp_path)
        assert all(ply["grade"]["looking_back"] != ply["grade"]["message"] for ply in snapshot["plies"] if ply["grade"]["message"])
        # A game reviewed before there was such a thing: its grades have only the comments made as it was played.
        old = {**snapshot, "plies": [{**ply, "grade": {k: v for k, v in ply["grade"].items() if k != "looking_back"}} for ply in snapshot["plies"]]}
        old["plies"][0] = {**old["plies"][0], "grade": None, "given": old["plies"][0]["grade"]}  # on the board at the start
        old["plies"][1] = {**old["plies"][1], "grade": {"classification": "book"}}  # half a grade, from who knows where
        said = looked_back_on(old)
        assert [p["grade"] for p in said["plies"][2:]] == [p["grade"] for p in snapshot["plies"][2:]]
        assert said["plies"][0]["given"] == snapshot["plies"][0]["grade"] and said["plies"][0]["grade"] is None
        assert said["plies"][1] == old["plies"][1]
        # What was kept is as it was, and a game with no review yet, or moves that can't be played, comes back as it is.
        assert all("looking_back" not in (p["grade"] or {}) for p in old["plies"])
        assert looked_back_on(None) is None
        broken = {**old, "plies": [{"uci": "e2e5", "san": "", "grade": None}]}
        assert looked_back_on(broken) is broken

    def test_a_game_from_a_set_up_position(self, tmp_path):
        library, fen = GameLibrary(tmp_path / "games"), "6k1/5ppp/8/8/8/8/5PPP/R5K1 b - - 0 23"
        plies = [{"uci": uci, "san": "", "grade": None} for uci in ("h7h6", "a1a8")]
        snapshot = {"plies": plies, "evals": [], "userColor": "white", "result": "Checkmate. You win!", "fen": fen}
        play = dict(opponent="Biscuit", opponent_rating=700, mode="graded")
        gid = library.add_played(snapshot, **play)
        assert library.summary(gid)["set_position"] and library.summary(gid)["opening"] is None
        # The same moves from somewhere else are another game.
        assert library.add_played(snapshot | {"fen": fen.replace("5PPP", "6PP")}, **play) != gid
        run_all(library)
        kept = library.get(gid)
        assert kept["status"] == "done" and kept["snapshot"]["fen"] == fen
        # Its moves are counted from where it began, and named by the number they had.
        assert [p["grade"]["ply"] for p in kept["snapshot"]["plies"]] == [1, 2]
        assert kept["snapshot"]["plies"][0]["grade"]["color"] == "black" and library.report(gid)["set_position"]

    def test_an_imported_game_from_a_set_position(self, tmp_path):
        library = GameLibrary(tmp_path / "games")
        library.add(imported(from_set_up()))
        [listed] = library.list()
        gid = listed["id"]
        assert listed["set_position"] and listed["opening"] is None and listed["status"] == "waiting"
        waiting = library.get(gid)
        assert waiting["snapshot"]["fen"] == SET_UP and [p["san"] for p in waiting["snapshot"]["plies"]][:2] == ["d5", "Qg4"]
        # It isn't one of the games the explorer counts, before it's analysed or after.
        assert OwnGames().at(library, chess.Board(), "white")["games"] == 0
        run_all(library)
        kept, report = library.get(gid), library.report(gid)
        assert kept["status"] == "done" and kept["snapshot"]["fen"] == SET_UP and "fen" not in kept
        assert kept["snapshot"]["plies"][0]["grade"]["color"] == "black"
        assert report["set_position"] and [m["ply"] for m in report["mistakes"]] == [2]
        assert OwnGames().at(library, chess.Board(), "white")["games"] == 0
        assert GameLibrary(tmp_path / "games").list() == library.list()

    def test_a_list_from_before_set_positions_is_read_again(self, tmp_path):
        library = GameLibrary(tmp_path / "games")
        library.add_played(self.reviewed(tmp_path), opponent="Biscuit", opponent_rating=700, mode="graded")
        index = tmp_path / "games" / "index.json"
        old = json.loads(index.read_text())
        for game in old["games"]:
            del game["set_position"]
        index.write_text(json.dumps(old))
        assert [g["set_position"] for g in GameLibrary(tmp_path / "games").list()] == [False]

    def test_games_saved_the_old_way_are_taken_in_once(self, tmp_path):
        old = tmp_path / "games.json"
        saved = {"id": "0123456789ab", "saved": "2026-10-24T09:00:00+00:00", "moves": 6, "color": "white",
                 "result": "You resigned. Your opponent wins this one.", "opponent": "Casual (~1400)",
                 "assistance": "unassisted", "snapshot": self.reviewed(tmp_path)}
        old.write_text(json.dumps({"version": 1, "games": [saved, {"id": "ba9876543210"}]}))
        library = GameLibrary(tmp_path / "games")
        assert library.adopt(old) == 1
        [game] = library.list()
        assert (game["id"], game["opponent"], game["opponent_rating"]) == ("0123456789ab", "Casual", 1400)
        assert game["played_at"] == saved["saved"] and game["status"] == "done"
        assert not old.exists() and json.loads((tmp_path / "games-before-library.json").read_text())["games"][0] == saved
        assert library.adopt(old) == 0

    def test_a_damaged_old_file_is_set_aside(self, tmp_path):
        old, library = tmp_path / "games.json", GameLibrary(tmp_path / "games")
        for damaged in ("{half a fi", "[]", '{"games": 5}'):
            old.write_text(damaged)
            assert library.adopt(old) == 0 and not old.exists()
            assert damaged in [p.read_text() for p in tmp_path.glob("games.json.damaged-*")]

    def test_bad_games_in_the_old_file_are_passed_over(self, tmp_path):
        old, snapshot = tmp_path / "games.json", self.reviewed(tmp_path)
        good = {"id": "0123456789ab", "saved": "2026-10-24T09:00:00+00:00", "snapshot": snapshot}
        bad = [7, {}, {**good, "id": "../../secret"}, {**good, "id": ["a"]}, {**good, "id": "1" * 12, "saved": "one day"},
               {**good, "id": "2" * 12, "snapshot": {**snapshot, "plies": ["e2e4"]}}, {**good, "id": "3" * 12, "opponent": 9}]
        old.write_text(json.dumps({"games": [*bad, good]}))
        library = GameLibrary(tmp_path / "games")
        assert library.adopt(old) == 1
        assert [g["id"] for g in library.list()] == ["0123456789ab"] and len(library.reports()) == 1

    def test_a_damaged_game_doesnt_stop_the_next_one_being_kept(self, tmp_path):
        library, snapshot = GameLibrary(tmp_path / "games"), self.reviewed(tmp_path)
        play = dict(opponent="Biscuit", opponent_rating=700, mode="graded")
        first = library.add_played(snapshot, **play)
        (tmp_path / "games" / f"{first}.json").write_text("")
        assert library.add_played(snapshot, **play) != first


class TestQueue:
    def games(self, n=3):
        return imported(*(pgn(HANGS_QUEEN, i) for i in range(1, n + 1)))

    def test_the_latest_games_first_and_progress(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(self.games())
        engine, seen = CountingEngine(), []

        async def go():
            a = analyser(library, engine)
            engine.on_look = lambda n: seen.append(a.progress())
            a.wake()
            await until(lambda: not library.with_status("waiting"))
            await a.close()
            return a.progress()

        end = asyncio.run(go())
        assert [p["current"]["opponent"] for p in seen[::7]] == ["Rival 3", "Rival 2", "Rival 1"]
        assert seen[0]["state"] == "working" and seen[0]["waiting"] == 3 and seen[-1]["finished"] == 2
        assert seen[6]["current"] == {"id": seen[6]["current"]["id"], "opponent": "Rival 3", "move": 3, "of": 3}
        assert end["state"] == "idle" and end["finished"] == 3 and end["current"] is None and engine.closed

    def test_pause_lasts_over_a_restart(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(self.games(2))
        engine = CountingEngine()

        async def pause():
            a = analyser(library, engine)
            engine.on_look = lambda n: n == 4 and a.pause()
            a.wake()
            await until(lambda: a.progress()["state"] == "paused")
            await asyncio.sleep(0.05)
            assert len(engine.looked_at) == 4  # nothing new is started
            await a.close()

        async def carry_on():
            again = GameLibrary(tmp_path)
            b = analyser(again, CountingEngine())
            b.wake()
            await asyncio.sleep(0.02)
            assert b.progress()["state"] == "paused" and len(again.with_status("waiting")) == 2
            b.pause(False)
            await until(lambda: not again.with_status("waiting"))
            await b.close()
            return again

        asyncio.run(pause())
        assert len(asyncio.run(carry_on()).reports()) == 2

    def test_it_stands_aside_while_the_app_is_using_its_engine(self, tmp_path, monkeypatch):
        library = GameLibrary(tmp_path)
        library.add(self.games(1))
        engine, now, used = CountingEngine(), 1000.0, 995.0

        async def go():
            nonlocal now
            a = analyser(library, engine, last_used=lambda: used, now=lambda: now)
            monkeypatch.setattr(a, "QUIET", 10.0)
            a.wake()
            await asyncio.sleep(0.02)
            assert a.progress()["state"] == "aside" and engine.looked_at == []
            now = 1005.0
            a.wake()
            await until(lambda: library.with_status("done"))
            await a.close()

        asyncio.run(go())

    def test_cancel_and_queue_again(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(self.games())
        engine = CountingEngine()

        async def go():
            a = analyser(library, engine)
            engine.on_look = lambda n: n == 9 and a.cancel()
            a.wake()
            await until(lambda: a.progress()["state"] == "idle")
            assert len(library.with_status("done")) == 1 and a.progress()["stopped"] == 2
            assert all(g["accuracy"] is None for g in library.list() if g["status"] == "stopped")
            assert a.queue(library.with_status("stopped")) == 2
            await until(lambda: len(library.with_status("done")) == 3)
            await a.close()

        asyncio.run(go())

    def test_a_game_being_looked_at_goes_first(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(self.games())
        engine, finished = CountingEngine(), []
        oldest = library.list()[-1]["id"]

        async def go():
            a = analyser(library, engine)
            engine.on_look = lambda n: n == 3 and a.first(oldest)
            a.wake()
            while len(finished) < 3:
                await asyncio.sleep(0)
                finished.extend(g for g in library.with_status("done") if g not in finished)
            await a.close()

        asyncio.run(go())
        assert finished[0] == oldest

    def test_a_crash_gets_a_second_try_then_the_next_game(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(self.games(2))
        first, second, third = CountingEngine(crash_at=2), CountingEngine(crash_at=2), CountingEngine()
        progress = run_all(library, first, second, third)
        assert first.closed and second.closed
        assert [g["status"] for g in library.list()] == ["failed", "done"]
        assert progress["stopped"] == 1

    @pytest.mark.parametrize("damaged", ["{half a fi", None])
    def test_a_damaged_game_doesnt_hold_up_the_rest(self, tmp_path, damaged):
        library = GameLibrary(tmp_path)
        library.add(self.games())
        path = tmp_path / f"{library.list()[0]['id']}.json"  # the one it starts on
        path.unlink() if damaged is None else path.write_text(damaged)
        run_all(library)
        assert [(g["opponent"], g["status"]) for g in library.list()] == [("Rival 2", "done"), ("Rival 1", "done")]

    def test_a_restart_half_way_through_a_game(self, tmp_path):
        library = GameLibrary(tmp_path)
        library.add(self.games(1))
        engine = CountingEngine(stuck_at=3)

        async def cut_off():
            a = analyser(library, engine)
            a.wake()
            await until(lambda: len(engine.looked_at) == 3)
            await a.close()

        asyncio.run(cut_off())
        again = GameLibrary(tmp_path)
        assert again.with_status("waiting")
        run_all(again)
        assert again.with_status("done")


class TestPuzzles:
    NOW = datetime(2026, 12, 1, tzinfo=UTC)

    def store(self, tmp_path):
        return PuzzleStore(tmp_path / "puzzles.json", lambda: self.NOW)

    def mistake(self, ply, cost, kind="hanging", before=60.0):
        return {"ply": ply, "cost": cost, "kind": kind, "before": before}

    def test_clear_mistakes_first_and_only_a_few(self):
        m = self.mistake
        report = {"mistakes": [
            m(5, 12), m(7, 40, "quiet"), m(9, 30), m(11, 20, "missed_tactic"), m(13, 4, "missed_mate"),
            m(15, 60, before=4.0), m(17, 25, "threat"),
        ]}
        assert [x["ply"] for x in clearest_mistakes(report, 10)] == [17, 11, 9, 13, 5]
        assert len(clearest_mistakes(report)) == PUZZLES_PER_GAME

    def test_mistakes_become_puzzles_once(self, tmp_path):
        library, store = GameLibrary(tmp_path / "games"), self.store(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN)))
        run_all(library, puzzles=lambda: store)
        [puzzle] = store.all()
        assert (puzzle.played_san, puzzle.best_san, puzzle.color) == ("Qg4", "exd5", "white")
        assert puzzle.moves == ["e2e4", "d7d5"] and puzzle.comment.startswith("Blunder!")
        store.remove(puzzle.id)  # the student threw it away: it stays away
        assert save_puzzles(library, store) == 0 and store.all() == []

    def test_a_mistake_in_a_game_from_a_set_position(self, tmp_path):
        library, store = GameLibrary(tmp_path / "games"), self.store(tmp_path)
        library.add(imported(from_set_up()))
        run_all(library, puzzles=lambda: store)
        [puzzle] = store.all()
        assert (puzzle.fen, puzzle.played_san, puzzle.color) == (SET_UP, "Qg4", "white")
        assert puzzle.moves == ["d7d5"] and "15.Qg4" in puzzle.comment

    def test_an_old_game_doesnt_restart_a_puzzle(self, tmp_path):
        library, store = GameLibrary(tmp_path / "games"), self.store(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN, 1)))
        run_all(library, puzzles=lambda: store)
        pid = store.all()[0].id
        self.NOW += timedelta(days=1)
        store.record(pid, solved=True)
        library.add(imported(pgn(HANGS_QUEEN, 2)))  # the same mistake, played before the puzzle was made
        run_all(library, puzzles=lambda: store)
        assert store.get(pid).streak == 1 and len(store.all()) == 1

    def test_not_too_many_at_once_and_they_can_be_turned_off(self, tmp_path):
        library, store = GameLibrary(tmp_path / "games"), self.store(tmp_path)
        library.add(imported(pgn(HANGS_QUEEN, 1), pgn("1. d4 e5 2. Qd3 e4 3. Qxe4+ Qe7 4. Qxe7+ Bxe7", 2),
                             pgn("1. e4 e5 2. Qg4 d5 3. a3 Bxg4", 3)))
        library.set(puzzles=False)
        run_all(library, puzzles=lambda: store)
        assert store.all() == []
        assert save_puzzles(library, store, untried=1) == 1 and len(store.all()) == 1
        assert save_puzzles(library, store, untried=1) == 0
        store.record(store.all()[0].id, solved=True)  # tried, so there's room for another
        assert save_puzzles(library, store, untried=1) == 1

    def test_games_played_here_save_their_own(self, tmp_path):
        other = GameLibrary(tmp_path / "other")
        other.add(imported(pgn(HANGS_QUEEN)))
        run_all(other)
        library = GameLibrary(tmp_path / "games")
        library.add_played(snapshot_of(other), opponent=None, opponent_rating=None, mode="graded")
        assert save_puzzles(library, self.store(tmp_path)) == 0


class TestCatchingUp:
    """Games played here from a set-up position before their mistakes were saved as they happened."""

    NOW = datetime(2026, 12, 1, tzinfo=UTC)

    def store(self, tmp_path):
        return PuzzleStore(tmp_path / "puzzles.json", lambda: self.NOW)

    def snapshot(self, tmp_path, text):
        other = GameLibrary(tmp_path / f"other-{len(list(tmp_path.iterdir()))}")
        other.add(imported(text))
        run_all(other)
        return snapshot_of(other)

    def old(self, tmp_path, *texts):
        """The library as it was left then: neither its games nor its list say whether mistakes were saved."""
        folder = tmp_path / "games"
        library = GameLibrary(folder)
        for text in texts:
            library.add_played(self.snapshot(tmp_path, text), opponent="Biscuit", opponent_rating=700, mode="graded")
        for path in folder.glob("*.json"):
            data = json.loads(path.read_text())
            for game in data["games"] if path.stem == "index" else [data]:
                game.pop("mistakes_saved", None)
            path.write_text(json.dumps(data))
        return GameLibrary(folder)

    def start(self, library, store):
        """What the server does when it starts, and then stops."""
        async def go():
            a = analyser(library, puzzles=lambda: store)
            a.wake()
            await a.close()
        asyncio.run(go())

    def test_its_mistakes_become_puzzles_when_the_app_starts_and_only_once(self, tmp_path):
        library, store = self.old(tmp_path, from_set_up()), self.store(tmp_path)
        self.start(library, store)
        [puzzle] = store.all()
        assert (puzzle.fen, puzzle.moves, puzzle.played_san, puzzle.color) == (SET_UP, ["d7d5"], "Qg4", "white")
        [listed] = library.list()
        assert listed["puzzled"] == [2] and listed["mistakes_saved"]
        store.remove(puzzle.id)  # the student threw it away: it stays away, over a restart and a lost list too
        self.start(library, store)
        (tmp_path / "games" / "index.json").unlink()
        self.start(GameLibrary(tmp_path / "games"), store)
        assert store.all() == []

    def test_other_games_are_left_alone(self, tmp_path):
        library, store = self.old(tmp_path, pgn(HANGS_QUEEN)), self.store(tmp_path)
        assert catch_up(library, store) == 0 and library.list()[0]["puzzled"] == []
        # One from a set-up position now has had its mistakes saved already, and any missing were removed.
        snapshot = self.snapshot(tmp_path, from_set_up())
        library.add_played(snapshot, opponent="Biscuit", opponent_rating=700, mode="graded")
        assert catch_up(library, store) == 0 and store.all() == []

    def test_a_puzzle_thats_there_is_left_as_it_is(self, tmp_path):
        library, store = self.old(tmp_path, from_set_up()), self.store(tmp_path)
        game = library.get(library.list()[0]["id"])
        board = chess.Board(SET_UP)
        board.push_uci("d7d5")
        # Made before the game was played, so that the same mistake in it would usually start it over.
        self.NOW = datetime.fromisoformat(game["played_at"]) - timedelta(days=9)
        pid = store.add(board.epd(), moves=["d7d5"], color="white", played="d1g4", played_san="Qg4", best="e4d5",
                        best_san="exd5", grade="blunder", comment=None, opening=None, fen=SET_UP).id
        self.NOW += timedelta(days=2)
        store.record(pid, solved=True)
        before = dict(vars(store.get(pid)))
        assert catch_up(library, store) == 0 and vars(store.get(pid)) == before
        assert library.list()[0]["mistakes_saved"]

    def test_no_more_than_there_is_room_for_and_the_rest_later(self, tmp_path):
        elsewhere = from_set_up().replace("/1PPP1PPP/", "/P1PP1PPP/")  # the same game, a different pawn missing
        library, store = self.old(tmp_path, from_set_up(), elsewhere), self.store(tmp_path)
        assert catch_up(library, store, untried=0) == 0
        assert catch_up(library, store, untried=1) == 1 and catch_up(library, store, untried=1) == 0
        store.record(store.all()[0].id, solved=True)
        assert catch_up(library, store, untried=1) == 1 and len(store.all()) == 2
        assert all(g["mistakes_saved"] for g in library.list())

    def test_not_while_puzzles_are_turned_off(self, tmp_path):
        library, store = self.old(tmp_path, from_set_up()), self.store(tmp_path)
        library.set(puzzles=False)
        self.start(library, store)
        assert store.all() == []
        library.set(puzzles=True)
        self.start(library, store)
        assert len(store.all()) == 1

    def test_one_that_was_never_analysed_gets_them_once_it_has_been(self, tmp_path):
        self.old(tmp_path, from_set_up())
        [path] = [p for p in (tmp_path / "games").glob("*.json") if p.stem not in ("index", "reports")]
        path.write_text(json.dumps({**json.loads(path.read_text()), "status": "waiting"}))
        for name in ("index", "reports"):
            (tmp_path / "games" / f"{name}.json").unlink()
        library, store = GameLibrary(tmp_path / "games"), self.store(tmp_path)
        assert catch_up(library, store) == 0 and not library.list()[0]["mistakes_saved"]
        run_all(library, puzzles=lambda: store)
        assert len(store.all()) == 1 and library.list()[0]["mistakes_saved"]

    def test_a_grade_that_makes_no_sense_doesnt_stop_the_app(self, tmp_path):
        library, store = self.old(tmp_path, from_set_up()), self.store(tmp_path)
        gid = library.list()[0]["id"]
        path = tmp_path / "games" / f"{gid}.json"
        game = json.loads(path.read_text())
        del game["snapshot"]["plies"][1]["grade"]["best_move"]
        path.write_text(json.dumps(game))
        self.start(library, store)
        assert store.all() == [] and library.list()[0]["mistakes_saved"]


def test_with_the_real_stockfish(tmp_path):
    try:
        path = find_stockfish()
    except RuntimeError:
        pytest.skip("Stockfish is not installed")
    library = GameLibrary(Path(tmp_path))
    library.add(imported(pgn("1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. d3 Nxh5", 1)))

    async def go():
        a = Analyser(library, lambda: LowPriorityStockfish.start(path, Depth(depth=8, time=0.5)))
        a.wake()
        await until(lambda: library.with_status("done"), 60)
        await a.close()

    asyncio.run(go())
    [report] = library.reports()
    assert [(m["move"], m["kind"], m["theme"]) for m in report["mistakes"]] == [("4.d3", "missed_mate", "mateIn1")]
