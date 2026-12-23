"""MCU limits that survive an MCU restart, kept from the stored history (#76)."""

from datetime import datetime, timedelta, timezone

import pytest

from app import unlock
from app.control.commands import CommandSender, IrrigationRequest
from app.ingest.contract import IrrigationResult
from app.policy.budget import BedHydraulics
from app.policy.run_limits import RunLimits
from app.policy.timer import TURKEY, BedTimer, TimerSchedule
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.mode import SQLiteModeLog

T0 = datetime(2026, 12, 24, 8, 0, tzinfo=TURKEY)
MINUTE = timedelta(minutes=1)


class Board:
    """A bridge whose MCU has just restarted: it always answers OK."""

    def __init__(self, path):
        self.path, self.calls, self.answer, self.now = path, [], "OK", T0
        self.commands, self.events = SQLiteCommandLog(path), SQLiteEventLog(path)
        for log in (self.commands, self.events, SQLiteDecisionLog(path), SQLiteModeLog(path)):
            log.initialize()
        self.sender = CommandSender(self, self.commands, is_synthetic=False,
                                    clock=lambda: self.now)

    def call(self, *args):
        self.calls.append(args)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def run(self, at, reason="OK", pulses=335, *, bed="A", answer="OK", run_ms=25_000):
        """One request at a time, with its result unless reason is None."""
        self.now, self.answer = at, answer
        outcome = self.sender.irrigate(IrrigationRequest(bed, 335, 39))
        self.answer = "OK"
        if reason is not None:
            self.events.save_result(
                IrrigationResult(1, outcome.req_id, bed, "done" if reason == "OK" else "aborted",
                                 reason, run_ms, pulses),
                received_at=at + timedelta(milliseconds=run_ms), is_synthetic=False)

    def reason(self, at, *, bed="A", pulses=335):
        return RunLimits(bed=bed, commands=self.commands, events=self.events,
                         is_synthetic=False).reason(at, pulses)


@pytest.fixture
def board(tmp_path):
    return Board(tmp_path / "suiz.sqlite")


def test_no_history_and_normal_history_allow_a_run(board):
    assert board.reason(T0) is None
    board.run(T0)
    assert board.reason(T0 + timedelta(hours=10)) is None


def test_twenty_minutes_count_from_the_stop(board):
    board.run(T0)
    assert "20 minutes" in board.reason(T0 + 20 * MINUTE)
    assert board.reason(T0 + 20 * MINUTE + timedelta(seconds=25)) is None
    assert board.reason(T0 + MINUTE, bed="B") is None


def test_without_a_result_the_run_may_have_lasted_to_its_limit(board):
    board.run(T0, None)
    assert "20 minutes" in board.reason(T0 + 20 * MINUTE + timedelta(seconds=38))
    assert board.reason(T0 + 20 * MINUTE + timedelta(seconds=39)) is None


def test_daily_limit_uses_a_rolling_24_hours(board):
    for hour in (0, 1, 2):
        board.run(T0 + timedelta(hours=hour), pulses=900)
    later = T0 + timedelta(hours=5)
    assert board.reason(later, pulses=300) is None
    assert "3000 pulses" in board.reason(later, pulses=301)
    assert board.reason(T0 + timedelta(hours=24, seconds=25), pulses=301) is None


def test_a_run_without_a_result_counts_at_its_target(board):
    board.run(T0, pulses=2400)
    board.run(T0 + timedelta(hours=1), None, answer=TimeoutError("lost"))
    later = T0 + timedelta(hours=2)
    assert board.reason(later, pulses=265) is None
    assert "3000 pulses" in board.reason(later, pulses=266)


def test_two_runs_without_flow_lock_until_the_user_unlocks(board):
    board.run(T0, "NO_FLOW", 0, run_ms=3000)
    assert board.reason(T0 + timedelta(hours=1)) is None
    board.run(T0 + timedelta(hours=1), "NO_FLOW", 0, run_ms=3000)
    assert "locked" in board.reason(T0 + timedelta(days=5))
    assert board.reason(T0 + timedelta(days=5), bed="B") is None
    board.sender.reset_lock("B")
    assert "locked" in board.reason(T0 + timedelta(days=5))
    board.sender.reset_lock("A")
    assert board.reason(T0 + timedelta(days=5)) is None


def test_flow_between_two_failures_resets_the_count(board):
    for hour, (reason, pulses) in enumerate(
            [("NO_FLOW", 0), ("MAX_RUNTIME", 50), ("NO_FLOW", 12)]):
        board.run(T0 + timedelta(hours=hour), reason, pulses)
    assert board.reason(T0 + timedelta(hours=9)) is None


def test_an_unknown_run_counts_as_a_possible_failure(board):
    board.run(T0, "NO_FLOW", 0)
    board.run(T0 + timedelta(hours=1), None)
    assert "locked" in board.reason(T0 + timedelta(hours=9))


