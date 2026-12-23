from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import csv

import pytest

from app.storage.export_csv import export_day, run_nightly_export
from app.storage.measurement import Measurement
from app.storage.sqlite import SQLiteMeasurementStore


DAY = date(2026, 12, 18)
START = datetime(2026, 12, 18, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    store = SQLiteMeasurementStore(tmp_path / "suiz.sqlite")
    store.initialize()
    return store


def sample(**changes):
    return replace(Measurement("A", START, "uno-q", False,
                               {"soil_5cm_adc": 1200, "soil_10cm_adc": None}), **changes)


def rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_export_real_measurements_for_exact_utc_day(store, tmp_path):
    records = [
        sample(timestamp=START - timedelta(microseconds=1)),
        sample(timestamp=START + timedelta(days=1)),
        sample(is_synthetic=True),
        sample(),
        sample(bed_id="B", timestamp=START + timedelta(hours=1),
               sensors={"seq": 25, "pump_on": 1, "soil_5cm_raw_adc": 4050, "soil_5cm_st": 1}),
        sample(bed_id="ENV", timestamp=START + timedelta(days=1, microseconds=-1),
               sensors={"air_temperature_c": 22.5}),
    ]
    for record in records:
        store.save(record)
    path = export_day(store, tmp_path / "export", DAY)
    assert path.name == "2026-12-18.csv"
    data = rows(path)
    assert [row["bed_id"] for row in data] == ["A", "B", "ENV"]
    assert all(row["is_synthetic"] == "false" for row in data)
    assert data[0]["timestamp_utc"] == START.isoformat(timespec="microseconds")
    assert data[0]["sensor.soil_5cm_adc"] == "1200"
    assert data[0]["sensor.soil_10cm_adc"] == ""
    assert data[1]["sensor.soil_5cm_raw_adc"] == "4050"
    assert data[1]["sensor.pump_on"] == "1"
    assert data[2]["sensor.air_temperature_c"] == "22.5"
    assert len(store.read(is_synthetic=None)) == len(records)


def test_export_can_be_repeated_and_is_empty_if_no_real_rows(store, tmp_path):
    directory = tmp_path / "export"
    store.save(sample(is_synthetic=True))
    path = export_day(store, directory, DAY)
    assert rows(path) == []
    store.save(sample())
    assert export_day(store, directory, DAY) == path
    first = path.read_bytes()
    assert export_day(store, directory, DAY).read_bytes() == first
    assert len(rows(path)) == 1


def test_export_failure_preserves_existing_file(store, tmp_path, monkeypatch):
    store.save(sample())
    directory = tmp_path / "export"
    path = export_day(store, directory, DAY)
    original = path.read_bytes()
    store.save(sample(bed_id="B"))

    def fail(*args):
        raise OSError("disk unavailable")

    monkeypatch.setattr("app.storage.export_csv.os.replace", fail)
    with pytest.raises(OSError, match="disk unavailable"):
        export_day(store, directory, DAY)
    assert path.read_bytes() == original
    assert list(directory.iterdir()) == [path]


def test_nightly_export_previous_day_at_start_and_after_midnight(store, tmp_path):
    store.save(sample())
    store.save(sample(timestamp=START + timedelta(days=1)))
    directory = tmp_path / "export"

    class Stop:
        waits = 0
        now = START + timedelta(days=1, hours=23, minutes=59)

        def is_set(self):
            return self.waits >= 3

        def wait(self, seconds):
            self.waits += 1
            self.now += timedelta(seconds=seconds)
            return self.is_set()

    stop = Stop()
    run_nightly_export(store, directory, stop=stop, now=lambda: stop.now)
    assert [row["bed_id"] for row in rows(directory / "2026-12-18.csv")] == ["A"]
    assert [row["bed_id"] for row in rows(directory / "2026-12-19.csv")] == ["A"]


def test_nightly_export_retries_after_temporary_failure(store, tmp_path, monkeypatch, caplog):
    calls = []
    from app.storage import export_csv

    def fail_once(store, directory, day):
        calls.append(day)
        if len(calls) == 1:
            raise OSError("disk unavailable")
        return export_day(store, directory, day)

    monkeypatch.setattr(export_csv, "export_day", fail_once)

    class Stop:
        waits = 0

        def is_set(self):
            return self.waits >= 3

        def wait(self, seconds):
            self.waits += 1
            return self.is_set()

    run_nightly_export(store, tmp_path, stop=Stop(), now=lambda: START + timedelta(days=1))
    assert calls == [DAY, DAY]
    assert "disk unavailable" in caplog.text

def test_runtime_starts_and_stops_export_worker(tmp_path, monkeypatch):
    from threading import Event
    from app import runtime

    entered = Event()
    exited = Event()
    calls = []

    def worker(store, directory, *, stop):
        calls.append(directory)
        entered.set()
        stop.wait(2)
        assert stop.is_set()
        exited.set()

    monkeypatch.setattr(runtime, "run_nightly_export", worker, raising=False)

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

    outside_timer_slots = datetime(2026, 12, 11, 10, tzinfo=timezone.utc)  # 13:00 Turkey time
    runtime.run(tmp_path / "suiz.sqlite", bridge=Bridge(), stop=Stop(),
                export_directory=tmp_path / "export", utcnow=lambda: outside_timer_slots)
    assert calls == [tmp_path / "export"]
    assert exited.is_set()



def test_store_time_bounds_combine_with_bed_and_synthetic_filters(store):
    store.save(sample())
    store.save(sample(bed_id="B"))
    store.save(sample(is_synthetic=True))
    local_start = START.astimezone(timezone(timedelta(hours=3)))
    assert store.read(bed_id="A", start=local_start, end=local_start + timedelta(hours=1)) == [sample()]
    assert store.read(bed_id="A", is_synthetic=True, start=START) == [sample(is_synthetic=True)]


@pytest.mark.parametrize("bounds", [
    {"start": datetime(2026, 12, 18)},
    {"end": "2026-12-18"},
    {"start": START, "end": START},
])
def test_invalid_store_time_bounds(store, bounds):
    with pytest.raises(ValueError):
        store.read(**bounds)


def test_export_rejects_datetime_instead_of_date(store, tmp_path):
    with pytest.raises(ValueError, match="date"):
        export_day(store, tmp_path, START)


@pytest.mark.skipif(__import__("os").name == "nt", reason="POSIX permissions")
def test_export_is_readable_by_the_board_user_under_a_strict_umask(store, tmp_path):
    """The runtime and the person who downloads the CSV may be different users (#72)."""
    import os
    store.save(sample())
    previous = os.umask(0o077)
    try:
        path = export_day(store, tmp_path / "export", DAY)
    finally:
        os.umask(previous)
    assert path.stat().st_mode & 0o777 == 0o644
    assert path.parent.stat().st_mode & 0o777 == 0o755
