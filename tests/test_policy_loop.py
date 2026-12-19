from datetime import datetime, timedelta, timezone

import pytest

from app.policy.loop import READY_RETRY_S, run_policies


START = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)


class Timeline:
    """A stop signal whose wait() moves a fake clock forward."""

    def __init__(self, waits_before_stop):
        self.now = START
        self.waits = []
        self.remaining = waits_before_stop

    def utcnow(self):
        return self.now

    def is_set(self):
        return self.remaining < 0

    def wait(self, seconds):
        self.waits.append(seconds)
        self.now += timedelta(seconds=seconds)
        self.remaining -= 1
        return self.is_set()


class Policy:
    def __init__(self, fail_at=()):
        self.ticks = []
        self.fail_at = fail_at

    def tick(self, now):
        self.ticks.append(now)
        if len(self.ticks) in self.fail_at:
            raise RuntimeError("database locked")


def test_policies_tick_at_once_and_then_every_period():
    timeline = Timeline(waits_before_stop=2)
    first, second = Policy(), Policy()
    run_policies((first, second), stop=timeline, period_s=600, utcnow=timeline.utcnow)
    expected = [START, START + timedelta(minutes=10), START + timedelta(minutes=20)]
    assert first.ticks == expected
    assert second.ticks == expected
    assert timeline.waits == [600, 600, 600]


def test_a_failing_policy_is_logged_and_neither_stops_the_loop_nor_the_others(caplog):
    timeline = Timeline(waits_before_stop=1)
    failing, healthy = Policy(fail_at={1}), Policy()
    run_policies((failing, healthy), stop=timeline, period_s=600, utcnow=timeline.utcnow)
    assert len(failing.ticks) == 2
    assert len(healthy.ticks) == 2
    assert "database locked" in caplog.text


def test_a_stopped_loop_does_not_tick():
    timeline = Timeline(waits_before_stop=-1)
    policy = Policy()
    run_policies((policy,), stop=timeline, period_s=600, utcnow=timeline.utcnow)
    assert policy.ticks == []


@pytest.mark.parametrize("period_s", [0, -1, 1.5, True])
def test_period_must_be_a_positive_whole_number_of_seconds(period_s):
    with pytest.raises(ValueError):
        run_policies((), stop=Timeline(0), period_s=period_s)



def test_policies_wait_while_python_is_not_ready(caplog):
    timeline = Timeline(waits_before_stop=2)
    states = iter([False, False, True])
    policy = Policy()
    run_policies((policy,), stop=timeline, period_s=600, utcnow=timeline.utcnow,
                 ready=lambda: next(states))
    # Not ready: no tick, check again after READY_RETRY_S; then the normal period.
    assert policy.ticks == [START + timedelta(seconds=2 * READY_RETRY_S)]
    assert timeline.waits == [READY_RETRY_S, READY_RETRY_S, 600]
    assert "not ready" in caplog.text


def test_readiness_is_checked_before_each_policy():
    timeline = Timeline(waits_before_stop=0)
    states = iter([True, False])
    first, second = Policy(), Policy()
    run_policies((first, second), stop=timeline, period_s=600, utcnow=timeline.utcnow,
                 ready=lambda: next(states))
    assert len(first.ticks) == 1
    assert second.ticks == []
    assert timeline.waits == [READY_RETRY_S]


def test_a_failing_readiness_check_counts_as_not_ready(caplog):
    timeline = Timeline(waits_before_stop=0)
    policy = Policy()

    def broken():
        raise RuntimeError("health lock")

    run_policies((policy,), stop=timeline, period_s=600, utcnow=timeline.utcnow, ready=broken)
    assert policy.ticks == []
    assert "health lock" in caplog.text


def test_only_a_true_readiness_counts():
    timeline = Timeline(waits_before_stop=0)
    policy = Policy()
    run_policies((policy,), stop=timeline, period_s=600, utcnow=timeline.utcnow,
                 ready=lambda: "yes")
    assert policy.ticks == []


def test_a_stop_during_a_round_runs_no_further_policy():
    timeline = Timeline(waits_before_stop=5)

    class Stopping(Policy):
        def tick(self, now):
            super().tick(now)
            timeline.remaining = -1  # shutdown begins while this policy runs

    first, second = Stopping(), Policy()
    run_policies((first, second), stop=timeline, period_s=600, utcnow=timeline.utcnow)
    assert len(first.ticks) == 1
    assert second.ticks == []
    assert timeline.waits == []
