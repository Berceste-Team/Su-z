"""Fixed-time irrigation: bed A's timer and bed B's sensor-fault backup dose.

Bed A is watered twice a day with about 1 mm, without looking at moisture or
budget (README §4.3–4.4). Decision (15 Dec 2026, software; the morning
slot moved from 08:00 to 07:00 on 26 Dec): at 07:00 and 18:00 Turkey time,
away from the midday heat. Bed B's backup dose reuses the same schedule while
both of its moisture sensors are suspect (#14, #34).

Each slot gets one decision in the decision log, recorded and linked to its
command before the request goes to the MCU. So a restart never sends a slot
twice, even when an answer could not be stored (Hilal's review of #60).
Python only asks; the MCU safety rules decide (§4.4):
- BUSY: the slot stays open and is asked again on the next tick, also after
  a restart; the retry links to the same decision (rule 4).
- OK, any other rejection, a Bridge failure or an answer that was not stored:
  the slot is closed and the request is not resent (rule 4). The answer is in
  the command log.
- Dose held back by the caller (bed B's water budget) or by a limit the MCU may
  have forgotten in a restart (run_limits, #76): the slot is recorded as
  not watered, with the cause, and never made up.
- Python not running at the slot time: the dose is still given within the
  grace period; later, the slot is recorded as missed and not watered.
- Measurement-only mode at any moment between the slot and its dose (#81):
  the slot is recorded as skipped and never made up.

In advisory mode (B2, #103) there is no sender: each slot gets one advise
decision with the dose in mm and mL, to pour by hand and record with
app.record_watering. The same rules close the slot (missed, held back,
measurement-only, under the same mode lock), and nothing reaches the MCU.
A recorded pour for bed A within its slot closes that slot before advice (#113);
if that entry is cancelled before the grace ends, the slot opens again.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone, tzinfo
from functools import partial
import logging
from math import ceil

from app.control.commands import CommandOutcome, CommandSender, IrrigationRequest
from app.ingest.contract import BEDS, MCU_MAX_RUN_S, MCU_MIN_INTERVAL_S
from app.policy.budget import BedHydraulics
from app.policy.run_limits import RunLimits
from app.storage.decisions import Decision, SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.manual_watering import ManualWatering, SQLiteManualWateringLog
from app.storage.mode import MeasurementOnlyActive, SQLiteModeLog

logger = logging.getLogger(__name__)

# Turkey has used UTC+3 all year since 2016; no time zone database is needed.
TURKEY = timezone(timedelta(hours=3), "TRT")
TIMER_POLICIES = frozenset({"timer", "backup_dose"})
DEFAULT_PART_S = 50  # #11: dose parts of about 50 s
RUNTIME_MARGIN = 1.5  # max_run_s = expected run time × 1.5, never above the MCU limit


def max_run_s_for(hydraulics: BedHydraulics, dose_mm: float) -> int:
    """The suiz_irrigate max_run_s for one dose part: expected time × 1.5, MCU limit at most."""
    expected_s = hydraulics.mm_to_ml(dose_mm) / 1000 / hydraulics.flow_l_per_min * 60
    return min(MCU_MAX_RUN_S, ceil(expected_s * RUNTIME_MARGIN))


def _poured_in(slot: datetime, now: datetime, pours: Iterable[ManualWatering]) -> bool:
    return any(slot <= pour.at <= now for pour in pours)


def pour_was_cancelled(
    decision: Decision, pours: Iterable[ManualWatering], now: datetime,
) -> bool:
    """Whether a wait stood for a manual pour in its slot that no longer counts (#113)."""
    return decision.inputs.get("manual_pour") == 1 and not _poured_in(
        datetime.fromisoformat(decision.inputs["slot"]), now, pours)


@dataclass(frozen=True)
class TimerSchedule:
    """Daily slot times (local, naive), dose per slot, grace period, time zone."""

    times: tuple[time, ...] = (time(8, 0), time(18, 0))
    dose_mm: float = 1.0
    grace: timedelta = timedelta(hours=2)
    tz: tzinfo = TURKEY
    end: datetime | None = None  # no slot from here on (E5 ends before the harvest)
    # Single slots with another dose, chosen beforehand; 0 = this slot does not exist.
    slot_doses: tuple[tuple[datetime, float], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.tz, tzinfo):
            raise ValueError("tz must be a tzinfo")
        if self.end is not None and (
                not isinstance(self.end, datetime) or self.end.utcoffset() is None):
            raise ValueError("end must be a timezone-aware datetime")
        times = self.times
        if (not isinstance(times, tuple) or not times
                or any(not isinstance(t, time) or t.tzinfo is not None for t in times)):
            raise ValueError("times must be a nonempty tuple of local times without tzinfo")
        ordered = sorted(times)
        minutes = [t.hour * 60 + t.minute + t.second / 60 for t in ordered]
        gaps = [b - a for a, b in zip(minutes, minutes[1:])] + [minutes[0] + 24 * 60 - minutes[-1]]
        if min(gaps) * 60 < MCU_MIN_INTERVAL_S:
            raise ValueError("slots must be at least the MCU's 20 minutes apart")
        if type(self.dose_mm) not in (int, float) or not 0 < self.dose_mm < float("inf"):
            raise ValueError("dose_mm must be a positive finite number")
        if not isinstance(self.grace, timedelta) or self.grace <= timedelta(0):
            raise ValueError("grace must be a positive timedelta")
        if self.grace >= timedelta(minutes=min(gaps)):
            raise ValueError("grace must be shorter than the gap between slots")
        object.__setattr__(self, "times", tuple(ordered))
        special = set()
        for slot, dose_mm in self.slot_doses:
            if (not isinstance(slot, datetime) or slot.utcoffset() is None
                    or slot.astimezone(self.tz).time() not in times or slot in special):
                raise ValueError(f"slot_doses: {slot!r} must be one timer slot, given once")
            if type(dose_mm) not in (int, float) or not 0 <= dose_mm < float("inf"):
                raise ValueError("slot_doses: dose_mm must be a nonnegative finite number")
            special.add(slot)

    def dose_at(self, slot: datetime) -> float:
        return dict(self.slot_doses).get(slot, self.dose_mm)

    def latest_slot(self, now: datetime) -> datetime | None:
        """The most recent slot at or before now and before the end, in the schedule's zone."""
        local = now.astimezone(self.tz)
        candidates = [
            datetime.combine(day, slot, tzinfo=self.tz)
            for day in (local.date() - timedelta(days=1), local.date())
            for slot in self.times
        ]
        past = [slot for slot in candidates
                if slot <= local and (self.end is None or slot < self.end)
                and self.dose_at(slot) > 0]
        return max(past) if past else None


class BedTimer:
    """Ask for one fixed dose per slot and keep the trail in the decision log."""

    def __init__(
        self,
        *,
        bed: str,
        schedule: TimerSchedule,
        hydraulics: BedHydraulics,
        sender: CommandSender | None,
        decisions: SQLiteDecisionLog,
        events: SQLiteEventLog,
        modes: SQLiteModeLog,
        policy: str = "timer",
        is_synthetic: bool,
        part_s: float = DEFAULT_PART_S,
        advisory: bool = False,
        manual: SQLiteManualWateringLog | None = None,
    ) -> None:
        if bed not in BEDS:
            raise ValueError(f"bed must be one of {BEDS}")
        if not isinstance(policy, str) or policy not in TIMER_POLICIES:
            raise ValueError(f"policy must be one of {sorted(TIMER_POLICIES)}")
        if type(advisory) is not bool:
            raise ValueError("advisory must be a boolean")
        if advisory is not (sender is None):
            raise ValueError("normal mode needs a sender; advisory mode must have no sender")
        if type(is_synthetic) is not bool or (
                sender is not None and sender.is_synthetic is not is_synthetic):
            raise ValueError("is_synthetic must be a boolean that matches the sender")
        if manual is not None and not isinstance(manual, SQLiteManualWateringLog):
            raise ValueError("manual must be the manual watering log")
        if schedule.slot_doses and not advisory:
            raise ValueError("slot_doses are only for advisory mode: a pump gives the fixed dose")
        # The dose fits the pump flow only where a pump gives it; B2 pours by hand.
        if not advisory and not hydraulics.fits_part(schedule.dose_mm, part_s):
            raise ValueError("a timer dose must fit one dose part of the measured flow")
        self._bed = bed
        self._schedule = schedule
        self._sender = sender
        self._decisions = decisions
        self._modes = modes
        self._advisory = advisory
        self._manual = manual if advisory and bed == "A" and not is_synthetic else None
        self._limits = None if advisory else RunLimits(
            bed=bed, commands=sender.log, events=events, is_synthetic=is_synthetic)
        self._policy = policy
        self._is_synthetic = is_synthetic
        self._hydraulics = hydraulics
        self._pulses = None if advisory else hydraulics.mm_to_pulses(schedule.dose_mm)
        self._max_run_s = None if advisory else max_run_s_for(hydraulics, schedule.dose_mm)

    @property
    def bed(self) -> str:
        return self._bed

    @property
    def policy(self) -> str:
        return self._policy

    @property
    def dose_mm(self) -> float:
        return self._schedule.dose_mm

    @property
    def advisory(self) -> bool:
        return self._advisory

    def tick(self, now: datetime, *, held_back: str | None = None) -> CommandOutcome | None:
        """Handle the latest slot if it is still open. Call every decision period.

        held_back is the reason why the dose may not be given now, if any.
        """
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise ValueError("now must be a timezone-aware datetime")
        slot = self._schedule.latest_slot(now)
        if slot is None:
            return None
        closed, decision_id, sent, cancelled = self._slot_state(slot, now)
        if closed:
            return None
        if self._modes.measurement_only_during(slot, slot + self._schedule.grace):
            return self._skip_for_measurement_only(now, slot)
        if now - slot > self._schedule.grace:
            if cancelled:
                cause = "its manual pour was cancelled and no other was recorded"
            elif sent:
                cause = "the MCU answered BUSY every time"
            elif decision_id is not None:
                cause = "the request could not be sent (storage errors)"
            else:
                cause = "Python was not running"
            self._record(now, slot, action="wait", reason=(
                f"missed slot {slot:%H:%M}: {cause} within {self._schedule.grace} of it; "
                "not watered"
            ))
            return None

        if held_back is None and self._limits is not None:
            held_back = self._limits.reason(now, self._pulses)
        if held_back is not None:
            reason = (f"{self._policy} dose for slot {slot:%H:%M} held back: {held_back}; "
                      "not watered, not made up later")
            self._record(now, slot, action="wait", reason=reason)
            logger.warning("Bed %s: %s", self._bed, reason)
            return None

        if self._advisory:
            return self._advise(now, slot)
        if decision_id is None:
            decision_id = self._record(now, slot, action="irrigate", reason=(
                f"{self._policy} dose for slot {slot:%H:%M} (≈ {self._schedule.dose_mm} mm) "
                "asked from the MCU; its answer is in the command log"
            ))
        try:
            return self._sender.irrigate(
                IrrigationRequest(bed=self._bed, target_pulses=self._pulses,
                                  max_run_s=self._max_run_s),
                before_send=partial(self._decisions.attach_command, decision_id),
                gate=partial(self._modes.sending, since=slot),
            )
        except MeasurementOnlyActive:  # maintenance since the check above
            return self._skip_for_measurement_only(now, slot)

    def _advise(self, now: datetime, slot: datetime) -> None:
        """Record the dose to pour by hand; the mode cannot change meanwhile (#83's lock)."""
        try:
            with self._modes.sending(since=slot):
                if self._manual is not None and _poured_in(
                        slot, now, self._manual.read(self._bed)):
                    self._record(now, slot, action="wait", reason=(
                        f"slot {slot:%H:%M} already recorded as a manual pour; no further advice"
                    ), manual_pour=True)
                    return None
                dose_mm = self._schedule.dose_at(slot)
                ml = self._hydraulics.mm_to_ml(dose_mm)
                self._record(now, slot, action="advise", reason=(
                    f"{self._policy} dose for slot {slot:%H:%M} (≈ {dose_mm} mm, "
                    f"{ml:.0f} mL): advisory mode (B2), pour it by hand and record it "
                    "with app.record_watering; nothing is asked from the MCU"
                ))
        except MeasurementOnlyActive:  # maintenance since the check in tick
            return self._skip_for_measurement_only(now, slot)
        # A warning, so the advice stands out among the measurement lines of the log.
        logger.warning("Bed %s advice: pour %.0f mL (%s mm) by hand, then record it with "
                       "app.record_watering (%s, slot %s)", self._bed, ml,
                       dose_mm, self._policy, f"{slot:%H:%M}")
        return None

    def _skip_for_measurement_only(self, now: datetime, slot: datetime) -> None:
        self._record(now, slot, action="wait", reason=(
            f"slot {slot:%H:%M} skipped: measurement-only mode; not watered, not made up later"
        ))

    def _slot_state(self, slot: datetime, now: datetime) -> tuple[bool, int | None, bool, bool]:
        """Whether the slot is closed, its irrigate decision if any, if a request went out,
        and if a manual pour that had closed it was cancelled.

        Closed: a missed-slot record, an advice (B2, also after a switch back to
        normal mode), or a linked command whose answer is not BUSY (OK, a
        rejection, a Bridge failure, or no stored answer at all). In advisory
        mode any decision for the slot closes it: there is no request to retry.
        Only the wait for a manual pour that was cancelled since does not count (#113).
        """
        key = slot.isoformat()
        stored = [
            item for item in self._decisions.read(bed=self._bed, is_synthetic=self._is_synthetic)
            if item.decision.policy == self._policy and item.decision.inputs.get("slot") == key
        ]
        cancelled = False
        if self._manual is not None and stored:
            pours = self._manual.read(self._bed)
            valid = [item for item in stored if not pour_was_cancelled(item.decision, pours, now)]
            cancelled, stored = len(valid) < len(stored), valid
        if any(item.decision.action in ("wait", "advise") for item in stored):
            return True, None, False, cancelled
        if not stored:
            return False, None, False, cancelled
        if self._sender is None:
            return True, None, False, cancelled
        decision = stored[0]
        answers = {
            record.req_id: record.answer
            for record in self._sender.log.read(is_synthetic=self._is_synthetic)
        }
        closed = any(answers.get(req_id) != "BUSY" for req_id in decision.req_ids)
        return closed, decision.decision_id, bool(decision.req_ids), cancelled

    def _record(
        self, now: datetime, slot: datetime, *, action: str, reason: str, manual_pour: bool = False,
    ) -> int:
        irrigate = action == "irrigate"
        if action == "advise":
            inputs = {"slot": slot.isoformat(), "ml": self._hydraulics.mm_to_ml(self._schedule.dose_at(slot))}
        else:
            inputs = {
                "slot": slot.isoformat(),
                "target_pulses": self._pulses if irrigate else None,
                "max_run_s": self._max_run_s if irrigate else None,
            }
        if manual_pour:
            inputs["manual_pour"] = 1
        return self._decisions.record(Decision(
            decided_at=now,
            bed=self._bed,
            policy=self._policy,
            action=action,
            state=None,
            dose_mm=self._schedule.dose_at(slot) if action in ("irrigate", "advise") else None,
            reason=reason,
            inputs=inputs,
            confidence=None,
            shadow=False,
            is_synthetic=self._is_synthetic,
        ))
