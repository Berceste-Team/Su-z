"""MCU → Python events (yazılım planı §4.3, §4.5): validation and SQLite log."""

from datetime import datetime, timedelta, timezone

import pytest

from app.ingest.contract import (
    ABORT_REASONS,
    DONE_REASON,
    EVENT_CODES,
    MESSAGE_FIELDS,
    SAFETY_CODES,
    SUIZ_IRRIGATION_RESULT,
    SUIZ_SAFETY,
    IrrigationResult,
    Safety,
    validate_event,
)
from app.storage.events import SQLiteEventLog


RECEIVED = datetime(2026, 12, 10, 18, 0, tzinfo=timezone(timedelta(hours=3)))
RESULT = (1, 7, "B", "done", "OK", 41_000, 980)
SAFETY = (1, "A", "TANK_LOW", 123_456)
INT32_MAX = 2**31 - 1


@pytest.fixture
def log(tmp_path):
    store = SQLiteEventLog(tmp_path / "suiz.sqlite")
    store.initialize()
    return store


def test_contract_fields_and_codes_match_plan():
    assert MESSAGE_FIELDS[SUIZ_IRRIGATION_RESULT] == IrrigationResult._fields == (
        "v", "req_id", "bed", "result", "reason", "run_ms", "pulses",
    )
    assert MESSAGE_FIELDS[SUIZ_SAFETY] == Safety._fields == ("v", "bed", "code", "up_ms")
    # §4.5 "Nerede" column: codes marked "aborted" and "safety".
    assert ABORT_REASONS == {"TANK_LOW", "NO_FLOW", "MAX_RUNTIME", "HEARTBEAT_LOST"}
    assert SAFETY_CODES == {
        "TANK_LOW", "LOCKED", "NO_FLOW", "MAX_RUNTIME", "HEARTBEAT_LOST", "BOOT",
    }
    assert ABORT_REASONS < EVENT_CODES and SAFETY_CODES < EVENT_CODES
    assert DONE_REASON == "OK"


def test_valid_events_are_returned_as_named_tuples():
    assert validate_event(SUIZ_IRRIGATION_RESULT, list(RESULT)) == IrrigationResult(*RESULT)
    assert validate_event(SUIZ_SAFETY, list(SAFETY)) == Safety(*SAFETY)
    aborted = (1, 8, "A", "aborted", "NO_FLOW", 3_000, 0)
    assert validate_event(SUIZ_IRRIGATION_RESULT, aborted).reason == "NO_FLOW"
    assert validate_event(SUIZ_SAFETY, (1, "-", "BOOT", 0)).bed == "-"


@pytest.mark.parametrize(("index", "value", "error"), [
    (0, 2, "v must"),
    (0, True, "v must"),
    (1, 0, "req_id"),
    (1, -1, "req_id"),
    (1, INT32_MAX + 1, "req_id"),
    (1, "7", "req_id"),
    (2, "-", "bed"),
    (2, "C", "bed"),
    (3, "rejected", "result"),  # #11: rejected requests send no result
    (3, "DONE", "result"),
    (4, "NO_FLOW", "reason"),   # done must carry DONE_REASON
    (4, "BUSY", "reason"),
    (5, -1, "run_ms"),
    (5, 1.5, "run_ms"),
    (6, -1, "pulses"),
    (6, True, "pulses"),
])
def test_invalid_irrigation_results_are_rejected(index, value, error):
    args = list(RESULT)
    args[index] = value
    with pytest.raises(ValueError, match=error):
        validate_event(SUIZ_IRRIGATION_RESULT, args)


@pytest.mark.parametrize("reason", ["OK", "BUSY", "LOCKED", "BOOT", "MIN_INTERVAL", "", ["NO_FLOW"], None])
def test_aborted_needs_an_abort_reason(reason):
    with pytest.raises(ValueError, match="reason"):
        validate_event(SUIZ_IRRIGATION_RESULT, (1, 7, "B", "aborted", reason, 10, 0))


@pytest.mark.parametrize(("index", "value", "error"), [
    (0, 0, "v must"),
    (1, "C", "bed"),
    (1, None, "bed"),
    (2, "OK", "code"),
    (2, "BUSY", "code"),
    (2, "tank_low", "code"),
    (2, ["BOOT"], "code"),
    (1, ["A"], "bed"),
    (3, -1, "up_ms"),
    (3, 2.0, "up_ms"),
])
def test_invalid_safety_events_are_rejected(index, value, error):
    args = list(SAFETY)
    args[index] = value
    with pytest.raises(ValueError, match=error):
        validate_event(SUIZ_SAFETY, args)


