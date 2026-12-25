"""The runtime wires bed A's timer, bed B's rule and the MCU's result and safety messages."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone, time as clock_time
from threading import Event, Thread
import time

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
from app.runtime import READY_HEARTBEAT_S, ready_to_irrigate, run
from app.settings import DEFAULT_SETTINGS, load_settings
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.manual_watering import SQLiteManualWateringLog
from app.storage.mode import SQLiteModeLog
from app.storage.sqlite import SQLiteMeasurementStore


AT_0805_TRT = datetime(2026, 12, 19, 5, 5, tzinfo=timezone.utc)
AT_1300_TRT = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
TIMEOUT_S = 10


class FakeBridge:
    """A fake MCU side: answers calls and, once registered, streams telemetry."""

    def __init__(self, answer="OK", streams=("A", "B", "ENV"), bed_b_adc=None):
        self.registration_failures = {}
        self.handlers = {}
        self.calls = []
        self.answer = answer
        self.called = Event()
        self.streams = streams
        self.bed_b_adc = bed_b_adc
        self.heartbeats = []

    def provide(self, name, handler):
        if self.registration_failures.get(name):
            self.registration_failures[name] -= 1
            raise ConnectionError("router unavailable")
        assert name not in self.handlers
        self.handlers[name] = handler
        if name == SUIZ_AMBIENT and self.streams:
            Thread(target=self._stream, daemon=True).start()

    def unprovide(self, name):
        del self.handlers[name]

    def notify(self, name, *args):
        self.heartbeats.append(args)

    def _stream(self):
        seq = 0
        while SUIZ_AMBIENT in self.handlers:
            seq += 1
            try:
                for bed in ("A", "B"):
                    if bed in self.streams:
                        adc5, adc10 = (2000, 2100)
                        if bed == "B" and self.bed_b_adc is not None:
                            adc5 = adc10 = self.bed_b_adc
                        self.handlers[SUIZ_READING](
                            *Reading(1, bed, seq, seq * 1000, adc5, adc10, 0, 0, 0, 1, 0))
                if "ENV" in self.streams:
                    self.handlers[SUIZ_AMBIENT](1, seq, seq * 1000, 21.0, 55.0, 0)
            except KeyError:  # handlers removed while stopping
                return
            time.sleep(0.05)

    def call(self, *args):
        self.calls.append(args)
        self.called.set()
        return self.answer


def normal_settings():
    """The packaged settings with pump requests on: the tests below check normal mode."""
    settings = load_settings(DEFAULT_SETTINGS)
    # Plain slots at 08:00 and 18:00, so the clock times below do not follow the settings file.
    slots = (clock_time(8), clock_time(18))
    return replace(settings, advisory=False,
                   timer=replace(settings.timer, times=slots, slot_doses=()))


def run_in_background(database, bridge, now, settings=None):
    stop = Event()
    thread = Thread(target=run, args=(database,), kwargs={
        "bridge": bridge, "stop": stop, "utcnow": lambda: now,
        "settings": settings or normal_settings(),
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


@pytest.fixture(autouse=True)
def quick_recovery(monkeypatch):
    # Same logic, shorter waits: readiness and heartbeat recovery are rechecked quickly.
    monkeypatch.setattr("app.policy.loop.READY_RETRY_S", 0.05)
    monkeypatch.setattr("app.control.heartbeat.RECOVERY_CHECK_S", 0.05)


# --- Hilal's review of #68: no irrigation request while Python is not healthy ---

def test_no_request_before_telemetry_and_heartbeat(database, caplog):
    bridge = FakeBridge(streams=())
    stop, thread = run_in_background(database, bridge, AT_0805_TRT)
    try:
        assert not bridge.called.wait(1.0)
    finally:
        finish(stop, thread)
    assert bridge.calls == []
    assert bridge.heartbeats == []
    assert "not ready" in caplog.text


def test_no_request_while_one_stream_is_missing(database):
    bridge = FakeBridge(streams=("A", "ENV"))
    stop, thread = run_in_background(database, bridge, AT_0805_TRT)
    try:
        assert not bridge.called.wait(1.0)
    finally:
        finish(stop, thread)
    assert bridge.calls == []


def test_a_stream_that_goes_stale_stops_requests_until_it_returns(database):
    clock = {"now": AT_0805_TRT - timedelta(minutes=35)}  # 07:30: healthy before the slot
    bridge = FakeBridge()
    stop = Event()
    thread = Thread(target=run, args=(database,), kwargs={
        "bridge": bridge, "stop": stop, "utcnow": lambda: clock["now"],
        # One-second decision period so the scenario plays out quickly.
        "settings": replace(normal_settings(), decision_period_s=1),
        "stale_after_s": 0.3,
    })
    thread.start()
    try:
        deadline = time.monotonic() + TIMEOUT_S
        while not bridge.heartbeats and time.monotonic() < deadline:
            time.sleep(0.02)
        assert bridge.heartbeats
        bridge.streams = ("A", "ENV")  # bed B stops reporting
        time.sleep(0.6)  # older than stale_after_s
        clock["now"] = AT_0805_TRT
        assert not bridge.called.wait(0.6)
        bridge.streams = ("A", "B", "ENV")
        assert bridge.called.wait(TIMEOUT_S)
    finally:
        finish(stop, thread)
    assert bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "A", 335, 39)]


def test_the_slot_stays_open_until_python_is_healthy(database):
    bridge = FakeBridge(streams=())
    stop, thread = run_in_background(database, bridge, AT_0805_TRT)
    try:
        assert not bridge.called.wait(0.5)
        bridge.streams = ("A", "B", "ENV")
        Thread(target=bridge._stream, daemon=True).start()
        assert bridge.called.wait(TIMEOUT_S)
    finally:
        finish(stop, thread)
    assert bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "A", 335, 39)]
    assert bridge.heartbeats  # a heartbeat went out before the request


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


def set_mode(database, measurement_only, at):
    database.parent.mkdir(parents=True, exist_ok=True)
    modes = SQLiteModeLog(database)
    modes.initialize()
    modes.set_measurement_only(measurement_only, at=at)


def wait_for(condition):
    deadline = time.monotonic() + TIMEOUT_S
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert condition()


def test_measurement_only_mode_records_everything_and_sends_no_request(database, caplog):
    set_mode(database, True, AT_0805_TRT - timedelta(hours=1))
    for run_number in (1, 2):  # the mode also holds after a restart
        bridge = FakeBridge(bed_b_adc=2700)  # bed B is dry and bed A's slot is open
        with caplog.at_level("INFO"):
            stop, thread = run_in_background(database, bridge, AT_0805_TRT)
            try:
                wait_for(lambda: bridge.heartbeats and len(
                    SQLiteDecisionLog(database).read(bed="B")) == run_number)
                bridge.handlers[SUIZ_SAFETY](1, "B", "TANK_LOW", 60_000)
            finally:
                finish(stop, thread)
        assert bridge.calls == []
    assert "measurement-only" in caplog.text
    assert SQLiteCommandLog(database).read() == []
    assert SQLiteMeasurementStore(database).read(bed_id="A")
    assert SQLiteMeasurementStore(database).read(bed_id="B")
    assert len(SQLiteEventLog(database).read_safety()) == 2
    skipped, = SQLiteDecisionLog(database).read(bed="A")
    assert skipped.decision.action == "wait"


@pytest.mark.parametrize("flow", [None, 0.135])
def test_advisory_mode_records_everything_and_never_asks_the_mcu_to_water(
        database, caplog, flow):
    """B2 (#103): the packaged settings send no suiz_irrigate, also after a restart.

    Bed A's slot is open and bed B is dry, so normal mode would water both. The flow
    of the removed pumps (0.135 L/min is too slow for the doses) must not stop the
    runtime: measurements, heartbeats and MCU events go on.
    """
    settings = load_settings(DEFAULT_SETTINGS)
    assert settings.advisory is True
    if flow is not None:
        slow = {bed: replace(item, flow_l_per_min=flow)
                for bed, item in settings.hydraulics.items()}
        settings = replace(settings, hydraulics=slow)
    for _ in range(2):
        bridge = FakeBridge(bed_b_adc=2700)
        with caplog.at_level("INFO"):
            stop, thread = run_in_background(database, bridge, AT_0805_TRT, settings)
            try:
                wait_for(lambda: bridge.heartbeats
                         and SQLiteMeasurementStore(database).read(bed_id="B"))
                bridge.handlers[SUIZ_SAFETY](1, "B", "TANK_LOW", 60_000)
                assert not bridge.called.wait(0.5)
            finally:
                finish(stop, thread)
        assert bridge.calls == []
    assert "advisory mode" in caplog.text
    assert SQLiteCommandLog(database).read() == []
    assert SQLiteMeasurementStore(database).read(bed_id="A")
    assert len(SQLiteEventLog(database).read_safety()) == 2


def test_advisory_runtime_counts_a_pour_before_the_first_tick(database):
    database.parent.mkdir(parents=True)
    SQLiteMeasurementStore(database).initialize()
    SQLiteDecisionLog(database).initialize()
    SQLiteManualWateringLog(database).record("A", 170, at=AT_0805_TRT - timedelta(minutes=4))

    bridge = FakeBridge()
    stop, thread = run_in_background(database, bridge, AT_0805_TRT,
                                     load_settings(DEFAULT_SETTINGS))
    try:
        wait_for(lambda: SQLiteDecisionLog(database).read(bed="A"))
    finally:
        finish(stop, thread)
    decision, = SQLiteDecisionLog(database).read(bed="A")
    assert decision.decision.action == "wait"
    assert decision.decision.dose_mm is None
    assert "already recorded" in decision.decision.reason
    assert bridge.calls == [] and SQLiteCommandLog(database).read() == []


def test_advisory_mode_advises_bed_a_once_per_slot_across_a_restart(database):
    """B2 (#103): bed A's 08:00 dose becomes one advice to pour, never a request."""
    for _ in range(2):
        bridge = FakeBridge()
        stop, thread = run_in_background(database, bridge, AT_0805_TRT,
                                         load_settings(DEFAULT_SETTINGS))
        try:
            wait_for(lambda: bridge.heartbeats and SQLiteDecisionLog(database).read(bed="A"))
            assert not bridge.called.wait(0.3)
        finally:
            finish(stop, thread)
        assert bridge.calls == []
    advice, = SQLiteDecisionLog(database).read(bed="A")
    assert (advice.decision.policy, advice.decision.action) == ("timer", "advise")
    assert advice.decision.dose_mm == 1.0
    assert advice.decision.inputs["ml"] == pytest.approx(170.0)
    assert advice.req_ids == ()
    assert SQLiteCommandLog(database).read() == []


@pytest.mark.parametrize("streams", [(), ("A", "B")])
def test_advisory_mode_advises_bed_a_without_fresh_data(database, caplog, streams):
    """B2 (#103): the readiness gate keeps requests from the MCU; advice needs none.

    No data at all, or the DHT22 (ENV) silent: bed A's 08:00 advice still comes on time,
    and the team sees it in the log.
    """
    database.parent.mkdir(parents=True)
    SQLiteDecisionLog(database).initialize()
    bridge = FakeBridge(streams=streams)
    with caplog.at_level("INFO"):
        stop, thread = run_in_background(database, bridge, AT_0805_TRT,
                                         load_settings(DEFAULT_SETTINGS))
        try:
            wait_for(lambda: SQLiteDecisionLog(database).read(bed="A"))
            assert not bridge.called.wait(0.3)
        finally:
            finish(stop, thread)
    assert bridge.calls == []
    advice, = SQLiteDecisionLog(database).read(bed="A")
    assert advice.decision.action == "advise"
    assert "Bed A advice: pour 170 mL" in caplog.text
    assert "not ready" not in caplog.text


def seed_bed_b(database, adc, now):
    """Ten minutes of bed B readings, so the rule decides on its first tick."""
    database.parent.mkdir(parents=True, exist_ok=True)
    store = SQLiteMeasurementStore(database)
    store.initialize()
    for minute in range(10):
        sample = Reading(1, "B", minute, minute * 60_000, adc, adc, 0, 0, 0, 1, 0)
        at = now - timedelta(minutes=minute)
        store.save(v1_to_measurement(
            {"name": SUIZ_READING, "args": sample, "timestamp": at.isoformat(),
             "is_synthetic": False}, source="uno-q-bridge"))


def test_advisory_mode_advises_dry_bed_b_and_counts_the_recorded_pour(database):
    """B2 (#103): one advice, no repeat after a restart, and the pour starts the settle time."""
    seed_bed_b(database, 2700, AT_1300_TRT)
    log = SQLiteDecisionLog(database)
    log.initialize()
    for run_number in (1, 2, 3):
        if run_number == 3:
            SQLiteManualWateringLog(database).record("B", 340.0, at=AT_1300_TRT)
        bridge = FakeBridge(bed_b_adc=2700)
        stop, thread = run_in_background(database, bridge, AT_1300_TRT,
                                         load_settings(DEFAULT_SETTINGS))
        try:
            wait_for(lambda: len(log.read(bed="B")) == run_number)
            assert not bridge.called.wait(0.3)
        finally:
            finish(stop, thread)
        assert bridge.calls == []
    advice, waiting, settling = (item.decision for item in log.read(bed="B"))
    assert (advice.policy, advice.action, advice.state) == ("rules", "advise", "sulama")
    assert advice.dose_mm == 2.0
    assert advice.inputs["ml"] == pytest.approx(340.0)
    assert (waiting.action, waiting.state) == ("wait", "sulama")
    assert "waiting for a recorded pour" in waiting.reason
    assert (settling.action, settling.state) == ("wait", "izleme")
    assert settling.inputs["window_mm"] == pytest.approx(2.0)
    assert SQLiteCommandLog(database).read() == []


def test_normal_mode_counts_a_recorded_pour_as_bed_b_water(database):
    """B2 (#103): a pour by hand before the switch back still holds the settle time."""
    seed_bed_b(database, 2700, AT_1300_TRT)
    log = SQLiteDecisionLog(database)
    log.initialize()
    SQLiteManualWateringLog(database).record("B", 340.0, at=AT_1300_TRT - timedelta(minutes=15))
    bridge = FakeBridge(bed_b_adc=2700)
    stop, thread = run_in_background(database, bridge, AT_1300_TRT)
    try:
        wait_for(lambda: log.read(bed="B"))
        assert not bridge.called.wait(0.3)
    finally:
        finish(stop, thread)
    assert bridge.calls == []
    settling, = log.read(bed="B")
    assert (settling.decision.action, settling.decision.state) == ("wait", "izleme")


def test_measurement_only_warning_in_advisory_mode_mentions_advice_and_keepalive(database, caplog):
    """#112: operators must see that measurement-only also halts B2 advice and keepalive."""
    set_mode(database, True, AT_0805_TRT - timedelta(hours=1))
    SQLiteDecisionLog(database).initialize()
    bridge = FakeBridge()
    with caplog.at_level("WARNING"):
        stop, thread = run_in_background(database, bridge, AT_0805_TRT,
                                         load_settings(DEFAULT_SETTINGS))
        try:
            wait_for(lambda: SQLiteDecisionLog(database).read(bed="A"))
        finally:
            finish(stop, thread)
    assert "measurement-only" in caplog.text
    assert "advice" in caplog.text and "keepalive" in caplog.text


def test_return_to_normal_mode_does_not_send_the_skipped_slot(database):
    set_mode(database, True, AT_0805_TRT - timedelta(hours=1))
    set_mode(database, False, AT_0805_TRT - timedelta(minutes=1))
    bridge = FakeBridge()
    stop, thread = run_in_background(database, bridge, AT_0805_TRT)
    try:
        wait_for(lambda: bridge.heartbeats and SQLiteDecisionLog(database).read(bed="A"))
        assert not bridge.called.wait(0.3)
    finally:
        finish(stop, thread)
    assert bridge.calls == []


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
    settings = normal_settings()
    settings = replace(settings, bed_b=replace(settings.bed_b, threshold_pct=None, calibration=None))
    stop, thread = run_in_background(database, bridge, AT_0805_TRT, settings)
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


@pytest.mark.parametrize("adc, irrigates", [(2500, True), (2390, True), (2389, False)])
def test_bed_b_rule_uses_measured_e1_threshold(database, adc, irrigates):
    database.parent.mkdir(parents=True)
    store = SQLiteMeasurementStore(database)
    store.initialize()
    for minute in range(10):
        sample = Reading(1, "B", minute, minute * 60_000, adc, adc, 0, 0, 0, 1, 0)
        at = AT_1300_TRT - timedelta(minutes=minute)
        store.save(v1_to_measurement(
            {"name": SUIZ_READING, "args": sample, "timestamp": at.isoformat(),
             "is_synthetic": False}, source="uno-q-bridge"))

    SQLiteDecisionLog(database).initialize()
    bridge = FakeBridge(bed_b_adc=adc)
    stop, thread = run_in_background(database, bridge, AT_1300_TRT)
    try:
        deadline = time.monotonic() + TIMEOUT_S
        log = SQLiteDecisionLog(database)
        while not log.read(bed="B") and time.monotonic() < deadline:
            time.sleep(0.02)
        stored, = log.read(bed="B")
        assert stored.decision.inputs["moisture_pct"] == pytest.approx(100 * (2750 - adc) / 900)
        assert stored.decision.inputs["threshold_pct"] == 40.0
        if irrigates:
            assert bridge.called.wait(TIMEOUT_S)
    finally:
        finish(stop, thread)
    if irrigates:
        assert bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "B", 645, 60)]
        assert (stored.decision.policy, stored.decision.state) == ("rules", "sulama")
    else:
        assert bridge.calls == []
        assert stored.decision.action == "wait"
        assert stored.decision.state == "normal"


class Health:
    def __init__(self, healthy, sent):
        self._healthy, self._sent = healthy, sent
        self.asked = []

    def healthy(self):
        return self._healthy

    def sent_within(self, seconds):
        self.asked.append(seconds)
        return self._sent


@pytest.mark.parametrize("healthy, sent, ready", [
    (True, True, True), (False, True, False), (True, False, False), (False, False, False),
])
def test_ready_needs_fresh_data_and_a_recent_heartbeat(healthy, sent, ready):
    state = Health(healthy, sent)
    assert ready_to_irrigate(state, state) is ready
    if healthy:
        assert state.asked == [READY_HEARTBEAT_S]
    assert READY_HEARTBEAT_S == 30
