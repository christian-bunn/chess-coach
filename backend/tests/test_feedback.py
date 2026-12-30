"""Notes to whoever looks after a copy of the coach, and the answers to them (app/feedback.py, /api/feedback)."""

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.access import Access
from app.feedback import LONGEST, SCREEN, TRAIL, Feedback, Full, clean, everyones, gathered, main, shown
from app.main import create_app
from app.routes import feedback as routes

PASSCODE = "made-up-for-the-tests"  # nothing real
SERVER = "coach.example"


def test_a_note_is_kept_as_it_was_written(tmp_path):
    feedback = Feedback(tmp_path)
    assert feedback.notes() == []
    first = feedback.add("  The board jumps when I tap.\r\nOn the Ponziani course.  ", pages=["/learn", "/settings"],
                         screen="390x664", browser="A phone")
    assert first["id"] == 1 and first["text"] == "The board jumps when I tap.\nOn the Ponziani course."
    assert first["pages"] == ["/learn", "/settings"] and first["screen"] == "390x664" and first["answer"] is None
    assert feedback.add("And another thing")["id"] == 2
    # It's on the disk, and a coach opened later finds it.
    assert [n["id"] for n in Feedback(tmp_path).notes()] == [1, 2]
    assert json.loads((tmp_path / "feedback.json").read_text())["notes"][0]["browser"] == "A phone"


def test_what_is_kept_is_plain_writing():
    assert clean("a\x1b[31mred\x07\x00 b") == "a[31mred b"  # nothing that could drive a terminal
    assert clean("left\u202eright") == "leftright"  # nothing that turns the writing round
    assert clean("tab\there\nnew line") == "tab\there\nnew line"
    assert clean("caf\u00e9 \U0001f468\u200d\U0001f469\u200d\U0001f467") == "caf\u00e9 \U0001f468\u200d\U0001f469\u200d\U0001f467"
    assert clean("x" * (LONGEST + 50)) == "x" * LONGEST
    assert clean(" \n\t ") == ""


def test_an_empty_note_and_one_too_many(tmp_path):
    feedback = Feedback(tmp_path, most=2)
    for nothing in ("", "   ", "\x00\x07"):
        with pytest.raises(ValueError):
            feedback.add(nothing)
    feedback.add("one")
    feedback.add("two", pages=[f"/{n}" for n in range(TRAIL + 4)])
    assert feedback.notes()[1]["pages"] == [f"/{n}" for n in range(4, TRAIL + 4)]  # the latest pages
    with pytest.raises(Full):
        feedback.add("three")
    assert [n["text"] for n in feedback.notes()] == ["one", "two"]  # and nothing was dropped to make room


def test_an_answer_sits_beside_its_note(tmp_path):
    feedback = Feedback(tmp_path)
    feedback.add("one")
    feedback.add("two")
    with pytest.raises(KeyError):
        feedback.answer(3, "There's no such note")
    with pytest.raises(ValueError):
        feedback.answer(1, "  ")
    feedback.answer(2, "Fixed.\x1b[2J")
    one, two = feedback.notes()
    assert one["answer"] is None and two["answer"]["text"] == "Fixed.[2J"
    feedback.answer(2, "Fixed, in today's update.")  # a second answer takes the first one's place
    assert feedback.notes()[1]["answer"]["text"] == "Fixed, in today's update."
    # The answers are in a file of their own: the coach never writes it, and answering never writes the notes.
    assert set(json.loads((tmp_path / "feedback-answers.json").read_text())["answers"]) == {"2"}
    feedback.add("three")
    assert feedback.notes()[1]["answer"]["text"] == "Fixed, in today's update."


def test_a_damaged_file_stops_nothing(tmp_path):
    (tmp_path / "feedback.json").write_text('{"notes": [{"id": 1, "text": "kept"}, "odd", {"text": "no number"}]}')
    (tmp_path / "feedback-answers.json").write_text("[1, 2]")
    feedback = Feedback(tmp_path)
    assert [n["text"] for n in feedback.notes()] == ["kept"] and feedback.notes()[0]["answer"] is None
    assert feedback.add("next")["id"] == 2
    (tmp_path / "feedback.json").write_text("not json")
    assert feedback.notes() == []  # set aside (app/storage.py), not read and not deleted
    assert any(".damaged-" in p.name for p in tmp_path.iterdir())


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.include_router(routes.router)
    routes.setup(app.state, SimpleNamespace(progress_dir=tmp_path))
    with TestClient(app) as client:
        client.folder = tmp_path
        yield client


def test_sending_a_note(client):
    assert client.get("/api/feedback").json() == {"notes": []}
    sent = client.post("/api/feedback", json={"text": "The board is too small", "pages": ["/learn/courses/ponziani"],
                                              "screen": "390x664"}, headers={"User-Agent": "A phone's browser"})
    assert sent.status_code == 200
    # They see what they wrote, and not what was sent along with it.
    assert sent.json() == {"id": 1, "at": sent.json()["at"], "text": "The board is too small", "answer": None}
    client.post("/api/feedback", json={"text": "Second"})
    assert [n["text"] for n in client.get("/api/feedback").json()["notes"]] == ["Second", "The board is too small"]
    kept = Feedback(client.folder).notes()[0]
    assert kept["pages"] == ["/learn/courses/ponziani"] and kept["browser"] == "A phone's browser"
    # An answer written on the server shows without the coach being restarted.
    Feedback(client.folder).answer(1, "It's bigger now.")
    assert client.get("/api/feedback").json()["notes"][1]["answer"]["text"] == "It's bigger now."


