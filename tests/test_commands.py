"""Python → MCU commands (yazılım planı §4.4–4.5), tested with a fake Bridge."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from app.control.commands import CommandSender, IrrigationRequest
from app.ingest.contract import (
    EVENT_CODES,
    IRRIGATE_REJECT_CODES,
    MESSAGE_FIELDS,
    RESET_LOCK_ANSWERS,
    SUIZ_HEARTBEAT,
    SUIZ_IRRIGATE,
    SUIZ_IRRIGATION_RESULT,
    SUIZ_RESET_LOCK,
    SUIZ_SAFETY,
)
from app.storage.commands import SQLiteCommandLog


START = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
INT32_MAX = 2**31 - 1


class FakeBridge:
    """Records Bridge.call arguments and replies with scripted answers."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def call(self, name, *args):
        self.calls.append((name, *args))
        answer = self.answers.pop(0) if self.answers else "OK"
        if isinstance(answer, BaseException):
            raise answer
        return answer


class FakeClock:
    def __init__(self):
        self.now = START

    def __call__(self):
        current = self.now
        self.now += timedelta(minutes=1)
        return current


@pytest.fixture
def log(tmp_path):
    store = SQLiteCommandLog(tmp_path / "suiz.sqlite")
    store.initialize()
    return store


def sender(log, bridge, *, is_synthetic=True):
    return CommandSender(bridge, log, is_synthetic=is_synthetic, clock=FakeClock())


def test_contract_names_and_codes_match_plan():
    assert (SUIZ_IRRIGATE, SUIZ_HEARTBEAT, SUIZ_RESET_LOCK) == (
        "suiz_irrigate", "suiz_heartbeat", "suiz_reset_lock",
    )
    assert (SUIZ_IRRIGATION_RESULT, SUIZ_SAFETY) == ("suiz_irrigation_result", "suiz_safety")
    assert MESSAGE_FIELDS[SUIZ_IRRIGATE] == ("v", "req_id", "bed", "target_pulses", "max_run_s")
    assert MESSAGE_FIELDS[SUIZ_RESET_LOCK] == ("v", "bed")
    # §4.5: codes marked "ret" are the only answers besides OK.
    assert IRRIGATE_REJECT_CODES == {
        "TANK_LOW", "BUSY", "MIN_INTERVAL", "DAILY_LIMIT", "LOCKED", "BAD_ARGS",
    }
    assert IRRIGATE_REJECT_CODES < EVENT_CODES
    # §4.4: suiz_reset_lock answers OK or BAD_ARGS, never LOCKED.
    assert RESET_LOCK_ANSWERS == {"OK", "BAD_ARGS"}


def test_irrigate_sends_contract_arguments_in_order(log):
    bridge = FakeBridge("OK", "OK")
    commands = sender(log, bridge)

    first = commands.irrigate(IrrigationRequest(bed="B", target_pulses=1000, max_run_s=50))
    second = commands.irrigate(IrrigationRequest(bed="A", target_pulses=1000, max_run_s=50))

    assert bridge.calls == [
        ("suiz_irrigate", 1, 1, "B", 1000, 50),
        ("suiz_irrigate", 1, 2, "A", 1000, 50),
    ]
    assert (first.req_id, second.req_id) == (1, 2)
    assert first.accepted and second.accepted


def test_req_id_survives_a_restart(tmp_path):
    path = tmp_path / "suiz.sqlite"
    first_log = SQLiteCommandLog(path)
    first_log.initialize()
    sender(first_log, FakeBridge()).irrigate(IrrigationRequest("A", 500, 30))

    restarted_log = SQLiteCommandLog(path)
    restarted_log.initialize()
    bridge = FakeBridge()
    outcome = sender(restarted_log, bridge).irrigate(IrrigationRequest("A", 500, 30))

    assert outcome.req_id == 2
    assert bridge.calls[0][2] == 2


def test_req_id_is_not_reused_after_the_last_row_is_deleted(tmp_path):
    path = tmp_path / "suiz.sqlite"
    log = SQLiteCommandLog(path)
    log.initialize()
    commands = sender(log, FakeBridge())
    commands.irrigate(IrrigationRequest("A", 500, 30))
    commands.irrigate(IrrigationRequest("A", 500, 30))
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DELETE FROM commands WHERE req_id = 2")

    assert commands.irrigate(IrrigationRequest("A", 500, 30)).req_id == 3


@pytest.mark.parametrize("code", sorted(IRRIGATE_REJECT_CODES))
def test_reject_codes_are_recorded_and_only_busy_may_be_retried(log, code):
    outcome = sender(log, FakeBridge(code)).irrigate(IrrigationRequest("B", 800, 40))

    assert outcome.answer == code
    assert outcome.error is None
    assert not outcome.accepted
    assert outcome.retry_allowed is (code == "BUSY")
    record, = log.read(is_synthetic=True)
    assert (record.req_id, record.kind, record.answer) == (outcome.req_id, "irrigate", code)


def test_accepted_request_is_recorded_with_its_arguments(log):
    outcome = sender(log, FakeBridge("OK")).irrigate(IrrigationRequest("B", 1200, 50))

    assert outcome.accepted and not outcome.retry_allowed
    record, = log.read(is_synthetic=True)
    assert record.kind == "irrigate"
    assert (record.bed, record.target_pulses, record.max_run_s) == ("B", 1200, 50)
    assert (record.answer, record.error, record.is_synthetic) == ("OK", None, True)
    assert record.sent_at == START
    assert record.sent_at.tzinfo is timezone.utc


