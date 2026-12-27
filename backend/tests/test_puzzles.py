"""The puzzle store: saving mistakes, and spaced repetition."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.puzzles import MASTERED_STREAK, PuzzleStore, due_after

EARLY = timedelta(hours=6)  # reviews come back this much before the full day is up


class Clock:
    def __init__(self):
        self.now = datetime(2026, 10, 23, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def days(self, n):
        self.now += timedelta(days=n)


def fields(**extra):
    return {
        "moves": ["e2e4", "d7d5"], "color": "white", "played": "d1g4", "played_san": "Qg4", "best": "e4d5",
        "best_san": "exd5", "grade": "blunder", "comment": "Blunder!", "opening": "Scandinavian Defense", **extra,
    }


def store(tmp_path, clock):
    return PuzzleStore(tmp_path / "puzzles.json", clock)


def test_a_new_puzzle_comes_back_the_next_day(tmp_path):
    clock = Clock()
    s = store(tmp_path, clock)
    p = s.add("position-a", **fields())
    assert s.summary() == {"total": 1, "due": 0, "mastered": 0, "next_due": p.due}
    assert s.next() is None and s.next(early=True).id == p.id  # early: the soonest one anyway
    clock.days(1)
    assert s.next().id == p.id and s.summary()["due"] == 1


def test_solving_spreads_reviews_out_and_a_miss_starts_over(tmp_path):
    clock = Clock()
    s = store(tmp_path, clock)
    pid = s.add("position-a", **fields()).id
    gaps = []
    for _ in range(MASTERED_STREAK):
        clock.days(40)
        before = clock.now
        p = s.record(pid, solved=True)
        gaps.append(datetime.fromisoformat(p.due) - before + EARLY)
    assert gaps == [timedelta(days=n) for n in (3, 7, 14, 30)]
    assert s.summary()["mastered"] == 1
    p = s.record(pid, solved=False)
    assert p.streak == 0 and p.lapses == 1 and datetime.fromisoformat(p.due) - clock.now == timedelta(days=1) - EARLY


def test_the_same_mistake_again_is_the_same_puzzle(tmp_path):
    clock = Clock()
    s = store(tmp_path, clock)
    first = s.add("position-a", **fields())
    clock.days(1)
    assert s.record(first.id, solved=True).streak == 1
    again = s.add("position-a", **fields(played="d1h5", played_san="Qh5"))
    assert again.id == first.id and s.summary()["total"] == 1
    assert again.streak == 0 and again.lapses == 1 and again.played_san == "Qh5"


def test_puzzles_are_kept_on_disk(tmp_path):
    clock = Clock()
    pid = store(tmp_path, clock).add("position-a", **fields()).id
    reloaded = store(tmp_path, clock)
    assert reloaded.get(pid).best_san == "exd5"
    assert reloaded.remove(pid) and store(tmp_path, clock).summary()["total"] == 0


def test_the_longest_overdue_comes_first(tmp_path):
    clock = Clock()
    s = store(tmp_path, clock)
    older = s.add("position-a", **fields()).id
    clock.days(1)
    s.add("position-b", **fields())
    clock.days(5)
    assert s.next().id == older


def test_all_puzzles_soonest_due_first(tmp_path):
    clock = Clock()
    s = store(tmp_path, clock)
    later = s.add("position-a", **fields()).id
    clock.days(2)
    s.record(later, solved=True)  # due in 3 days
    sooner = s.add("position-b", **fields()).id  # due tomorrow
    assert [p.id for p in s.all()] == [sooner, later]


def test_solving_one_that_isnt_due_is_only_practice(tmp_path):
    clock = Clock()
    s = store(tmp_path, clock)
    pid = s.add("position-a", **fields()).id
    clock.days(1)
    p = s.record(pid, solved=True)
    due = p.due
    for _ in range(4):
        p = s.record(pid, solved=True)
    assert (p.streak, p.due, p.reviews) == (1, due, 5) and s.summary()["mastered"] == 0
    p = s.record(pid, solved=False)  # but a miss says it isn't known after all
    assert (p.streak, p.lapses, p.due) == (0, 1, due_after(clock.now, 1))


def test_practising_a_little_earlier_each_day_finds_them_due(tmp_path):
    clock = Clock()
    s = store(tmp_path, clock)
    pid = s.add("position-a", **fields()).id
    clock.now += timedelta(hours=23)
    assert s.next().id == pid


@pytest.mark.parametrize("damaged", ["", '{"version": 1, "puz', "[]", '{"puzzles": [{"id": "a"}]}', '{"puzzles": 5}'])
def test_a_damaged_file_is_set_aside(tmp_path, damaged):
    (tmp_path / "puzzles.json").write_text(damaged)
    s = store(tmp_path, Clock())
    assert s.all() == []
    s.add("position-a", **fields())
    assert len(store(tmp_path, Clock()).all()) == 1
    [kept] = tmp_path.glob("puzzles.json.damaged-*")
    assert kept.read_text() == damaged


def test_a_field_from_a_newer_version_is_ignored(tmp_path):
    pid = store(tmp_path, Clock()).add("position-a", **fields()).id
    path = tmp_path / "puzzles.json"
    data = json.loads(path.read_text())
    data["puzzles"][0]["stars"] = 3
    path.write_text(json.dumps(data))
    assert store(tmp_path, Clock()).get(pid).best_san == "exd5"


def test_a_puzzle_from_a_set_position(tmp_path):
    clock, fen = Clock(), "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 23"
    pid = store(tmp_path, clock).add("position-a", **fields(moves=[], fen=fen)).id
    assert store(tmp_path, clock).get(pid).fen == fen
    # Reached again in a normal game, it's still one puzzle, kept as it was first come to.
    again = store(tmp_path, clock).add("position-a", **fields(fen=None))
    assert again.id == pid and again.lapses == 1 and (again.fen, again.moves) == (fen, [])


def test_puzzles_from_before_set_positions(tmp_path):
    clock = Clock()
    first = store(tmp_path, clock).add("position-a", **fields())
    path = tmp_path / "puzzles.json"
    old = json.loads(path.read_text())
    del old["puzzles"][0]["fen"]
    path.write_text(json.dumps(old))
    assert store(tmp_path, clock).all() == [first] and first.fen is None
    assert not list(tmp_path.glob("*damaged*")) and json.loads(path.read_text()) == old
