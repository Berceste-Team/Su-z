"""Show what to pour now, the moisture, the air and bed B's budget (B2, #103).

    python -m app.plan_status
    python -m app.plan_status --database <path to suiz.sqlite>

It only reads the runtime's database. An advice is shown until a pour of that
bed is recorded (app.record_watering) or a later decision replaces it, so there
is at most one per bed: the one to pour. A timer dose also ends when the next
slot begins, and measurement-only mode cancels every advice from before it, also
after a short maintenance (Hilal's review of #111). The budget is computed at the time of
the command, with the rule's own water history, so a pour counts at once.

The text is plain ASCII: a terminal inside the container may not show more.
"""

import argparse
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys

from app.climate import vpd_kpa
from app.policy.rules import BED as RULE_BED
from app.policy.rules import POLICY as RULE_POLICY
from app.policy.rules import bed_b_water
from app.policy.timer import TimerSchedule, pour_was_cancelled
from app.settings import Settings, load_settings
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import Decision, SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.manual_watering import ManualWatering, SQLiteManualWateringLog
from app.storage.measurement import Measurement
from app.storage.mode import SQLiteModeLog
from app.storage.sqlite import SQLiteMeasurementStore

DEFAULT_DATABASE = Path("/app/data/suiz.sqlite")
READING_WINDOW = timedelta(hours=1)
# Bed B gets a decision every period; after three without one the runtime is not deciding.
MISSED_PERIODS = 3
_KINDS = {"timer": "timer", "rules": "moisture rule", "backup_dose": "backup dose"}


def open_advice(
    decisions: Sequence[Decision], pours: Sequence[ManualWatering],
) -> Decision | None:
    """One bed's advice that still waits for its pour; decisions in the order recorded.

    The latest advice replaces any earlier one. Another decision after it drops it,
    except the rule's waits that keep it open: for the rule's own advice those with
    its advised_at, for a backup advice those while both probes are still suspect.
    """
    advice = None
    for decision in decisions:
        if decision.action == "advise":
            advice = decision
        elif advice is not None and not _keeps_open(decision, advice):
            advice = None
    if advice is not None and any(pour.at >= advice.decided_at for pour in pours):
        return None
    return advice


def _keeps_open(decision: Decision, advice: Decision) -> bool:
    if advice.policy == RULE_POLICY:
        return "advised_at" in decision.inputs
    return decision.state == "guvenli_bekleme"


def next_slot(schedule: TimerSchedule, now: datetime) -> datetime | None:
    """The first timer slot after now, or None once the schedule has ended."""
    local = now.astimezone(schedule.tz)
    # Slots without a dose are skipped, however many days they cover.
    days = range(2 + len(schedule.slot_doses))
    slot = min(
        slot for day in (local.date() + timedelta(days=offset) for offset in days)
        for slot in (datetime.combine(day, at, tzinfo=schedule.tz) for at in schedule.times)
        if slot > local and schedule.dose_at(slot) > 0
    )
    return slot if schedule.end is None or slot < schedule.end else None


