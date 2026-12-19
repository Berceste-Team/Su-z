"""Run the irrigation policies on the decision period (README §7: every 10 minutes).

Each policy has tick(now). A failing policy is logged and tried again on the
next period; it neither stops the loop nor the other policies. The MCU's
safety rules stay in charge whatever happens here.

Before each policy the loop asks ready() (Hilal's review of #68): while the
data pipeline is unhealthy or no heartbeat went out, no policy runs, so no
request reaches the MCU and no slot is closed. The loop checks again after
READY_RETRY_S.

The stop signal is also checked before each policy (Hilal's review of #69):
once shutdown begins, no further policy in the round runs, so no new request
reaches the MCU.
"""

from collections.abc import Callable, Iterable
from datetime import datetime, timezone
import logging
from typing import Protocol

from app.control.heartbeat import StopSignal

logger = logging.getLogger(__name__)
READY_RETRY_S = 60


class Policy(Protocol):
    def tick(self, now: datetime) -> object: ...


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def run_policies(
    policies: Iterable[Policy],
    *,
    stop: StopSignal,
    period_s: int,
    utcnow: Callable[[], datetime] = _utc_now,
    ready: Callable[[], bool] = lambda: True,
) -> None:
    """Tick every policy now and then once per period until stopped."""
    if type(period_s) is not int or period_s <= 0:
        raise ValueError("period_s must be a positive whole number of seconds")
    policies = tuple(policies)
    while not stop.is_set():
        now = utcnow()
        for policy in policies:
            if stop.is_set():
                return
            if not _is_ready(ready):
                logger.warning("Python is not ready (data or heartbeat); no policy runs, "
                               "checking again in %s s", READY_RETRY_S)
                stop.wait(READY_RETRY_S)
                break
            try:
                policy.tick(now)
            except Exception:
                logger.exception("Policy %s failed; it runs again next period",
                                 type(policy).__name__)
        else:
            stop.wait(period_s)


def _is_ready(ready: Callable[[], bool]) -> bool:
    try:
        return ready() is True
    except Exception:
        logger.exception("Readiness check failed; counted as not ready")
        return False
