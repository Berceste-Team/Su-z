"""Bed A timer (README §4.3–4.4, plan §4.4; 15 Dec 2026 decision: 08:00 and 18:00)."""

from datetime import datetime, time, timedelta, timezone
import sqlite3

import pytest

from app.control.commands import CommandSender
from app.policy.budget import BedHydraulics
from app.policy.timer import TURKEY, BedTimer, TimerSchedule
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.manual_watering import SQLiteManualWateringLog
from app.storage.mode import SQLiteModeLog
from app.storage.sqlite import SQLiteMeasurementStore


BED_A = BedHydraulics(area_m2=0.17, pulses_per_liter=1971, flow_l_per_min=0.40)


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=TURKEY)


class FakeBridge:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def call(self, name, *args):
        self.calls.append((name, *args))
        answer = self.answers.pop(0) if self.answers else "OK"
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.fixture
def logs(tmp_path):
    path = tmp_path / "suiz.sqlite"
    commands, decisions = SQLiteCommandLog(path), SQLiteDecisionLog(path)
    commands.initialize()
    decisions.initialize()
    SQLiteModeLog(path).initialize()
    SQLiteEventLog(path).initialize()
    return commands, decisions


def events_of(logs):
    return SQLiteEventLog(logs[1]._path)


def modes_of(logs):
    return SQLiteModeLog(logs[1]._path)


def make_timer(logs, bridge, *, policy="timer", bed="A", synthetic=True, schedule=None):
    commands, decisions = logs
    clock = {"now": at(18, 8)}
    sender = CommandSender(bridge, commands, is_synthetic=synthetic, clock=lambda: clock["now"])
    timer = BedTimer(
        bed=bed,
        schedule=schedule or TimerSchedule(),
        hydraulics=BED_A,
        sender=sender,
        decisions=decisions,
        events=events_of(logs), modes=modes_of(logs),
        policy=policy,
        is_synthetic=synthetic,
    )
    return timer, clock


def tick(timer, clock, when):
    clock["now"] = when
    return timer.tick(when)


def test_default_schedule_is_the_team_decision():
    schedule = TimerSchedule()
    assert schedule.times == (time(8, 0), time(18, 0))
    assert schedule.dose_mm == 1.0
    assert schedule.grace == timedelta(hours=2)
    assert TURKEY.utcoffset(None) == timedelta(hours=3)


def test_waters_once_per_slot_with_about_one_millimetre(logs):
    bridge = FakeBridge("OK")
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 8, 5))
    tick(timer, clock, at(18, 8, 15))  # same slot: nothing more
    tick(timer, clock, at(18, 12, 0))

    assert len(bridge.calls) == 1
    name, v, req_id, bed, pulses, max_run_s = bridge.calls[0]
    assert (name, v, bed, pulses) == ("suiz_irrigate", 1, "A", 335)  # 1 mm ≈ 335 pulses
    # 170 mL at 0.40 L/min = 25.5 s; × 1.5 margin = 38.25 → 39 s, under the MCU's 60 s.
    assert max_run_s == 39
    stored, = logs[1].read(is_synthetic=True)
    assert stored.decision.policy == "timer" and stored.decision.action == "irrigate"
    assert stored.decision.dose_mm == 1.0
    assert stored.decision.inputs["slot"] == at(18, 8).isoformat()
    assert stored.req_ids == (req_id,)


def test_two_slots_a_day(logs):
    bridge = FakeBridge("OK", "OK", "OK")
    timer, clock = make_timer(logs, bridge)

    for when in (at(18, 8, 1), at(18, 18, 1), at(19, 8, 1)):
        tick(timer, clock, when)

    assert [d.decision.inputs["slot"] for d in logs[1].read(is_synthetic=True)] == [
        at(18, 8).isoformat(), at(18, 18).isoformat(), at(19, 8).isoformat(),
    ]


def test_nothing_happens_before_the_first_slot_of_the_day(logs):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)
    # The 18:00 slot of the day before was handled by an earlier run.
    tick(timer, clock, at(17, 18, 1))
    bridge.calls.clear()

    assert tick(timer, clock, at(18, 7, 59)) is None
    assert bridge.calls == []


def test_busy_is_retried_on_the_next_tick(logs):
    bridge = FakeBridge("BUSY", "OK")
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 8, 0))
    tick(timer, clock, at(18, 8, 10))

    assert len(bridge.calls) == 2
    assert bridge.calls[0][2] != bridge.calls[1][2]  # a new req_id for the retry
    stored, = logs[1].read(is_synthetic=True)  # one decision for the slot
    assert stored.req_ids == (bridge.calls[0][2], bridge.calls[1][2])
    tick(timer, clock, at(18, 8, 20))
    assert len(bridge.calls) == 2  # OK closes the slot


