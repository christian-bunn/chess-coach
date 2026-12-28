"""End-to-end API tests against a real Stockfish."""

import json
import time

import chess
import pytest
from fastapi.testclient import TestClient

from app.config import find_stockfish
from app.grading import grade_move
from app.levels import LEVELS
from app.main import app
from app.puzzles import PuzzleStore
from app.repertoire import RepertoireStore

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

SCHOLARS_SETUP = ["e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6"]  # Black's last move allows Qxf7#


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def fresh_progress(client, folder):
    """Point the app's puzzles, saved games and repertoire at an empty `folder`."""
    client.app.state.puzzles = PuzzleStore(folder / "puzzles.json")
    client.app.state.repertoire = RepertoireStore(folder / "repertoire.json")
    client.app.state.courses_dir = folder / "courses"
    client.app.state.course_progress = {}


def grade(client, moves):
    response = client.post("/api/grade", json={"moves": moves})
    assert response.status_code == 200, response.text
    return response.json()


def test_health(client):
    assert client.get("/api/health").json()["engine"].startswith("Stockfish")


def test_start_position_is_roughly_equal(client):
    ev = client.post("/api/analyze", json={"moves": []}).json()["eval"]
    assert 45 < ev["white_win"] < 60


def test_analysis_says_how_deep_it_looked(client):
    assert client.post("/api/analyze", json={"moves": []}).json()["depth"] >= 1
    over = client.post("/api/analyze", json={"moves": ["f2f3", "e7e5", "g2g4", "d8h4"]}).json()
    assert over["lines"] == [] and over["depth"] is None


def test_looking_deeper_is_kept_apart(client, monkeypatch):
    monkeypatch.setattr("app.engine.DEEP_TIME", 0.1)
    engines, fen = client.app.state.engines, "4k3/8/8/8/8/8/4P3/4K3 w - - 0 9"
    usual = client.post("/api/analyze", json={"fen": fen}).json()
    deep = client.post("/api/analyze", json={"fen": fen, "deep": True}).json()
    assert deep["lines"] and deep["depth"] >= 1
    assert f"{fen}|" in engines._cache and f"deep|{fen}|" in engines._cache
    assert client.post("/api/analyze", json={"fen": fen}).json() == usual


def test_looking_deeper_stops_when_the_page_moves_on(client):
    engines, fen = client.app.state.engines, "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
    body = json.dumps({"fen": fen, "deep": True}).encode()
    messages, sent = [{"type": "http.request", "body": body, "more_body": False}], []

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def ask():
        await client.app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": "/api/analyze",
            "raw_path": b"/api/analyze", "query_string": b"", "scheme": "http", "server": ("testserver", 80),
            "client": ("127.0.0.1", 1), "app": client.app,
            "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
        }, receive, send)

    began = time.monotonic()
    client.portal.call(ask)
    assert not engines._analyse_lock.locked()
    assert client.post("/api/analyze", json={"fen": fen}).json()["lines"]  # and the engine still answers
    assert time.monotonic() - began < 5 and f"deep|{fen}|" not in engines._cache


def test_threat(client):
    def threat(**body):
        response = client.post("/api/threat", json=body)
        assert response.status_code == 200, response.text
        return response.json()

    assert threat(moves=SCHOLARS_SETUP[:5]) == {"uci": "h5f7", "san": "Qxf7#"}
    assert threat(moves=[]) is None  # a quiet best move isn't a threat
    assert threat(moves=["e2e4", "f7f6", "d1h5"]) is None  # in check: that comes first
    assert client.post("/api/threat", json={"moves": ["e2e5"]}).status_code == 400


