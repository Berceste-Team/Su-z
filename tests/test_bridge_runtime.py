from dataclasses import replace
from datetime import datetime, timedelta, timezone
import sqlite3
from threading import Event

import pytest

from app.control.heartbeat import HeartbeatSender
from app.ingest.bridge_adapter import BridgeRecorder
from app.ingest.contract import (
    HEARTBEAT_PERIOD_S,
    HEARTBEAT_TIMEOUT_S,
    SUIZ_AMBIENT,
    SUIZ_HEARTBEAT,
    SUIZ_IRRIGATION_RESULT,
    SUIZ_READING,
    SUIZ_SAFETY,
    Reading,
)
from app import runtime
from app.runtime import run
from app.settings import load_settings
from app.storage.sqlite import SQLiteMeasurementStore


START = datetime(2026, 12, 11, 9, tzinfo=timezone.utc)
OUTSIDE_TIMER_SLOTS = datetime(2026, 12, 11, 10, tzinfo=timezone.utc)  # 13:00 Turkey time
READING = Reading(1, "A", 4, 240_000, 0, -1, 1, 1, 83, 1, 1)
AMBIENT = (1, 4, 240_000, -1.0, 55.0, 0)


class FakeBridge:
    def __init__(self):
        self.handlers = {}
        self.notifications = []
        self.registration_failures = 0
        self.notify_error = False

    def provide(self, name, handler):
        if name == SUIZ_AMBIENT and self.registration_failures:
            self.registration_failures -= 1
            raise ConnectionError("router unavailable")
        assert name not in self.handlers
        self.handlers[name] = handler

    def unprovide(self, name):
        del self.handlers[name]

    def notify(self, name, *args):
        if self.notify_error:
            raise ConnectionError("router disconnected")
        self.notifications.append((name, *args))

    def emit(self, name, args):
        self.handlers[name](*args)


class Clock:
    seconds = 0.0

    def monotonic(self):
        return self.seconds

    def utcnow(self):
        return START + timedelta(seconds=self.seconds)


@pytest.fixture
def recorder(tmp_path):
    bridge = FakeBridge()
    store = SQLiteMeasurementStore(tmp_path / "measurements.sqlite")
    store.initialize()
    clock = Clock()
    service = BridgeRecorder(
        bridge, lambda record: store.save(record), utcnow=clock.utcnow, monotonic=clock.monotonic
    )
    service.start()
    yield service, bridge, store, clock
    service.close()


def bed_sample(bridge, bed, seq):
    bridge.emit(SUIZ_READING, READING._replace(bed=bed, seq=seq, up_ms=seq * 60_000))


def ambient_sample(bridge, seq):
    bridge.emit(SUIZ_AMBIENT, (1, seq, seq * 60_000, *AMBIENT[3:]))


def bed_samples(bridge, seq):
    for bed in ("A", "B"):
        bed_sample(bridge, bed, seq)


def sample_round(bridge, seq):
    bed_samples(bridge, seq)
    ambient_sample(bridge, seq)


def test_bridge_records_real_readings_with_raw_diagnostics(recorder):
    _, bridge, store, _ = recorder
    bridge.emit(SUIZ_READING, READING)
    bridge.emit(SUIZ_READING, READING._replace(
        bed="B", soil5_adc=2000, soil10_adc=4095, soil5_st=0
    ))

    a, b = store.read()
    assert a.bed_id == "A" and b.bed_id == "B"
    assert a.timestamp == b.timestamp == START
    assert a.source == b.source == "uno-q-bridge"
    assert a.is_synthetic is b.is_synthetic is False
    assert store.read(is_synthetic=True) == []
    assert a.sensors == {
        "v": 1, "seq": 4, "up_ms": 240_000,
        "soil_5cm_raw_adc": 0, "soil_10cm_raw_adc": None,
        "soil_5cm_st": 1, "soil_10cm_st": 1,
        "soil_5cm_adc": None, "soil_10cm_adc": None,
        "flow_pulses_total": 83, "tank_ok": 1, "pump_on": 1,
    }
    assert b.sensors["soil_5cm_adc"] == 2000
    assert b.sensors["soil_10cm_raw_adc"] == 4095
    assert b.sensors["soil_10cm_adc"] is None