def test_unknown_names_and_wrong_shapes_are_rejected():
    with pytest.raises(ValueError, match="unsupported event"):
        validate_event("suiz_reading", (1,))
    with pytest.raises(ValueError, match="positional sequence"):
        validate_event(SUIZ_SAFETY, "1,A,BOOT,0")
    with pytest.raises(ValueError, match="requires 7 arguments"):
        validate_event(SUIZ_IRRIGATION_RESULT, RESULT[:-1])
    with pytest.raises(ValueError, match="requires 4 arguments"):
        validate_event(SUIZ_SAFETY, (*SAFETY, 0))


def test_result_is_stored_once_with_utc_receive_time(log):
    result = IrrigationResult(*RESULT)

    assert log.save_result(result, received_at=RECEIVED, is_synthetic=False) is True
    assert log.save_result(result, received_at=RECEIVED, is_synthetic=False) is False

    stored, = log.read_results()
    assert stored.result == result
    assert stored.received_at == RECEIVED.astimezone(timezone.utc)
    assert stored.received_at.tzinfo is timezone.utc
    assert stored.is_synthetic is False


def test_a_second_different_result_for_the_same_request_is_a_conflict(log):
    log.save_result(IrrigationResult(*RESULT), received_at=RECEIVED, is_synthetic=False)
    changed = IrrigationResult(1, 7, "B", "aborted", "MAX_RUNTIME", 60_000, 1500)

    with pytest.raises(ValueError, match="req_id 7"):
        log.save_result(changed, received_at=RECEIVED, is_synthetic=False)
    assert log.read_results()[0].result.result == "done"


def test_results_can_be_found_by_req_id(log):
    for req_id in (3, 9):
        log.save_result(
            IrrigationResult(1, req_id, "A", "done", "OK", 10_000, 200),
            received_at=RECEIVED, is_synthetic=False,
        )

    assert log.result_for(9).result.req_id == 9
    assert log.result_for(4) is None


def test_safety_events_are_appended_in_arrival_order(log):
    later = RECEIVED + timedelta(seconds=5)
    log.save_safety(Safety(1, "-", "BOOT", 0), received_at=RECEIVED, is_synthetic=False)
    log.save_safety(Safety(*SAFETY), received_at=later, is_synthetic=False)

    events = log.read_safety()
    assert [event.safety.code for event in events] == ["BOOT", "TANK_LOW"]
    assert events[1].received_at == later.astimezone(timezone.utc)


def test_real_and_synthetic_events_stay_apart(log):
    log.save_result(IrrigationResult(*RESULT), received_at=RECEIVED, is_synthetic=True)
    log.save_safety(Safety(*SAFETY), received_at=RECEIVED, is_synthetic=True)

    assert log.read_results() == [] and log.read_safety() == []
    assert len(log.read_results(is_synthetic=True)) == 1
    assert len(log.read_safety(is_synthetic=None)) == 1
    # A mock result must never answer for a real request with the same req_id.
    assert log.result_for(7) is None
    # The same req_id from a mock run does not collide with a real one.
    assert log.save_result(IrrigationResult(*RESULT), received_at=RECEIVED, is_synthetic=False)
    assert log.result_for(7) is not None and log.result_for(7, is_synthetic=True) is not None


@pytest.mark.parametrize("received_at", [datetime(2026, 12, 10, 18), "2026-12-10T18:00Z"])
def test_receive_time_must_be_aware(log, received_at):
    with pytest.raises(ValueError, match="received_at"):
        log.save_safety(Safety(*SAFETY), received_at=received_at, is_synthetic=False)


@pytest.mark.parametrize("flag", [None, 0, 1, "false"])
def test_is_synthetic_must_be_a_boolean(log, flag):
    with pytest.raises(ValueError, match="is_synthetic"):
        log.save_result(IrrigationResult(*RESULT), received_at=RECEIVED, is_synthetic=flag)


def test_only_validated_events_are_stored(log):
    with pytest.raises(ValueError):
        log.save_result(RESULT, received_at=RECEIVED, is_synthetic=False)
    with pytest.raises(ValueError):
        log.save_safety(Safety(1, "A", "OK", 0), received_at=RECEIVED, is_synthetic=False)
    assert log.read_results(is_synthetic=None) == [] and log.read_safety(is_synthetic=None) == []


def test_events_share_the_database_file_with_other_logs(tmp_path):
    from app.storage.commands import SQLiteCommandLog
    from app.storage.sqlite import SQLiteMeasurementStore

    path = tmp_path / "suiz.sqlite"
    for store in (SQLiteMeasurementStore(path), SQLiteCommandLog(path), SQLiteEventLog(path)):
        store.initialize()
    events = SQLiteEventLog(path)
    events.save_safety(Safety(*SAFETY), received_at=RECEIVED, is_synthetic=False)
    assert len(events.read_safety()) == 1