@pytest.mark.parametrize("answer", ["TANK_LOW", "LOCKED", "MIN_INTERVAL", "DAILY_LIMIT", "BAD_ARGS"])
def test_other_rejections_close_the_slot_with_the_reason(logs, answer):
    bridge = FakeBridge(answer)
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 8, 0))
    tick(timer, clock, at(18, 8, 10))

    assert len(bridge.calls) == 1
    stored, = logs[1].read(is_synthetic=True)
    assert stored.req_ids == (bridge.calls[0][2],)  # the trail stays linked
    command, = logs[0].read(is_synthetic=True)
    assert command.answer == answer


def test_a_bridge_failure_is_not_retried(logs):
    bridge = FakeBridge(TimeoutError("no answer"))
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 8, 0))
    tick(timer, clock, at(18, 8, 10))

    assert len(bridge.calls) == 1  # the MCU may have the request: never resend
    stored, = logs[1].read(is_synthetic=True)
    command, = logs[0].read(is_synthetic=True)
    assert stored.req_ids == (command.req_id,)
    assert "TimeoutError" in command.error


def test_late_within_grace_still_waters(logs):
    bridge = FakeBridge("OK")
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 9, 55))  # Python was down at 08:00

    assert len(bridge.calls) == 1
    assert logs[1].read(is_synthetic=True)[0].decision.inputs["slot"] == at(18, 8).isoformat()


def test_a_slot_missed_beyond_grace_is_recorded_not_watered(logs):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 10, 30))

    assert bridge.calls == []
    stored, = logs[1].read(is_synthetic=True)
    assert stored.decision.action == "wait"
    assert stored.decision.dose_mm is None
    assert "missed" in stored.decision.reason
    assert stored.decision.inputs["slot"] == at(18, 8).isoformat()
    # A later tick in the same gap does not record the miss twice.
    tick(timer, clock, at(18, 11, 0))
    assert len(logs[1].read(is_synthetic=True)) == 1


def test_a_restart_remembers_handled_slots(logs):
    first, clock = make_timer(logs, FakeBridge("OK"))
    tick(first, clock, at(18, 8, 0))

    bridge = FakeBridge()
    restarted, clock = make_timer(logs, bridge)
    tick(restarted, clock, at(18, 8, 30))

    assert bridge.calls == []


def test_backup_dose_reuses_the_schedule_for_bed_b(logs):
    bridge = FakeBridge("OK")
    hydraulics_b = BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=0.41)
    commands, decisions = logs
    sender = CommandSender(bridge, commands, is_synthetic=True, clock=lambda: at(18, 18))
    timer = BedTimer(
        bed="B", schedule=TimerSchedule(), hydraulics=hydraulics_b, sender=sender,
        decisions=decisions, events=events_of(logs), modes=modes_of(logs), policy="backup_dose", is_synthetic=True,
    )

    timer.tick(at(18, 18, 0))

    assert bridge.calls[0][3:5] == ("B", 322)
    stored, = decisions.read(is_synthetic=True)
    assert stored.decision.policy == "backup_dose"


@pytest.mark.parametrize("bed, policy", [("A", "timer"), ("B", "backup_dose")])
@pytest.mark.parametrize("flow, dose, fits", [
    (0.408, 2.0, True), (0.204, 1.0, True), (0.4079, 2.0, False), (0.135, 1.0, False),
])
def test_a_dose_must_fit_fifty_seconds_of_flow(logs, bed, policy, flow, dose, fits):
    commands, decisions = logs
    values = dict(
        bed=bed, policy=policy, schedule=TimerSchedule(dose_mm=dose),
        hydraulics=BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=flow),
        sender=CommandSender(FakeBridge(), commands, is_synthetic=True),
        decisions=decisions, events=events_of(logs), modes=modes_of(logs), is_synthetic=True,
    )
    if fits:
        BedTimer(**values)
    else:
        with pytest.raises(ValueError, match="fit one dose part"):
            BedTimer(**values)


def test_slots_of_timer_and_backup_policies_do_not_mix(logs):
    timer_a, clock = make_timer(logs, FakeBridge("OK"), bed="A", policy="timer")
    tick(timer_a, clock, at(18, 8, 0))

    bridge = FakeBridge("OK")
    backup_a, clock = make_timer(logs, bridge, bed="A", policy="backup_dose")
    tick(backup_a, clock, at(18, 8, 30))  # over 20 minutes after the first run (#76)
    assert len(bridge.calls) == 1  # each policy tracks its own slots


def test_real_and_synthetic_runs_track_their_own_slots(logs):
    synthetic, clock = make_timer(logs, FakeBridge("OK"), synthetic=True)
    tick(synthetic, clock, at(18, 8, 0))

    bridge = FakeBridge("OK")
    real, clock = make_timer(logs, bridge, synthetic=False)
    tick(real, clock, at(18, 8, 5))
    assert len(bridge.calls) == 1