@pytest.mark.parametrize(("sample", "status", "temp", "humidity"), [
    (AMBIENT, 0, -1.0, 55.0),
    ((1, 4, 240_000, -1.0, -1.0, 1), 1, None, None),
])
def test_bridge_records_ambient_with_dht_status(recorder, sample, status, temp, humidity):
    _, bridge, store, _ = recorder
    bridge.emit(SUIZ_AMBIENT, sample)
    measurement, = store.read(bed_id="ENV")
    assert measurement.is_synthetic is False
    assert measurement.sensors == {
        "v": 1, "seq": 4, "up_ms": 240_000, "dht_st": status,
        "air_temperature_c": temp, "relative_humidity_pct": humidity,
    }


@pytest.mark.parametrize(("name", "args", "error"), [
    (SUIZ_READING, READING[:-1], "requires 11 arguments"),
    (SUIZ_READING, READING._replace(v=2), "v must be the integer 1"),
    (SUIZ_READING, READING._replace(soil5_st=0), "normal ADC"),
    (SUIZ_AMBIENT, (), "requires 6 arguments"),
    (SUIZ_AMBIENT, (1, 4, 240_000, -1.0, 55.0, 1), "requires both"),
])
def test_invalid_frames_are_logged_without_rows(recorder, name, args, error, caplog):
    service, bridge, store, _ = recorder
    bridge.emit(name, args)
    assert store.read(is_synthetic=None) == []
    assert name in caplog.text
    assert error in caplog.text
    assert not service.healthy()


def test_repeated_frame_keeps_first_receipt_and_conflict_preserves_first_row(recorder, caplog):
    service, bridge, store, clock = recorder
    sample_round(bridge, 4)
    assert service.healthy()
    first = store.read(bed_id="A")
    clock.seconds = 1
    bridge.emit(SUIZ_READING, READING)
    assert store.read(bed_id="A") == first

    bridge.emit(SUIZ_READING, READING._replace(flow_pulses=84))
    assert store.read(bed_id="A") == first
    assert "identity already exists" in caplog.text
    assert not service.healthy()


@pytest.fixture
def a_write_failures(recorder, monkeypatch):
    _, _, store, _ = recorder
    save_measurement = store.save
    failed_sequences = set()

    def save(record):
        if record.bed_id == "A" and record.sensors["seq"] in failed_sequences:
            raise sqlite3.OperationalError("database is locked")
        return save_measurement(record)

    monkeypatch.setattr(store, "save", save)
    return failed_sequences


class Timeline:
    """Advance the fake clock, delivering Bridge messages during sender waits."""

    def __init__(self, clock, *, actions, until):
        self.clock = clock
        self.actions = iter(actions)
        self.next_action = next(self.actions, None)
        self.until = until

    def is_set(self):
        return self.clock.seconds >= self.until

    def wait(self, delay):
        end = min(self.clock.seconds + delay, self.until)
        while self.next_action is not None and self.next_action[0] <= end:
            self.clock.seconds, action = self.next_action
            action()
            self.next_action = next(self.actions, None)
        self.clock.seconds = end
        return self.is_set()


@pytest.fixture
def beat_times(recorder, monkeypatch):
    _, bridge, _, clock = recorder
    times = []
    notify = bridge.notify

    def timed_notify(name, *args):
        notify(name, *args)
        times.append(clock.seconds)

    monkeypatch.setattr(bridge, "notify", timed_notify)
    return times


@pytest.mark.parametrize(("recovery_at", "first_recovery_beat"), [
    (119.999, 120),
    (120.001, 121),
], ids=["just-before-tick", "just-after-tick"])
def test_single_write_failure_does_not_reach_mcu_heartbeat_timeout(
    recorder, a_write_failures, beat_times, caplog, recovery_at, first_recovery_beat
):
    service, bridge, store, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy, monotonic=clock.monotonic)
    a_write_failures.add(5)
    sample_round(bridge, 4)
    timeline = Timeline(clock, actions=[
        (60, lambda: sample_round(bridge, 5)),
        (recovery_at, lambda: sample_round(bridge, 6)),
    ], until=152)
    heartbeat.run(timeline)

    assert beat_times == [
        0, 15, 30, 45, 60, 75, first_recovery_beat,
        first_recovery_beat + HEARTBEAT_PERIOD_S,
        first_recovery_beat + 2 * HEARTBEAT_PERIOD_S,
    ]
    assert max(b - a for a, b in zip(beat_times, beat_times[1:])) < HEARTBEAT_TIMEOUT_S
    assert [row.sensors["seq"] for row in store.read(bed_id="A")] == [4, 6]
    assert [row.sensors["seq"] for row in store.read(bed_id="B")] == [4, 5, 6]
    assert "database is locked" in caplog.text