def test_rejected_and_unsent_requests_leave_no_trace(board):
    for hour, answer in enumerate(("BUSY", "TANK_LOW", "LOCKED", "MIN_INTERVAL")):
        board.run(T0 + timedelta(hours=hour), None, answer=answer)
    assert board.reason(T0 + timedelta(hours=3, minutes=1), pulses=3000) is None


def timer(board):
    return BedTimer(
        bed="A", schedule=TimerSchedule(),
        hydraulics=BedHydraulics(area_m2=0.17, pulses_per_liter=1971, flow_l_per_min=0.40),
        sender=board.sender, decisions=SQLiteDecisionLog(board.path), events=board.events,
        modes=SQLiteModeLog(board.path), is_synthetic=False)


def test_the_timer_does_not_ask_a_restarted_mcu_past_a_lock(board):
    board.run(T0 - timedelta(hours=20), "NO_FLOW", 0)
    board.run(T0 - timedelta(hours=10), "NO_FLOW", 0)
    before = len(board.calls)
    board.now = T0 + MINUTE
    assert timer(board).tick(board.now) is None
    assert len(board.calls) == before
    decision = SQLiteDecisionLog(board.path).read(bed="A")[-1].decision
    assert decision.action == "wait" and "locked" in decision.reason


def test_a_slot_with_a_lost_answer_is_not_repeated_after_a_python_restart(board):
    board.now, board.answer = T0 + MINUTE, TimeoutError("lost")
    timer(board).tick(board.now)
    board.answer = "OK"
    for minutes in (11, 60, 119):
        board.now = T0 + minutes * MINUTE
        assert timer(board).tick(board.now) is None
    assert len(board.calls) == 1


def test_a_normal_restart_between_slots_waters_the_next_slot(board):
    board.run(T0)
    board.now = T0 + timedelta(hours=10, minutes=1)
    assert timer(board).tick(board.now).accepted


def test_unlock_command_clears_both_locks(board, capsys):
    for hour in (0, 1):
        board.run(datetime.now(timezone.utc) - timedelta(hours=3 - hour), "NO_FLOW", 0)
    later = datetime.now(timezone.utc) + timedelta(hours=1)
    assert "locked" in board.reason(later)
    options = ["--bed", "A", "--database", str(board.path)]
    board.answer = TimeoutError("lost")
    assert unlock.main(options, bridge=lambda: board) == 1
    assert "locked" in board.reason(later)
    board.answer = "OK"
    assert unlock.main(options, bridge=lambda: board) == 0
    assert board.calls[-1] == ("suiz_reset_lock", 1, "A")
    assert board.reason(later) is None
    assert "unlocked" in capsys.readouterr().out


def test_unlock_does_not_create_a_database_at_a_wrong_path(tmp_path, board):
    path = tmp_path / "typo.sqlite"
    calls = len(board.calls)
    assert unlock.main(["--bed", "A", "--database", str(path)], bridge=lambda: board) == 1
    assert not path.exists() and len(board.calls) == calls


def test_a_clock_behind_the_last_run_holds_the_bed(board):
    board.run(T0)  # then the board restarts with a clock that is behind
    assert "clock" in board.reason(T0 - 2 * MINUTE)
    assert "clock" in board.reason(T0 - timedelta(hours=23))
    assert board.reason(T0 - 2 * MINUTE, bed="B") is None


def test_one_record_far_in_the_future_does_not_stop_watering_for_good(board):
    board.run(T0 + timedelta(days=400))
    assert board.reason(T0) is None


def test_a_result_stamped_far_in_the_future_does_not_hold_the_bed(board):
    board.run(T0, run_ms=400 * 86_400_000)  # the clock jumped while the pump ran
    assert "20 minutes" in board.reason(T0 + 5 * MINUTE)
    assert board.reason(T0 + 30 * MINUTE) is None


def test_a_lock_does_not_depend_on_the_clock(board):
    board.run(T0, "NO_FLOW", 0)
    board.run(T0 + 30 * MINUTE, "NO_FLOW", 0)
    assert "locked" in board.reason(T0 - 5 * MINUTE)
    assert "locked" in board.reason(T0 - timedelta(days=30))


def test_an_old_wrong_stamp_does_not_hold_the_bed_after_normal_runs(board):
    board.run(T0 + timedelta(days=5))  # stamped wrongly, then the clock was corrected
    board.run(T0 + timedelta(days=4))
    assert board.reason(T0 + timedelta(days=4, hours=10)) is None


def test_a_step_back_past_one_run_still_sees_the_run_before_it(board):
    board.run(T0)
    board.run(T0 + timedelta(hours=14))
    assert "clock" in board.reason(T0 - timedelta(hours=11))  # the later one is 25 h ahead
