"""The MCU's per-bed limits, checked from the stored history as well (#76).

The MCU keeps the 20-minute interval, the 24-hour pulse limit and the NO_FLOW
lock in RAM, so a restart or a sketch upload clears them. Python checks the
same limits from its command and result logs before it asks. The MCU rules
still decide; this is an extra layer.

A request that may have watered but has no result is taken at its worst: it
ran for max_run_s, gave its full target and may have seen no flow. So two
such requests in a row, or one after a NO_FLOW, also hold the bed until a user
checks it and unlocks it (python -m app.unlock).

If the clock is behind the latest run (a restart without time sync), the time
since that run is unknown, so the bed waits until the clock has caught up. A
record more than a day ahead is taken as a wrong stamp, so it cannot stop
watering for good. The lock counts runs in their order, whatever the clock.
"""

from datetime import datetime, timedelta

from app.control.commands import IRRIGATE, NOT_SENT, RESET_LOCK
from app.ingest.contract import (
    BEDS,
    IRRIGATE_REJECT_CODES,
    MCU_DAILY_LIMIT_PULSES,
    MCU_MIN_INTERVAL_S,
    MCU_NO_FLOW_LOCK_COUNT,
)
from app.storage.commands import CommandRecord, SQLiteCommandLog
from app.storage.events import SQLiteEventLog

MIN_INTERVAL = timedelta(seconds=MCU_MIN_INTERVAL_S)
DAY = timedelta(hours=24)


def may_have_watered(record: CommandRecord) -> bool:
    """An irrigate request that was neither rejected nor left unsent."""
    return (record.kind == IRRIGATE and record.answer not in IRRIGATE_REJECT_CODES
            and not (record.error or "").startswith(NOT_SENT))


class RunLimits:
    """Say why a bed may not run now, from what is stored about its earlier runs."""

    def __init__(
        self, *, bed: str, commands: SQLiteCommandLog, events: SQLiteEventLog, is_synthetic: bool,
    ) -> None:
        if bed not in BEDS:
            raise ValueError(f"bed must be one of {BEDS}")
        if type(is_synthetic) is not bool:
            raise ValueError("is_synthetic must be a boolean")
        self._bed = bed
        self._commands = commands
        self._events = events
        self._is_synthetic = is_synthetic

    def reason(self, now: datetime, target_pulses: int) -> str | None:
        """Why this request would break a limit, or None if it would not."""
        results = {
            stored.result.req_id: stored
            for stored in self._events.read_results(is_synthetic=self._is_synthetic)
        }
        last_stop = None
        clock_behind = False
        day_pulses = 0
        failures = 0
        for record in self._commands.read(is_synthetic=self._is_synthetic):  # oldest first
            if record.bed != self._bed:
                continue
            if record.kind == RESET_LOCK and record.answer == "OK":
                failures = 0
            if not may_have_watered(record):
                continue
            stored = results.get(record.req_id)
            if stored is None:
                stop = record.sent_at + timedelta(seconds=record.max_run_s)
                pulses = record.target_pulses
                failures += 1
            else:
                stop, pulses = stored.received_at, stored.result.pulses
                if stored.result.reason == "NO_FLOW":
                    failures += 1
                elif pulses > 0:
                    failures = 0
            if record.sent_at > now:
                clock_behind = clock_behind or record.sent_at - now <= DAY
                continue
            clock_behind = False  # a later run has a normal stamp, so the earlier one was wrong
            if stop > now:  # still running, or stamped by a clock that has jumped
                stop = min(stop, record.sent_at + timedelta(seconds=record.max_run_s))
            last_stop = stop if last_stop is None else max(last_stop, stop)
            if now - stop < DAY:
                day_pulses += pulses
        if failures >= MCU_NO_FLOW_LOCK_COUNT:
            return (f"bed {self._bed} is locked: {failures} runs in a row without confirmed flow; "
                    "check the line, then run python -m app.unlock")
        if clock_behind:
            return "the clock is behind the last run, so the time since then is unknown"
        if last_stop is not None and now - last_stop < MIN_INTERVAL:
            return f"the last run may have ended less than {MCU_MIN_INTERVAL_S // 60} minutes ago"
        if day_pulses + target_pulses > MCU_DAILY_LIMIT_PULSES:
            return (f"{day_pulses} pulses in the last 24 hours plus {target_pulses} exceed "
                    f"the limit of {MCU_DAILY_LIMIT_PULSES} pulses")
        return None
