"""One supervised pump run for the M2/E3 checks (#88): python -m app.pump_check."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import sqlite3

import pytest

from app import pump_check, settings
from app.ingest.contract import IrrigationResult
from app.storage.commands import SQLiteCommandLog
from app.storage.events import SQLiteEventLog
from app.storage.mode import SQLiteModeLog


class FakeBridge:
    """Answers like the MCU; an accepted run stores its result as the runtime would."""

    def __init__(self, path, answer="OK", result=("done", "OK", 25100, 336)):
        self.path, self.answer, self.result, self.calls = path, answer, result, []

    def call(self, name, *args):
        self.calls.append((name, *args))
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer == "OK" and self.result:
            _, req_id, bed, _, _ = args
            SQLiteEventLog(self.path).save_result(
                IrrigationResult(1, req_id, bed, *self.result),
                received_at=datetime.now(timezone.utc), is_synthetic=False)
        return self.answer


@pytest.fixture(autouse=True)
def pumps_installed(monkeypatch):
    """The checks below need pumps: the packaged settings with advisory mode off."""
    monkeypatch.setattr(pump_check, "load_settings",
                        lambda: replace(settings.load_settings(), advisory=False))


def test_nothing_is_sent_in_advisory_mode(path, capsys, monkeypatch):
    """B2 (#103): the packaged settings have no pumps, so even a supervised run is refused."""
    monkeypatch.setattr(pump_check, "load_settings", settings.load_settings)
    bridge = FakeBridge(path)
    assert run(path, bridge, "--bed", "A", "--ml", "170") == 1
    assert bridge.calls == []
    assert SQLiteCommandLog(path).read() == []
    assert "advisory mode" in capsys.readouterr().err


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "suiz.sqlite"
    for log in (SQLiteModeLog, SQLiteCommandLog, SQLiteEventLog):
        log(path).initialize()
    SQLiteModeLog(path).set_measurement_only(True)
    return path


def run(path, bridge, *options, sleep=lambda _s: None):
    return pump_check.main(
        ["--database", str(path), *options], bridge=lambda: bridge, sleep=sleep)


def test_one_request_is_sent_and_its_result_shown(path, capsys):
    bridge = FakeBridge(path)
    assert run(path, bridge, "--bed", "A", "--ml", "170") == 0
    assert bridge.calls == [("suiz_irrigate", 1, 1, "A", 335, 60)]  # 0.170 L x 1971
    out = capsys.readouterr().out
    assert "done / OK" in out and "25.1 s" in out and "336 pulses" in out
    [command] = SQLiteCommandLog(path).read()
    assert (command.answer, command.target_pulses) == ("OK", 335)


def test_run_time_can_be_shortened_for_the_time_limit_check(path, capsys):
    bridge = FakeBridge(path, result=("aborted", "MAX_RUNTIME", 10000, 60))
    assert run(path, bridge, "--bed", "B", "--ml", "170", "--max-run-s", "10") == 0
    assert bridge.calls[0][3:] == ("B", 322, 10)
    assert "aborted / MAX_RUNTIME" in capsys.readouterr().out


def test_nothing_is_sent_in_normal_mode(path, capsys):
    SQLiteModeLog(path).set_measurement_only(False)
    bridge = FakeBridge(path)
    assert run(path, bridge, "--bed", "A", "--ml", "170") == 1
    assert bridge.calls == [] and SQLiteCommandLog(path).read() == []
    assert "measurement-only" in capsys.readouterr().err


def test_a_refusal_is_reported_and_not_retried(path, capsys):
    bridge = FakeBridge(path, answer="MIN_INTERVAL")
    assert run(path, bridge, "--bed", "A", "--ml", "170") == 1
    assert len(bridge.calls) == 1
    assert "MIN_INTERVAL" in capsys.readouterr().err


def test_an_unclear_call_warns_that_the_pump_may_run(path, capsys):
    bridge = FakeBridge(path, answer=TimeoutError("no answer"))
    assert run(path, bridge, "--bed", "A", "--ml", "170") == 1
    assert len(bridge.calls) == 1
    assert "may be running" in capsys.readouterr().err


def test_a_missing_result_is_reported_after_a_bounded_wait(path, capsys):
    slept = []
    bridge = FakeBridge(path, result=None)
    assert run(path, bridge, "--bed", "A", "--ml", "170", "--max-run-s", "10",
               sleep=slept.append) == 1
    assert 10 < sum(slept) <= 30
    assert "no result" in capsys.readouterr().err


@pytest.mark.parametrize("options", [
    ("--bed", "C", "--ml", "170"),
    ("--bed", "A", "--ml", "0"),
    ("--bed", "A", "--ml", "nan"),
    ("--bed", "A", "--ml", "501"),
    ("--bed", "A", "--ml", "170", "--max-run-s", "0"),
    ("--bed", "A", "--ml", "170", "--max-run-s", "61"),
])
def test_bad_options_are_refused(path, options):
    bridge = FakeBridge(path)
    with pytest.raises(SystemExit):
        run(path, bridge, *options)
    assert bridge.calls == []


def test_a_wrong_database_path_is_not_created(tmp_path, capsys):
    path = tmp_path / "typo.sqlite"
    assert run(path, FakeBridge(path), "--bed", "A", "--ml", "170") == 1
    assert not path.exists()
    assert "does not exist" in capsys.readouterr().err


def test_without_the_board_libraries_nothing_is_logged(path, capsys):
    def no_bridge():
        raise ImportError("No module named 'arduino'")
    assert pump_check.main(
        ["--database", str(path), "--bed", "A", "--ml", "170"], bridge=no_bridge) == 1
    assert SQLiteCommandLog(path).read() == []


def test_the_mode_cannot_change_while_the_request_is_sent(path):
    held = []

    class Watching(FakeBridge):
        def call(self, name, *args):
            try:
                with closing(sqlite3.connect(f"{path}.mode-lock", timeout=0)) as other:
                    other.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError:
                held.append(True)
            return super().call(name, *args)

    assert run(path, Watching(path), "--bed", "A", "--ml", "170") == 0
    assert held == [True]


def test_nothing_is_sent_if_normal_mode_returns_just_before(path, capsys, monkeypatch):
    reserve = SQLiteCommandLog.reserve

    def switch_then_reserve(self, *args, **kwargs):
        SQLiteModeLog(path).set_measurement_only(False)
        return reserve(self, *args, **kwargs)

    monkeypatch.setattr(SQLiteCommandLog, "reserve", switch_then_reserve)
    bridge = FakeBridge(path)
    assert run(path, bridge, "--bed", "A", "--ml", "170") == 1
    assert bridge.calls == []
    assert "measurement-only" in capsys.readouterr().err


def test_a_storage_error_after_sending_warns_that_the_pump_may_run(path, capsys, monkeypatch):
    def broken(self, req_id):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(SQLiteEventLog, "result_for", broken)
    assert run(path, FakeBridge(path), "--bed", "A", "--ml", "170") == 1
    assert "may be running" in capsys.readouterr().err


def test_a_busy_mode_lock_is_not_reported_as_a_running_pump(path, capsys, monkeypatch):
    monkeypatch.setattr("app.storage.mode.LOCK_TIMEOUT_S", 0)
    bridge = FakeBridge(path)
    with closing(sqlite3.connect(f"{path}.mode-lock", isolation_level=None)) as other:
        other.execute("BEGIN EXCLUSIVE")
        assert run(path, bridge, "--bed", "A", "--ml", "170") == 1
    err = capsys.readouterr().err
    assert bridge.calls == [] and "locked" in err and "may be running" not in err