def test_turkey_date_is_used_when_utc_is_still_the_day_before(logs):
    bridge = FakeBridge("OK")
    schedule = TimerSchedule(times=(time(1, 0), time(13, 0)), grace=timedelta(hours=1))
    timer, clock = make_timer(logs, bridge, schedule=schedule)

    tick(timer, clock, datetime(2026, 12, 17, 22, 35, tzinfo=timezone.utc))  # 18 Dec 01:35 TR

    stored, = logs[1].read(is_synthetic=True)
    assert stored.decision.inputs["slot"] == at(18, 1).isoformat()


def test_a_slot_just_before_midnight_is_still_due_after_it(logs):
    bridge = FakeBridge("OK")
    schedule = TimerSchedule(times=(time(11, 30), time(23, 30)), grace=timedelta(hours=1))
    timer, clock = make_timer(logs, bridge, schedule=schedule)

    tick(timer, clock, at(19, 0, 10))

    stored, = logs[1].read(is_synthetic=True)
    assert stored.decision.inputs["slot"] == at(18, 23, 30).isoformat()
    assert stored.decision.action == "irrigate"


def test_times_are_compared_in_turkey_time(logs):
    bridge = FakeBridge("OK")
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, datetime(2026, 12, 18, 5, 1, tzinfo=timezone.utc))  # 08:01 in Turkey

    assert len(bridge.calls) == 1


@pytest.mark.parametrize("changes", [
    {"times": ()},
    {"times": (time(8, 0), time(8, 0))},
    {"times": (time(8, 0), time(8, 10)), "grace": timedelta(minutes=5)},  # < MCU's 20 min
    {"times": ("08:00",)},
    {"times": (time(8, 0, tzinfo=timezone.utc),)},
    {"dose_mm": 0.0},
    {"dose_mm": float("nan")},
    {"grace": timedelta(0)},
    {"grace": timedelta(hours=12)},         # longer than the gap between slots
    {"tz": None},
])
def test_invalid_schedules_are_rejected(changes):
    with pytest.raises(ValueError):
        TimerSchedule(**changes)


def test_a_dose_that_needs_more_than_one_part_is_rejected(logs):
    with pytest.raises(ValueError, match="part"):
        make_timer(logs, FakeBridge(), schedule=TimerSchedule(dose_mm=3.0))


def test_timer_and_sender_must_agree_on_synthetic(logs):
    commands, decisions = logs
    real_sender = CommandSender(FakeBridge(), commands, is_synthetic=False)
    with pytest.raises(ValueError, match="sender"):
        BedTimer(bed="A", schedule=TimerSchedule(), hydraulics=BED_A, sender=real_sender,
                 decisions=decisions, events=events_of(logs), modes=modes_of(logs), is_synthetic=True)
    assert real_sender.is_synthetic is False


def test_now_must_be_aware(logs):
    timer, clock = make_timer(logs, FakeBridge())
    with pytest.raises(ValueError, match="now"):
        timer.tick(datetime(2026, 12, 18, 8, 1))


@pytest.mark.parametrize("policy", ["rules", "model", "manual"])
def test_only_timer_or_backup_policies(logs, policy):
    with pytest.raises(ValueError, match="policy"):
        make_timer(logs, FakeBridge(), policy=policy)


# --- Hilal's review of #60: no second dose for a slot after a storage failure ---

