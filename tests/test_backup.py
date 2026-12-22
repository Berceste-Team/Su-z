"""Daily whole-database backup and restore (#72). All data here is synthetic."""

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import sqlite3
import threading

import pytest

from app.ingest.contract import IrrigationResult, Safety
from app.storage import backup as backup_module
from app.storage.backup import KEEP_DAYS, backup_database, run_daily_backup
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import Decision, SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.measurement import Measurement
from app.storage.mode import SQLiteModeLog
from app.storage.sqlite import SQLiteMeasurementStore

DAY = date(2026, 12, 22)
T0 = datetime(2026, 12, 22, 5, 5, tzinfo=timezone.utc)


def measurement(minute: int, bed: str = "A") -> Measurement:
    return Measurement(bed, T0 + timedelta(minutes=minute), "uno-q-bridge", True,
                       {"soil_5cm_adc": 2000 + minute, "soil_10cm_adc": None, "seq": minute})


@pytest.fixture
def database(tmp_path) -> Path:
    """A runtime database with a row in every table, plus a table added later (#83)."""
    path = tmp_path / "data" / "suiz.sqlite"
    path.parent.mkdir()
    store = SQLiteMeasurementStore(path)
    store.initialize()
    commands = SQLiteCommandLog(path)
    commands.initialize()
    decisions = SQLiteDecisionLog(path)
    decisions.initialize()
    events = SQLiteEventLog(path)
    events.initialize()
    for minute in range(3):
        store.save(measurement(minute))
    decision_id = decisions.record(Decision(
        decided_at=T0, bed="A", policy="timer", action="irrigate", state=None, dose_mm=1.0,
        reason="synthetic test dose", inputs={"slot": T0.isoformat()}, confidence=None,
        shadow=False, is_synthetic=True))
    req_id = commands.reserve(kind="irrigate", bed="A", target_pulses=335, max_run_s=39,
                              sent_at=T0, is_synthetic=True)
    decisions.attach_command(decision_id, req_id)
    commands.record_result(req_id, answer="OK", error=None)
    events.save_result(IrrigationResult(1, req_id, "A", "done", "OK", 25000, 335),
                       received_at=T0 + timedelta(seconds=30), is_synthetic=True)
    events.save_safety(Safety(1, "B", "TANK_LOW", 1000), received_at=T0, is_synthetic=True)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE mode_changes (changed_at_utc TEXT, measurement_only INTEGER)")
        connection.execute("INSERT INTO mode_changes VALUES (?, 1)", (T0.isoformat(),))
    return path


def older_backups(directory: Path, count: int) -> list[Path]:
    """count backups of the days before DAY, oldest first."""
    directory.mkdir(exist_ok=True)
    paths = [directory / f"suiz-{(DAY - timedelta(days=back)).isoformat()}.sqlite"
             for back in range(count, 0, -1)]
    for path in paths:
        path.write_bytes(b"older backup")
    return paths