def test_what_is_not_a_note(client):
    assert client.post("/api/feedback", json={"text": "   "}).json() == {"detail": "Write something first."}
    for not_one in ({}, {"text": "x" * (LONGEST + 1)}, {"text": "ok", "pages": ["/a"] * (TRAIL + 1)},
                    {"text": "ok", "pages": ["x" * 201]}, {"text": "ok", "screen": "x" * (SCREEN + 1)}):
        assert client.post("/api/feedback", json=not_one).status_code == 422
    assert client.get("/api/feedback").json() == {"notes": []}


def test_each_person_has_their_own_on_a_server_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_PROGRESS_DIR", str(tmp_path))
    app = create_app(Access(PASSCODE, (SERVER,)))
    with TestClient(app, base_url=f"https://{SERVER}") as ann:
        ben = TestClient(app, base_url=f"https://{SERVER}")
        assert ann.get("/api/feedback").status_code == 401  # the passcode comes first
        assert ann.post("/api/feedback", json={"text": "Let me in"}).status_code == 401
        for client, name in ((ann, "Ann Lee"), (ben, "Ben")):
            assert client.post("/api/signin", json={"passcode": PASSCODE, "name": name, "new": True}).status_code == 200
        assert ann.post("/api/feedback", json={"text": "From Ann"}).status_code == 200
        assert [n["text"] for n in ann.get("/api/feedback").json()["notes"]] == ["From Ann"]
        assert ben.get("/api/feedback").json() == {"notes": []}
        assert (tmp_path / "people" / "ann-lee" / "feedback.json").is_file()
        assert not (tmp_path / "feedback.json").exists()

        # Whoever looks after the copy reads them all, by name, and answers one.
        assert list(everyones(tmp_path)) == ["ann-lee"]
        [note] = gathered(tmp_path)
        assert (note["who"], note["name"], note["id"], note["text"]) == ("ann-lee", "Ann Lee", 1, "From Ann")
        assert main(["answer", "ann-lee", "1", "Thanks, Ann."], root=tmp_path) == 0
        assert ann.get("/api/feedback").json()["notes"][0]["answer"]["text"] == "Thanks, Ann."
        assert ben.get("/api/feedback").json() == {"notes": []}


def test_reading_them_on_the_server(tmp_path, capsys):
    assert main([], root=tmp_path) == 0
    assert capsys.readouterr().out.strip() == "Nobody has written a note yet."
    sam = tmp_path / "people" / "sam"
    sam.mkdir(parents=True)
    (sam / "person.json").write_text('{"name": "Sam"}')
    (tmp_path / "people" / "quiet").mkdir()  # someone who has written nothing
    Feedback(sam).add("The Sicilian course\nis hard to find.", pages=["/learn", "/settings"], screen="390x664",
                      browser="A phone")
    Feedback(sam).add("Second note")
    Feedback(tmp_path).add("On a copy without names")

    assert sorted((n["who"], n["id"]) for n in gathered(tmp_path)) == [("-", 1), ("sam", 1), ("sam", 2)]
    assert main([], root=tmp_path) == 0
    page = capsys.readouterr().out
    assert "3 notes, 3 not answered yet." in page and "Sam (answer as: sam 1)" in page
    assert "  | The Sicilian course\n  | is hard to find." in page
    assert "had just been on: /learn, /settings" in page and "on: 390x664 · A phone" in page

    assert main(["answer", "sam", "1", "It's under Learn, then Courses."], root=tmp_path) == 0
    assert "Sam will see it" in capsys.readouterr().out
    assert main(["answer", "-", "1", "Noted."], root=tmp_path) == 0
    capsys.readouterr()
    assert main(["--new"], root=tmp_path) == 0
    page = capsys.readouterr().out
    assert "1 note, not answered yet." in page and "Second note" in page and "Sicilian" not in page
    assert main(["--json"], root=tmp_path) == 0
    everything = json.loads(capsys.readouterr().out)
    assert len(everything) == 3 and {n["who"] for n in everything} == {"-", "sam"}
    assert next(n for n in everything if (n["who"], n["id"]) == ("sam", 1))["answer"]["text"].startswith("It's under")
    assert "  answer: It's under Learn, then Courses." in shown(gathered(tmp_path))

    # Asking for someone, or a note, that isn't there says so and changes nothing.
    assert main(["answer", "nobody", "1", "Hello"], root=tmp_path) == 1
    assert main(["answer", "sam", "9", "Hello"], root=tmp_path) == 1
    assert main(["answer", "../sam", "1", "Hello"], root=tmp_path) == 1
    assert main(["answer", "sam", "2", "  "], root=tmp_path) == 1
    assert "Nobody called nobody" in capsys.readouterr().err
    assert main(["--new"], root=tmp_path) == 0 and "Second note" in capsys.readouterr().out
