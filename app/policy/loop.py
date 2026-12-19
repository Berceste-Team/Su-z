"""Run the irrigation policies on the decision period (README §7: every 10 minutes).

Each policy has tick(now). A failing policy is logged and tried again on the
next period; it neither stops the loop nor the other policies. The MCU's
safety rules stay in charge whatever happens here.
"""

from collections.abc import Callable, Iterable
from datetime import datetime, timezone
import logging
from typing import Protocol

from app.control.heartbeat import StopSignal

logger = logging.getLogger(__name__)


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
) -> None:
    """Tick every policy now and then once per period until stopped."""
    if type(period_s) is not int or period_s <= 0:
        raise ValueError("period_s must be a positive whole number of seconds")
    policies = tuple(policies)
    while not stop.is_set():
        now = utcnow()
        for policy in policies:
            try:
                policy.tick(now)
            except Exception:
                logger.exception("Policy %s failed; it runs again next period",
                                 type(policy).__name__)
        stop.wait(period_s)