def dump(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as connection:
        return list(connection.iterdump())


def user_tables(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as connection:
        return {name for name, in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def test_backup_is_a_complete_checked_copy_named_by_day(database, tmp_path):
    directory = tmp_path / "data" / "backup"
    path = backup_database(database, directory, DAY)
    assert path == directory / "suiz-2026-12-22.sqlite"
    assert user_tables(path) == {
        "measurements", "commands", "decisions", "decision_commands",
        "irrigation_results", "safety_events", "mode_changes"}
    assert dump(path) == dump(database)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert [entry.name for entry in directory.iterdir()] == [path.name]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_backup_is_readable_by_the_board_user_under_a_strict_umask(database, tmp_path):
    previous = os.umask(0o077)
    try:
        path = backup_database(database, tmp_path / "backup", DAY)
    finally:
        os.umask(previous)
    assert path.stat().st_mode & 0o777 == 0o644
    assert path.parent.stat().st_mode & 0o777 == 0o755  # the folder must be enterable too


def test_restoring_the_backup_brings_back_every_record(database, tmp_path):
    path = backup_database(database, tmp_path / "backup", DAY)
    expected = dump(database)
    database.rename(database.with_name("suiz.sqlite.broken"))  # the procedure keeps the old file
    shutil.copyfile(path, database)
    assert dump(database) == expected
    store = SQLiteMeasurementStore(database)
    assert store.read(is_synthetic=True) == [measurement(minute) for minute in range(3)]
    assert [record.answer for record in SQLiteCommandLog(database).read(is_synthetic=True)] == ["OK"]
    stored, = SQLiteDecisionLog(database).read(is_synthetic=True)
    assert stored.req_ids == (1,)
    assert len(SQLiteEventLog(database).read_results(is_synthetic=True)) == 1
    assert len(SQLiteEventLog(database).read_safety(is_synthetic=True)) == 1
    store.save(measurement(10))  # the restored file takes new records
    assert len(store.read(is_synthetic=True)) == 4


def test_backup_stays_consistent_while_the_runtime_writes(database, tmp_path):
    store = SQLiteMeasurementStore(database)
    stop = threading.Event()
    failures = []

    def write():
        minute = 100
        while not stop.is_set():
            try:
                store.save(measurement(minute, bed="B"))
            except sqlite3.Error as error:  # pragma: no cover - reported below
                failures.append(error)
            minute += 1

    writer = threading.Thread(target=write)
    writer.start()
    try:
        paths = [backup_database(database, tmp_path / "backup", DAY) for _ in range(5)]
    finally:
        stop.set()
        writer.join()
    assert failures == []
    with closing(sqlite3.connect(paths[-1])) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        backed_up = connection.execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
    assert 3 <= backed_up <= len(store.read(is_synthetic=True))


def test_a_failed_check_keeps_the_previous_backup(database, tmp_path, monkeypatch):
    directory = tmp_path / "backup"
    previous = backup_database(database, directory, DAY)
    original = previous.read_bytes()
    SQLiteMeasurementStore(database).save(measurement(50))
    monkeypatch.setattr(backup_module, "_integrity", lambda connection: "page 3: corrupt")
    with pytest.raises(sqlite3.DatabaseError, match="integrity"):
        backup_database(database, directory, DAY)
    assert previous.read_bytes() == original
    assert [entry.name for entry in directory.iterdir()] == [previous.name]


def test_a_failed_check_never_removes_an_older_backup(database, tmp_path, monkeypatch):
    directory = tmp_path / "backup"
    old = older_backups(directory, KEEP_DAYS)  # one more would make the oldest due
    monkeypatch.setattr(backup_module, "_integrity", lambda connection: "page 3: corrupt")
    with pytest.raises(sqlite3.DatabaseError):
        backup_database(database, directory, DAY)
    assert sorted(directory.iterdir()) == old


def test_a_copy_missing_a_table_is_rejected(database, tmp_path, monkeypatch):
    def copy_nothing(source, target):
        target.execute("CREATE TABLE measurements (x)")

    monkeypatch.setattr(backup_module, "_copy", copy_nothing)
    directory = tmp_path / "backup"
    with pytest.raises(sqlite3.DatabaseError, match="commands"):
        backup_database(database, directory, DAY)
    assert list(directory.iterdir()) == []


def test_a_failed_rename_leaves_no_partial_file_and_removes_nothing(
        database, tmp_path, monkeypatch):
    def fail(*args):
        raise OSError("disk unavailable")

    monkeypatch.setattr(backup_module.os, "replace", fail)
    directory = tmp_path / "backup"
    old = older_backups(directory, KEEP_DAYS)
    with pytest.raises(OSError, match="disk unavailable"):
        backup_database(database, directory, DAY)
    assert sorted(directory.iterdir()) == old


def test_low_disk_space_skips_the_backup_and_keeps_old_ones(database, tmp_path, monkeypatch):
    directory = tmp_path / "backup"
    old = older_backups(directory, KEEP_DAYS)
    usage = shutil.disk_usage(directory)
    monkeypatch.setattr(backup_module.shutil, "disk_usage",
                        lambda path: usage._replace(free=database.stat().st_size))
    with pytest.raises(OSError, match="free"):
        backup_database(database, directory, DAY)
    assert sorted(directory.iterdir()) == old


def test_only_the_newest_backups_are_kept_and_other_files_are_left_alone(database, tmp_path):
    directory = tmp_path / "backup"
    old = older_backups(directory, KEEP_DAYS + 1)
    others = ["notes.txt", "suiz-manual.sqlite", "suiz-2026-12-01.sqlite.keep"]
    for name in others:
        (directory / name).write_bytes(b"not ours")
    new = backup_database(database, directory, DAY)
    kept = sorted(directory.glob("suiz-????-??-??.sqlite"))
    assert kept == [*old[2:], new]  # the two oldest went
    assert len(kept) == KEEP_DAYS
    assert all((directory / name).read_bytes() == b"not ours" for name in others)


def test_the_whole_experiment_stays_on_the_board():
    """E5 lasts 13 days (#90); 14 days keep all of it and one day more (22 Dec decision)."""
    assert KEEP_DAYS == 14


def test_sixteen_days_of_backups_keep_the_last_fourteen(database, tmp_path):
    directory = tmp_path / "backup"
    first = DAY - timedelta(days=15)
    for back in range(16):
        backup_database(database, directory, first + timedelta(days=back))
    kept = sorted(entry.name for entry in directory.iterdir())
    assert kept == [f"suiz-{(DAY - timedelta(days=back)).isoformat()}.sqlite"
                    for back in range(13, -1, -1)]


def test_leftovers_of_an_interrupted_backup_are_removed(database, tmp_path):
    directory = tmp_path / "backup"
    directory.mkdir()
    (directory / ".suiz-backup-abc.tmp").write_bytes(b"half written")
    (directory / ".suiz-backup-abc.tmp-journal").write_bytes(b"journal")
    path = backup_database(database, directory, DAY)
    assert [entry.name for entry in directory.iterdir()] == [path.name]


def test_leftovers_are_removed_even_when_the_disk_is_too_full_to_back_up(
        database, tmp_path, monkeypatch):
    directory = tmp_path / "backup"
    directory.mkdir()
    (directory / ".suiz-backup-abc.tmp").write_bytes(b"half written")
    usage = shutil.disk_usage(directory)
    monkeypatch.setattr(backup_module.shutil, "disk_usage", lambda path: usage._replace(free=0))
    with pytest.raises(OSError, match="free"):
        backup_database(database, directory, DAY)
    assert list(directory.iterdir()) == []


def test_a_leftover_that_cannot_be_removed_does_not_block_the_backup(
        database, tmp_path, monkeypatch):
    directory = tmp_path / "backup"
    directory.mkdir()
    (directory / ".suiz-backup-old.tmp").write_bytes(b"left by another user")
    real_unlink = Path.unlink

    def refuse_leftover(self, *args, **kwargs):
        if self.name == ".suiz-backup-old.tmp":
            raise PermissionError(13, "Permission denied", str(self))
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse_leftover)
    path = backup_database(database, directory, DAY)
    assert dump(path) == dump(database)


def test_an_old_backup_that_cannot_be_removed_does_not_fail_the_new_one(
        database, tmp_path, monkeypatch, caplog):
    directory = tmp_path / "backup"
    oldest = older_backups(directory, KEEP_DAYS)[0]  # due once today's backup exists
    real_unlink = Path.unlink

    def refuse_old(self, *args, **kwargs):
        if self.name == oldest.name:
            raise PermissionError(13, "Permission denied", str(self))
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse_old)
    path = backup_database(database, directory, DAY)
    assert dump(path) == dump(database)
    assert oldest.exists()
    assert oldest.name in caplog.text


def test_a_second_backup_on_the_same_day_replaces_the_first(database, tmp_path):
    directory = tmp_path / "backup"
    backup_database(database, directory, DAY)
    SQLiteMeasurementStore(database).save(measurement(60))
    path = backup_database(database, directory, DAY)
    assert dump(path) == dump(database)
    assert len(list(directory.iterdir())) == 1


def test_a_missing_database_is_an_error_and_is_not_created(tmp_path):
    missing = tmp_path / "data" / "suiz.sqlite"
    missing.parent.mkdir()  # the folder exists, so only read-only opening keeps the file away
    with pytest.raises(sqlite3.Error):
        backup_database(missing, tmp_path / "backup", DAY)
    assert not missing.exists()


def test_backup_rejects_a_datetime_instead_of_a_date(database, tmp_path):
    with pytest.raises(ValueError, match="date"):
        backup_database(database, tmp_path / "backup", T0)


class Clock:
    """Stop signal and clock in one: each wait moves the time on."""

    def __init__(self, start: datetime, waits: int) -> None:
        self.now = start
        self.waits = 0
        self.limit = waits

    def is_set(self) -> bool:
        return self.waits >= self.limit

    def wait(self, seconds: float) -> bool:
        self.waits += 1
        self.now += timedelta(seconds=seconds)
        return self.is_set()


def test_daily_backup_at_start_and_after_utc_midnight(database, tmp_path, monkeypatch):
    days = []
    monkeypatch.setattr(backup_module, "backup_database",
                        lambda source, directory, day: days.append((source, directory, day)))
    clock = Clock(datetime(2026, 12, 22, 23, 58, tzinfo=timezone.utc), waits=4)
    run_daily_backup(database, tmp_path / "backup", stop=clock, now=lambda: clock.now)
    assert days == [(database, tmp_path / "backup", DAY),
                    (database, tmp_path / "backup", DAY + timedelta(days=1))]


def test_a_restart_on_the_same_day_keeps_that_days_backup(database, tmp_path):
    """A restart must not replace the day's snapshot with a state that may be worse."""
    directory = tmp_path / "backup"
    first = backup_database(database, directory, DAY)
    kept = first.read_bytes()
    SQLiteMeasurementStore(database).save(measurement(70))
    clock = Clock(datetime(2026, 12, 22, 10, tzinfo=timezone.utc), waits=2)
    run_daily_backup(database, directory, stop=clock, now=lambda: clock.now)
    assert first.read_bytes() == kept


def test_a_failed_daily_backup_is_logged_and_retried_an_hour_later(
        database, tmp_path, monkeypatch, caplog):
    calls = []

    def fail(source, directory, day):
        calls.append(clock.now)
        raise OSError("not enough free space")

    monkeypatch.setattr(backup_module, "backup_database", fail)
    start = datetime(2026, 12, 22, 1, tzinfo=timezone.utc)
    clock = Clock(start, waits=90)  # 90 polls of a minute
    run_daily_backup(database, tmp_path / "backup", stop=clock, now=lambda: clock.now)
    assert calls == [start, start + timedelta(hours=1)]
    failures = [record for record in caplog.records if record.exc_info]
    assert [str(record.exc_info[1]) for record in failures] == ["not enough free space"] * 2


def test_an_unexpected_error_does_not_end_the_daily_backup(database, tmp_path, monkeypatch, caplog):
    calls = []

    def fail(source, directory, day):
        calls.append(day)
        raise MemoryError("out of memory")

    monkeypatch.setattr(backup_module, "backup_database", fail)
    clock = Clock(datetime(2026, 12, 22, 1, tzinfo=timezone.utc), waits=70)
    run_daily_backup(database, tmp_path / "backup", stop=clock, now=lambda: clock.now)
    assert len(calls) == 2  # tried again an hour later, the thread kept running
    assert "out of memory" in caplog.text


def test_the_runtime_waits_long_enough_for_a_lock_before_dropping_a_record(database):
    """Every runtime write waits 20 s for a lock instead of the 5 s default (#72).

    A backup holds a read lock for seconds; a command answer lost then would close a slot,
    and a measurement-only change made then would fail.
    """
    for log in (SQLiteMeasurementStore(database), SQLiteEventLog(database),
                SQLiteCommandLog(database), SQLiteDecisionLog(database),
                SQLiteModeLog(database)):
        with closing(log._connect()) as connection:
            assert connection.execute("PRAGMA busy_timeout").fetchone() == (20000,)


def test_runtime_starts_and_stops_the_backup_worker(tmp_path, monkeypatch):
    from app import runtime

    entered = threading.Event()
    exited = threading.Event()
    calls = []

    def worker(source, directory, *, stop):
        calls.append((source, directory))
        entered.set()
        stop.wait(2)
        assert stop.is_set()
        exited.set()

    monkeypatch.setattr(runtime, "run_daily_backup", worker)
    monkeypatch.setattr(runtime, "run_nightly_export", lambda *args, **kwargs: None)

    class Bridge:
        def provide(self, name, handler):
            pass

        def unprovide(self, name):
            pass

        def notify(self, name, *args):
            pytest.fail("No measurements were received")

    class Stop:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, seconds):
            assert entered.wait(2)
            self.stopped = True
            return True

    database = tmp_path / "suiz.sqlite"
    outside_timer_slots = datetime(2026, 12, 11, 10, tzinfo=timezone.utc)  # 13:00 Turkey time
    runtime.run(database, bridge=Bridge(), stop=Stop(), backup_directory=tmp_path / "backup",
                utcnow=lambda: outside_timer_slots)
    assert calls == [(database, tmp_path / "backup")]
    assert exited.is_set()


def test_the_board_entry_point_backs_up_next_to_the_database(tmp_path, monkeypatch):
    from app import runtime

    seen = {}
    monkeypatch.setattr(runtime, "board_bridge", lambda: object())
    monkeypatch.setattr(runtime, "run", lambda database, **kwargs: seen.update(kwargs))
    database = tmp_path / "data" / "suiz.sqlite"
    assert runtime.main(["--database", str(database)]) == 0
    assert seen["backup_directory"] == tmp_path / "data" / "backup"
    assert seen["export_directory"] == tmp_path / "data" / "export"