def test_repeated_write_failures_can_recover_without_heartbeat_bursts(
    recorder, a_write_failures, beat_times
):
    service, bridge, _, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy, monotonic=clock.monotonic)
    a_write_failures.update((5, 7))
    sample_round(bridge, 4)
    timeline = Timeline(clock, actions=[
        (60, lambda: sample_round(bridge, 5)),
        (120.001, lambda: sample_round(bridge, 6)),
        (180, lambda: sample_round(bridge, 7)),
        (240.001, lambda: sample_round(bridge, 8)),
    ], until=258)
    heartbeat.run(timeline)

    assert beat_times == [0, 15, 30, 45, 60, 75, 121, 136, 151, 166, 181, 196, 241, 256]
    gaps = [b - a for a, b in zip(beat_times, beat_times[1:])]
    assert min(gaps) == HEARTBEAT_PERIOD_S
    assert max(gaps) < HEARTBEAT_TIMEOUT_S


@pytest.mark.parametrize(("elapsed", "expected_beat"), [(60, True), (90, False)])
def test_in_flight_write_neither_blocks_fresh_health_nor_refreshes_stale_health(
    recorder, monkeypatch, elapsed, expected_beat
):
    service, bridge, store, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy)
    sample_round(bridge, 4)
    clock.seconds = elapsed
    save_measurement = store.save
    during_write = []

    def save(record):
        during_write.append(heartbeat.beat())
        return save_measurement(record)

    monkeypatch.setattr(store, "save", save)
    bridge.emit(SUIZ_READING, READING._replace(seq=5, up_ms=300_000))

    assert during_write == [expected_beat]
    assert [row.sensors["seq"] for row in store.read(bed_id="A")] == [4, 5]


def test_persistent_write_failure_expires_at_90_seconds_and_recovers(
    recorder, a_write_failures
):
    service, bridge, store, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy)
    a_write_failures.update((5, 6))
    sample_round(bridge, 4)
    assert heartbeat.beat()

    clock.seconds = 60
    sample_round(bridge, 5)
    clock.seconds = 89
    assert heartbeat.beat()
    clock.seconds = 90
    assert not heartbeat.beat()

    clock.seconds = 120
    sample_round(bridge, 6)
    assert not heartbeat.beat()

    clock.seconds = 135
    bridge.emit(SUIZ_READING, READING._replace(seq=7, up_ms=375_000))
    assert heartbeat.beat()
    assert [row.sensors["seq"] for row in store.read(bed_id="A")] == [4, 7]
    assert [row.sensors["seq"] for row in store.read(bed_id="ENV")] == [4, 5, 6]


def test_heartbeat_requires_fresh_writes_and_replays_do_not_refresh_health(recorder):
    service, bridge, _, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy)
    assert not heartbeat.beat()
    bridge.emit(SUIZ_READING, READING)
    assert not heartbeat.beat()
    sample_round(bridge, 4)
    assert heartbeat.beat()
    clock.seconds = 80
    sample_round(bridge, 4)
    clock.seconds = 91
    assert not heartbeat.beat()
    sample_round(bridge, 5)
    assert heartbeat.beat()
    assert bridge.notifications == [(SUIZ_HEARTBEAT, 1, 0), (SUIZ_HEARTBEAT, 1, 1)]


# --- Separate ENV freshness during DHT deferral (#89) ---


