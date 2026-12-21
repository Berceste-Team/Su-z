"""Measurement-only mode (#81): recording goes on, no automatic irrigation request is sent."""

from datetime import datetime, timedelta, timezone

import pytest

from app.mode import main
from app.storage.mode import SQLiteModeLog


T0 = datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


@pytest.fixture
def modes(tmp_path):
    log = SQLiteModeLog(tmp_path / "suiz.sqlite")
    log.initialize()
    return log


def test_a_new_database_is_in_normal_mode(modes):
    assert modes.measurement_only() is False
    assert modes.measurement_only_during(T0, T0 + HOUR) is False
    assert modes.read() == []


def test_the_mode_and_its_changes_survive_a_restart(tmp_path, modes):
    assert modes.set_measurement_only(True, at=T0) is True
    reopened = SQLiteModeLog(tmp_path / "suiz.sqlite")
    reopened.initialize()
    assert reopened.measurement_only() is True
    assert reopened.set_measurement_only(False, at=T0 + HOUR) is True
    assert modes.measurement_only() is False
    assert [(c.changed_at, c.measurement_only) for c in modes.read()] == [
        (T0, True), (T0 + HOUR, False),
    ]


def test_setting_the_same_mode_again_keeps_the_first_time(modes):
    assert modes.set_measurement_only(False, at=T0) is False  # already normal
    modes.set_measurement_only(True, at=T0)
    assert modes.set_measurement_only(True, at=T0 + HOUR) is False
    assert [c.changed_at for c in modes.read()] == [T0]


@pytest.mark.parametrize("start, end, expected", [
    (-3, -1, False),   # before
    (-1, 0, True),     # it starts at the end of the span
    (0, 1, True),
    (0.5, 0.6, True),  # inside
    (-1, 5, True),     # around
    (2, 3, False),     # back to normal at the start: a new slot is a normal one
    (3, 4, False),
])
def test_measurement_only_during_a_span(modes, start, end, expected):
    modes.set_measurement_only(True, at=T0)
    modes.set_measurement_only(False, at=T0 + 2 * HOUR)
    assert modes.measurement_only_during(T0 + start * HOUR, T0 + end * HOUR) is expected


def test_an_active_mode_has_no_end_yet(modes):
    modes.set_measurement_only(True, at=T0)
    assert modes.measurement_only_during(T0 + 50 * HOUR, T0 + 51 * HOUR) is True
    assert modes.measurement_only_during(T0 - 2 * HOUR, T0 - HOUR) is False


def test_every_period_counts(modes):
    for hours, on in ((0, True), (1, False), (5, True), (6, False)):
        modes.set_measurement_only(on, at=T0 + hours * HOUR)
    assert modes.measurement_only_during(T0, T0) is True
    assert modes.measurement_only_during(T0 + 2 * HOUR, T0 + 3 * HOUR) is False
    assert modes.measurement_only_during(T0 + 4 * HOUR, T0 + 5.5 * HOUR) is True


@pytest.mark.parametrize("value, at", [(1, T0), ("on", T0), (True, datetime(2026, 12, 21)), (True, None)])
def test_invalid_changes_are_rejected(modes, value, at):
    with pytest.raises(ValueError):
        modes.set_measurement_only(value, at=at)
    assert modes.read() == []


def test_command_line_switches_and_shows_the_mode(tmp_path, capsys):
    path = tmp_path / "suiz.sqlite"
    SQLiteModeLog(path).initialize()
    before = datetime.now(timezone.utc)
    assert main(["measurement-only", "--database", str(path)]) == 0
    assert SQLiteModeLog(path).measurement_only() is True
    assert before <= SQLiteModeLog(path).read()[0].changed_at <= datetime.now(timezone.utc)
    assert "measurement-only" in capsys.readouterr().out

    assert main(["status", "--database", str(path)]) == 0
    assert "measurement-only" in capsys.readouterr().out
    assert len(SQLiteModeLog(path).read()) == 1

    assert main(["normal", "--database", str(path)]) == 0
    assert SQLiteModeLog(path).measurement_only() is False
    assert capsys.readouterr().out.startswith("Mode: normal")


def test_command_line_works_on_a_database_from_before_this_feature(tmp_path):
    path = tmp_path / "suiz.sqlite"
    path.touch()
    assert main(["measurement-only", "--database", str(path)]) == 0
    assert SQLiteModeLog(path).measurement_only() is True


def test_command_line_does_not_create_a_database_at_a_wrong_path(tmp_path, capsys):
    path = tmp_path / "typo.sqlite"
    assert main(["measurement-only", "--database", str(path)]) == 1
    assert not path.exists()
    assert "does not exist" in capsys.readouterr().err


def test_command_line_reports_a_database_error(tmp_path, capsys):
    path = tmp_path / "suiz.sqlite"
    path.write_bytes(b"this is not a SQLite file" * 100)
    assert main(["measurement-only", "--database", str(path)]) == 1
    assert "not changed" in capsys.readouterr().err
