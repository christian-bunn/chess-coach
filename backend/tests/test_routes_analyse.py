"""The games and analysis endpoints, with the student's files in a temporary folder and nothing going online."""

import asyncio
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import imports
from app.background import Analyser, GameLibrary
from app.config import find_stockfish
from app.main import app
from app.puzzles import PuzzleStore
from app.routes import analyse, games
from app.today import Weakness
from tests.test_background import CountingEngine

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

FIXTURES = Path(__file__).parent / "fixtures"
PGN = '[White "Me"]\n[Black "Rival"]\n[UTCDate "2026.11.02"]\n[Result "0-1"]\n\n1. e4 d5 2. Qg4 Bxg4 3. d4 dxe4 0-1\n'


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def fresh(client, tmp_path):
    """An empty library, with a stand-in for Stockfish that never waits for the app's own engine."""
    state = client.app.state
    before = {name: getattr(state, name) for name in ("library", "analyser", "puzzles")}
    state.library, state.puzzles = GameLibrary(tmp_path / "games"), PuzzleStore(tmp_path / "puzzles.json")

    async def start():
        return CountingEngine()

    state.analyser = Analyser(state.library, start, puzzles=lambda: state.puzzles)
    yield
    client.portal.call(state.analyser.close)
    for name, value in before.items():
        setattr(state, name, value)


def wait_until_done(client):
    for _ in range(500):
        if client.get("/api/analyse/queue").json()["state"] == "idle":
            return
        time.sleep(0.01)
    raise AssertionError("The analysis never finished")


def bring_in(client, **body):
    return client.post("/api/games/import-pgn", json={"text": PGN, "color": "white", **body})


def test_paste_analyse_and_open(client):
    found = bring_in(client).json()
    assert found == {"added": 1, "duplicates": 0, "unclear": [], "text": "1 new game."}
    wait_until_done(client)
    [listed] = client.get("/api/games").json()
    assert listed["status"] == "done" and listed["opponent"] == "Rival" and listed["moves"] == 6
    game = client.get(f"/api/games/{listed['id']}").json()
    assert len(game["snapshot"]["plies"]) == 6 and game["uci"][:2] == ["e2e4", "d7d5"]
    assert game["report"]["mistakes"][0]["move"] == "2.Qg4" and game["report"]["focus"]["id"] == "hanging"
    # The report can be had for a review the page is holding, too.
    report = client.post("/api/analyse/report", json={"snapshot": game["snapshot"]}).json()
    assert report["mistakes"] == game["report"]["mistakes"] and report["outcome"] == "loss"
    assert len(client.app.state.puzzles.all()) == 1  # and its blunder is a puzzle now
    assert bring_in(client).json()["duplicates"] == 1
    assert client.delete(f"/api/games/{listed['id']}").json() == {"removed": True}
    assert client.get(f"/api/games/{listed['id']}").status_code == 404


def test_whose_game(client):
    asked = bring_in(client, color=None).json()
    assert asked["added"] == 0 and asked["unclear"] == [
        {"white": "Me", "black": "Rival", "played_at": asked["unclear"][0]["played_at"]}
    ]
    assert bring_in(client, color=None, me="rival").json()["added"] == 1
    assert client.get("/api/games").json()[0]["color"] == "black"


def test_from_a_site(client, monkeypatch):
    def fetch(url, accept):
        assert url.startswith("https://lichess.org/api/games/user/pat_learner?max=30&perfType=blitz&")
        return (FIXTURES / "lichess.ndjson").read_bytes()

    monkeypatch.setitem(games.SITES, "lichess", lambda *args: imports.import_lichess(*args, fetch=fetch))
    body = {"site": "lichess", "username": " pat_learner ", "limit": 30, "speeds": ["blitz"]}
    assert client.post("/api/games/import", json=body).json()["added"] == 2
    queue = client.get("/api/analyse/queue").json()
    assert queue["accounts"] == {"lichess": "pat_learner"}  # for next time
    wait_until_done(client)
    assert client.post("/api/games/import", json=body).json()["duplicates"] == 2


