"""Manual watering on the B2 setup (#103), without a board or a pump."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3
import subprocess
import sys

import pytest

from app.policy.budget import WaterBudget
from app.record_watering import main
from app.storage.backup import backup_database
from app.storage.manual_watering import SQLiteManualWateringLog
from app.storage.sqlite import SQLiteMeasurementStore

UTC = timezone.utc
NOW = datetime(2026, 12, 27, 8, tzinfo=UTC)


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "suiz.sqlite"
    SQLiteMeasurementStore(path).initialize()
    return path


def test_existing_database_and_reopen(database):
    log = SQLiteManualWateringLog(database)
    assert log.read("A") == []
    local = NOW.astimezone(timezone(timedelta(hours=3)))
    log.record("A", 170.5, at=local)
    log.record("B", 80, at=NOW)
    log.record("A", 90, at=NOW - timedelta(hours=1))
    rows = SQLiteManualWateringLog(database).read("A")
    assert [row.ml for row in rows] == [90, 170.5]
    assert rows[-1].at == NOW and rows[-1].at.tzinfo is UTC
    assert rows[-1].bed == "A" and rows[-1].is_synthetic is False
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT is_synthetic FROM manual_waterings").fetchall() == [
            (0,), (0,), (0,)
        ]


def test_same_time_same_bed_keeps_two_separate_pours(database):
    log = SQLiteManualWateringLog(database)
    log.record("B", 50, at=NOW)
    log.record("B", 50, at=NOW)
    assert len(log.read("B")) == 2


@pytest.mark.parametrize("ml", [0, -1, float("inf"), float("nan"), True, "170", None])
def test_bad_volume_is_rejected(database, ml):
    log = SQLiteManualWateringLog(database)
    with pytest.raises(ValueError):
        log.record("A", ml, at=NOW)
    assert log.read("A") == []


@pytest.mark.parametrize("bed", ["C", "a", None, "A' OR 1=1"])
def test_bad_bed_is_rejected(database, bed):
    log = SQLiteManualWateringLog(database)
    with pytest.raises(ValueError):
        log.record(bed, 170, at=NOW)
    with pytest.raises(ValueError):
        log.read(bed)


def test_naive_timestamp_is_rejected(database):
    with pytest.raises(ValueError):
        SQLiteManualWateringLog(database).record("A", 170, at=NOW.replace(tzinfo=None))


def test_measured_water_feeds_budget_window_and_settle(database):
    log = SQLiteManualWateringLog(database)
    budget = WaterBudget("B", 23.4, NOW - timedelta(days=1), NOW + timedelta(days=10))
    assert log.history("B", area_m2=0.17, now=NOW).last_watering is None
    log.record("A", 170, at=NOW)
    log.record("B", 170, at=NOW - timedelta(hours=72))
    log.record("B", 340, at=NOW - timedelta(hours=48))
    log.record("B", 85, at=NOW - timedelta(minutes=15))
    log.record("B", 510, at=NOW + timedelta(minutes=1))
    history = log.history("B", area_m2=0.17, now=NOW)
    assert budget.used_mm(NOW, history.deliveries) == pytest.approx(0.5)
    assert budget.remaining_mm(NOW, history.deliveries) == pytest.approx(22.9)
    assert budget.window_mm(NOW, history.deliveries) == pytest.approx(2.5)
    assert NOW - history.last_watering == timedelta(minutes=15)
    assert all(not row.is_synthetic for row in history.deliveries)
    assert log.history("B", area_m2=0.34, now=NOW).deliveries[-1].mm == pytest.approx(0.25)


def test_cli_records_real_volume_and_reports_utc(database, capsys):
    assert main(["--database", str(database), "--bed", "A", "--ml", "170"],
                clock=lambda: NOW) == 0
    row, = SQLiteManualWateringLog(database).read("A")
    assert (row.at, row.ml, row.is_synthetic) == (NOW, 170, False)
    output = capsys.readouterr().out
    assert "170" in output and "A" in output and "UTC" in output


@pytest.mark.parametrize("ml", ["nan", "inf", "0", "-1", "bad", "1000.01", "1001", "3400"])
def test_cli_rejects_bad_volume(database, ml):
    with pytest.raises(SystemExit) as error:
        main(["--database", str(database), "--bed", "B", "--ml", ml])
    assert error.value.code == 2
    assert SQLiteManualWateringLog(database).read("B") == []


def test_cli_accepts_exactly_one_litre(database):
    assert main(["--database", str(database), "--bed", "A", "--ml", "1000"],
                clock=lambda: NOW) == 0
    pour, = SQLiteManualWateringLog(database).read("A")
    assert pour.ml == 1000


def test_cli_does_not_create_a_database_on_a_wrong_path(tmp_path, capsys):
    path = tmp_path / "missing.sqlite"
    assert main(["--database", str(path), "--bed", "B", "--ml", "85"]) == 1
    assert not path.exists()
    assert capsys.readouterr().err


def test_cli_rejects_an_unrelated_database(tmp_path):
    path = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE other (id INTEGER)")
    assert main(["--database", str(path), "--bed", "B", "--ml", "85"]) == 1
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("SELECT name FROM sqlite_master").fetchall() == [("other",)]


def test_failed_write_does_not_report_success(database, capsys):
    log = SQLiteManualWateringLog(database)
    log.record("B", 85, at=NOW)
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("""CREATE TRIGGER reject_insert BEFORE INSERT ON manual_waterings
                              BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
    assert main(["--database", str(database), "--bed", "B", "--ml", "170"]) == 1
    output = capsys.readouterr()
    assert not output.out and "write failed" in output.err
    assert len(log.read("B")) == 1


def test_cli_entry_point_and_full_backup(database, tmp_path):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "app.record_watering", "--database", str(database),
         "--bed", "B", "--ml", "85.5"],
        capture_output=True, text=True, check=True,
    )
    assert "85.5 mL" in result.stdout
    original, = SQLiteManualWateringLog(database).read("B")
    assert original.ml == 85.5
    copy = backup_database(database, tmp_path / "backup", NOW.date())
    assert SQLiteManualWateringLog(copy).read("B") == [original]


@pytest.mark.parametrize("area", [0, -1, True, None, float("nan"), float("inf")])
def test_invalid_area_cannot_produce_budget_inputs(database, area):
    with pytest.raises(ValueError):
        SQLiteManualWateringLog(database).history("B", area_m2=area, now=NOW)


def test_recording_does_not_depend_on_pump_or_recommendation(database):
    log = SQLiteManualWateringLog(database)
    log.record("B", 170, at=NOW)
    history = log.history("B", area_m2=0.17, now=NOW)
    budget = WaterBudget("B", 1, NOW, NOW + timedelta(days=1))
    assert history.last_watering == NOW
    assert budget.remaining_mm(NOW, history.deliveries) == 0
    assert not budget.allows(0.1, NOW, history.deliveries)