@pytest.mark.parametrize(("bed", "pulses", "seconds"), [
    ("C", 100, 30),
    ("a", 100, 30),
    (None, 100, 30),
    ("A", 0, 30),
    ("A", -5, 30),
    ("A", 1.5, 30),
    ("A", True, 30),
    ("A", INT32_MAX + 1, 30),
    ("A", 100, 0),
    ("A", 100, -1),
    ("A", 100, 2.0),
    ("A", 100, True),
])
def test_invalid_requests_are_rejected_before_the_bridge(bed, pulses, seconds):
    with pytest.raises(ValueError):
        IrrigationRequest(bed=bed, target_pulses=pulses, max_run_s=seconds)


def test_irrigate_accepts_only_a_validated_request(log):
    bridge = FakeBridge()
    with pytest.raises(ValueError):
        sender(log, bridge).irrigate(("A", 100, 30))
    assert bridge.calls == []
    assert log.read(is_synthetic=None) == []


@pytest.mark.parametrize("failure", [TimeoutError("no answer"), RuntimeError("bridge down")])
def test_bridge_failure_is_recorded_once_and_never_retried(log, failure):
    bridge = FakeBridge(failure)
    outcome = sender(log, bridge).irrigate(IrrigationRequest("A", 500, 30))

    assert len(bridge.calls) == 1
    assert outcome.answer is None
    assert type(failure).__name__ in outcome.error
    assert not outcome.accepted and not outcome.retry_allowed
    record, = log.read(is_synthetic=True)
    assert (record.answer, record.error) == (None, outcome.error)


@pytest.mark.parametrize("answer", ["WHAT", "ok", "", None, 0, "NO_FLOW", "HEARTBEAT_LOST"])
def test_unexpected_answer_is_recorded_as_error(log, answer):
    outcome = sender(log, FakeBridge(answer)).irrigate(IrrigationRequest("A", 500, 30))

    assert outcome.answer is None
    assert "unexpected answer" in outcome.error
    assert not outcome.accepted and not outcome.retry_allowed


def test_command_is_logged_before_the_bridge_is_called(log):
    seen = []

    class InspectingBridge:
        def call(self, name, *args):
            seen.extend(log.read(is_synthetic=True))
            return "OK"

    sender(log, InspectingBridge()).irrigate(IrrigationRequest("A", 500, 30))

    pending, = seen
    assert (pending.answer, pending.error) == (None, None)


def test_reset_lock_sends_bed_and_records_answer(log):
    bridge = FakeBridge("OK")
    outcome = sender(log, bridge).reset_lock("B")

    assert bridge.calls == [("suiz_reset_lock", 1, "B")]
    assert outcome.accepted
    record, = log.read(is_synthetic=True)
    assert (record.kind, record.bed, record.target_pulses, record.max_run_s) == (
        "reset_lock", "B", None, None,
    )


def test_reset_lock_rejects_bad_bed_and_unexpected_answers(log):
    bridge = FakeBridge("LOCKED")
    with pytest.raises(ValueError):
        sender(log, bridge).reset_lock("C")
    assert bridge.calls == []

    # §4.4: LOCKED is no longer a valid reset_lock answer.
    outcome = sender(log, bridge).reset_lock("A")
    assert outcome.answer is None and "unexpected answer" in outcome.error


def test_real_and_synthetic_commands_stay_apart(log):
    sender(log, FakeBridge(), is_synthetic=True).irrigate(IrrigationRequest("A", 500, 30))
    sender(log, FakeBridge(), is_synthetic=False).irrigate(IrrigationRequest("B", 500, 30))

    assert [r.bed for r in log.read()] == ["B"]
    assert [r.bed for r in log.read(is_synthetic=True)] == ["A"]
    assert [r.bed for r in log.read(is_synthetic=None)] == ["A", "B"]


def test_is_synthetic_must_be_a_boolean(log):
    with pytest.raises(ValueError):
        CommandSender(FakeBridge(), log, is_synthetic=1)


def test_clock_must_return_aware_time(log):
    commands = CommandSender(
        FakeBridge(), log, is_synthetic=True, clock=lambda: datetime(2026, 12, 7, 9),
    )
    with pytest.raises(ValueError):
        commands.irrigate(IrrigationRequest("A", 500, 30))


def test_req_id_never_exceeds_int32(tmp_path):
    path = tmp_path / "suiz.sqlite"
    log = SQLiteCommandLog(path)
    log.initialize()
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "INSERT INTO commands (req_id, kind, bed, sent_at_utc, is_synthetic)"
            " VALUES (?, 'irrigate', 'A', ?, 1)",
            (INT32_MAX, START.isoformat()),
        )
    bridge = FakeBridge()

    with pytest.raises(ValueError, match="req_id"):
        sender(log, bridge).irrigate(IrrigationRequest("A", 500, 30))
    assert bridge.calls == []


def test_before_send_gets_the_req_id_before_the_bridge_is_called(log):
    bridge = FakeBridge("OK")
    seen = []

    def before_send(req_id):
        seen.append((req_id, len(bridge.calls)))

    outcome = sender(log, bridge).irrigate(
        IrrigationRequest(bed="A", target_pulses=335, max_run_s=39), before_send=before_send)
    assert seen == [(outcome.req_id, 0)]
    assert len(bridge.calls) == 1


def test_a_failing_before_send_stops_the_request_and_is_recorded(log):
    bridge = FakeBridge("OK")

    def before_send(req_id):
        raise sqlite3.OperationalError("database is locked")

    with pytest.raises(sqlite3.OperationalError):
        sender(log, bridge).irrigate(
            IrrigationRequest(bed="A", target_pulses=335, max_run_s=39), before_send=before_send)
    assert bridge.calls == []
    record, = log.read(is_synthetic=True)
    assert record.answer is None
    assert record.error == "not sent: OperationalError: database is locked"
