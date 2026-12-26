"""The daily copy of the student's files."""

import zipfile
from datetime import date

from app import backup


def _progress(tmp_path):
    progress = tmp_path / "progress"
    (progress / "courses").mkdir(parents=True)
    (progress / "tactics.json").write_text('{"rating": 1200}')
    (progress / "courses" / "ponziani.json").write_text("{}")
    (progress / "tactics.json.abc.tmp").write_text("half")
    return progress


def test_a_copy_a_day_with_everything_but_the_copies(tmp_path):
    progress = _progress(tmp_path)
    made = backup.daily(progress, date(2026, 12, 27))
    assert made == progress / "backups" / "progress-2026-12-27.zip"
    with zipfile.ZipFile(made) as archive:
        assert sorted(archive.namelist()) == ["courses/ponziani.json", "tactics.json"]
        assert archive.read("tactics.json") == b'{"rating": 1200}'
    # The same day again makes nothing new, and the next day's copy doesn't hold the first.
    assert backup.daily(progress, date(2026, 12, 27)) is None
    second = backup.daily(progress, date(2026, 12, 28))
    with zipfile.ZipFile(second) as archive:
        assert not any(name.startswith("backups") for name in archive.namelist())


def test_old_copies_go_and_nothing_else_does(tmp_path):
    progress = _progress(tmp_path)
    kept_by_hand = progress / "backups" / "2026-12-26"
    kept_by_hand.mkdir(parents=True)
    (kept_by_hand / "puzzles.json").write_text("[]")
    for day in range(1, 6):
        backup.daily(progress, date(2026, 12, day), keep=3)
    assert [c["day"] for c in backup.copies(progress)] == ["2026-12-05", "2026-12-04", "2026-12-03"]
    assert (kept_by_hand / "puzzles.json").exists()


def test_nothing_to_copy_makes_nothing(tmp_path):
    assert backup.daily(tmp_path / "nowhere", date(2026, 12, 27)) is None
    assert not (tmp_path / "nowhere").exists()
    assert backup.copies(tmp_path / "nowhere") == []


def test_the_zip_to_download(tmp_path):
    progress = _progress(tmp_path)
    with zipfile.ZipFile(__import__("io").BytesIO(backup.archive(progress))) as archive:
        assert sorted(archive.namelist()) == ["courses/ponziani.json", "tactics.json"]