@pytest.mark.parametrize("body, status", [
    ({"site": "lichess", "username": "../../etc"}, 400), ({"site": "elsewhere.com", "username": "pat"}, 422),
    ({"site": "lichess", "username": "pat", "limit": 100000}, 422), ({"site": "lichess", "username": "x" * 99}, 422),
])
def test_bad_requests(client, body, status):
    answer = client.post("/api/games/import", json=body)
    assert answer.status_code == status
    if status == 400:
        assert "username" in answer.json()["detail"]


def test_not_a_pgn(client):
    answer = client.post("/api/games/import-pgn", json={"text": "hello"})
    assert answer.status_code == 400 and "PGN" in answer.json()["detail"]


def test_the_queue(client):
    client.post("/api/analyse/queue", json={"paused": True, "puzzles": False})
    bring_in(client)
    queue = client.get("/api/analyse/queue").json()
    assert queue["state"] == "paused" and queue["waiting"] == 1 and queue["puzzles"] is False
    gid = client.get("/api/games").json()[0]["id"]
    assert client.get(f"/api/games/{gid}").json()["snapshot"] is None
    assert client.post("/api/analyse/queue", json={"stop": True}).json()["stopped"] == 1
    assert client.post("/api/analyse/queue", json={"again": True}).json()["waiting"] == 1
    assert client.post("/api/analyse/queue", json={"first": "nope"}).status_code == 404
    client.post("/api/analyse/queue", json={"first": gid, "paused": False})
    wait_until_done(client)
    assert client.get("/api/games").json()[0]["status"] == "done" and client.app.state.puzzles.all() == []


def test_a_games_review_and_its_report(client):
    bring_in(client)
    wait_until_done(client)
    snapshot = client.get(f"/api/games/{client.get('/api/games').json()[0]['id']}").json()["snapshot"]
    gid = client.app.state.library.add_played(snapshot, opponent="Biscuit", opponent_rating=None, mode="graded")
    saved = client.get(f"/api/games/{gid}").json()
    assert saved["source"] == "app" and saved["snapshot"] == snapshot and saved["status"] == "done"
    bad = {**snapshot, "plies": [{"uci": "e2e5"}]}
    assert client.post("/api/analyse/report", json={"snapshot": bad}).status_code == 400
    broken = {**snapshot, "plies": [{"uci": "e2e4", "grade": {"classification": "blunder", "color": "white"}}]}
    assert client.post("/api/analyse/report", json={"snapshot": broken}).status_code == 400


def test_what_the_games_say(client):
    empty = client.get("/api/analyse/overview").json()
    assert empty["games"] == 0 and empty["weaknesses"] == [] and "no reviewed games yet" in empty["note"]
    assert analyse.signals(client.app.state) == {"weaknesses": ()}
    client.post("/api/games/import-pgn", json={"text": "\n".join(PGN.replace("11.02", f"11.{n:02}") for n in range(1, 4)),
                                               "color": "white"})
    wait_until_done(client)
    said = client.get("/api/analyse/overview").json()
    assert said["games"] == 3 and not said["enough"] and said["weaknesses"][0]["id"] == "hanging"
    assert said["results"]["white"]["losses"] == 3
    [weakness] = analyse.signals(client.app.state)["weaknesses"]
    assert isinstance(weakness, Weakness) and weakness.theme == "hangingPiece" and not weakness.certain


def test_what_some_of_the_games_say(client):
    two = PGN + "\n" + PGN.replace("2026.11.02", "2026.08.01").replace("[Result", '[TimeControl "180"]\n[Result', 1)
    client.post("/api/games/import-pgn", json={"text": two, "color": "white"})
    wait_until_done(client)

    def games(**asked):
        return client.get("/api/analyse/overview", params=asked).json()["games"]

    said = client.get("/api/analyse/overview").json()
    assert said["games"] == said["all_games"] == 2 and said["choices"] == {"sources": ["pgn"], "speeds": ["blitz"]}
    assert games(source="pgn") == 2 and games(source="lichess") == 0
    assert games(speed="blitz") == 1 and games(speed="rapid") == 0
    assert games(since="2026-11-02") == 1 and games(since="2026-08-01") == 2 and games(since="2026-11-03") == 0
    assert client.get("/api/analyse/overview?source=lichess").json()["all_games"] == 2
    assert client.get("/api/analyse/overview?since=yesterday").status_code == 422