@pytest.mark.parametrize("env_delay", [105, 120])
def test_expected_dht_deferral_preserves_every_heartbeat(recorder, beat_times, env_delay):
    service, bridge, store, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy, monotonic=clock.monotonic)
    sample_round(bridge, 4)
    # Soil telemetry continues; MCU defers ambient readings while a pump runs.
    timeline = Timeline(clock, actions=[
        (60, lambda: bed_samples(bridge, 5)),
        (env_delay, lambda: ambient_sample(bridge, 5)),
        (120, lambda: bed_samples(bridge, 6)),
    ], until=136)
    heartbeat.run(timeline)

    assert beat_times == list(range(0, 136, 15))
    assert [row.sensors["seq"] for row in store.read(bed_id="ENV")] == [4, 5]


@pytest.mark.parametrize("failure", ["missing", "write_error", "replay", "invalid"])
def test_real_env_loss_expires_at_150_and_only_fresh_write_recovers(
    recorder, monkeypatch, failure
):
    service, bridge, store, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy, monotonic=clock.monotonic)
    sample_round(bridge, 4)
    save_measurement = store.save

    def save(record):
        if record.bed_id == "ENV" and record.sensors["seq"] in (5, 6):
            raise sqlite3.OperationalError("database is locked")
        return save_measurement(record)

    if failure == "write_error":
        monkeypatch.setattr(store, "save", save)
    for second, seq in [(60, 5), (120, 6)]:
        clock.seconds = second
        bed_samples(bridge, seq)
        if failure == "write_error":
            ambient_sample(bridge, seq)
        elif failure == "replay":
            ambient_sample(bridge, 4)
        elif failure == "invalid":
            bridge.emit(SUIZ_AMBIENT, (1, seq, seq * 60_000, 21.0, 50.0, 1))

    clock.seconds = 149.999
    assert heartbeat.beat()
    clock.seconds = 150
    assert not service.healthy()
    assert not heartbeat.beat()
    assert [row.sensors["seq"] for row in store.read(bed_id="ENV")] == [4]

    clock.seconds = 165
    ambient_sample(bridge, 7)
    assert service.healthy()
    assert heartbeat.beat()
    assert [row.sensors["seq"] for row in store.read(bed_id="ENV")] == [4, 7]


@pytest.mark.parametrize("missing_bed", ["A", "B"])
def test_bed_streams_still_expire_at_90_seconds(recorder, missing_bed):
    service, bridge, _, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy, monotonic=clock.monotonic)
    sample_round(bridge, 4)
    clock.seconds = 60
    bed_sample(bridge, "B" if missing_bed == "A" else "A", 5)
    ambient_sample(bridge, 5)
    clock.seconds = 89.999
    assert heartbeat.beat()
    clock.seconds = 90
    assert not heartbeat.beat()
    bed_sample(bridge, missing_bed, 6)
    assert heartbeat.beat()


def test_first_env_write_remains_required_for_heartbeat(recorder):
    service, bridge, _, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy)
    bed_samples(bridge, 4)
    clock.seconds = 105
    bed_samples(bridge, 5)
    assert not heartbeat.beat()
    ambient_sample(bridge, 5)
    assert heartbeat.beat()


def test_env_tolerance_can_be_configured_independently(tmp_path):
    bridge = FakeBridge()
    store = SQLiteMeasurementStore(tmp_path / "custom.sqlite")
    store.initialize()
    clock = Clock()
    service = BridgeRecorder(bridge, store.save, stale_after_s=90, ambient_stale_after_s=120,
                             utcnow=clock.utcnow, monotonic=clock.monotonic)
    service.start()
    try:
        sample_round(bridge, 4)
        clock.seconds = 60
        bed_samples(bridge, 5)
        clock.seconds = 119.999
        assert service.healthy()
        clock.seconds = 120
        assert not service.healthy()
    finally:
        service.close()


@pytest.mark.parametrize("invalid", [0, -1, float("inf"), float("nan"), True])
def test_invalid_env_tolerance_is_rejected(invalid):
    with pytest.raises(ValueError, match="ambient_stale_after_s"):
        BridgeRecorder(FakeBridge(), lambda record: True, ambient_stale_after_s=invalid)


