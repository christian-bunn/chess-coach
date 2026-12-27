"""The API of Safe or not, with the real engine."""

import random

import pytest
from fastapi.testclient import TestClient

from app.activity import ActivityLog
from app.background import GameLibrary
from app.config import find_stockfish
from app.main import app
from app.safe import Question, SafeStore

try:
    find_stockfish()
except RuntimeError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

# A knight takes a pawn: one that another pawn guards, which gives the knight away, and one that a queen guards, where
# the student's own queen takes back.
UNSAFE = "4k3/ppp2ppp/3p4/4p3/8/5N2/PPP2PPP/4K3 w - - 0 20"
SAFE = "1n1q2k1/ppp2ppp/8/3p4/8/2N5/PPP2PPP/3Q2K1 w - - 0 30"


@pytest.fixture(scope="module")
def running():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(running, tmp_path):
    """The app with games and questions of its own."""
    state = running.app.state
    kept = state.safe, state.library, state.activity
    state.safe = SafeStore(tmp_path / "safe.json", rng=random.Random(1))
    state.library, state.activity = GameLibrary(tmp_path / "games"), ActivityLog(tmp_path / "activity.jsonl")
    yield running
    state.safe, state.library, state.activity = kept


def ask(client, qid, fen, uci, san, safe):
    client.app.state.safe._questions[qid] = Question(
        id=qid, fen=fen, color="white", uci=uci, san=san, safe=safe, game="0123456789ab", ply=38,
        created="2026-12-01T09:00:00+00:00", opponent="Cobbler")


def stock(client):
    for n in range(3):
        ask(client, f"u{n}", UNSAFE, "f3e5", "Nxe5", False)
        ask(client, f"s{n}", SAFE, "c3d5", "Nxd5", True)


def test_nothing_to_begin_with(client):
    empty = {"ready": 0, "due": 0, "enough": False, "rounds": 0, "last": None}
    assert client.get("/api/safe").json() == empty and client.get("/api/safe/summary").json() == empty
    assert client.post("/api/safe/questions").json() == {"ids": []}
    assert client.post("/api/safe/check", json={"id": "nope"}).json() == {"question": None}
    assert client.post("/api/safe/nope/answer", json={"safe": True}).status_code == 404
    assert client.post("/api/safe/done", json={"answers": [{"id": "nope", "safe": True}]}).status_code == 404


def test_a_round_from_the_first_question_to_the_tally(client):
    stock(client)
    assert client.get("/api/safe/summary").json()["ready"] == 6
    ids = client.post("/api/safe/questions").json()["ids"]
    assert sorted(ids) == ["s0", "s1", "s2", "u0", "u1", "u2"]
    assert client.post(f"/api/safe/{ids[0]}/answer", json={"safe": True}).status_code == 400  # not checked yet
    answers = []
    for qid in ids:
        question = client.post("/api/safe/check", json={"id": qid, "round": ids}).json()["question"]
        assert question["id"] == qid, "the engine didn't bear it out"
        assert "safe" not in question and question["label"] in ("20.Nxe5", "30.Nxd5") and question["opponent"] == "Cobbler"
        said = qid != "u0"  # everything is safe, it says, but the first of them
        truth = client.post(f"/api/safe/{qid}/answer", json={"safe": said}).json()
        assert truth["safe"] == (qid[0] == "s") and truth["right"] == (qid[0] == "s" or qid == "u0")
        assert truth["game"] is None and truth["line"][0] == question["uci"]
        if truth["safe"]:
            assert truth["text"].startswith("The engine finds nothing against 30.Nxd5. If 30...Qxd5, ")
        else:
            assert truth["text"] == "20.Nxe5 puts your knight on e5, and 20...dxe5 takes it."
            assert truth["line"] == ["f3e5", "d6e5"]
        answers.append({"id": qid, "safe": said})
    done = client.post("/api/safe/done", json={"answers": answers, "seconds": 80}).json()
    assert {k: done[k] for k in ("right", "of", "caught", "unsafe", "trusted", "safe")} == {
        "right": 4, "of": 6, "caught": 1, "unsafe": 3, "trusted": 3, "safe": 3}
    assert sorted(m["question"]["id"] for m in done["missed"]) == ["u1", "u2"] and done["missed"][0]["truth"]["text"]
    [record] = client.app.state.activity.records()
    assert (record["kind"], record["seconds"], record["detail"]) == ("safe", 80, {"right": 4, "of": 6})
    last = client.get("/api/safe").json()
    assert (last["rounds"], last["last"]["right"], last["ready"]) == (1, 4, 0)


def test_one_the_engine_doesnt_agree_about_is_replaced(client):
    stock(client)
    # Said to be safe, but it gives the knight away; and the other way round.
    ask(client, "bad", UNSAFE, "f3e5", "Nxe5", True)
    ask(client, "good", SAFE, "c3d5", "Nxd5", False)
    round_ = ["bad", "good", "s0", "s1", "u0", "u1"]
    first = client.post("/api/safe/check", json={"id": "bad", "round": round_}).json()["question"]
    second = client.post("/api/safe/check", json={"id": "good", "round": round_}).json()["question"]
    assert (first["id"], second["id"]) == ("s2", "u2")
    store = client.app.state.safe
    assert store.get("bad") is None and store.get("good") is None and SafeStore(store.path).get("s2").checked
    # Asked again, because the answer never arrived: another one, if there is one that isn't in the round.
    again = client.post("/api/safe/check", json={"id": "bad", "round": [*round_, "s2", "u2"]}).json()
    assert again == {"question": None}