def test_reading_a_game_for_the_board(client):
    def read(text):
        answer = client.post("/api/analyse/pgn", json={"text": text})
        return answer.json() if answer.status_code == 200 else answer.json()["detail"]

    # Two comments in a row, a mark after a comment, a variation, and another game after it.
    messy = "1. e4 {one} {two} e5 {hm} $6 (1... c5 2. Nf3) 2. Nf3 *\n\n[Event \"Next\"]\n\n1. d4 *\n"
    assert read(messy) == {
        "moves": ["e2e4", "e7e5", "g1f3"], "fen": None, "tree": "e2e4,e7e5(c7c5,g1f3),g1f3", "cut": 0,
    }
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 5"
    assert read(f'[SetUp "1"]\n[FEN "{fen}"]\n\n5. e4 *') == {
        "moves": ["e2e4"], "fen": fen, "tree": "e2e4", "cut": 0,
    }
    assert "no moves" in read("") and "moves" in read("hello there")
    assert read("1. e4 e5 2. Ke3 Nf6 *") .startswith("White's move 2 in that game can't be played.")
    assert "isn't standard chess" in read('[Variant "Atomic"]\n\n1. e4 e5 *')
    assert "where that game starts" in read('[SetUp "1"]\n[FEN "nonsense"]\n\n1. e4 *')


def test_reading_a_game_with_variations(client):
    def read(text):
        answer = client.post("/api/analyse/pgn", json={"text": text})
        return (answer.json()["tree"], answer.json()["cut"]) if answer.status_code == 200 else answer.json()["detail"]

    # One inside another, two at the same move, and the game carrying on after them.
    nested = "1. e4 e5 (1... c5 2. Nf3 $1 (2. c3 {a (quiet) one} d5) 2... d6) (1... e6) 2. Nf3 Nc6 *"
    assert read(nested) == ("e2e4,e7e5(c7c5,g1f3(c2c3,d7d5),d7d6)(e7e6),g1f3,b8c6", 0)
    # A variation that starts with the game's own move is the same line until it leaves it.
    assert read("1. e4 (1. e4 c5) 1... e5 2. Nf3 *") == ("e2e4,e7e5(c7c5),g1f3", 0)
    # A move that can't be played spoils its own variation only. A result at the end of one spoils nothing.
    assert read("1. e4 e5 (1... c5 2. Ke4 d6) (1... e6 2. d4 1-0) 2. Nf3 *") == ("e2e4,e7e5(c7c5)(e7e6,d2d4),g1f3", 1)
    assert read("1. e4 e5 (1... c5) 2. Ke3 (2. Nf3) *").startswith("White's move 2 in that game can't be played.")
    # A turn nobody took.
    assert read("1. e4 e5 (1... c5 2. -- d5) 2. Nf3 *") == ("e2e4,e7e5(c7c5),g1f3", 1)
    assert "skips a turn" in read("1. e4 -- 2. d4 *")
    # Nested deeper than anyone would, each line leaving the last one a move later.
    deep = "Nf3 (Nc3 Nf6 (Nc6 Nf3 (Nb1 Nf6 (Nb8 " * 300 + "Nf3" + ")" * 1200 + " *"
    tree, cut = read(deep)
    assert cut == 0 and tree.count("(") == 1200 and tree.startswith("g1f3(b1c3,g8f6(b8c6,g1f3(c3b1")


