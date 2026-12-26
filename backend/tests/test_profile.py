"""The setup answers: sensible defaults, only real choices, and nothing lost to a bad file."""

import json

import pytest

from app.profile import DAYS, FOCUSES, LEVELS, MINUTES, Profile, ProfileStore, options


def test_the_defaults_work_without_setup(tmp_path):
    store = ProfileStore(tmp_path / "profile.json")
    assert store.profile == Profile("some", 20, 5, "blunders", finished=False)
    assert store.view()["rating"] == 1000
    assert not (tmp_path / "profile.json").exists()  # nothing written until there's something to keep


def test_answers_are_kept(tmp_path):
    path = tmp_path / "profile.json"
    store = ProfileStore(path)
    store.update(level="new", minutes=45)
    assert not store.profile.finished  # halfway through setup
    store.finish(days=3, focus="openings")
    again = ProfileStore(path)
    assert again.profile == Profile("new", 45, 3, "openings", finished=True)
    assert again.view() == {"level": "new", "minutes": 45, "days": 3, "focus": "openings", "finished": True,
                            "rating": 600}


def test_skipping_setup_keeps_the_defaults_and_doesnt_ask_again(tmp_path):
    path = tmp_path / "profile.json"
    ProfileStore(path).finish()
    assert ProfileStore(path).profile == Profile(finished=True)


@pytest.mark.parametrize("answers", [
    {"minutes": 15}, {"minutes": "20"}, {"minutes": 20.0}, {"days": 0}, {"days": True}, {"level": "master"},
    {"focus": None}, {"name": "x"}, {"minutes": 30, "days": 8},
])
def test_only_real_choices_are_taken(tmp_path, answers):
    store = ProfileStore(tmp_path / "profile.json")
    with pytest.raises(ValueError):
        store.update(**answers)
    assert store.profile == Profile() and not store.path.exists()


@pytest.mark.parametrize("text", ["", "{\"level\": \"clu", "[]", "null"])
def test_an_unreadable_file_means_asking_again(tmp_path, text):
    path = tmp_path / "profile.json"
    path.write_text(text)
    assert ProfileStore(path).profile == Profile()


def test_one_bad_answer_doesnt_lose_the_others(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps({"level": "club", "minutes": 25, "days": 6, "extra": 1, "finished": True}))
    assert ProfileStore(path).profile == Profile("club", 20, 6, "blunders", finished=True)


def test_the_options_are_what_the_store_accepts(tmp_path):
    offered = options()
    json.dumps(offered)
    store = ProfileStore(tmp_path / "profile.json")
    for name, choices in (("level", [c["id"] for c in offered["levels"]]), ("minutes", offered["minutes"]),
                          ("days", offered["days"]), ("focus", [c["id"] for c in offered["focuses"]])):
        for choice in choices:
            assert getattr(store.update(**{name: choice}), name) == choice
    assert len(LEVELS) == 3 and len(FOCUSES) == 5 and MINUTES == (10, 20, 30, 45, 60) and len(DAYS) == 7
    assert [level.rating for level in LEVELS] == sorted(level.rating for level in LEVELS)