class FailOnce:
    """Make one storage method raise once, as a locked or full SQLite would."""

    def __init__(self, monkeypatch, target, name):
        original = getattr(target, name)
        self.calls = 0

        def failing(*args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise sqlite3.OperationalError("database is locked")
            return original(*args, **kwargs)

        monkeypatch.setattr(target, name, failing)


def test_the_decision_is_linked_to_its_command_before_the_bridge_is_called(logs):
    commands, decisions = logs
    seen = []

    class Watching(FakeBridge):
        def call(self, name, *args):
            seen.append(decisions.decision_for(args[1]))
            return super().call(name, *args)

    timer, clock = make_timer(logs, Watching("OK"))
    tick(timer, clock, at(18, 8, 0))
    assert seen[0] is not None and seen[0].decision.inputs["slot"] == at(18, 8).isoformat()


def test_an_accepted_request_whose_answer_was_not_stored_is_not_resent(logs, monkeypatch):
    first = FakeBridge("OK")
    timer, clock = make_timer(logs, first)
    FailOnce(monkeypatch, logs[0], "record_result")
    with pytest.raises(sqlite3.OperationalError):
        tick(timer, clock, at(18, 8, 0))
    assert len(first.calls) == 1

    # Restart after the MCU's 20 minutes, still within the grace period.
    second = FakeBridge("OK")
    restarted, clock = make_timer(logs, second)
    tick(restarted, clock, at(18, 8, 30))
    assert second.calls == []


def test_a_decision_that_could_not_be_stored_sends_nothing(logs, monkeypatch):
    bridge = FakeBridge("OK")
    timer, clock = make_timer(logs, bridge)
    FailOnce(monkeypatch, logs[1], "record")
    with pytest.raises(sqlite3.OperationalError):
        tick(timer, clock, at(18, 8, 0))
    assert bridge.calls == []

    tick(timer, clock, at(18, 8, 10))
    assert len(bridge.calls) == 1
    stored, = logs[1].read(is_synthetic=True)
    assert stored.req_ids == (bridge.calls[0][2],)


def test_a_failed_link_sends_nothing_and_the_next_tick_reuses_the_decision(logs, monkeypatch):
    bridge = FakeBridge("OK")
    timer, clock = make_timer(logs, bridge)
    FailOnce(monkeypatch, logs[1], "attach_command")
    with pytest.raises(sqlite3.OperationalError):
        tick(timer, clock, at(18, 8, 0))
    assert bridge.calls == []
    unsent, = logs[0].read(is_synthetic=True)
    assert unsent.error.startswith("not sent")

    tick(timer, clock, at(18, 8, 10))
    assert len(bridge.calls) == 1
    stored, = logs[1].read(is_synthetic=True)
    assert stored.req_ids == (bridge.calls[0][2],)


def test_busy_is_retried_after_a_restart(logs):
    first, clock = make_timer(logs, FakeBridge("BUSY"))
    tick(first, clock, at(18, 8, 0))

    bridge = FakeBridge("OK")
    restarted, clock = make_timer(logs, bridge)
    tick(restarted, clock, at(18, 8, 30))
    assert len(bridge.calls) == 1
    stored, = logs[1].read(is_synthetic=True)
    assert len(stored.req_ids) == 2


def test_busy_until_the_grace_period_ends_is_recorded_as_missed(logs):
    bridge = FakeBridge("BUSY", "BUSY")
    timer, clock = make_timer(logs, bridge)
    tick(timer, clock, at(18, 8, 0))
    tick(timer, clock, at(18, 9, 0))
    tick(timer, clock, at(18, 10, 30))
    tick(timer, clock, at(18, 11, 0))

    assert len(bridge.calls) == 2
    irrigate, missed = logs[1].read(is_synthetic=True)
    assert irrigate.decision.action == "irrigate"
    assert missed.decision.action == "wait"
    assert "BUSY" in missed.decision.reason


def test_a_slot_never_sent_because_of_storage_errors_is_missed_with_that_cause(logs, monkeypatch):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)

    def broken(decision_id, req_id):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(logs[1], "attach_command", broken)
    for when in (at(18, 8, 0), at(18, 9, 0)):
        with pytest.raises(sqlite3.OperationalError):
            tick(timer, clock, when)
    tick(timer, clock, at(18, 10, 30))

    assert bridge.calls == []
    missed = logs[1].read(is_synthetic=True)[-1].decision
    assert missed.action == "wait"
    assert "could not be sent" in missed.reason
    assert "BUSY" not in missed.reason


# --- measurement-only mode (#81) ---

@pytest.mark.parametrize("bed, policy", [("A", "timer"), ("B", "backup_dose")])
def test_measurement_only_mode_skips_the_slot_and_never_makes_it_up(logs, bed, policy):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge, bed=bed, policy=policy)
    modes = modes_of(logs)
    modes.set_measurement_only(True, at=at(18, 7, 55))
    assert tick(timer, clock, at(18, 8, 0)) is None
    modes.set_measurement_only(False, at=at(18, 8, 30))
    assert tick(timer, clock, at(18, 8, 40)) is None  # within grace, still not made up
    assert bridge.calls == []
    stored, = logs[1].read(is_synthetic=True)
    assert (stored.decision.policy, stored.decision.action) == (policy, "wait")
    assert "measurement-only mode" in stored.decision.reason

    tick(timer, clock, at(18, 18, 0))  # the next slot is a normal one
    assert len(bridge.calls) == 1


def test_a_slot_in_measurement_only_mode_is_skipped_even_if_no_tick_saw_the_mode(logs):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)
    modes = modes_of(logs)
    modes.set_measurement_only(True, at=at(18, 7, 58))
    modes.set_measurement_only(False, at=at(18, 8, 3))
    tick(timer, clock, at(18, 8, 5))
    assert bridge.calls == []


def test_a_mode_set_just_after_the_round_began_still_holds_the_slot_back(logs):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)
    modes_of(logs).set_measurement_only(True, at=at(18, 8, 0) + timedelta(seconds=1))
    tick(timer, clock, at(18, 8, 0))
    assert bridge.calls == []


