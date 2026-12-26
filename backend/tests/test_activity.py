from datetime import UTC, datetime, timedelta

import pytest

from app.activity import ActivityLog, local_day
from app.storage import read_json, write_json


def test_records_are_kept_and_read_back(tmp_path):
    now = [datetime(2026, 12, 1, 9, tzinfo=UTC)]
    log = ActivityLog(tmp_path / "activity.jsonl", clock=lambda: now[0])
    log.add("tactic", ok=True, seconds=12.34, puzzle="abc", themes=["fork"], mode="rated", rating=1210)
    now[0] += timedelta(days=2)
    log.add("game", ok=None, result="draw", opponent="Casual")

    again = ActivityLog(tmp_path / "activity.jsonl")
    assert again.records() == log.records()
    assert [r["kind"] for r in again.records()] == ["tactic", "game"]
    first = again.records(kinds=["tactic"])[0]
    assert first["seconds"] == 12.3 and first["detail"]["themes"] == ["fork"]
    assert [r["kind"] for r in again.records(since=local_day(first["at"]) + timedelta(days=1))] == ["game"]


def test_a_line_cut_short_loses_only_itself(tmp_path):
    path = tmp_path / "activity.jsonl"
    log = ActivityLog(path)
    log.add("lesson", ok=True, lesson="one")
    with path.open("a") as file:
        file.write('{"at": "2026-12-01T09:00:00+00:00", "ki')
    log = ActivityLog(path)
    log.add("lesson", ok=True, lesson="two")
    assert [r["detail"]["lesson"] for r in ActivityLog(path).records()] == ["one", "two"]


def test_a_line_that_makes_no_sense_is_skipped(tmp_path):
    path = tmp_path / "activity.jsonl"
    good = '{"at": "2026-12-01T09:00:00+00:00", "kind": "lesson", "ok": true, "seconds": null, "detail": {}}'
    path.write_text("\n".join([good, '{"at": "yesterday", "kind": "lesson", "detail": {}}', '{"at": 5, "kind": "lesson", "detail": {}}',
                               '{"kind": "lesson"}', "[]", "7", '{"at": "2026-12-01T09:00:00+00:00", "kind": "?", "detail": {}}', good]))
    assert len(ActivityLog(path).records()) == 2


def test_unknown_kinds_are_refused(tmp_path):
    with pytest.raises(ValueError):
        ActivityLog(tmp_path / "a.jsonl").add("nonsense")


def test_json_files_are_replaced_whole(tmp_path):
    path = tmp_path / "deep" / "x.json"
    assert read_json(path, {"none": True}) == {"none": True}
    write_json(path, {"a": "é"})
    write_json(path, {"a": 2})
    assert read_json(path, None) == {"a": 2}
    assert [p.name for p in path.parent.iterdir()] == ["x.json"]


def test_a_line_cut_in_the_middle_of_a_letter_loses_only_itself(tmp_path):
    path = tmp_path / "activity.jsonl"
    ActivityLog(path).add("lesson", ok=True, lesson="one")
    with path.open("ab") as file:
        file.write('{"at": "2026-12-01T09:00:00+00:00", "kind": "game", "detail": {"opponent": "Zoé'.encode()[:-1])
    log = ActivityLog(path)
    log.add("lesson", ok=True, lesson="two")
    assert [r["detail"]["lesson"] for r in ActivityLog(path).records()] == ["one", "two"]
