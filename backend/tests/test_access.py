"""The passcode in front of a copy of the coach that's on a server (app/access.py)."""

from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from app import access as module
from app.access import COOKIE, SESSION, TRIES, TRIES_BY_EVERYONE, WINDOW, Access, install

PASSCODE = "made-up-for-the-tests"  # nothing real: only this file knows it
SERVER = "coach.example"


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


def coach(access: Access) -> FastAPI:
    """As app/main.py puts it together, with one thing to ask for and a page."""
    app = FastAPI()
    install(app, access)

    @app.middleware("http")
    async def only_this_page(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).hostname not in access.allowed_hosts:
            return PlainTextResponse("Only the coach's own page can use it.", status_code=403)
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(access.allowed_hosts))

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/games")
    async def games():
        return ["a game"]

    @app.post("/api/games")
    async def keep():
        return {"kept": True}

    @app.get("/")
    async def page():
        return PlainTextResponse("the page")

    return app


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(module, "WRONG_TAKES", 0)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def hosted(clock):
    """A copy on a server, reached over https at its own name."""
    return TestClient(coach(Access(PASSCODE, (SERVER,), clock)), base_url=f"https://{SERVER}")


def sign_in(client, passcode=PASSCODE):
    return client.post("/api/signin", json={"passcode": passcode})


def test_on_your_own_computer_nothing_is_asked():
    client = TestClient(coach(Access()))
    assert client.get("/api/games").json() == ["a game"]
    assert client.get("/api/access").json() == {"required": False, "people": False, "signed_in": True, "name": None}
    assert sign_in(client, "anything").json() == {"signed_in": True} and COOKIE not in client.cookies
    assert client.get("/api/games", headers={"host": SERVER}).status_code == 400  # and it has no other name


def test_the_real_coach_asks_for_nothing_unless_its_told_to():
    from app.main import access, app
    assert not access.required and access.allowed_hosts == module.LOCAL
    assert app.docs_url == "/docs"


def test_nothing_is_given_out_before_the_passcode(hosted):
    for ask in (hosted.get, hosted.post):
        refused = ask("/api/games")
        assert refused.status_code == 401 and refused.json() == {"detail": "Sign in first."}
    # The page itself, whether a passcode is needed, and the check that it's running are all there is.
    assert hosted.get("/").text == "the page"
    assert hosted.get("/api/health").json() == {"status": "ok"}
    assert hosted.get("/api/access").json() == {"required": True, "people": False, "signed_in": False, "name": None}


def test_signing_in(hosted):
    wrong = sign_in(hosted, "not-the-passcode")
    assert wrong.status_code == 401 and wrong.json() == {"detail": "That isn't the passcode."}
    assert COOKIE not in hosted.cookies and hosted.get("/api/games").status_code == 401
    right = sign_in(hosted, f"  {PASSCODE}\n")  # a space from the keyboard doesn't matter
    assert right.status_code == 200 and right.json() == {"signed_in": True, "name": None}
    kept = right.headers["set-cookie"].lower()
    assert "httponly" in kept and "secure" in kept and "samesite=lax" in kept and f"max-age={SESSION}" in kept
    assert PASSCODE not in right.headers["set-cookie"]
    assert hosted.get("/api/games").json() == ["a game"] and hosted.post("/api/games").json() == {"kept": True}
    assert hosted.get("/api/access").json()["signed_in"] is True
    assert hosted.post("/api/signout").json() == {"signed_in": False}
    assert hosted.get("/api/games").status_code == 401


def test_the_cookie_cant_be_made_up_and_doesnt_last_for_ever(hosted, clock):
    sign_in(hosted)
    real = hosted.cookies[COOKIE]
    expires, person, mac = real.split(".")
    assert person == ""  # this copy doesn't ask who
    for forged in (f"{int(expires) + 1000}..{mac}", f"{expires}..{'0' * len(mac)}", f"{expires}.someone.{mac}",
                   f"{expires}.{mac}", "nonsense", "", f"{expires}.."):
        hosted.cookies.set(COOKIE, forged, domain=SERVER)
        assert hosted.get("/api/games").status_code == 401, forged
    hosted.cookies.set(COOKIE, real, domain=SERVER)
    assert hosted.get("/api/games").status_code == 200
    clock.now += SESSION + 1
    assert hosted.get("/api/games").status_code == 401
    # Another passcode is another key: changing it signs everyone out.
    assert Access("another-passcode-altogether", clock=clock).session(Access(PASSCODE, clock=clock).token()) is None


def test_a_sign_in_carries_on_while_its_used(hosted, clock):
    sign_in(hosted)
    first = hosted.cookies[COOKIE]
    assert "set-cookie" not in hosted.get("/api/games").headers  # not on every answer
    clock.now += SESSION / 2 + 60
    assert "set-cookie" in hosted.get("/api/games").headers
    assert hosted.cookies[COOKIE] != first
    clock.now += SESSION / 2 + 60  # past the end of the first one
    assert hosted.get("/api/games").status_code == 200


def test_guessing_is_stopped(hosted, clock):
    for _ in range(TRIES):
        assert sign_in(hosted, "a guess").status_code == 401
    stopped = sign_in(hosted, "another guess")
    assert stopped.status_code == 429 and stopped.headers["retry-after"] == str(WINDOW)
    assert sign_in(hosted).status_code == 429  # even the right one, while it's stopped
    clock.now += WINDOW + 1
    assert sign_in(hosted).status_code == 200


def test_guessing_from_many_places_is_stopped_too(clock):
    access = Access(PASSCODE, clock=clock)
    for n in range(TRIES_BY_EVERYONE):
        assert access.try_passcode("a guess", f"10.0.0.{n}") == "wrong"
    assert access.try_passcode(PASSCODE, "10.9.9.9") == "wait"
    clock.now += WINDOW + 1
    assert access.try_passcode(PASSCODE, "10.9.9.9") == "ok"
    # A right answer clears what was against that address.
    for _ in range(TRIES - 1):
        access.try_passcode("a guess", "10.1.1.1")
    assert access.try_passcode(PASSCODE, "10.1.1.1") == "ok"
    assert access.try_passcode("a guess", "10.1.1.1") == "wrong"


def test_only_its_own_name_and_its_own_page(hosted):
    sign_in(hosted)
    assert hosted.get("/api/games", headers={"host": "evil.example"}).status_code == 400
    assert hosted.post("/api/games", headers={"origin": "https://evil.example"}).status_code == 403
    assert hosted.post("/api/games", headers={"origin": f"https://{SERVER}"}).status_code == 200


def test_it_cant_be_put_on_a_server_open(monkeypatch):
    with pytest.raises(RuntimeError, match="COACH_PASSCODE must be set"):
        Access(None, (SERVER,))
    with pytest.raises(RuntimeError, match="at least 12"):
        Access("too-short")
    monkeypatch.setenv("COACH_HOSTS", f" {SERVER.upper()} , other.example ,")
    monkeypatch.delenv("COACH_PASSCODE", raising=False)
    with pytest.raises(RuntimeError):
        Access.from_env()
    monkeypatch.setenv("COACH_PASSCODE", f" {PASSCODE} ")
    found = Access.from_env()
    assert found.required and found.passcode == PASSCODE
    assert found.allowed_hosts == (*module.LOCAL, SERVER, "other.example")
    monkeypatch.delenv("COACH_HOSTS")
    monkeypatch.setenv("COACH_PASSCODE", "  ")
    assert not Access.from_env().required