def test_threat_check(client):
    def check(**body):
        response = client.post("/api/threat-check", json=body)
        assert response.status_code == 200
        return response.json()

    [mate] = check(moves=SCHOLARS_SETUP[:5])
    assert mate["uci"] == "h5f7" and mate["mate"] and mate["squares"] == ["f7", "e8"]
    assert mate["text"] == "4.Qxf7 would be checkmate."
    assert check(moves=["e2e4", "e7e5", "d1h5", "g8f6"])[0]["squares"] == ["h5"]
    assert check(moves=[]) == check(moves=["e2e4"]) == []  # nothing's threatened
    assert check(moves=["e2e4", "f7f6", "d1h5"]) == []  # in check
    assert check(moves=[*SCHOLARS_SETUP, "h5f7"]) == []  # over
    # Two loose knights: the engine would take one, and the other is as good an answer.
    both = check(moves=[], fen="q3k2q/8/8/8/N6N/8/8/4K3 w - - 0 30")
    assert {square for threat in both for square in threat["squares"]} >= {"a4", "h4"}
    assert client.post("/api/threat-check", json={"moves": ["e2e5"]}).status_code == 400


def test_normal_opening_move_is_book(client):
    g = grade(client, ["e2e4"])
    assert g["classification"] == "book" and g["opening"] == "King's Pawn Game" and g["eco"] == "B00"
    assert g["message"] == "Book move. That's opening theory: the King's Pawn Game."
    assert not g["retry_suggested"]


def test_hanging_the_queen(client):
    g = grade(client, ["e2e4", "d7d5", "d1g4"])  # 2...Bxg4
    assert g["classification"] == "blunder"
    assert g["retry_suggested"]
    assert g["refutation"][0] == "Bxg4"
    assert g["message"] == "Blunder! 2.Qg4 puts your queen on g4, and 2...Bxg4 takes it."


def test_allowing_mate(client):
    g = grade(client, SCHOLARS_SETUP)
    assert g["allows_mate_in"] == 1
    assert g["classification"] == "blunder"


def test_delivering_mate(client):
    g = grade(client, SCHOLARS_SETUP + ["h5f7"])
    assert g["delivers_mate"] and g["classification"] == "best"
    assert g["message"] == "Checkmate! Well played."


def test_missing_mate_in_one(client):
    # Back-rank mate with Ra8#; h3 is still completely winning, so it's a "miss", not a blunder.
    board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    engines = client.app.state.engines
    move = board.parse_uci("h2h3")
    after = board.copy()
    after.push(move)
    before_analysis = client.portal.call(engines.analyse, board)
    after_analysis = client.portal.call(engines.analyse, after)
    g = grade_move(board, move, before_analysis, after_analysis)
    assert g.classification == "miss"
    assert g.missed_mate_in == 1
    assert g.best_san == "Ra8#"
    assert g.retry_suggested


def test_missing_mate_and_hanging_the_queen(client):
    g = grade(client, SCHOLARS_SETUP + ["d2d3"])  # 4...Nxh5
    assert g["classification"] == "blunder"
    assert g["missed_mate_in"] == 1
    assert "checkmate in one" in g["message"]


@pytest.mark.parametrize("level", [level.id for level in LEVELS])
def test_bot_plays_a_legal_move_at_every_level(client, level):
    moves = ["e2e4", "e7e5", "g1f3"]
    response = client.post("/api/bot-move", json={"moves": moves, "level": level})
    assert response.status_code == 200, response.text
    board = chess.Board()
    for uci in moves:
        board.push_uci(uci)
    assert chess.Move.from_uci(response.json()["uci"]) in board.legal_moves


def test_rejects_illegal_moves(client):
    assert client.post("/api/grade", json={"moves": ["e2e5"]}).status_code == 400
    assert client.post("/api/grade", json={"moves": ["zz"]}).status_code == 400


def test_rejects_unknown_level(client):
    assert client.post("/api/bot-move", json={"moves": [], "level": "nope"}).status_code == 400


def test_bot_refuses_to_move_after_game_over(client):
    fools_mate = ["f2f3", "e7e5", "g2g4", "d8h4"]
    assert client.post("/api/bot-move", json={"moves": fools_mate}).status_code == 409


def post(client, path, payload):
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_config_reports_the_voice(client):
    assert client.get("/api/config").json() == {"voice": False}


