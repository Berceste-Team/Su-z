"""Send suiz_heartbeat to the MCU every 15 seconds (yazılım planı §4.4).

The heartbeat tells the MCU that Python is working. If it stops for 60
seconds the MCU turns the pump off and waits safely. So a heartbeat is sent
only while the health check passes: a stuck main loop must not keep the MCU
believing all is well. The runtime decides what "healthy" means.

The Bridge is passed in; on the UNO Q the runtime passes arduino.app_utils.Bridge.
"""

from collections.abc import Callable
import logging
from threading import Lock
import time
from typing import Protocol

from app.ingest.contract import (
    HEARTBEAT_PERIOD_S,
    HEARTBEAT_TIMEOUT_S,
    SUIZ_HEARTBEAT,
    VERSION,
)

logger = logging.getLogger(__name__)
RECOVERY_CHECK_S = 1.0


class NotifyBridge(Protocol):
    def notify(self, name: str, *args: object) -> None: ...


class StopSignal(Protocol):
    """threading.Event fits: wait() returns True once the signal is set."""

    def is_set(self) -> bool: ...

    def wait(self, timeout: float) -> bool: ...


class HeartbeatSender:
    """Notify suiz_heartbeat with an increasing seq; never raise on failure."""

    def __init__(
        self,
        bridge: NotifyBridge,
        *,
        period_s: int = HEARTBEAT_PERIOD_S,
        healthy: Callable[[], bool] = lambda: True,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if type(period_s) is not int or not 0 < period_s < HEARTBEAT_TIMEOUT_S:
            raise ValueError(
                f"period_s must be a whole number of seconds below {HEARTBEAT_TIMEOUT_S}"
            )
        self._bridge = bridge
        self._period_s = period_s
        self._healthy = healthy
        self._monotonic = monotonic
        self._seq = 0
        self._last_sent: float | None = None
        self._lock = Lock()

    def _is_healthy(self) -> bool:
        try:
            return self._healthy() is True
        except Exception:
            logger.exception("health check failed; heartbeat withheld")
            return False

    def beat(self) -> bool:
        """Send one heartbeat if healthy. Return whether it was sent."""
        if not self._is_healthy():
            logger.warning("Python is not healthy; heartbeat withheld")
            return False
        return self._send()

    def _send(self) -> bool:
        seq = self._seq
        self._seq += 1
        try:
            self._bridge.notify(SUIZ_HEARTBEAT, VERSION, seq)
        except Exception:
            logger.exception("heartbeat %d could not be sent", seq)
            return False
        with self._lock:
            self._last_sent = self._monotonic()
        return True

    def sent_within(self, seconds: float) -> bool:
        """Whether a heartbeat was sent successfully less than seconds ago.

        Thread-safe, so the decision loop can ask before each request (#68 review).
        """
        with self._lock:
            last = self._last_sent
        return last is not None and self._monotonic() - last < seconds

    def run(self, stop: StopSignal) -> None:
        """Send on the normal cadence, or recheck health after a withheld beat.

        A recovered sender starts a new period from the recovery beat. Send
        time does not stretch the cadence, and a late beat causes no burst.
        """
        next_beat = self._monotonic()
        waiting_for_recovery = False
        while not stop.is_set():
            if not self._is_healthy():
                if not waiting_for_recovery:
                    logger.warning("Python is not healthy; heartbeat withheld")
                waiting_for_recovery = True
                stop.wait(RECOVERY_CHECK_S)
                continue
            if waiting_for_recovery:
                next_beat = self._monotonic()
                waiting_for_recovery = False
            self._send()
            next_beat += self._period_s
            delay = next_beat - self._monotonic()
            if delay < 0:
                next_beat -= delay
                delay = 0
            stop.wait(delay)