def test_a_busy_slot_is_not_asked_again_after_measurement_only_mode(logs):
    bridge = FakeBridge("BUSY")
    timer, clock = make_timer(logs, bridge)
    modes = modes_of(logs)
    tick(timer, clock, at(18, 8, 0))
    modes.set_measurement_only(True, at=at(18, 8, 5))
    tick(timer, clock, at(18, 8, 10))
    modes.set_measurement_only(False, at=at(18, 8, 15))
    tick(timer, clock, at(18, 8, 20))
    assert len(bridge.calls) == 1


def switch_mode_while_linking(monkeypatch, decisions, modes, at):
    """The mode is switched by another process after the policy's own check (review of #83)."""
    link = decisions.attach_command

    def link_and_switch(decision_id, req_id):
        link(decision_id, req_id)
        modes.set_measurement_only(True, at=at)

    monkeypatch.setattr(decisions, "attach_command", link_and_switch)


@pytest.mark.parametrize("bed, policy", [("A", "timer"), ("B", "backup_dose")])
def test_a_mode_set_while_the_request_is_prepared_stops_it(logs, monkeypatch, bed, policy):
    commands, decisions = logs
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge, bed=bed, policy=policy)
    modes = modes_of(logs)
    switch_mode_while_linking(monkeypatch, decisions, modes, at(18, 8, 0))
    assert tick(timer, clock, at(18, 8, 0)) is None
    assert bridge.calls == []
    command, = commands.read(is_synthetic=True)
    assert command.answer is None
    assert command.error.startswith("not sent") and "measurement-only" in command.error
    asked, skipped = decisions.read(is_synthetic=True)
    assert asked.req_ids == (1,)
    assert skipped.decision.action == "wait"
    assert "measurement-only mode" in skipped.decision.reason

    monkeypatch.undo()
    modes.set_measurement_only(False, at=at(18, 8, 10))
    tick(timer, clock, at(18, 8, 20))
    assert bridge.calls == []  # the slot stays closed
    tick(timer, clock, at(18, 18, 0))
    assert len(bridge.calls) == 1


@pytest.mark.parametrize("started", [-60, 1])  # seconds from the start of the round
@pytest.mark.parametrize("bed, policy", [("A", "timer"), ("B", "backup_dose")])
def test_a_short_maintenance_while_the_request_is_prepared_skips_the_slot(
    logs, monkeypatch, bed, policy, started,
):
    """On and off again between the policy's check and the send (second review of #83)."""
    commands, decisions = logs
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge, bed=bed, policy=policy)
    modes = modes_of(logs)
    link = decisions.attach_command

    def link_and_switch_twice(decision_id, req_id):
        link(decision_id, req_id)
        modes.set_measurement_only(True, at=at(18, 8, 5) + timedelta(seconds=started))
        modes.set_measurement_only(
            False, at=at(18, 8, 5) + timedelta(seconds=started + 1))

    monkeypatch.setattr(decisions, "attach_command", link_and_switch_twice)
    assert tick(timer, clock, at(18, 8, 5)) is None
    monkeypatch.undo()
    assert bridge.calls == []
    command, = commands.read(is_synthetic=True)
    assert command.error.startswith("not sent")
    skipped = decisions.read(is_synthetic=True)[-1].decision
    assert skipped.action == "wait" and "measurement-only mode" in skipped.reason

    tick(timer, clock, at(18, 8, 15))
    assert bridge.calls == []
    tick(timer, clock, at(18, 18, 0))
    assert len(bridge.calls) == 1


def test_a_mode_set_just_after_the_grace_period_still_stops_the_last_request(logs, monkeypatch):
    commands, decisions = logs
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)
    end = at(18, 10, 0)  # the last moment of the grace period
    switch_mode_while_linking(monkeypatch, decisions, modes_of(logs), end + timedelta(seconds=1))
    tick(timer, clock, end)
    assert bridge.calls == []


def test_a_slot_at_the_moment_of_return_to_normal_is_watered(logs):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)
    modes = modes_of(logs)
    modes.set_measurement_only(True, at=at(18, 7, 0))
    modes.set_measurement_only(False, at=at(18, 8, 0))
    tick(timer, clock, at(18, 8, 0))
    assert len(bridge.calls) == 1


def test_a_mode_set_after_the_grace_period_does_not_explain_a_missed_slot(logs):
    timer, clock = make_timer(logs, FakeBridge())
    modes_of(logs).set_measurement_only(True, at=at(18, 11, 0))
    tick(timer, clock, at(18, 11, 5))
    stored, = logs[1].read(is_synthetic=True)
    assert "Python was not running" in stored.decision.reason


def test_nothing_is_sent_when_the_mode_cannot_be_read(logs):
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)
    with sqlite3.connect(logs[1]._path) as connection:
        connection.execute("DROP TABLE mode_changes")
    connection.close()
    with pytest.raises(sqlite3.Error):
        tick(timer, clock, at(18, 8, 0))
    assert bridge.calls == []


