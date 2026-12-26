"""The API as a whole: every feature is plugged in, and only this computer can use it."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.config import find_stockfish
from app.main import app
from app.routes import FEATURES

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_every_route_module_is_registered():
    folder = Path(__file__).resolve().parents[1] / "app" / "routes"
    modules = {p.stem for p in folder.glob("*.py")} - {"__init__", "common"}
    assert modules == {f.__name__.rsplit(".", 1)[-1] for f in FEATURES}


def test_no_two_routes_share_an_address():
    seen = set()
    for feature in FEATURES:
        for route in feature.router.routes:
            for method in route.methods:
                key = (method, re.sub(r"\{\w+\}", "{}", route.path))
                assert key not in seen, key
                seen.add(key)


def test_other_hosts_are_refused(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


def test_other_websites_are_refused(client):
    # A page on another site can make the browser send a request here; the browser says where it's from.
    assert client.post("/api/home/plan", headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/health", headers={"origin": "http://localhost:5173"}).status_code == 200
    assert client.get("/api/health", headers={"origin": "http://127.0.0.1:8000"}).status_code == 200


def test_positions_can_start_anywhere(client):
    fen = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"
    found = client.post("/api/analyze", json={"moves": ["e1d2"], "fen": fen}).json()
    assert found["lines"]
    assert client.post("/api/analyze", json={"fen": "not a position"}).status_code == 400
    # Both kings missing, or the side that just moved left in check, can't happen in a game.
    assert client.post("/api/analyze", json={"fen": "8/8/8/8/8/8/8/8 w - - 0 1"}).status_code == 400
    assert client.post("/api/analyze", json={"fen": "4k3/8/8/8/8/8/4R3/4K3 w - - 0 1"}).status_code == 400


def test_finishing_things_is_recorded(client, tmp_path):
    client.app.state.activity = ActivityLog(tmp_path / "activity.jsonl")
    client.app.state.courses_dir = tmp_path / "courses"
    client.app.state.course_progress = {}
    line = client.get("/api/courses/ponziani").json()["lines"][0]["id"]
    url = f"/api/courses/ponziani/lines/{line}"
    client.post(f"{url}/learn")
    client.post(f"{url}/learn")  # again: nothing new was learned
    client.post(f"{url}/review", json={"mistakes": 2, "seconds": 41})
    records = client.app.state.activity.records()
    assert [(r["kind"], r["ok"], r["detail"]["mode"], r["seconds"]) for r in records] == [
        ("line", True, "learn", None), ("line", False, "review", 41),
    ]