def test_hint_levels(client):
    payload = {"moves": SCHOLARS_SETUP, "student_color": "white"}
    assert post(client, "/api/hint", {**payload, "level": 1}) == {
        "text": "There's checkmate in one here. Look at every check you can give.", "square": None, "move": None,
    }
    assert post(client, "/api/hint", {**payload, "level": 2}) == {
        "text": "Look at your queen on h5. The move is a capture and a check.", "square": "h5", "move": None,
    }
    assert post(client, "/api/hint", {**payload, "level": 3}) == {
        "text": "The engine's move is 4.Qxf7#. It's checkmate.", "square": "h5", "move": "h5f7",
    }


def test_hint_only_on_the_students_move(client):
    response = client.post("/api/hint", json={"moves": SCHOLARS_SETUP, "student_color": "black", "level": 1})
    assert response.status_code == 409


class FakeSpeech:
    available = True

    async def wav(self, text):
        return b"RIFF" + text.encode()


def test_speech_without_a_voice(client):
    assert client.get("/api/config").json()["voice"] is False
    assert client.post("/api/speech", json={"text": "Hello"}).status_code == 503


def test_speech_returns_audio(client):
    real = client.app.state.speech
    client.app.state.speech = FakeSpeech()
    try:
        response = client.post("/api/speech", json={"text": "Knight takes e4"})
        assert response.status_code == 200
        assert response.headers["content-type"] == "audio/wav"
        assert response.content == b"RIFFKnight takes e4"
        assert client.get("/api/config").json()["voice"] is True
    finally:
        client.app.state.speech = real


def test_puzzles_from_mistakes(client, tmp_path):
    fresh_progress(client, tmp_path)
    # A good move isn't saved; hanging the queen is.
    assert client.post("/api/puzzles", json={"moves": ["e2e4"]}).json() == {"saved": False, "id": None}
    saved = client.post("/api/puzzles", json={"moves": ["e2e4", "d7d5", "d1g4"]}).json()
    assert saved["saved"]
    summary = client.get("/api/puzzles").json()
    assert summary["total"] == 1 and summary["due"] == 0  # back tomorrow
    assert client.get("/api/puzzles/next").json() is None
    puzzle = client.get("/api/puzzles/next", params={"early": True}).json()
    assert puzzle["id"] == saved["id"] and puzzle["moves"] == ["e2e4", "d7d5"] and puzzle["color"] == "white"
    assert puzzle["played_san"] == "Qg4" and puzzle["grade"] == "blunder"
    assert puzzle["comment"] == "Blunder! 2.Qg4 puts your queen on g4, and 2...Bxg4 takes it."

    pid = puzzle["id"]
    assert [p["id"] for p in client.get("/api/puzzles/all").json()] == [pid]
    assert client.get(f"/api/puzzles/{pid}").json() == puzzle
    assert client.get("/api/puzzles/nope").status_code == 404
    # Why the engine's move is the one: it takes the pawn, and what follows is the engine's own line.
    why = client.get(f"/api/puzzles/{pid}/why").json()
    assert why["steps"][0]["san"] == "2.exd5" and why["steps"][0]["mine"]
    assert why["steps"][0]["text"].startswith("Trades pawns.")  # the queen takes back
    assert len(why["steps"]) in (1, 3, 5) and all(step["text"] for step in why["steps"])
    assert client.get(f"/api/puzzles/{pid}/why").json() == why
    assert client.get("/api/puzzles/nope/why").status_code == 404
    wrong = client.post(f"/api/puzzles/{pid}/attempt", json={"uci": "d1g4"}).json()
    assert not wrong["correct"] and wrong["grade"]["classification"] == "blunder"
    right = client.post(f"/api/puzzles/{pid}/attempt", json={"uci": "e4d5"}).json()
    assert right["correct"]
    assert client.post(f"/api/puzzles/{pid}/attempt", json={"uci": "e2e5"}).status_code == 400

    after = client.post(f"/api/puzzles/{pid}/result", json={"solved": True}).json()
    # It isn't due until tomorrow, so this was practice: it counts as tried, and comes back when it would have.
    assert after["streak"] == 0 and after["reviews"] == 1 and after["due"] == summary["next_due"]
    assert client.delete(f"/api/puzzles/{pid}").json() == {"removed": True}
    assert client.post(f"/api/puzzles/{pid}/result", json={"solved": True}).status_code == 404


