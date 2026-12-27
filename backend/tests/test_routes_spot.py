"""The API of Is there a tactic. A stand-in for the engine makes the rounds quick; the real one checks a few positions at
the end."""

import json
import random
import time

import chess
import chess.engine
import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.config import find_stockfish
from app.engine import Analysis, Line
from app.main import app
from app.routes import spot as routes
from app.spot import ROUND, SpotStore, Unsure, fits, nothing_there, position, sound
from app.tactics import TacticsStore, load_puzzles

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

BAD = -300  # what the move `blunder` leaves the student with


class Stand:
    """Every position is level, whatever is played, but for one move."""

    def __init__(self):
        self.blunder = None
        self.last_used = time.monotonic() + 1000  # busy, so nothing is got ready for the next round

    def _lines(self, board, moves):
        quiet = [m for m in moves if not board.is_capture(m)]
        found = [Line(chess.engine.Cp(BAD if m.uci() == self.blunder else 0), (m,)) for m in quiet or moves]
        return tuple(sorted(found, key=lambda line: line.score, reverse=True))

    async def look(self, board, depth, moves=None, time=0.0):
        return self._lines(board, list(moves or board.legal_moves))

    async def analyse(self, board):
        bad = board.move_stack and board.peek().uci() == self.blunder
        best = next(iter(board.legal_moves))
        lines = (Line(chess.engine.Cp(-BAD), (best,)),) if bad else self._lines(board, list(board.legal_moves)[:12])[:3]
        return Analysis(board.turn, lines[0].score, lines, 18)


@pytest.fixture(scope="module")
def running():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(running, tmp_path):
    state = running.app.state
    kept = state.spot, state.tactics, state.activity, state.engines
    state.tactics = TacticsStore(tmp_path / "tactics.json", load_puzzles(), rng=random.Random(1))
    state.spot = SpotStore(tmp_path / "spot.json", lambda: state.tactics, rng=random.Random(4))
    state.activity, state.engines = ActivityLog(tmp_path / "activity.jsonl"), Stand()
    yield running
    running.portal.call(routes._stop_ahead, state)
    state.spot, state.tactics, state.activity, state.engines = kept


def post(client, path, code=200, **body):
    response = client.post(f"/api/spot/round{path}", json=body)
    assert response.status_code == code, response.text
    return response.json()


def kept(client, number):
    """What the server knows about a position and the page doesn't."""
    place = client.app.state.spot.round["positions"][number - 1]
    return client.app.state.tactics.puzzles.get(place["puzzle"]), place["quiet"]


def test_nothing_gives_it_away(client):
    assert client.get("/api/spot/round").json() is None
    begun = post(client, "")
    assert set(begun["position"]) == {"number", "fen", "side", "said"} and begun["position"]["said"] is None
    assert (begun["marks"], begun["result"], begun["tally"], begun["results"]) == ([], None, None, [])
    sent = json.dumps(begun)
    assert not any(p["puzzle"] in sent for p in client.app.state.spot.round["positions"])
    board = chess.Board(begun["position"]["fen"])
    assert board.halfmove_clock == 0 and begun["position"]["side"] == ("white" if board.turn else "black")
    # Asked for again, by a reload or a second click, it's the same one.
    assert post(client, "") == begun == client.get("/api/spot/round").json()


