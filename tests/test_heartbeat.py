"""suiz_heartbeat (yazılım planı §4.4), tested with a fake Bridge and a fake clock."""

import pytest

from app.control.heartbeat import HeartbeatSender
from app.ingest.contract import (
    HEARTBEAT_PERIOD_S,
    HEARTBEAT_TIMEOUT_S,
    MESSAGE_FIELDS,
    SUIZ_HEARTBEAT,
)


class NotifyOnlyBridge:
    """Has no call(): a heartbeat must use Bridge.notify and expect no answer."""

    def __init__(self, failures=()):
        self.failures = list(failures)
        self.sent = []

    def notify(self, name, *args):
        if self.failures:
            failure = self.failures.pop(0)
            if failure is not None:
                raise failure
        self.sent.append((name, *args))


class FakeTime:
    """A monotonic clock plus a stop event whose wait() advances the clock."""

    def __init__(self, *, stop_after_waits):
        self.now = 1000.0
        self.waits = []
        self.stop_after_waits = stop_after_waits

    def monotonic(self):
        return self.now

    def is_set(self):
        return len(self.waits) >= self.stop_after_waits

    def wait(self, timeout):
        self.waits.append(timeout)
        self.now += timeout
        return self.is_set()


def test_contract_values_match_plan():
    assert SUIZ_HEARTBEAT == "suiz_heartbeat"
    assert MESSAGE_FIELDS[SUIZ_HEARTBEAT] == ("v", "seq")
    assert (HEARTBEAT_PERIOD_S, HEARTBEAT_TIMEOUT_S) == (15, 60)
    # §4.1 table: three missed heartbeats are tolerated, the fourth stops the pump.
    assert HEARTBEAT_TIMEOUT_S // HEARTBEAT_PERIOD_S == 4


def test_beat_notifies_version_and_increasing_seq():
    bridge = NotifyOnlyBridge()
    heartbeat = HeartbeatSender(bridge)

    assert [heartbeat.beat() for _ in range(3)] == [True, True, True]
    assert bridge.sent == [
        ("suiz_heartbeat", 1, 0),
        ("suiz_heartbeat", 1, 1),
        ("suiz_heartbeat", 1, 2),
    ]


def test_failed_notify_is_reported_not_raised_and_next_beat_still_goes():
    bridge = NotifyOnlyBridge(failures=[ConnectionError("bridge down"), None])
    heartbeat = HeartbeatSender(bridge)

    assert heartbeat.beat() is False
    assert heartbeat.beat() is True
    assert bridge.sent == [("suiz_heartbeat", 1, 1)]


def test_unhealthy_python_sends_nothing_so_the_mcu_times_out():
    bridge = NotifyOnlyBridge()
    status = {"healthy": False}
    heartbeat = HeartbeatSender(bridge, healthy=lambda: status["healthy"])

    assert heartbeat.beat() is False
    status["healthy"] = True
    assert heartbeat.beat() is True
    assert bridge.sent == [("suiz_heartbeat", 1, 0)]


def test_a_failing_health_check_counts_as_unhealthy():
    def broken():
        raise RuntimeError("main loop state unknown")

    bridge = NotifyOnlyBridge()
    assert HeartbeatSender(bridge, healthy=broken).beat() is False
    assert bridge.sent == []


def test_run_beats_every_period_until_stopped():
    bridge = NotifyOnlyBridge()
    clock = FakeTime(stop_after_waits=4)
    heartbeat = HeartbeatSender(bridge, monotonic=clock.monotonic)

    heartbeat.run(clock)

    assert [message[2] for message in bridge.sent] == [0, 1, 2, 3]
    assert clock.waits == [HEARTBEAT_PERIOD_S] * 4


def test_run_does_not_start_when_already_stopped():
    bridge = NotifyOnlyBridge()
    clock = FakeTime(stop_after_waits=0)

    HeartbeatSender(bridge, monotonic=clock.monotonic).run(clock)

    assert bridge.sent == []


def test_slow_notify_keeps_the_period_without_bursts():
    clock = FakeTime(stop_after_waits=3)

    class SlowBridge(NotifyOnlyBridge):
        def notify(self, name, *args):
            super().notify(name, *args)
            clock.now += 40  # longer than one period

    HeartbeatSender(SlowBridge(), monotonic=clock.monotonic).run(clock)

    # Behind schedule: send again at once instead of catching up in a burst.
    assert clock.waits == [0, 0, 0]


def test_one_late_beat_does_not_cause_a_burst_afterwards():
    clock = FakeTime(stop_after_waits=3)

    class OnceSlowBridge(NotifyOnlyBridge):
        def notify(self, name, *args):
            super().notify(name, *args)
            if len(self.sent) == 1:
                clock.now += 40  # only the first send is late

    HeartbeatSender(OnceSlowBridge(), monotonic=clock.monotonic).run(clock)

    assert clock.waits == [0, HEARTBEAT_PERIOD_S, HEARTBEAT_PERIOD_S]


def test_wait_shortens_by_the_time_spent_sending():
    clock = FakeTime(stop_after_waits=2)

    class SomewhatSlowBridge(NotifyOnlyBridge):
        def notify(self, name, *args):
            super().notify(name, *args)
            clock.now += 2

    HeartbeatSender(SomewhatSlowBridge(), monotonic=clock.monotonic).run(clock)

    assert clock.waits == [HEARTBEAT_PERIOD_S - 2] * 2


@pytest.mark.parametrize("period", [0, -1, HEARTBEAT_TIMEOUT_S, 15.0, True])
def test_period_must_be_positive_whole_seconds_below_timeout(period):
    with pytest.raises(ValueError):
        HeartbeatSender(NotifyOnlyBridge(), period_s=period)


def test_sent_within_reports_only_successful_recent_beats():
    clock = FakeTime(stop_after_waits=99)
    bridge = NotifyOnlyBridge(failures=[ConnectionError("router down")])
    heartbeat = HeartbeatSender(bridge, monotonic=clock.monotonic)
    assert not heartbeat.sent_within(30)  # nothing sent yet
    heartbeat.beat()  # fails
    assert not heartbeat.sent_within(30)
    heartbeat.beat()
    assert heartbeat.sent_within(30)
    clock.now += 30
    assert not heartbeat.sent_within(30)


def test_a_withheld_beat_is_not_a_sent_beat():
    clock = FakeTime(stop_after_waits=99)
    heartbeat = HeartbeatSender(NotifyOnlyBridge(), healthy=lambda: False,
                                monotonic=clock.monotonic)
    heartbeat.beat()
    assert not heartbeat.sent_within(30)
