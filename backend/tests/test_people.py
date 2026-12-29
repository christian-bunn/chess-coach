"""A copy of the coach on a server that a handful of people use, each by name (app/people.py)."""

from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app import access as access_module
from app.access import COOKIE, Access, install
from app.courses import courses
from app.main import create_app
from app.people import People, ToTheirOwn, person_of

PASSCODE = "made-up-for-the-tests"  # nothing real
SERVER = "coach.example"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(access_module, "WRONG_TAKES", 0)


def test_names():
    assert person_of("Sam") == ("Sam", "sam")
    assert person_of("  Sam   Lee ") == ("Sam Lee", "sam-lee")
    assert person_of("sam_lee")[1] == person_of("SAM LEE")[1] == person_of("Sam-Lee")[1] == "sam-lee"
    assert person_of("a2") == ("a2", "a2") and person_of("x" * 20)[1] == "x" * 20
    assert person_of("a\nb") == ("a b", "a-b")  # any space is a space
    for not_a_name in ("", " ", "a", "x" * 21, "..", "../ann", "ann/..", "ann.json", "-ann", "ann-", "José",
                       "ann;rm", "people/ann", "~ann", "ann\\ben", "ann\x00"):
        with pytest.raises(ValueError):
            person_of(not_a_name)


def small_coach(folder, opened, closed):
    """A coach with one thing to ask it: whose it is."""
    @asynccontextmanager
    async def lifespan(coach):
        opened.append(folder.name)
        try:
            yield
        finally:
            closed.append(folder.name)

    coach = FastAPI(lifespan=lifespan)

    @coach.get("/api/whose")
    async def whose(request: Request):
        assert request.app is coach
        return {"folder": folder.name}

    return coach


@pytest.fixture
def server(tmp_path):
    """A server copy with small coaches behind it, and how to get a browser of one's own."""
    access, people, opened, closed = Access(PASSCODE, (SERVER,)), People(most=3), [], []

    @asynccontextmanager
    async def lifespan(app):
        people.start(tmp_path / "people", lambda folder: small_coach(folder, opened, closed))
        try:
            yield
        finally:
            await people.close()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(ToTheirOwn, people=people)
    install(app, access, people)

    @app.get("/api/whose")
    async def nobodys():  # never reached by someone signed in
        return {"folder": None}

    with TestClient(app, base_url=f"https://{SERVER}") as first:
        first.another = lambda: TestClient(app, base_url=f"https://{SERVER}")
        first.people, first.opened, first.closed, first.folder = people, opened, closed, tmp_path / "people"
        yield first
    assert sorted(closed) == sorted(opened)  # every coach that was opened is closed with the server


def sign_in(client, name, passcode=PASSCODE, **more):
    return client.post("/api/signin", json={"passcode": passcode, "name": name, **more})


def test_a_new_name_is_asked_about_first(server):
    asked = sign_in(server, "Ann")
    assert asked.status_code == 404 and asked.json()["unknown"] == "Ann"
    assert COOKIE not in server.cookies and not server.folder.exists()
    assert server.get("/api/whose").status_code == 401
    started = sign_in(server, " ann ", new=True)
    assert started.status_code == 200 and started.json() == {"signed_in": True, "name": "ann"}
    assert (server.folder / "ann" / "person.json").is_file()
    assert server.get("/api/access").json() == {"required": True, "people": True, "signed_in": True, "name": "ann"}
    # From then on the name is known, however it's typed, and is shown as it was first given.
    again = server.another()
    assert sign_in(again, "ANN").json() == {"signed_in": True, "name": "ann"}


def test_each_person_has_a_coach_of_their_own(server):
    sign_in(server, "Ann", new=True)
    ben = server.another()
    sign_in(ben, "Ben", new=True)
    assert server.opened == []  # not until it's wanted
    assert server.get("/api/whose").json() == {"folder": "ann"}
    assert ben.get("/api/whose").json() == {"folder": "ben"}
    assert server.get("/api/whose").json() == {"folder": "ann"}
    assert server.opened == ["ann", "ben"]  # and each once
    # Signed out, it's nobody's again.
    server.post("/api/signout")
    assert server.get("/api/whose").status_code == 401 and ben.get("/api/whose").status_code == 200