def test_old_saved_games_are_there(client, tmp_path):
    bring_in(client)
    wait_until_done(client)
    snapshot = client.get(f"/api/games/{client.get('/api/games').json()[0]['id']}").json()["snapshot"]
    old = {"id": "0123456789ab", "saved": "2026-10-24T09:00:00+00:00", "color": "white", "opponent": "Casual (~1400)",
           "result": "Checkmate. You win!", "assistance": "graded",
           "snapshot": {**snapshot, "result": "Checkmate. You win!"}}
    folder = tmp_path / "progress"
    folder.mkdir()
    (folder / "games.json").write_text(json.dumps({"games": [old]}))

    class Settings:
        progress_dir = folder

    class State:
        pass

    state = State()
    games.setup(state, Settings)
    assert [(g["opponent"], g["outcome"]) for g in state.library.list()] == [("Casual", "win")]


def test_the_queue_carries_on_when_the_server_starts(monkeypatch, tmp_path):
    waiting = GameLibrary(tmp_path / "games")
    waiting.add(imports.import_pgn(PGN, color="white").games)

    async def start(path, hash_mb=64):
        return CountingEngine()

    monkeypatch.setenv("COACH_PROGRESS_DIR", str(tmp_path))
    monkeypatch.setattr("app.routes.analyse.LowPriorityStockfish.start", start)
    monkeypatch.setattr(Analyser, "QUIET", 0.0)  # the engine has only just been started
    before = dict(app.state._state)
    try:
        with TestClient(app) as started:
            library = started.app.state.library
            for _ in range(500):  # without asking it for anything
                if library.with_status("done"):
                    break
                time.sleep(0.01)
            assert library.with_status("done")
    finally:
        app.state._state.update(before)


class TestWhyNot:
    ITALIAN = ["e2e4", "e7e5", "g1f3", "b8c6"]

    def test_the_answer_comes_with_its_lines_and_is_kept(self, client):
        body = {"moves": self.ITALIAN, "move": "f3e5"}
        answer = client.post("/api/analyse/why-not", json=body).json()
        assert answer["verdict"] == "clear" and answer["title"] == "3.Nxe5 is clearly worse"
        assert answer["points"][0]["text"] == "3.Nxe5 takes a pawn, but 3...Nxe5 takes the knight."
        assert answer["points"][0]["at"] == 2 and answer["line"][1] == {"uci": "c6e5", "san": "3...Nxe5"}
        assert answer["better"]
        kept = client.app.state.why_nots
        assert len([key for key in kept if key.endswith("|f3e5")]) == 1
        assert client.post("/api/analyse/why-not", json=body).json() == answer
        assert not client.app.state.why_nots_wanted

    def test_a_move_that_cannot_be_played(self, client):
        assert client.post("/api/analyse/why-not", json={"moves": self.ITALIAN, "move": "f3f6"}).status_code == 400
        assert client.post("/api/analyse/why-not", json={"moves": ["e2e5"], "move": "e7e5"}).status_code == 400
        over = client.post("/api/analyse/why-not", json={"fen": "8/8/4k3/8/8/4K3/8/8 w - - 0 1", "move": "e3e4"})
        assert over.status_code == 409 and "The game is over" in over.json()["detail"]

    def test_it_stops_when_the_page_moves_on(self, client, monkeypatch):
        stopped = []

        async def slow(*_):
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                stopped.append(True)
                raise

        monkeypatch.setattr(analyse, "why_not", slow)
        messages = [{"type": "http.request", "body": json.dumps({"move": "a2a4"}).encode(), "more_body": False}]

        async def receive():
            if messages:
                return messages.pop(0)
            await asyncio.sleep(0.1)  # long enough for the work to have begun
            return {"type": "http.disconnect"}

        async def send(_):
            pass

        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": "/api/analyse/why-not", "raw_path": b"/api/analyse/why-not", "query_string": b"",
            "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
            "client": ("testclient", 1), "server": ("testserver", 80),
        }
        began = time.monotonic()
        client.portal.call(app, scope, receive, send)
        assert time.monotonic() - began < 5 and stopped == [True]
        assert not client.app.state.why_nots_wanted and not any(key.endswith("|a2a4") for key in client.app.state.why_nots)
