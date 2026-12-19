from datetime import datetime, timedelta, timezone

import pytest

from app.ingest.bridge_adapter import BridgeEventRecorder
from app.ingest.contract import SUIZ_IRRIGATION_RESULT, SUIZ_SAFETY, IrrigationResult, Safety
from app.storage.events import SQLiteEventLog


START = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)
DONE = (1, 7, "A", "done", "OK", 25_100, 336)
SAFETY = (1, "A", "TANK_LOW", 3_600_000)


class FakeBridge:
    def __init__(self):
        self.handlers = {}
        self.fail_on = None

    def provide(self, name, handler):
        if name == self.fail_on:
            raise ConnectionError("router unavailable")
        assert name not in self.handlers
        self.handlers[name] = handler

    def unprovide(self, name):
        del self.handlers[name]

    def emit(self, name, args):
        self.handlers[name](*args)


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now


@pytest.fixture
def setup(tmp_path):
    events = SQLiteEventLog(tmp_path / "suiz.sqlite")
    events.initialize()
    bridge = FakeBridge()
    clock = Clock()
    recorder = BridgeEventRecorder(bridge, events, utcnow=clock)
    recorder.start()
    yield recorder, bridge, events, clock
    recorder.close()


def test_start_registers_result_and_safety_handlers(setup):
    _, bridge, _, _ = setup
    assert set(bridge.handlers) == {SUIZ_IRRIGATION_RESULT, SUIZ_SAFETY}


def test_result_is_stored_as_real_data_with_receipt_time(setup):
    _, bridge, events, clock = setup
    clock.now = START + timedelta(seconds=30)
    bridge.emit(SUIZ_IRRIGATION_RESULT, DONE)
    stored, = events.read_results()
    assert stored.result == IrrigationResult(*DONE)
    assert stored.received_at == clock.now
    assert events.read_results(is_synthetic=True) == []


def test_repeated_result_is_kept_once(setup):
    _, bridge, events, clock = setup
    bridge.emit(SUIZ_IRRIGATION_RESULT, DONE)
    clock.now = START + timedelta(seconds=5)
    bridge.emit(SUIZ_IRRIGATION_RESULT, DONE)
    stored, = events.read_results()
    assert stored.received_at == START


def test_safety_is_stored_as_real_data(setup):
    _, bridge, events, _ = setup
    bridge.emit(SUIZ_SAFETY, SAFETY)
    stored, = events.read_safety()
    assert stored.safety == Safety(*SAFETY)
    assert stored.received_at == START
    assert events.read_safety(is_synthetic=True) == []


@pytest.mark.parametrize("name, args", [
    (SUIZ_IRRIGATION_RESULT, (1, 7, "C", "done", "OK", 25_100, 336)),
    (SUIZ_IRRIGATION_RESULT, (1, 7, "A", "done")),
    (SUIZ_SAFETY, (1, "A", "FIRE", 10)),
    (SUIZ_SAFETY, (2, "A", "TANK_LOW", 10)),
])
def test_invalid_messages_are_logged_and_not_stored(setup, caplog, name, args):
    _, bridge, events, _ = setup
    bridge.emit(name, args)
    assert events.read_results(is_synthetic=None) == []
    assert events.read_safety(is_synthetic=None) == []
    assert f"Rejected Bridge message {name}" in caplog.text


def test_a_storage_failure_is_logged_and_does_not_reach_the_bridge(setup, caplog, monkeypatch):
    recorder, bridge, events, _ = setup

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(events, "save_safety", broken)
    bridge.emit(SUIZ_SAFETY, SAFETY)
    assert "Could not store Bridge message suiz_safety" in caplog.text
    assert "disk full" in caplog.text


def test_conflicting_result_for_the_same_request_is_logged(setup, caplog):
    _, bridge, events, _ = setup
    bridge.emit(SUIZ_IRRIGATION_RESULT, DONE)
    bridge.emit(SUIZ_IRRIGATION_RESULT, (1, 7, "A", "aborted", "NO_FLOW", 10_000, 0))
    assert len(events.read_results()) == 1
    assert "Could not store Bridge message suiz_irrigation_result" in caplog.text


def test_close_unregisters_and_ignores_late_messages(setup):
    recorder, bridge, events, _ = setup
    handler = bridge.handlers[SUIZ_SAFETY]
    recorder.close()
    assert bridge.handlers == {}
    handler(*SAFETY)
    assert events.read_safety() == []


def test_failed_registration_unregisters_what_was_registered(tmp_path):
    events = SQLiteEventLog(tmp_path / "suiz.sqlite")
    events.initialize()
    bridge = FakeBridge()
    bridge.fail_on = SUIZ_SAFETY
    recorder = BridgeEventRecorder(bridge, events)
    with pytest.raises(ConnectionError):
        recorder.start()
    assert bridge.handlers == {}