def test_runtime_reads_freshness_settings_and_respects_overrides(tmp_path, monkeypatch):
    seen = []

    def make_recorder(*args, **kwargs):
        seen.append((kwargs["stale_after_s"], kwargs["ambient_stale_after_s"]))
        return BridgeRecorder(*args, **kwargs)

    monkeypatch.setattr(runtime, "BridgeRecorder", make_recorder)
    settings = replace(load_settings(), bed_stale_after_s=80, ambient_stale_after_s=140)
    stop = Event()
    stop.set()
    run(tmp_path / "default.sqlite", bridge=FakeBridge(), stop=stop, settings=settings)
    run(tmp_path / "override.sqlite", bridge=FakeBridge(), stop=stop, settings=settings,
        stale_after_s=85, ambient_stale_after_s=145)
    assert seen == [(80, 140), (85, 145)]


def test_runtime_cli_exposes_independent_freshness_overrides(tmp_path, monkeypatch):
    seen = []

    def capture(database, **kwargs):
        seen.append((kwargs["stale_after_s"], kwargs["ambient_stale_after_s"]))

    monkeypatch.setattr(runtime, "board_bridge", FakeBridge)
    monkeypatch.setattr(runtime, "run", capture)
    options = ["--database", str(tmp_path / "cli.sqlite")]
    assert runtime.main(options) == 0
    assert runtime.main(options + ["--stale-after", "85", "--ambient-stale-after", "140"]) == 0
    assert seen == [(None, None), (85, 140)]


def test_bridge_send_error_invalidates_health_until_measurements_resume(recorder, caplog):
    service, bridge, _, clock = recorder
    heartbeat = HeartbeatSender(service, healthy=service.healthy)
    sample_round(bridge, 4)
    bridge.notify_error = True
    assert not heartbeat.beat()
    assert not service.healthy()
    assert "router disconnected" in caplog.text
    bridge.notify_error = False
    assert not heartbeat.beat()
    clock.seconds = 60
    sample_round(bridge, 5)
    assert heartbeat.beat()


def test_close_unregisters_handlers_and_blocks_late_callbacks(recorder):
    service, bridge, store, _ = recorder
    late_reading = bridge.handlers[SUIZ_READING]
    service.close()
    late_reading(*READING)
    assert bridge.handlers == {}
    assert store.read() == []
    assert not service.healthy()


class RuntimeStop:
    def __init__(self, on_wait):
        self.on_wait = on_wait
        self.stopped = Event()

    def is_set(self):
        return self.stopped.is_set()

    def wait(self, seconds):
        self.on_wait()
        return self.is_set()


def test_runtime_retries_registration_and_preserves_database_on_restart(tmp_path, caplog):
    database = tmp_path / "data" / "suiz.sqlite"

    def record(bridge, seq):
        waits = []

        def on_wait():
            assert len(waits) < 4
            waits.append(tuple(bridge.handlers))
            if bridge.notifications:
                stop.stopped.set()
            elif bridge.handlers:
                sample_round(bridge, seq)

        stop = RuntimeStop(on_wait)
        run(database, bridge=bridge, stop=stop, utcnow=lambda: OUTSIDE_TIMER_SLOTS)
        assert bridge.handlers == {}
        assert bridge.notifications == [(SUIZ_HEARTBEAT, 1, 0)]
        return waits

    bridge = FakeBridge()
    bridge.registration_failures = 1
    waits = record(bridge, 4)
    assert waits[0] == ()
    assert waits[1] == (SUIZ_READING, SUIZ_AMBIENT, SUIZ_IRRIGATION_RESULT, SUIZ_SAFETY)
    assert "router unavailable" in caplog.text

    store = SQLiteMeasurementStore(database)
    original = store.read()
    assert len(original) == 3
    mock = replace(original[0], source="mock", is_synthetic=True)
    store.save(mock)

    record(FakeBridge(), 5)
    records = store.read()
    assert len(records) == 6
    assert [row for row in records if row.sensors["seq"] == 4] == original
    assert {row.sensors["seq"] for row in records} == {4, 5}
    assert store.read(is_synthetic=True) == [mock]