class _Screen:
    """Read the records once and write them as text at one time."""

    def __init__(self, database: Path, settings: Settings, now: datetime) -> None:
        self._settings = settings
        self._now = now
        self._tz = settings.timer.tz
        self._store = SQLiteMeasurementStore(database)
        self._manual = SQLiteManualWateringLog(database)
        self._modes = SQLiteModeLog(database)
        self._changes = self._modes.read()
        log = SQLiteDecisionLog(database)
        self._decisions = {
            bed: [item.decision for item in log.read(bed=bed) if item.decision.decided_at <= now]
            for bed in ("A", "B")
        }
        self._pours = {
            bed: [pour for pour in self._manual.read(bed) if pour.at <= now] for bed in ("A", "B")
        }
        # The timer decides such a slot again on its next tick (#113).
        self._decisions = {
            bed: [item for item in decisions
                  if not pour_was_cancelled(item, self._pours[bed], now)]
            for bed, decisions in self._decisions.items()
        }
        self._water_b = bed_b_water(
            now, hydraulics=settings.hydraulics[RULE_BED], commands=SQLiteCommandLog(database),
            events=SQLiteEventLog(database), manual=self._manual, is_synthetic=False,
            advisory=settings.advisory)

    @property
    def _measurement_only(self) -> bool:
        return bool(self._changes) and self._changes[-1].measurement_only

    def lines(self) -> list[str]:
        lines = [f"Suiz status, {self._now.astimezone(self._tz):%d %b %Y %H:%M} (Turkey time)"]
        lines += [*self._mode(), self._air()]
        for bed in ("A", "B"):
            lines += ["", f"Bed {bed}", *self._advice(bed)]
            lines += [self._moisture(bed), self._last_pour(bed)]
        lines.append(self._budget())
        return lines

    def _mode(self) -> list[str]:
        lines = []
        if self._measurement_only:
            lines.append(f"Mode: measurement-only since {self._at(self._changes[-1].changed_at)}; "
                         "do not pour, no advice is given")
        elif not self._settings.advisory:
            lines.append("Mode: normal; the MCU's pumps are asked for water, no advice is given")
        else:
            lines.append("Mode: advisory; pour by hand and record it")
        decisions = self._decisions[RULE_BED]
        limit = MISSED_PERIODS * timedelta(seconds=self._settings.decision_period_s)
        if not decisions:
            lines.append("WARNING: no decision is recorded; is the app running?")
        elif self._now - decisions[-1].decided_at > limit:
            lines.append(
                f"WARNING: the last decision is from {self._at(decisions[-1].decided_at)}; "
                "the app may have stopped and an advice may be out of date")
        return lines

    def _advice(self, bed: str) -> list[str]:
        if self._measurement_only:
            return ["  Nothing to pour: measurement-only mode"]
        if not self._settings.advisory:
            return ["  Nothing to pour by hand: normal mode"]
        decisions, pours = self._decisions[bed], self._pours[bed]
        advice = open_advice(decisions, pours)
        end = self._settings.timer.end  # bed B's budget ends at the same time
        if advice is not None and (
                self._slot_is_over(bed, advice) or (end is not None and self._now >= end)):
            advice = None
        ended = None if advice is None else self._why_ended(advice)
        if advice is not None and ended is None:
            ml = advice.inputs["ml"]
            kind = _KINDS[advice.policy]
            lines = [
                f"  POUR {ml:.0f} mL ({advice.dose_mm:.1f} mm): {kind} advice of "
                f"{self._at(advice.decided_at)}",
                f"  then record what you poured: python -m app.record_watering "
                f"--bed {bed} --ml {ml:.0f}",
            ]
            if advice.policy == "timer":
                lines[0] += f"; pour it by {self._deadline(advice):%H:%M}"
            # The rule's own waits only repeat its advice; a backup advice's say why.
            if advice.policy == "backup_dose" and decisions[-1] is not advice:
                lines.append(f"  Last decision: {_ascii(decisions[-1].reason)}")
            return lines
        lines = ["  Nothing to pour now"]
        if bed == self._settings.timer_bed:
            lines[0] += f"; {self._next_advice(decisions)}"
        if ended is not None:
            lines.append(ended)
            return lines
        # A decision from before the latest pour no longer describes the bed.
        if decisions and not any(pour.at >= decisions[-1].decided_at for pour in pours):
            if decisions[-1].action != "advise":
                lines.append(f"  Last decision: {_ascii(decisions[-1].reason)}")
        return lines

    def _slot_is_over(self, bed: str, advice: Decision) -> bool:
        """A timer or backup dose is not made up once the next slot has begun."""
        slot = advice.inputs.get("slot")
        return slot is not None and (
            datetime.fromisoformat(slot)
            != self._settings.schedule_for(bed).latest_slot(self._now))

    def _deadline(self, advice: Decision) -> datetime:
        """Bed A's dose is poured up to grace late, like the timer's slots (25 Dec 2026)."""
        slot = datetime.fromisoformat(advice.inputs["slot"]).astimezone(self._tz)
        return slot + self._settings.timer.grace

    def _why_ended(self, advice: Decision) -> str | None:
        """Why the advice must no longer be poured, or None if it still stands."""
        if self._modes.measurement_only_during(advice.decided_at, self._now):
            return (f"  The {_KINDS[advice.policy]} advice of {self._at(advice.decided_at)} "
                    "is cancelled: measurement-only mode was on after it")
        if advice.policy == "timer" and self._now > (deadline := self._deadline(advice)):
            slot = deadline - self._settings.timer.grace
            return (f"  The {slot:%H:%M} dose was not recorded by {deadline:%H:%M}: skip it "
                    "(if you poured it in time, record it now)")
        return None

    def _next_advice(self, decisions: Sequence[Decision]) -> str:
        schedule = self._settings.timer
        slot = schedule.latest_slot(self._now)
        waiting = slot is not None and not (
            decisions and decisions[-1].decided_at >= slot)
        if waiting and self._now - slot <= schedule.grace:  # the loop's next tick gives it
            return f"the {slot:%H:%M} advice is not given yet, look again in a few minutes"
        upcoming = next_slot(schedule, self._now)
        if upcoming is None:
            return ("no more advice: the schedule ends at "
                    f"{schedule.end.astimezone(self._tz):%d %b %H:%M}")
        return f"next advice at {upcoming:%d %b %H:%M}"

    def _recent(self, bed: str) -> list[Measurement]:
        return [
            item for item in self._store.read(bed_id=bed, start=self._now - READING_WINDOW)
            if item.timestamp <= self._now
        ]

    def _air(self) -> str:
        """The latest readable DHT22 values; a single failed read is skipped."""
        for item in reversed(self._recent("ENV")):
            temperature = item.sensors.get("air_temperature_c")
            humidity = item.sensors.get("relative_humidity_pct")
            try:
                vpd = vpd_kpa(temperature, humidity)
            except ValueError:
                continue
            return (f"Air: {temperature:.1f} C, {humidity:.0f} % humidity, VPD {vpd:.2f} kPa "
                    f"({self._ago(item.timestamp)}); not used for watering")
        return "Air: no reading in the last hour"

    def _moisture(self, bed: str) -> str:
        readings = self._recent(bed)
        if not readings:
            return "  Moisture: no reading in the last hour"
        latest = readings[-1]
        probes = ", ".join(
            f"{depth} cm " + ("suspect" if percent is None else f"{percent:.0f} %")
            for depth in (5, 10)
            for percent in (latest.sensors.get(f"soil_{depth}cm_pct"),)
        )
        text = f"  Moisture: {probes} ({self._ago(latest.timestamp)})"
        threshold = self._settings.bed_b.threshold_pct
        if bed == RULE_BED and threshold is not None:
            text += f"; threshold {threshold:.0f} %"
        return text

    def _last_pour(self, bed: str) -> str:
        if not self._pours[bed]:
            return "  Last pour: none recorded"
        pour = self._pours[bed][-1]
        return f"  Last pour: {pour.ml:g} mL at {self._at(pour.at)}"

    def _budget(self) -> str:
        budget = self._settings.bed_b.budget
        left = budget.remaining_mm(self._now, self._water_b)
        window = budget.window_mm(self._now, self._water_b)
        ml = self._settings.hydraulics[RULE_BED].mm_to_ml(left)
        return (f"  Budget: {left:.1f} of {budget.total_mm:.1f} mm left ({ml:.0f} mL); "
                f"{window:.1f} mm in the last 72 h")

    def _at(self, at: datetime) -> str:
        return f"{at.astimezone(self._tz):%d %b %H:%M} ({self._ago(at)})"

    def _ago(self, at: datetime) -> str:
        hours, minutes = divmod(int((self._now - at) / timedelta(minutes=1)), 60)
        return f"{hours} h {minutes} min ago" if hours else f"{minutes} min ago"


def _ascii(text: str) -> str:
    return text.replace("\N{ALMOST EQUAL TO}", "about").encode("ascii", "replace").decode()


def main(
    argv: Sequence[str] | None = None,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    settings: Settings | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="Show what to pour now, moisture and the budget.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    options = parser.parse_args(argv)
    try:
        if not options.database.is_file():  # connecting would create an empty one
            raise FileNotFoundError("the database does not exist")
        lines = _Screen(options.database, settings or load_settings(), clock()).lines()
    except (OSError, sqlite3.Error, ValueError) as error:
        print(f"Could not read the status from {options.database}: {error}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