# --- B2 advisory mode (#103): the dose is advised, poured by hand and recorded --------

SLOW = BedHydraulics(area_m2=0.17, pulses_per_liter=1971, flow_l_per_min=0.135)


def make_advisor(logs, *, policy="timer", bed="A", synthetic=True, hydraulics=BED_A, manual=None):
    return BedTimer(
        bed=bed, schedule=TimerSchedule(), hydraulics=hydraulics, sender=None,
        decisions=logs[1], events=events_of(logs), modes=modes_of(logs),
        policy=policy, is_synthetic=synthetic, advisory=True, manual=manual,
    )


def advice_of(logs, synthetic=True):
    return [item.decision for item in logs[1].read(is_synthetic=synthetic)]


def test_advisory_mode_advises_each_slot_once_and_sends_nothing(logs):
    advisor = make_advisor(logs)
    for minute in (5, 15, 55):
        assert advisor.tick(at(18, 8, minute)) is None
    assert advisor.tick(at(18, 9, 59)) is None
    advice, = advice_of(logs)
    assert (advice.policy, advice.action, advice.bed) == ("timer", "advise", "A")
    assert advice.dose_mm == 1.0
    assert advice.inputs["slot"] == at(18, 8).isoformat()
    assert advice.inputs["ml"] == pytest.approx(170.0)  # 1 mm on 0.17 m²
    assert "pour" in advice.reason and "record" in advice.reason
    assert logs[0].read(is_synthetic=True) == []  # no command at all

    advisor.tick(at(18, 18, 1))
    assert [item.inputs["slot"] for item in advice_of(logs)] == [
        at(18, 8).isoformat(), at(18, 18).isoformat()]


def test_a_restart_in_the_same_slot_does_not_advise_again(logs):
    make_advisor(logs).tick(at(18, 8, 5))
    make_advisor(logs).tick(at(18, 8, 15))
    assert len(advice_of(logs)) == 1


def test_a_slot_missed_beyond_grace_is_recorded_not_advised(logs):
    make_advisor(logs).tick(at(18, 10, 1))
    missed, = advice_of(logs)
    assert missed.action == "wait" and missed.dose_mm is None
    assert "Python was not running" in missed.reason


def test_measurement_only_mode_skips_the_advice(logs):
    modes = modes_of(logs)
    modes.set_measurement_only(True, at=at(18, 7, 55))
    modes.set_measurement_only(False, at=at(18, 8, 30))
    advisor = make_advisor(logs)
    advisor.tick(at(18, 8, 40))
    advisor.tick(at(18, 8, 50))
    skipped, = advice_of(logs)
    assert skipped.action == "wait" and "measurement-only" in skipped.reason


def test_a_slot_in_measurement_only_mode_seen_late_is_recorded_as_skipped(logs):
    """The record says why the slot was not advised: maintenance, not a stopped Python."""
    modes = modes_of(logs)
    modes.set_measurement_only(True, at=at(18, 7, 55))
    modes.set_measurement_only(False, at=at(18, 8, 30))
    make_advisor(logs).tick(at(18, 10, 30))
    skipped, = advice_of(logs)
    assert "measurement-only" in skipped.reason
    assert "Python was not running" not in skipped.reason


def test_a_mode_set_while_the_advice_is_prepared_skips_it(logs, monkeypatch):
    """The mode cannot change between the check and the advice (#83's lock, second review)."""
    modes = modes_of(logs)
    advisor = make_advisor(logs)
    modes.set_measurement_only(True, at=at(18, 8, 1))
    monkeypatch.setattr(advisor._modes, "measurement_only_during", lambda *args: False)
    advisor.tick(at(18, 8, 2))
    skipped, = advice_of(logs)
    assert skipped.action == "wait" and "measurement-only" in skipped.reason


def test_advice_held_back_is_recorded_and_not_made_up(logs):
    advisor = make_advisor(logs, policy="backup_dose", bed="B")
    advisor.tick(at(18, 8, 5), held_back="1.0 mm exceeds the remaining budget")
    advisor.tick(at(18, 8, 15))
    held, = advice_of(logs)
    assert held.action == "wait" and "remaining budget" in held.reason


def test_advice_does_not_depend_on_the_removed_pumps_flow(logs):
    make_advisor(logs, hydraulics=SLOW).tick(at(18, 8, 5))
    assert advice_of(logs)[0].action == "advise"


def test_a_slot_advised_before_a_switch_to_normal_mode_is_not_sent(logs):
    make_advisor(logs).tick(at(18, 8, 5))
    bridge = FakeBridge()
    timer, clock = make_timer(logs, bridge)
    tick(timer, clock, at(18, 8, 15))
    assert bridge.calls == []
    assert len(advice_of(logs)) == 1


