"""Bed A timer (README §4.3–4.4, plan §4.4; 15 Dec 2026 decision: 08:00 and 18:00)."""

from datetime import datetime, time, timedelta, timezone

import pytest

from app.control.commands import CommandSender
from app.policy.budget import BedHydraulics
from app.policy.timer import TURKEY, BedTimer, TimerSchedule
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog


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
    return commands, decisions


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
    assert logs[1].read(is_synthetic=True) == []  # slot still open
    tick(timer, clock, at(18, 8, 10))

    assert len(bridge.calls) == 2
    assert bridge.calls[0][2] != bridge.calls[1][2]  # a new req_id for the retry
    stored, = logs[1].read(is_synthetic=True)
    assert stored.req_ids == (bridge.calls[1][2],)


@pytest.mark.parametrize("answer", ["TANK_LOW", "LOCKED", "MIN_INTERVAL", "DAILY_LIMIT", "BAD_ARGS"])
def test_other_rejections_close_the_slot_with_the_reason(logs, answer):
    bridge = FakeBridge(answer)
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 8, 0))
    tick(timer, clock, at(18, 8, 10))

    assert len(bridge.calls) == 1
    stored, = logs[1].read(is_synthetic=True)
    assert answer in stored.decision.reason
    assert stored.req_ids == (bridge.calls[0][2],)  # the trail stays linked


def test_a_bridge_failure_is_not_retried(logs):
    bridge = FakeBridge(TimeoutError("no answer"))
    timer, clock = make_timer(logs, bridge)

    tick(timer, clock, at(18, 8, 0))
    tick(timer, clock, at(18, 8, 10))

    assert len(bridge.calls) == 1  # the MCU may have the request: never resend
    stored, = logs[1].read(is_synthetic=True)
    assert "TimeoutError" in stored.decision.reason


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
        decisions=decisions, policy="backup_dose", is_synthetic=True,
    )

    timer.tick(at(18, 18, 0))

    assert bridge.calls[0][3:5] == ("B", 322)
    stored, = decisions.read(is_synthetic=True)
    assert stored.decision.policy == "backup_dose"


def test_slots_of_timer_and_backup_policies_do_not_mix(logs):
    timer_a, clock = make_timer(logs, FakeBridge("OK"), bed="A", policy="timer")
    tick(timer_a, clock, at(18, 8, 0))

    bridge = FakeBridge("OK")
    backup_a, clock = make_timer(logs, bridge, bed="A", policy="backup_dose")
    tick(backup_a, clock, at(18, 8, 5))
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
                 decisions=decisions, is_synthetic=True)
    assert real_sender.is_synthetic is False


def test_now_must_be_aware(logs):
    timer, clock = make_timer(logs, FakeBridge())
    with pytest.raises(ValueError, match="now"):
        timer.tick(datetime(2026, 12, 18, 8, 1))


@pytest.mark.parametrize("policy", ["rules", "model", "manual"])
def test_only_timer_or_backup_policies(logs, policy):
    with pytest.raises(ValueError, match="policy"):
        make_timer(logs, FakeBridge(), policy=policy)
