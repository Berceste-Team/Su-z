"""Decision log (README §7.1, §7.5; #11 dose parts; #34 backup dose; shadow mode)."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import (
    ACTIONS,
    POLICIES,
    STATES,
    Decision,
    SQLiteDecisionLog,
)


DECIDED = datetime(2026, 12, 12, 9, 0, tzinfo=timezone(timedelta(hours=3)))


def decision(**changes):
    values = dict(
        decided_at=DECIDED,
        bed="B",
        policy="rules",
        action="irrigate",
        state="sulama",
        dose_mm=4.0,
        reason="Toprak nemi eşiğin altında; bütçe uygun.",
        inputs={"soil_5cm_pct": 27.0, "soil_10cm_pct": 31.0, "threshold_pct": 30.0},
        confidence=0.88,
        shadow=False,
        is_synthetic=False,
    )
    values.update(changes)
    return Decision(**values)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "suiz.sqlite"


@pytest.fixture
def commands(path):
    store = SQLiteCommandLog(path)
    store.initialize()
    return store


@pytest.fixture
def log(path, commands):
    store = SQLiteDecisionLog(path)
    store.initialize()
    return store


def sent(commands, bed="B", *, is_synthetic=False, kind="irrigate"):
    """Write a command the way CommandSender does and return its req_id."""
    irrigate = kind == "irrigate"
    return commands.reserve(
        kind=kind, bed=bed,
        target_pulses=330 if irrigate else None, max_run_s=50 if irrigate else None,
        sent_at=DECIDED, is_synthetic=is_synthetic,
    )


def test_vocabularies():
    assert POLICIES == {"timer", "rules", "backup_dose", "model"}
    assert ACTIONS == {"irrigate", "advise", "wait"}
    # README §7.5 decision states.
    assert STATES == {"normal", "izleme", "sulama", "kritik_su", "guvenli_bekleme", "kilit"}


def test_advice_round_trips_with_its_dose(log):
    """B2 (#103): a dose to pour by hand is kept like a decision, with its millimetres."""
    advice = decision(policy="timer", action="advise", state=None, dose_mm=1.0,
                      inputs={"slot": "2026-12-26T08:00:00+03:00", "ml": 170.0})
    log.record(advice)
    stored, = log.read()
    assert stored.decision.action == "advise"
    assert stored.decision.dose_mm == 1.0
    assert stored.decision.inputs["ml"] == 170.0
    assert stored.req_ids == ()


def test_decision_round_trips_with_utc_time(log):
    decision_id = log.record(decision())

    stored, = log.read()
    assert stored.decision_id == decision_id == 1
    assert stored.decision == decision(decided_at=DECIDED.astimezone(timezone.utc))
    assert stored.decision.decided_at.tzinfo is timezone.utc
    assert stored.req_ids == ()


def test_dose_parts_belong_to_one_decision_in_order(log, commands):
    decision_id = log.record(decision(dose_mm=4.0))
    first, second = sent(commands), sent(commands)
    for req_id in (first, second):
        log.attach_command(decision_id, req_id)

    assert log.read()[0].req_ids == (first, second)
    assert log.decision_for(second).decision_id == decision_id
    assert log.decision_for(99) is None


def test_a_command_belongs_to_at_most_one_decision(log, commands):
    first = log.record(decision())
    second = log.record(decision())
    req_id = sent(commands)
    log.attach_command(first, req_id)

    with pytest.raises(ValueError, match=f"req_id {req_id}"):
        log.attach_command(second, req_id)
    with pytest.raises(ValueError, match=f"req_id {req_id}"):
        log.attach_command(first, req_id)


def test_commands_attach_only_to_executed_irrigation_decisions(log, commands):
    shadow = log.record(decision(policy="model", shadow=True))
    wait = log.record(decision(action="wait", state="normal", dose_mm=None))
    advice = log.record(decision(action="advise"))
    req_id = sent(commands)

    with pytest.raises(ValueError, match="shadow"):
        log.attach_command(shadow, req_id)
    with pytest.raises(ValueError, match="irrigate"):
        log.attach_command(wait, req_id)
    with pytest.raises(ValueError, match="irrigate"):  # B2 advice is poured by hand (#103)
        log.attach_command(advice, req_id)
    with pytest.raises(ValueError, match="decision 999"):
        log.attach_command(999, req_id)
    assert all(stored.req_ids == () for stored in log.read())


def test_a_decision_links_only_its_own_kind_of_command(log, commands):
    real_b = log.record(decision(bed="B", is_synthetic=False))

    with pytest.raises(ValueError, match="no command"):
        log.attach_command(real_b, 4242)
    with pytest.raises(ValueError, match="bed"):
        log.attach_command(real_b, sent(commands, "A"))
    with pytest.raises(ValueError, match="synthetic"):
        log.attach_command(real_b, sent(commands, "B", is_synthetic=True))
    with pytest.raises(ValueError, match="irrigate"):
        log.attach_command(real_b, sent(commands, "B", kind="reset_lock"))
    assert log.read()[0].req_ids == ()


def test_attaching_needs_the_command_log(tmp_path):
    log = SQLiteDecisionLog(tmp_path / "decisions-only.sqlite")
    log.initialize()
    with pytest.raises(ValueError, match="command log"):
        log.attach_command(log.record(decision()), 1)


@pytest.mark.parametrize("req_id", [0, -1, 2**31, 1.0, True, "1"])
def test_attached_req_id_must_be_a_contract_req_id(log, commands, req_id):
    decision_id = log.record(decision())
    assert sent(commands) == 1  # 1.0, True and "1" would otherwise match this row
    with pytest.raises(ValueError, match="positive 32-bit integer"):
        log.attach_command(decision_id, req_id)
    assert log.read()[0].req_ids == ()


def test_backup_dose_is_marked_by_policy(log):
    log.record(decision(policy="backup_dose", state="guvenli_bekleme", dose_mm=1.0,
                        reason="İki nem sensörü 24 saatten uzun şüpheli; yedek doz (#14)."))
    log.record(decision())

    assert [s.decision.policy for s in log.read() if s.decision.policy == "backup_dose"] == [
        "backup_dose",
    ]


def test_real_and_synthetic_decisions_stay_apart(log):
    log.record(decision(is_synthetic=True, bed="A"))
    log.record(decision(is_synthetic=False, bed="B"))

    assert [s.decision.bed for s in log.read()] == ["B"]
    assert [s.decision.bed for s in log.read(is_synthetic=True)] == ["A"]
    assert [s.decision.bed for s in log.read(is_synthetic=None)] == ["A", "B"]


def test_read_can_filter_by_bed_in_time_order(log):
    later = DECIDED + timedelta(minutes=10)
    log.record(decision(decided_at=later))
    log.record(decision(bed="A"))
    log.record(decision())

    assert [s.decision.decided_at for s in log.read(bed="B")] == [
        DECIDED.astimezone(timezone.utc), later.astimezone(timezone.utc),
    ]
    assert [s.decision.bed for s in log.read(bed="A")] == ["A"]


@pytest.mark.parametrize(("changes", "error"), [
    ({"decided_at": datetime(2026, 12, 12, 9)}, "decided_at"),
    ({"decided_at": "2026-12-12T09:00Z"}, "decided_at"),
    ({"bed": "C"}, "bed"),
    ({"bed": "ENV"}, "bed"),
    ({"policy": "manual"}, "policy"),
    ({"action": "water"}, "action must be one of"),
    ({"action": "water", "dose_mm": None}, "action must be one of"),
    ({"state": "Sulama"}, "state"),
    ({"dose_mm": None}, "dose_mm"),
    ({"dose_mm": 0.0}, "dose_mm"),
    ({"dose_mm": -1.0}, "dose_mm"),
    ({"dose_mm": float("nan")}, "dose_mm"),
    ({"dose_mm": float("inf")}, "dose_mm"),
    ({"dose_mm": True}, "dose_mm"),
    ({"action": "wait", "dose_mm": 2.0}, "dose_mm"),
    ({"action": "advise", "dose_mm": None}, "dose_mm"),
    ({"action": "advise", "dose_mm": 0.0}, "dose_mm"),
    ({"action": "advise", "policy": "model", "shadow": True}, "advise"),
    ({"reason": ""}, "reason"),
    ({"reason": "   "}, "reason"),
    ({"reason": None}, "reason"),
    ({"confidence": 1.5}, "confidence"),
    ({"confidence": -0.1}, "confidence"),
    ({"confidence": float("nan")}, "confidence"),
    ({"inputs": [1, 2]}, "inputs"),
    ({"inputs": {"x": float("nan")}}, "inputs"),
    ({"inputs": {"x": object()}}, "inputs"),
    ({"inputs": {1: 2.0}}, "inputs"),
    ({"shadow": 1}, "shadow"),
    ({"is_synthetic": None}, "is_synthetic"),
    ({"policy": "model", "shadow": False}, "model"),
])
def test_invalid_decisions_are_rejected(changes, error):
    with pytest.raises(ValueError, match=error):
        decision(**changes)


def test_valid_variants_are_accepted():
    decision(action="wait", state="izleme", dose_mm=None, confidence=None)
    decision(policy="timer", state=None, dose_mm=1, inputs={})
    decision(policy="model", shadow=True)
    decision(policy="timer", action="advise", state=None, dose_mm=1.0, confidence=None)
    decision(inputs={"note": "tek sensör", "used_sensor": "soil_10cm", "gap": None, "n": 3})


def test_inputs_are_copied_and_cannot_change_afterwards(log):
    inputs = {"soil_5cm_pct": 27.0}
    made = decision(inputs=inputs)
    inputs["soil_5cm_pct"] = 99.0

    assert made.inputs["soil_5cm_pct"] == 27.0
    with pytest.raises(TypeError):
        made.inputs["soil_5cm_pct"] = 1.0
    log.record(made)
    assert log.read()[0].decision.inputs == {"soil_5cm_pct": 27.0}


def test_decision_ids_are_not_reused(tmp_path):
    path = tmp_path / "suiz.sqlite"
    log = SQLiteDecisionLog(path)
    log.initialize()
    log.record(decision())
    log.record(decision())
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DELETE FROM decisions WHERE decision_id = 2")

    assert log.record(decision()) == 3


def test_shares_the_database_file_with_other_logs(tmp_path):
    from app.storage.events import SQLiteEventLog
    from app.storage.sqlite import SQLiteMeasurementStore

    path = tmp_path / "suiz.sqlite"
    stores = (
        SQLiteMeasurementStore(path), SQLiteCommandLog(path),
        SQLiteEventLog(path), SQLiteDecisionLog(path),
    )
    for store in stores:
        store.initialize()
    log = SQLiteDecisionLog(path)
    req_id = sent(SQLiteCommandLog(path))
    log.attach_command(log.record(decision()), req_id)
    assert log.read()[0].req_ids == (req_id,)