def test_a_slot_already_asked_from_the_mcu_is_not_advised_after_a_switch(logs):
    """A slot asked in normal mode may have been watered: B2 does not advise it again."""
    bridge = FakeBridge("OK")
    timer, clock = make_timer(logs, bridge)
    tick(timer, clock, at(18, 8, 5))
    make_advisor(logs).tick(at(18, 8, 15))
    asked, = advice_of(logs)
    assert asked.action == "irrigate"
    make_advisor(logs).tick(at(18, 18, 5))  # the next slot is advised as usual
    assert [item.action for item in advice_of(logs)] == ["irrigate", "advise"]


def test_advisory_and_normal_mode_each_need_their_own_sender(logs):
    commands, decisions = logs
    sender = CommandSender(FakeBridge(), commands, is_synthetic=True)
    common = dict(bed="A", schedule=TimerSchedule(), hydraulics=BED_A, decisions=decisions,
                  events=events_of(logs), modes=modes_of(logs), is_synthetic=True)
    with pytest.raises(ValueError, match="sender"):
        BedTimer(sender=sender, advisory=True, **common)
    with pytest.raises(ValueError, match="sender"):
        BedTimer(sender=None, **common)
    with pytest.raises(ValueError, match="advisory must be a boolean"):
        BedTimer(sender=None, advisory=1, **common)


@pytest.fixture
def manual(logs):
    path = logs[1]._path
    SQLiteMeasurementStore(path).initialize()
    return SQLiteManualWateringLog(path)


@pytest.mark.parametrize("minute", [0, 1, 5])
def test_a_pour_in_the_slot_closes_it_once_across_restarts(logs, manual, minute):
    manual.record("A", 170, at=at(18, 8, minute).astimezone(timezone.utc))
    for now in (at(18, 8, 5), at(18, 8, 15)):
        make_advisor(logs, synthetic=False, manual=manual).tick(now)
    decision, = advice_of(logs, synthetic=False)
    assert decision.action == "wait" and decision.dose_mm is None
    assert decision.inputs["slot"] == at(18, 8).isoformat()
    assert "already recorded" in decision.reason
    assert logs[0].read() == []

    make_advisor(logs, synthetic=False, manual=manual).tick(at(18, 18, 5))
    assert [d.action for d in advice_of(logs, synthetic=False)] == ["wait", "advise"]


@pytest.mark.parametrize("bed, when", [
    ("B", at(18, 8, 1)), ("A", at(18, 7, 59)), ("A", at(18, 8, 6)),
])
def test_only_current_bed_and_slot_pours_suppress_advice(logs, manual, bed, when):
    manual.record(bed, 170, at=when)
    make_advisor(logs, synthetic=False, manual=manual).tick(at(18, 8, 5))
    assert advice_of(logs, synthetic=False)[0].action == "advise"


def test_real_pours_do_not_affect_synthetic_advice(logs, manual):
    manual.record("A", 170, at=at(18, 8, 1))
    make_advisor(logs, manual=manual).tick(at(18, 8, 5))
    assert advice_of(logs)[0].action == "advise"


def test_a_cancelled_early_pour_reopens_its_slot(logs, manual):
    """Wrong entry at 08:01, wait at 08:05, cancelled at 08:07: advised at 08:15, once."""
    manual.record("A", 170, at=at(18, 8, 1))
    make_advisor(logs, synthetic=False, manual=manual).tick(at(18, 8, 5))
    manual.cancel_last("A", at=at(18, 8, 7))
    for minute in (15, 25):
        make_advisor(logs, synthetic=False, manual=manual).tick(at(18, 8, minute))
    assert [d.action for d in advice_of(logs, synthetic=False)] == ["wait", "advise"]


def test_a_corrected_or_replaced_early_pour_keeps_its_slot_closed(logs, manual):
    manual.record("A", 17, at=at(18, 8, 1))
    advisor = make_advisor(logs, synthetic=False, manual=manual)
    advisor.tick(at(18, 8, 5))
    manual.correct_last("A", 170, at=at(18, 8, 7))
    advisor.tick(at(18, 8, 15))
    manual.cancel_last("A", at=at(18, 8, 16))
    manual.record("A", 170, at=at(18, 8, 17))
    advisor.tick(at(18, 8, 25))
    assert [d.action for d in advice_of(logs, synthetic=False)] == ["wait"]


def test_an_early_pour_cancelled_after_grace_is_a_missed_slot(logs, manual):
    manual.record("A", 170, at=at(18, 8, 1))
    advisor = make_advisor(logs, synthetic=False, manual=manual)
    advisor.tick(at(18, 8, 5))
    manual.cancel_last("A", at=at(18, 10, 5))
    for minute in (15, 25):
        advisor.tick(at(18, 10, minute))
    decisions = advice_of(logs, synthetic=False)
    assert [d.action for d in decisions] == ["wait", "wait"]
    assert "missed slot 08:00: its manual pour was cancelled" in decisions[-1].reason


