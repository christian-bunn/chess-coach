"""The explorer's API for the student's own games. (The rest of /api/openings is in test_api.py.)"""

import pytest
from fastapi.testclient import TestClient

from app.background import GameLibrary
from app.config import find_stockfish
from app.main import app
from tests.test_background import imported, pgn

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)


def test_own_games(tmp_path):
    with TestClient(app) as client:
        kept, client.app.state.library = client.app.state.library, GameLibrary(tmp_path)
        try:
            client.app.state.library.add(imported(pgn("1. e4 e5 2. Nf3 Nc6", 1, "1-0")))
            found = client.post("/api/openings/mine", json={"moves": ["e2e4"], "color": "white"}).json()
            assert found["games"] == found["wins"] == 1 and found["moves"][0]["san"] == "e5"
            assert found["recent"][0]["opponent"] == "Rival 1" and found["recent"][0]["ply"] == 1
            assert client.post("/api/openings/mine", json={"moves": ["e2e4"], "color": "black"}).json()["games"] == 0
            assert client.post("/api/openings/mine", json={"moves": ["e2e5"], "color": "white"}).status_code == 400
            assert client.post("/api/openings/mine", json={"moves": [], "color": "red"}).status_code == 422
        finally:
            client.app.state.library = kept