def test_runtime_records_calibrated_real_measurements_and_keeps_raw_diagnostics(tmp_path):
    database = tmp_path / "calibrated.sqlite"
    bridge = FakeBridge()

    def on_wait():
        if bridge.notifications:
            stop.stopped.set()
            return
        a = Reading(1, "A", 1, 1000, 2310, 2290, 0, 0, 1971, 1, 0)
        bridge.emit(SUIZ_READING, a)
        bridge.emit(SUIZ_READING, a)  # a retransmission stays one calibrated row
        bridge.emit(SUIZ_READING, Reading(1, "A", 2, 2000, 2800, 1315, 0, 0, 1971, 1, 0))
        bridge.emit(SUIZ_READING, Reading(1, "B", 1, 1000, 2390, 2390, 0, 0, 1896, 1, 0))
        bridge.emit(SUIZ_READING, Reading(1, "B", 2, 2000, 1733, 1850, 0, 0, 1896, 1, 0))
        bridge.emit(SUIZ_READING, Reading(1, "B", 3, 3000, 4095, -1, 1, 1, 1896, 1, 1))
        bridge.emit(SUIZ_AMBIENT, AMBIENT)

    stop = RuntimeStop(on_wait)
    run(database, bridge=bridge, stop=stop, utcnow=lambda: OUTSIDE_TIMER_SLOTS)
    store = SQLiteMeasurementStore(database)
    a, a_clipped = store.read(bed_id="A")
    b, b_clipped, fault = store.read(bed_id="B")
    env, = store.read(bed_id="ENV")
    for row, adc5, adc10, pct, pulses in [
        (a, 2310, 2290, 50, 1971),
        (b, 2390, 2390, 40, 1896),
    ]:
        assert row.is_synthetic is False
        assert row.sensors["soil_5cm_raw_adc"] == adc5
        assert row.sensors["soil_10cm_raw_adc"] == adc10
        assert row.sensors["soil_5cm_pct"] == pytest.approx(pct)
        assert row.sensors["soil_10cm_pct"] == pytest.approx(pct)
        assert row.sensors["flow_pulses_total"] == pulses
        assert row.sensors["flow_liters_total"] == pytest.approx(1)
    assert a_clipped.sensors["soil_5cm_e1_clip"] == -1
    assert a_clipped.sensors["soil_10cm_e1_clip"] == 1
    assert a_clipped.sensors["soil_10cm_raw_adc"] == 1315
    assert a_clipped.sensors["soil_10cm_pct"] == 100
    assert b_clipped.sensors["soil_5cm_e1_clip"] == 1
    assert b_clipped.sensors["soil_5cm_raw_adc"] == 1733
    assert b_clipped.sensors["soil_5cm_pct"] == 100
    assert b_clipped.sensors["soil_10cm_e1_clip"] == 0  # exactly saturated
    assert fault.sensors["soil_5cm_e1_clip"] is None
    assert fault.sensors["soil_5cm_raw_adc"] == 4095
    assert fault.sensors["soil_5cm_pct"] is None
    assert fault.sensors["soil_10cm_pct"] is None
    assert fault.sensors["pump_on"] == 1
    assert fault.sensors["soil_5cm_st"] == 1
    assert fault.sensors["soil_10cm_st"] == 1
    assert env.sensors["dht_st"] == 0
    assert "soil_5cm_pct" not in env.sensors
    assert "soil_5cm_e1_clip" not in env.sensors
    assert "flow_liters_total" not in env.sensors
    assert store.read(is_synthetic=True) == []


def test_registration_does_not_drop_an_immediate_measurement(tmp_path):
    class EagerBridge(FakeBridge):
        def provide(self, name, handler):
            super().provide(name, handler)
            if name == SUIZ_READING:
                handler(*READING)

    store = SQLiteMeasurementStore(tmp_path / "startup.sqlite")
    store.initialize()
    service = BridgeRecorder(EagerBridge(), store.save)
    service.start()
    try:
        record, = store.read()
        assert record.bed_id == "A"
        assert not service.healthy()
    finally:
        service.close()


def test_failed_database_initialization_does_not_register_bridge(tmp_path):
    database = tmp_path / "directory.sqlite"
    database.mkdir()
    bridge = FakeBridge()
    with pytest.raises(sqlite3.OperationalError):
        run(database, bridge=bridge, stop=Event())
    assert bridge.handlers == {}
    assert bridge.notifications == []