def test_saved_games(client, tmp_path):
    fresh_progress(client, tmp_path)
    plies = [{"uci": "e2e4", "san": "e4", "grade": {"classification": "book"}}, {"uci": "e7e5", "san": "e5", "grade": None}]
    snapshot = {"plies": plies, "evals": [None] * 3, "userColor": "white", "result": None}
    gid = client.app.state.library.add_played(snapshot, opponent="Casual", opponent_rating=1400, mode=None)
    [listed] = client.get("/api/games").json()
    assert listed["id"] == gid and listed["moves"] == 2 and listed["opening"] == "King's Pawn Game"
    saved = client.get(f"/api/games/{gid}").json()
    assert saved["snapshot"]["plies"] == plies and saved["snapshot"]["userColor"] == "white"
    assert client.delete(f"/api/games/{gid}").json() == {"removed": True}
    assert client.get(f"/api/games/{gid}").status_code == 404


def test_the_moves_a_game_began_with_keep_the_grades_its_review_gives_them(client, tmp_path):
    fresh_progress(client, tmp_path)
    first, second = (client.post("/api/grade", json={"moves": ["e2e4", "e7e5"][:n]}).json() for n in (1, 2))
    # Played on from 1.e4: that move was on the board already, so nobody graded it.
    plies = [{"uci": "e2e4", "san": "e4", "grade": None}, {"uci": "e7e5", "san": "e5", "grade": second}]
    snapshot = {"plies": plies, "evals": [None] * 3, "userColor": "black", "result": None}
    gid = client.app.state.library.add_played(snapshot, opponent="Casual", opponent_rating=1400, mode="graded")
    assert client.post(f"/api/games/{gid}/given", json={"grades": [first]}).json() == {"kept": 1}
    [e4, e5] = client.get(f"/api/games/{gid}").json()["snapshot"]["plies"]
    assert e4["grade"] is None and e4["given"]["classification"] == "book" and "given" not in e5
    # A grade for some other move isn't kept, half a grade isn't one, and there has to be a game.
    assert client.post(f"/api/games/{gid}/given", json={"grades": [second]}).json() == {"kept": 0}
    assert client.post(f"/api/games/{gid}/given", json={"grades": [{"uci": "e2e4"}]}).status_code == 422
    assert client.post(f"/api/games/{'0' * 12}/given", json={"grades": [first]}).status_code == 404


def test_what_the_coach_says_looking_back(client, tmp_path):
    fresh_progress(client, tmp_path)
    moves = ["e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6", "h5f3"]  # 4.Qf3 passes up mate on f7
    mine = client.post("/api/grade", json={"moves": moves}).json()
    # While the game is on the mate is for the student to find. Looking back, it's named.
    assert mine["missed_mate_in"] == 1 and "Qxf7" not in mine["message"]
    assert "checkmate in one" in mine["looking_back"] and "4.Qxf7#" in mine["looking_back"]
    # The same move by the other side is spoken of as theirs, in both comments.
    theirs = client.post("/api/grade", json={"moves": moves, "theirs": True}).json()
    had = "They had checkmate in one with 4.Qxf7#."
    assert had in theirs["message"] and "your opponent" in theirs["message"].split(had)[0]
    assert theirs["looking_back"].startswith(had) and "?" not in theirs["looking_back"]
    # A game kept without it has it when it's opened, whoever's move it was.
    grades = [client.post("/api/grade", json={"moves": moves[:n]}).json() | {"ply": n, "looking_back": None} for n in (6, 7)]
    plies = [{"uci": uci, "san": "", "grade": None} for uci in moves[:5]]
    plies += [{"uci": uci, "san": grade["san"], "grade": grade} for uci, grade in zip(moves[5:], grades)]
    snapshot = {"plies": plies, "evals": [None] * 8, "userColor": "white", "result": None}
    gid = client.app.state.library.add_played(snapshot, opponent="Casual", opponent_rating=1400, mode="graded")
    kept = client.get(f"/api/games/{gid}").json()["snapshot"]["plies"]
    assert kept[6]["grade"]["looking_back"] == mine["looking_back"]
    assert kept[5]["grade"]["looking_back"] == client.post("/api/grade", json={"moves": moves[:6], "theirs": True}).json()["looking_back"]
    assert client.app.state.library.get(gid)["snapshot"]["plies"][6]["grade"]["looking_back"] is None