def test_the_passcode_comes_first(server):
    sign_in(server, "Ann", new=True)
    other = server.another()
    # Without the passcode, nothing says whether there's an Ann.
    for name in ("Ann", "Nobody", "../ann", ""):
        refused = sign_in(other, name, passcode="not-the-passcode", new=True)
        assert refused.status_code == 401 and refused.json() == {"detail": "That isn't the passcode."}
    assert sorted(p.name for p in server.folder.iterdir()) == ["ann"]
    for not_a_name in ("", "a", "../ann", "x" * 21):
        assert sign_in(other, not_a_name, new=True).status_code == 422
    assert sorted(p.name for p in server.folder.iterdir()) == ["ann"]


def test_a_cookie_is_one_persons(server):
    sign_in(server, "Ann", new=True)
    ben = server.another()
    sign_in(ben, "Ben", new=True)
    expires, person, mac = server.cookies[COOKIE].split(".")
    assert person == "ann"
    # Ann's cookie can't be turned into Ben's by changing the name in it.
    server.cookies.set(COOKIE, f"{expires}.ben.{mac}", domain=SERVER)
    assert server.get("/api/whose").status_code == 401
    # And a sign-in for someone who is no longer here is no sign-in.
    (server.folder / "ben" / "person.json").unlink()
    assert ben.get("/api/whose").status_code == 401
    assert ben.get("/api/access").json()["signed_in"] is False


def test_there_is_room_for_only_so_many(server):
    for name in ("Ann", "Ben", "Cat"):
        assert sign_in(server.another(), name, new=True).status_code == 200
    full = sign_in(server.another(), "Dan", new=True)
    assert full.status_code == 403 and "all the people it takes (3)" in full.json()["detail"]
    assert not (server.folder / "dan").exists()
    assert sign_in(server.another(), "Ben").status_code == 200  # the ones already here still get in


def test_the_real_coach_for_two_people(tmp_path, monkeypatch):
    """The whole app as a server copy: two people learn different things, and neither sees the other's."""
    monkeypatch.setenv("COACH_PROGRESS_DIR", str(tmp_path))
    app = create_app(Access(PASSCODE, (SERVER,)))
    assert app.docs_url is None
    with TestClient(app, base_url=f"https://{SERVER}") as ann:
        ben = TestClient(app, base_url=f"https://{SERVER}")
        assert ann.get("/api/health").json()["status"] == "ok"  # open, and answered by the server itself
        assert ann.get("/api/courses").status_code == 401
        assert sign_in(ann, "Ann", new=True).status_code == 200 and sign_in(ben, "Ben", new=True).status_code == 200
        course = courses()[0]
        line = course.lines[0].id
        assert ann.post(f"/api/courses/{course.id}/lines/{line}/learn", json={"seconds": 30}).status_code == 200
        learned = {who: next(c for c in client.get("/api/courses").json() if c["id"] == course.id)["learned"]
                   for who, client in (("ann", ann), ("ben", ben))}
        assert learned == {"ann": 1, "ben": 0}
        assert (tmp_path / "people" / "ann" / "courses" / f"{course.id}.json").is_file()
        assert not (tmp_path / "people" / "ben" / "courses" / f"{course.id}.json").exists()
        assert not (tmp_path / "courses").exists()  # nothing is kept outside their folders
        # Both are new here, so both are asked the setup questions; the engine is one, and answers either.
        assert ann.get("/api/home").json()["setup"] and ben.get("/api/home").json()["setup"]
        for client in (ann, ben):
            graded = client.post("/api/grade", json={"moves": ["e2e4", "e7e5", "g1f3", "b8c6", "f1a6"]})
            assert graded.status_code == 200 and graded.json()["classification"] == "blunder"
        # The server's own state holds nobody's progress, and it has no routes of its own to give any out.
        assert not hasattr(app.state, "puzzles") and not hasattr(app.state, "library")
        signed_out = TestClient(app, base_url=f"https://{SERVER}")
        assert signed_out.get("/api/courses").status_code == 401 and signed_out.post("/api/grade", json={}).status_code == 401
