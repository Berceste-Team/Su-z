"""Restart the App when no reading arrives (python -m app.keepalive, on the board's Linux)."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess

import pytest

from app import keepalive
from app.storage.measurement import Measurement
from app.storage.mode import SQLiteModeLog
from app.storage.sqlite import SQLiteMeasurementStore

T0 = datetime(2026, 12, 25, 8, 0, tzinfo=timezone.utc)
INSTALLER = Path(__file__).resolve().parents[1] / "scripts" / "install-keepalive.sh"


class Board:
    def __init__(self, tmp_path):
        self.app = tmp_path / "suiz"
        (self.app / "data").mkdir(parents=True)
        self.path = self.app / "data" / "suiz.sqlite"
        self.store = SQLiteMeasurementStore(self.path)
        self.store.initialize()
        self.modes = SQLiteModeLog(self.path)
        self.modes.initialize()
        self.minute, self.boot, self.calls, self.failing, self.rows = 5, "boot-1", [], (), 0

    def reading(self, *, at=None, is_synthetic=False):
        self.rows += 1
        self.store.save(Measurement(
            bed_id="A", source="test", timestamp=at or T0 + timedelta(minutes=self.rows),
            is_synthetic=is_synthetic, sensors={"soil_5cm_adc": 2000}))

    def execute(self, command, timeout):
        self.calls.append(command[1:])
        if command[2] in self.failing:
            raise subprocess.TimeoutExpired(command, timeout)
        return 0

    def check(self, minute=None):
        """One timer run at this minute since the board's boot."""
        self.minute = self.minute if minute is None else minute
        return keepalive.main(
            ["--app-dir", str(self.app), "--cli", "arduino-app-cli"],
            uptime=lambda: self.minute * 60.0, boot_id=lambda: self.boot, execute=self.execute)

    @property
    def starts(self):
        return self.calls.count(["app", "start", "user:suiz"])


@pytest.fixture
def board(tmp_path):
    return Board(tmp_path)


def test_fresh_readings_leave_the_app_alone(board):
    for minute in range(5, 200, 2):
        board.reading()
        assert board.check(minute) == 0
    assert board.calls == []


def test_ten_minutes_without_a_reading_restart_the_app_once(board):
    board.reading()
    board.check(5)
    board.check(14)
    assert board.calls == []
    board.check(15)
    assert board.calls == [["app", "stop", "user:suiz"], ["app", "start", "user:suiz"]]
    board.check(17)
    board.check(34)
    assert board.starts == 1


def test_repeated_failures_are_retried_with_longer_pauses(board):
    board.reading()
    for minute in range(5, 15 + 24 * 60, 2):
        board.check(minute)
    assert 12 <= board.starts <= 16  # three at 20 minutes, then every 2 hours
    board.reading()
    board.check()
    starts = board.starts
    board.check(board.minute + 10)
    assert board.starts == starts + 1  # a new outage starts from the beginning


def test_nothing_happens_in_measurement_only_mode(board):
    board.reading()
    board.check(5)
    board.modes.set_measurement_only(True)
    board.check(300)
    assert board.calls == []
    board.modes.set_measurement_only(False)
    board.check(302)
    assert board.calls == []  # ten minutes for the App to be started by hand
    board.check(311)
    assert board.starts == 1


def test_a_switch_to_measurement_only_during_the_stop_cancels_the_start(board):
    board.reading()
    board.check(5)
    execute = board.execute

    def switch(command, timeout):
        board.modes.set_measurement_only(True)
        return execute(command, timeout)

    board.execute = switch
    assert board.check(15) == 0
    assert board.calls == [["app", "stop", "user:suiz"]]


def test_after_a_power_cut_the_app_gets_ten_minutes(board):
    board.reading()
    board.check(500)
    board.boot = "boot-2"
    board.check(1)
    board.check(9)
    assert board.calls == []
    board.check(11)
    assert board.starts == 1


def test_the_wall_clock_does_not_matter(board):
    board.reading(at=T0 + timedelta(days=400))
    board.check(5)
    board.reading(at=T0 - timedelta(days=30))
    board.check(14)
    board.check(23)
    assert board.calls == []
    board.check(24)
    assert board.starts == 1


def test_synthetic_rows_are_no_sign_of_life(board):
    board.reading()
    board.check(5)
    board.reading(is_synthetic=True)
    board.check(15)
    assert board.starts == 1


def test_a_failed_stop_does_not_prevent_the_start(board):
    board.reading()
    board.check(5)
    board.failing = ("stop",)
    assert board.check(15) == 0
    assert board.starts == 1


def test_a_failed_start_is_reported_and_tried_later(board, capsys):
    board.reading()
    board.check(5)
    board.failing = ("start",)
    assert board.check(15) == 1
    assert "failed" in capsys.readouterr().err
    board.check(17)
    assert board.starts == 1
    board.check(35)
    assert board.starts == 2


def test_a_missing_or_broken_database_changes_nothing(board, capsys):
    board.path.write_bytes(b"not a database" * 100)
    assert board.check(5) == 1 and board.check(50) == 1
    board.path.unlink()
    assert board.check(100) == 1
    assert board.calls == [] and not board.path.exists()
    assert "keepalive" in capsys.readouterr().err


def test_a_broken_state_file_starts_a_new_ten_minutes(board):
    board.reading()
    board.check(5)
    (board.app / "data" / "keepalive.json").write_text("{")
    board.check(15)
    assert board.calls == []
    board.check(25)
    assert board.starts == 1


@pytest.mark.skipif(os.name == "nt", reason="the installer runs in Bash on the board")
@pytest.mark.parametrize("linger, enable_code, run_code, ok", [
    ("yes", 0, 0, True), ("no", 0, 0, False), ("yes", 1, 0, False), ("yes", 0, 1, False)])
def test_the_installer_writes_and_starts_the_timer(tmp_path, linger, enable_code, run_code, ok):
    app = tmp_path / "ArduinoApps" / "suiz"
    (app / "python" / "app").mkdir(parents=True)
    (app / "python" / "app" / "keepalive.py").write_text("")
    binary = tmp_path / "bin"
    binary.mkdir()
    log = tmp_path / "log"
    for name in ("systemctl", "arduino-app-cli", "loginctl"):
        (binary / name).write_text(
            f'#!/bin/sh\necho "{name} $*" >> "$LOG"\n'
            f'case "{name} $1" in "loginctl show-user") echo "{linger}";;\n'
            f'"loginctl enable-linger") exit {enable_code};; esac\n'
            f'case "$*" in "--user start suiz-keepalive.service") exit {run_code};; esac\n')
        (binary / name).chmod(0o755)
    env = {**os.environ, "HOME": str(tmp_path), "LOG": str(log), "USER": "arduino",
           "PATH": str(binary) + os.pathsep + os.environ["PATH"]}
    result = subprocess.run(["bash", str(INSTALLER)], env=env, capture_output=True, text=True)
    units = tmp_path / ".config" / "systemd" / "user"
    service = (units / "suiz-keepalive.service").read_text()
    assert f"--app-dir {app}" in service and f"--cli {binary / 'arduino-app-cli'}" in service
    assert "OnUnitActiveSec=2min" in (units / "suiz-keepalive.timer").read_text()
    calls = log.read_text()
    assert "enable --now suiz-keepalive.timer" in calls
    assert "arduino-app-cli properties set default user:suiz" in calls
    assert (result.returncode == 0) == ok
    assert ("Keepalive installed" in result.stdout) == ok
    assert ("sudo loginctl enable-linger" in result.stderr) == (linger == "no" or enable_code == 1)