def test_openings(client):
    groups = client.get("/api/openings/featured").json()
    assert [g["group"] for g in groups] == ["For White", "Against 1.e4", "Against 1.d4"]
    italian = next(line for line in groups[0]["lines"] if line["name"] == "Italian Game")
    assert italian == {"name": "Italian Game", "eco": "C50", "moves": ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"],
                       "pgn": "1. e4 e5 2. Nf3 Nc6 3. Bc4"}
    assert client.get("/api/openings/search", params={"q": "caro"}).json()[0]["name"] == "Caro-Kann Defense"

    here = client.post("/api/openings/explore", json={"moves": italian["moves"]}).json()
    assert here["opening"] == {"name": "Italian Game", "eco": "C50"} and here["named"]
    assert here["moves"][0]["san"] == "Bc5" and here["moves"][0]["name"].startswith("Italian Game")

    practice = client.post("/api/openings/practice", json={"target": italian["moves"], "moves": italian["moves"]}).json()
    assert practice["on_line"] and practice["moves"][0] == {"uci": "f8c5", "san": "Bc5", "lines": practice["moves"][0]["lines"]}
    off = client.post("/api/openings/practice", json={"target": italian["moves"], "moves": ["d2d4"]}).json()
    assert off == {"on_line": False, "moves": []}


def test_repertoire(client, tmp_path):
    fresh_progress(client, tmp_path)
    body = {"name": "Italian Game", "eco": "C50", "moves": ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"], "side": "white"}
    entry = client.post("/api/repertoire", json=body).json()
    listed = client.get("/api/repertoire").json()
    assert listed["total"] == 1 and listed["due"] == 1 and listed["entries"][0]["id"] == entry["id"]
    reviewed = client.post(f"/api/repertoire/{entry['id']}/review", json={"mistakes": 0}).json()
    assert reviewed["counted"] and reviewed["entry"]["streak"] == 1
    assert client.get("/api/repertoire").json()["due"] == 0
    assert client.post("/api/repertoire", json={**body, "moves": ["e2e5"]}).status_code == 400
    assert client.delete(f"/api/repertoire/{entry['id']}").json() == {"removed": True}
    assert client.post(f"/api/repertoire/{entry['id']}/review", json={"mistakes": 0}).status_code == 404


def test_courses(client, tmp_path):
    fresh_progress(client, tmp_path)
    [listed] = [c for c in client.get("/api/courses").json() if c["id"] == "ponziani"]
    assert listed["side"] == "white" and listed["learned"] == 0 and listed["new"] == listed["total"] > 0
    course = client.get("/api/courses/ponziani").json()
    first = course["lines"][0]
    assert first["progress"] is None and first["sans"][:5] == ["e4", "e5", "Nf3", "Nc6", "c3"]
    url = f"/api/courses/ponziani/lines/{first['id']}"
    assert client.post(f"{url}/review", json={"mistakes": 0}).status_code == 409  # learn it first
    learned = client.post(f"{url}/learn").json()
    assert learned["summary"]["learned"] == 1 and learned["summary"]["due"] == 1
    reviewed = client.post(f"{url}/review", json={"mistakes": 0}).json()
    assert reviewed["counted"] and reviewed["line"]["streak"] == 1 and reviewed["summary"]["due"] == 0
    assert (tmp_path / "courses" / "ponziani.json").is_file()
    assert client.post("/api/courses/ponziani/lines/nope/learn").status_code == 404
    assert client.get("/api/courses/nope").status_code == 404
    assert client.delete(url).json()["summary"]["learned"] == 0