def test_a_whole_round(client):
    engine, now = client.app.state.engines, post(client, "")
    rid, false_alarm, missed, unsound, wrong, right = now["id"], 0, 0, 0, 0, 0
    for number in range(1, ROUND + 1):
        puzzle, quiet = kept(client, number)
        assert now["position"]["number"] == number
        board = chess.Board(now["position"]["fen"])
        say = {"number": number, "seconds": 4}
        play = {"number": number, "seconds": 2}
        if quiet and not false_alarm:
            false_alarm = 1
            now = post(client, f"/{rid}/say", something=True, **say)
            found = now["result"]
            assert found["title"] == "Nothing here" and len(found["lines"]) == 3 and not found["right"]
            assert found["game"]["moves"] == list(puzzle.moves[:2]) and found["solution"] == []
            # The same answer again changes nothing.
            assert post(client, f"/{rid}/say", something=False, **say) == now
        elif quiet:
            now = post(client, f"/{rid}/say", something=False, **say)
            assert now["result"] is None and now["position"]["said"] is False
            move = next(m for m in board.legal_moves if not board.is_capture(m)).uci()
            engine.blunder = None if unsound else move
            now = post(client, f"/{rid}/play", uci=move, **play)
            found = now["result"]
            assert found["right"] == bool(unsound) and found["san"] and found["game"]["text"]
            if not unsound:
                assert len(found["played"]) == 2 and "winning chances go from 50% to 25%" in found["text"][0]
            right += bool(unsound)
            unsound, engine.blunder = 1, None
        elif not missed:
            missed = 1
            found = post(client, f"/{rid}/say", something=False, **say)
            now = found
            assert found["result"]["title"] == "There was something"
            assert found["result"]["solution"] == list(puzzle.moves[1:]) and found["result"]["text"]
        else:
            now = post(client, f"/{rid}/say", something=True, **say)
            assert now["position"]["said"] is True and now["result"] is None
            post(client, f"/{rid}/play", 400, uci="a1a1", **play)
            uci = puzzle.moves[1]
            if not wrong:
                wrong = 1
                uci = engine.blunder = next(
                    m.uci() for m in board.legal_moves if m.uci() != uci and not board.gives_check(m) and not board.is_capture(m))
                now = post(client, f"/{rid}/play", uci=uci, **play)
                assert now["result"]["title"] == "There was something, but not that" and not now["result"]["right"]
                engine.blunder = None
            else:
                now = post(client, f"/{rid}/play", uci=uci, **play)
                assert now["result"]["title"] == "You saw it" and now["result"]["right"]
                right += 1
    assert now["done"] and now["position"] is None and len(now["results"]) == ROUND
    tally = now["tally"]
    assert (tally["right"], tally["of"], tally["false_alarms"]) == (right, ROUND, 1)
    assert tally["spotted"] == tally["tactics"] - 1 and tally["found"] == tally["tactics"] - 2
    assert now["recent"] == [right] and now["marks"] == [r["right"] for r in now["results"]]
    [record] = client.app.state.activity.records()
    assert (record["kind"], record["ok"], record["detail"]) == ("spot", None, {"right": right, "of": ROUND})
    assert record["seconds"] >= 4 * ROUND
    card = client.get("/api/spot").json()
    assert card["rounds"] == 1 and card["last"]["right"] == right and card["answered"] is None
    # The results can be come back to until there's another round.
    assert client.get("/api/spot/round").json()["results"] == now["results"]
    assert post(client, "")["id"] != rid
    post(client, f"/{rid}/say", 404, number=1, something=True)
    assert client.app.state.tactics.data["seen"] == {}


def test_answers_out_of_turn(client):
    rid = post(client, "")["id"]
    post(client, f"/{rid}/say", 409, number=2, something=True)
    post(client, f"/{rid}/play", 409, number=1, uci="a2a3")
    post(client, "/nope/say", 404, number=1, something=True)
    assert client.get("/api/spot").json()["answered"] == 0


def test_an_engine_that_finds_no_quiet_positions(client, monkeypatch):
    async def something(puzzle, engines):
        return None

    monkeypatch.setattr(routes, "nothing_there", something)
    monkeypatch.setattr(routes, "MOST_CHECKS", 5)
    assert "Try again" in post(client, "", 503)["detail"]
    store = client.app.state.spot
    assert not store.going and len(store.data["not_quiet"]) == 5
    monkeypatch.undo()
    assert post(client, "")["position"]["number"] == 1


def test_the_next_round_is_got_ready(client):
    client.app.state.engines.last_used = 0
    post(client, "")
    store, until = client.app.state.spot, time.monotonic() + 20
    while store.spares() < routes.SPARE and time.monotonic() < until:
        time.sleep(0.05)
    assert store.spares() == routes.SPARE


def test_with_the_real_engine(running):
    """What it says about quiet positions stands up: each of its best moves is sound, and the move that lost the game
    isn't."""
    engines, puzzles, rng = running.app.state.engines, load_puzzles(), random.Random(8)

    async def some():
        found, looked = [], 0
        band = [p for p in puzzles.all if 900 <= p.rating <= 1200]
        while len(found) < 2 and looked < 200:
            looked += 1
            puzzle = rng.choice(band)
            if not fits(puzzle, True):
                continue
            try:
                lines = await nothing_there(puzzle, engines)
            except Unsure:  # the computer is busy
                continue
            if lines:
                found.append((puzzle, lines))
        for puzzle, lines in found:
            board = position(puzzle, quiet=True)
            for line in lines:
                assert (await sound(board, line.move, engines)).ok
            blunder = await sound(board, chess.Move.from_uci(puzzle.moves[0]), engines)
            assert not blunder.ok and blunder.text, puzzle.id
        return len(found)

    assert running.portal.call(some) == 2
