"""The runtime wires bed A's timer, bed B's rule and the MCU's result and safety messages."""

from datetime import datetime, timedelta, timezone
from threading import Event, Thread

import pytest

from app.ingest.contract import (
    SUIZ_AMBIENT,
    SUIZ_IRRIGATE,
    SUIZ_IRRIGATION_RESULT,
    SUIZ_READING,
    SUIZ_SAFETY,
    Reading,
)
from app.ingest.mock_adapter import v1_to_measurement
from app.runtime import run
from app.settings import DEFAULT_SETTINGS, load_settings
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.sqlite import SQLiteMeasurementStore


AT_0805_TRT = datetime(2026, 12, 19, 5, 5, tzinfo=timezone.utc)
AT_1300_TRT = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
TIMEOUT_S = 10


class FakeBridge:
    def __init__(self, answer="OK"):
        self.registration_failures = {}
        self.handlers = {}
        self.calls = []
        self.answer = answer
        self.called = Event()

    def provide(self, name, handler):
        if self.registration_failures.get(name):
            self.registration_failures[name] -= 1
            raise ConnectionError("router unavailable")
        assert name not in self.handlers
        self.handlers[name] = handler

    def unprovide(self, name):
        del self.handlers[name]

    def notify(self, name, *args):
        pass

    def call(self, *args):
        self.calls.append(args)
        self.called.set()
        return self.answer


def run_in_background(database, bridge, now, settings=None):
    stop = Event()
    thread = Thread(target=run, args=(database,), kwargs={
        "bridge": bridge, "stop": stop, "utcnow": lambda: now,
        "settings": settings or load_settings(DEFAULT_SETTINGS),
    })
    thread.start()
    return stop, thread


def finish(stop, thread):
    stop.set()
    thread.join(TIMEOUT_S)
    assert not thread.is_alive()


@pytest.fixture
def database(tmp_path):
    return tmp_path / "data" / "suiz.sqlite"


def test_timer_slot_is_requested_from_the_mcu_and_its_result_is_stored(database):
    bridge = FakeBridge()
    stop, thread = run_in_background(database, bridge, AT_0805_TRT)
    try:
        assert bridge.called.wait(TIMEOUT_S)
        assert set(bridge.handlers) == {
            SUIZ_READING, SUIZ_AMBIENT, SUIZ_IRRIGATION_RESULT, SUIZ_SAFETY,
        }
        bridge.handlers[SUIZ_IRRIGATION_RESULT](1, 1, "A", "done", "OK", 25_200, 336)
        bridge.handlers[SUIZ_SAFETY](1, "B", "TANK_LOW", 60_000)
    finally:
        finish(stop, thread)

    # 1 mm on 0.17 m² at 1971 pulses/L; 25.5 s expected × 1.5 → 39 s
    assert bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "A", 335, 39)]
    assert bridge.handlers == {}

    stored, = SQLiteDecisionLog(database).read(bed="A")
    assert stored.req_ids == (1,)
    assert stored.decision.policy == "timer"
    assert stored.decision.bed == "A"
    assert stored.decision.is_synthetic is False

    command, = SQLiteCommandLog(database).read()
    assert command.answer == "OK"
    assert command.is_synthetic is False
    assert command.sent_at == AT_0805_TRT

    events = SQLiteEventLog(database)
    result = events.result_for(1)
    assert result.result.pulses == 336
    assert result.received_at == AT_0805_TRT
    safety, = events.read_safety()
    assert safety.safety.code == "TANK_LOW"
    assert safety.received_at == AT_0805_TRT


def test_restart_in_the_same_slot_does_not_water_again(database):
    first = FakeBridge()
    stop, thread = run_in_background(database, first, AT_0805_TRT)
    try:
        assert first.called.wait(TIMEOUT_S)
    finally:
        finish(stop, thread)

    second = FakeBridge()
    stop, thread = run_in_background(database, second, AT_0805_TRT)
    try:
        assert not second.called.wait(0.5)
    finally:
        finish(stop, thread)
    assert second.calls == []
    assert len(SQLiteDecisionLog(database).read(bed="A")) == 1


def test_no_request_outside_a_slot(database):
    bridge = FakeBridge()
    stop, thread = run_in_background(database, bridge, AT_1300_TRT)
    try:
        assert not bridge.called.wait(0.5)
    finally:
        finish(stop, thread)
    assert bridge.calls == []


def test_bed_b_is_not_watered_before_e1_values_are_set(database):
    bridge = FakeBridge()
    stop, thread = run_in_background(database, bridge, AT_0805_TRT)
    try:
        assert bridge.called.wait(TIMEOUT_S)
    finally:
        finish(stop, thread)
    assert {call[3] for call in bridge.calls} == {"A"}


def test_failed_event_handler_registration_is_retried_cleanly(database, monkeypatch, caplog):
    monkeypatch.setattr("app.runtime.REGISTRATION_RETRY_S", 0)
    bridge = FakeBridge()
    bridge.registration_failures[SUIZ_SAFETY] = 1
    stop, thread = run_in_background(database, bridge, AT_0805_TRT)
    try:
        assert bridge.called.wait(TIMEOUT_S)
        assert len(bridge.handlers) == 4
    finally:
        finish(stop, thread)
    assert caplog.text.count("Bridge registration failed") == 1  # one retry is enough
    assert "router unavailable" in caplog.text
    assert bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "A", 335, 39)]


E1 = """threshold_pct = 40.0

[bed_b.calibration.soil_5cm]
dry_adc = 2600
wet_adc = 1100

[bed_b.calibration.soil_10cm]
dry_adc = 2600
wet_adc = 1100
"""


def test_dry_bed_b_is_watered_by_its_rule(database, tmp_path):
    custom = tmp_path / "settings.toml"
    custom.write_text(DEFAULT_SETTINGS.read_text(encoding="utf-8") + E1, encoding="utf-8")
    database.parent.mkdir(parents=True)
    store = SQLiteMeasurementStore(database)
    store.initialize()
    for minute in range(10):
        sample = Reading(1, "B", minute, minute * 60_000, 2300, 2300, 0, 0, 0, 1, 0)
        at = AT_1300_TRT - timedelta(minutes=minute)
        store.save(v1_to_measurement(
            {"name": SUIZ_READING, "args": sample, "timestamp": at.isoformat(),
             "is_synthetic": False}, source="uno-q-bridge"))

    bridge = FakeBridge()
    stop, thread = run_in_background(database, bridge, AT_1300_TRT, load_settings(custom))
    try:
        assert bridge.called.wait(TIMEOUT_S)
    finally:
        finish(stop, thread)
    assert bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "B", 645, 60)]
    stored = SQLiteDecisionLog(database).decision_for(1)
    assert (stored.decision.policy, stored.decision.state) == ("rules", "sulama")
