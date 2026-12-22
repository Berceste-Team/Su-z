"""Measurement-only mode (#81): recording goes on, no automatic irrigation request is sent."""

from datetime import datetime, timedelta, timezone
import os
import sqlite3
import subprocess
import sys
from threading import Event, Thread

import pytest

from app.control.commands import CommandSender, IrrigationRequest
from app.mode import main
from app.storage.commands import SQLiteCommandLog
from app.storage.mode import MeasurementOnlyActive, SQLiteModeLog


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


@pytest.mark.parametrize("value, at", [(1, T0), ("on", T0), (True, datetime(2026, 12, 21))])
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


# --- one lock for a mode change and a send (Hilal's review of #83) ---

def test_a_send_is_refused_in_measurement_only_mode(modes):
    with modes.sending():
        pass
    modes.set_measurement_only(True, at=T0)
    with pytest.raises(MeasurementOnlyActive):
        with modes.sending():
            pytest.fail("must not get here")


def test_the_mode_change_waits_for_a_request_that_is_being_sent(tmp_path, modes):
    """Once the command reports the new mode, no request is on its way (two processes)."""
    path = tmp_path / "suiz.sqlite"
    log = SQLiteCommandLog(path)
    log.initialize()
    calling, answer = Event(), Event()

    class SlowBridge:
        def call(self, *args):
            calling.set()
            assert answer.wait(20)
            return "OK"

    sender = CommandSender(SlowBridge(), log, is_synthetic=False)
    sending = Thread(target=sender.irrigate, args=(IrrigationRequest("A", 335, 39),),
                     kwargs={"gate": modes.sending})
    sending.start()
    assert calling.wait(20)
    command = subprocess.Popen(
        [sys.executable, "-m", "app.mode", "measurement-only", "--database", str(path)])
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            command.wait(1.5)
        assert modes.measurement_only() is False
        released_at = datetime.now(timezone.utc)
        answer.set()
        assert command.wait(20) == 0
    finally:
        answer.set()
        command.kill()
        sending.join(20)
    assert modes.measurement_only() is True
    assert modes.read()[0].changed_at >= released_at  # the time the mode really began
    assert log.read()[0].answer == "OK"


def test_a_change_that_cannot_get_the_lock_is_reported_as_not_made(tmp_path, modes, monkeypatch, capsys):
    monkeypatch.setattr("app.storage.mode.LOCK_TIMEOUT_S", 0.1)
    with modes.sending():
        assert main(["measurement-only", "--database", str(tmp_path / "suiz.sqlite")]) == 1
    assert "not changed" in capsys.readouterr().err
    assert modes.measurement_only() is False


def test_nothing_is_sent_when_the_lock_is_taken(tmp_path, modes, monkeypatch):
    monkeypatch.setattr("app.storage.mode.LOCK_TIMEOUT_S", 0.1)
    log = SQLiteCommandLog(tmp_path / "suiz.sqlite")
    log.initialize()
    calls = []

    class Bridge:
        def call(self, *args):
            calls.append(args)
            return "OK"

    sender = CommandSender(Bridge(), log, is_synthetic=False)
    with modes.sending():
        with pytest.raises(sqlite3.OperationalError):
            sender.irrigate(IrrigationRequest("A", 335, 39), gate=modes.sending)
    assert calls == []
    assert log.read()[0].error.startswith("not sent")
    sender.irrigate(IrrigationRequest("A", 335, 39), gate=modes.sending)  # the lock is free again
    assert len(calls) == 1


def test_a_lock_file_without_write_permission_blocks_sending(tmp_path, modes):
    """SQLite opens such a file read-only and would report a lock that excludes nobody."""
    lock = tmp_path / "suiz.sqlite.mode-lock"
    with modes.sending():
        pass
    lock.chmod(0o444)
    if os.access(lock, os.W_OK):
        pytest.skip("this user may write any file")
    try:
        with pytest.raises(sqlite3.OperationalError):
            with modes.sending():
                pytest.fail("must not get here")
        with pytest.raises(sqlite3.OperationalError):
            modes.set_measurement_only(True)
    finally:
        lock.chmod(0o666)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_the_lock_file_can_be_shared_by_the_container_and_the_board_user(tmp_path, modes):
    previous = os.umask(0o077)
    try:
        with modes.sending():
            pass
    finally:
        os.umask(previous)
    assert (tmp_path / "suiz.sqlite.mode-lock").stat().st_mode & 0o777 == 0o666


def test_command_line_reports_a_lock_file_it_cannot_create(tmp_path, modes, monkeypatch, capsys):
    def denied(self, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr("pathlib.Path.touch", denied)
    assert not (tmp_path / "suiz.sqlite.mode-lock").exists()
    assert main(["measurement-only", "--database", str(tmp_path / "suiz.sqlite")]) == 1
    error = capsys.readouterr().err
    assert "Permission denied" in error and "not changed" in error
    assert modes.measurement_only() is False


def test_command_line_reports_an_existing_lock_file_it_cannot_write(tmp_path, modes, capsys):
    lock = tmp_path / "suiz.sqlite.mode-lock"
    with modes.sending():
        pass
    lock.chmod(0o444)
    if os.access(lock, os.W_OK):
        pytest.skip("this user may write any file")
    try:
        assert main(["measurement-only", "--database", str(tmp_path / "suiz.sqlite")]) == 1
    finally:
        lock.chmod(0o666)
    assert "not changed" in capsys.readouterr().err
    assert modes.measurement_only() is False


def test_command_line_reports_a_folder_it_cannot_open(tmp_path, monkeypatch, capsys):
    def denied(self, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr("pathlib.Path.is_file", denied)
    assert main(["status", "--database", str(tmp_path / "suiz.sqlite")]) == 1
    assert "Permission denied" in capsys.readouterr().err


def test_a_stored_change_is_never_reported_as_not_made(tmp_path, modes, monkeypatch, capsys):
    store = SQLiteModeLog.set_measurement_only

    def store_then_break_reading(self, value, **kwargs):
        store(self, value, **kwargs)
        monkeypatch.setattr(SQLiteModeLog, "read", broken)

    def broken(self):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(SQLiteModeLog, "set_measurement_only", store_then_break_reading)
    assert main(["measurement-only", "--database", str(tmp_path / "suiz.sqlite")]) == 1
    error = capsys.readouterr().err
    assert "not changed" not in error
    assert "mode set to measurement-only" in error


def test_an_error_while_sending_frees_the_lock(modes, monkeypatch):
    monkeypatch.setattr("app.storage.mode.LOCK_TIMEOUT_S", 0.1)
    with pytest.raises(RuntimeError):
        with modes.sending():
            raise RuntimeError("bridge")
    with modes.sending():
        pass


def test_a_change_waits_for_a_send_that_waited_for_the_database():
    """A send holds the lock while it reads the mode and calls the Bridge (#72).

    During a backup that read may wait the whole database timeout; a change must
    still outlast it plus one Bridge call instead of failing.
    """
    from app.storage import mode
    from app.storage.sqlite import BUSY_TIMEOUT_S

    assert mode.LOCK_TIMEOUT_S >= BUSY_TIMEOUT_S + 30
