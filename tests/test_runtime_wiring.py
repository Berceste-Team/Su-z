"""The runtime wires the bed A timer and the MCU's result and safety messages."""

from datetime import datetime, timezone
from threading import Event, Thread

import pytest

from app.ingest.contract import (
    SUIZ_AMBIENT,
    SUIZ_IRRIGATE,
    SUIZ_IRRIGATION_RESULT,
    SUIZ_READING,
    SUIZ_SAFETY,
)
from app.runtime import run
from app.settings import DEFAULT_SETTINGS, load_settings
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog
from app.storage.events import SQLiteEventLog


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


def run_in_background(database, bridge, now):
    stop = Event()
    thread = Thread(target=run, args=(database,), kwargs={
        "bridge": bridge, "stop": stop, "utcnow": lambda: now,
        "settings": load_settings(DEFAULT_SETTINGS),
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

    stored, = SQLiteDecisionLog(database).read()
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
    assert len(SQLiteDecisionLog(database).read()) == 1


def test_no_request_outside_a_slot(database):
    bridge = FakeBridge()
    stop, thread = run_in_background(database, bridge, AT_1300_TRT)
    try:
        assert not bridge.called.wait(0.5)
    finally:
        finish(stop, thread)
    assert bridge.calls == []


def test_bed_b_is_never_watered_by_the_runtime_yet(database):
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