def test_measurement_only_still_skips_a_reopened_slot(logs, manual):
    manual.record("A", 170, at=at(18, 8, 1))
    advisor = make_advisor(logs, synthetic=False, manual=manual)
    advisor.tick(at(18, 8, 5))
    manual.cancel_last("A", at=at(18, 8, 7))
    modes_of(logs).set_measurement_only(True, at=at(18, 8, 8))
    advisor.tick(at(18, 8, 15))
    decisions = advice_of(logs, synthetic=False)
    assert [d.action for d in decisions] == ["wait", "wait"]
    assert "measurement-only" in decisions[-1].reason


def test_the_schedule_has_no_slot_from_its_end_on():
    end = datetime(2027, 1, 6, tzinfo=TURKEY)
    schedule = TimerSchedule(end=end)
    last = datetime(2027, 1, 5, 18, tzinfo=TURKEY)
    assert schedule.latest_slot(last) == last
    assert schedule.latest_slot(datetime(2027, 1, 6, 8, 5, tzinfo=TURKEY)) == last
    assert schedule.latest_slot(datetime(2027, 1, 7, 8, 5, tzinfo=TURKEY)) is None
    assert TimerSchedule(end=last).latest_slot(last) == last.replace(hour=8)  # end is exclusive


@pytest.mark.parametrize("end", ["2027-01-06", datetime(2027, 1, 6)])
def test_the_schedule_end_needs_a_utc_offset(end):
    with pytest.raises(ValueError, match="end"):
        TimerSchedule(end=end)


def test_no_dose_is_advised_after_the_experiment(logs, manual):
    advisor = BedTimer(
        bed="A", schedule=TimerSchedule(end=datetime(2027, 1, 6, tzinfo=TURKEY)),
        hydraulics=BED_A, sender=None, decisions=logs[1], events=events_of(logs),
        modes=modes_of(logs), is_synthetic=False, advisory=True, manual=manual)
    for day, hour in ((5, 18), (6, 8), (6, 18), (7, 8)):
        advisor.tick(datetime(2027, 1, day, hour, 5, tzinfo=TURKEY))
    decision, = advice_of(logs, synthetic=False)
    assert decision.action == "advise" and "18:00" in decision.reason


SAT, SUN = (datetime(2026, 12, day, tzinfo=TURKEY) for day in (26, 27))
WEEKEND = ((SAT.replace(hour=8), 2.0), (SAT.replace(hour=18), 0.0),
           (SUN.replace(hour=8), 0.0), (SUN.replace(hour=18), 2.0))


def test_special_slot_doses_move_the_water_of_the_first_weekend(logs, manual):
    advisor = BedTimer(
        bed="A", schedule=TimerSchedule(slot_doses=WEEKEND), hydraulics=BED_A, sender=None,
        decisions=logs[1], events=events_of(logs), modes=modes_of(logs), is_synthetic=False,
        advisory=True, manual=manual)
    for day in (26, 27, 28):
        for hour in (8, 18):
            advisor.tick(datetime(2026, 12, day, hour, 5, tzinfo=TURKEY))
    decisions = advice_of(logs, synthetic=False)
    assert [(d.decided_at.astimezone(TURKEY).strftime("%d %H"), d.action, d.dose_mm,
             round(d.inputs["ml"])) for d in decisions] == [
        ("26 08", "advise", 2.0, 340), ("27 18", "advise", 2.0, 340),
        ("28 08", "advise", 1.0, 170), ("28 18", "advise", 1.0, 170)]
    assert "340 mL" in decisions[0].reason and "2.0 mm" in decisions[0].reason


@pytest.mark.parametrize("slot_doses", [
    ((datetime(2026, 12, 26, 8), 2.0),),                      # no UTC offset
    ((SAT.replace(hour=9), 2.0),),                            # not a slot
    ((SAT.replace(hour=8), -1.0),), ((SAT.replace(hour=8), float("nan")),),
    ((SAT.replace(hour=8), 2.0), (SAT.replace(hour=8), 1.0)),  # twice
])
def test_bad_special_slot_doses_are_rejected(slot_doses):
    with pytest.raises(ValueError, match="slot_doses"):
        TimerSchedule(slot_doses=slot_doses)


def test_special_slot_doses_need_advisory_mode(logs):
    """A pump request always asks for the measured dose part."""
    with pytest.raises(ValueError, match="slot_doses"):
        BedTimer(bed="A", schedule=TimerSchedule(slot_doses=WEEKEND), hydraulics=BED_A,
                 sender=CommandSender(FakeBridge(), logs[0], is_synthetic=True),
                 decisions=logs[1], events=events_of(logs), modes=modes_of(logs),
                 is_synthetic=True)
