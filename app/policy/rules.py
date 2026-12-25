"""Bed B's rule-based policy, the MVP before the forecast model (README §7.5, #34).

Every decision period:
- In measurement-only mode (#81) nothing is asked, the backup dose included.
0. Without E1 (threshold and dry/wet calibration) bed B gets no automatic
   water at all, the backup dose included (Hilal's review of #69).
1. Sensor health (README §7.4, #14): a probe counts only if its latest
   pump-off reading in the window is healthy (quality checks); then only its
   healthy samples are averaged. A reading taken while either pump ran is left
   out, because the pumps disturb the shared wiring (#77); it stays in the store
   and is no sensor fault. Runs come from the command log and the MCU results,
   since pump_on shows only the reading's own bed.
   - One probe suspect: decide with the healthy one.
   - Both suspect: Güvenli Bekleme, no irrigation. Once more than backup_after
     (24 h, #105) has passed since the first suspect reading, the backup dose is
     given at bed A's timer slots (#14, #34) if it fits the budget and the
     72-hour window like any other dose (team decision, 20 Dec 2026); if not,
     the slot is skipped with a warning. Within settle of the last water it
     waits and the slot stays open (Hilal's review of #110).
2. Moisture: the mean relative moisture of the healthy probes, from their
   measured dry/wet calibration (E1).
3. At or below the threshold, one dose part is asked if
   - no request for this bed that may have watered is within settle (let the
     soil respond, README §5.2), and
   - the dose fits the budget and the 72-hour window (README §7.5 condition 3).
     Water is counted from the MCU results; a request that may have watered
     but has no result yet is counted at its full target until the result
     arrives (Hilal's review of #69), and
   - no limit that the MCU may have forgotten in a restart forbids it (#76).
Python only asks; the MCU safety rules decide (§4.4). As in the timer (#60),
the irrigate decision is recorded and linked to its command before the request
goes out, so the trail survives a storage error; the MCU answer is in the
command log. BUSY keeps the decision open: the next tick's request joins it.
Any other answer, or none stored, is not resent; settle and the budget
reservation hold back a new request.

Measured manual pours (app.record_watering, B2, #103) are bed B's real water
in both modes: they count in the budget, the 72-hour window and settle. They
are never mixed into a synthetic run (AGENTS.md code rule 4).

In advisory mode (B2, #103) there is no sender and no MCU limit to keep: where
normal mode would ask, the rule records one advise decision with the dose in
mm and mL, under #83's mode lock. Until a pour is recorded after it, later
ticks record that the advice is still waiting instead of advising again; any
other decision in between (wet soil, settle, budget) drops it, and so does
measurement-only mode, also when it began and ended between two ticks. The backup dose
is advised at the timer slots the same way. The two do not wait for each
other: an advice holds no water until its pour is recorded, so only the
latest open advice is to be poured.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
import logging
from math import isfinite
from types import MappingProxyType

from app.control.commands import (
    CommandOutcome,
    CommandSender,
    IrrigationRequest,
)
from app.ingest.calibration import ProbeCalibration
from app.ingest.contract import BEDS
from app.policy.budget import BedHydraulics, Delivery, WaterBudget
from app.policy.run_limits import RunLimits, may_have_watered
from app.policy.timer import DEFAULT_PART_S, BedTimer, max_run_s_for
from app.quality.checks import check_soil
from app.storage.commands import CommandRecord, SQLiteCommandLog
from app.storage.decisions import Decision, SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.manual_watering import SQLiteManualWateringLog
from app.storage.measurement import Measurement
from app.storage.mode import MeasurementOnlyActive, SQLiteModeLog
from app.storage.sqlite import SQLiteMeasurementStore

logger = logging.getLogger(__name__)

BED = "B"
PROBES = ("soil_5cm", "soil_10cm")
POLICY = "rules"
MEASUREMENT_ONLY_REASON = "measurement-only mode: no automatic irrigation, backup dose included"


def _positive(name: str, value: object) -> None:
    if not isinstance(value, timedelta) or value <= timedelta(0):
        raise ValueError(f"{name} must be a positive timedelta")


@dataclass(frozen=True)
class BedBConfig:
    """Rule settings. threshold_pct and calibration come from E1 together, or not at all."""

    threshold_pct: float | None
    calibration: Mapping[str, ProbeCalibration] | None
    dose_mm: float
    settle: timedelta
    window: timedelta
    backup_after: timedelta
    budget: WaterBudget

    def __post_init__(self) -> None:
        if (self.threshold_pct is None) != (self.calibration is None):
            raise ValueError("threshold_pct and calibration must be set together")
        if self.threshold_pct is not None:
            if (type(self.threshold_pct) not in (int, float) or not isfinite(self.threshold_pct)
                    or not 0 <= self.threshold_pct <= 100):
                raise ValueError("threshold_pct must be a percentage from 0 to 100")
            if (not isinstance(self.calibration, Mapping) or set(self.calibration) != set(PROBES)
                    or not all(isinstance(c, ProbeCalibration) for c in self.calibration.values())):
                raise ValueError(f"calibration must give a ProbeCalibration for {PROBES}")
            object.__setattr__(self, "calibration", MappingProxyType(dict(self.calibration)))
        if type(self.dose_mm) not in (int, float) or not isfinite(self.dose_mm) or self.dose_mm <= 0:
            raise ValueError("dose_mm must be a positive finite number")
        for name in ("settle", "window", "backup_after"):
            _positive(name, getattr(self, name))
        if not isinstance(self.budget, WaterBudget) or self.budget.bed != BED:
            raise ValueError("budget must be bed B's WaterBudget")


def _requests_that_may_have_watered(
    commands: SQLiteCommandLog, now: datetime, bed: str, is_synthetic: bool,
) -> list[CommandRecord]:
    """A bed's irrigate requests sent by now that were not rejected or left unsent."""
    return [
        record for record in commands.read(is_synthetic=is_synthetic)
        if record.bed == bed and record.sent_at <= now and may_have_watered(record)
    ]


def bed_b_water(
    now: datetime,
    *,
    hydraulics: BedHydraulics,
    commands: SQLiteCommandLog,
    events: SQLiteEventLog,
    manual: SQLiteManualWateringLog | None,
    is_synthetic: bool,
    advisory: bool = False,
) -> list[Delivery]:
    """Water bed B received (results, pours), plus requests still waiting for a result.

    In B2 advisory mode (#103, #112), pumps and flow sensors are removed, so only
    recorded manual pours count; pre-B2 pump tests in SQLite stay out of the budget.
    In normal mode, a request that may have watered but has no result yet (late,
    lost, or not stored) is counted at its full target, so the window cannot be
    overrun; its result, once stored, replaces it with the measured pulses. The
    rule and the status command (app.plan_status) share this, so they show one budget.
    """
    if advisory:
        if manual is None:
            return []
        return manual.history(BED, area_m2=hydraulics.area_m2, now=now).deliveries

    def delivery(at: datetime, pulses: int) -> Delivery:
        return Delivery(at=at, bed=BED, mm=hydraulics.pulses_to_mm(pulses),
                        backup=False, is_synthetic=is_synthetic)

    results = {
        stored.result.req_id: stored
        for stored in events.read_results(is_synthetic=is_synthetic)
        if stored.result.bed == BED and stored.received_at <= now
    }
    # The budget counts backup water like any other (#34, 7 Dec 2026), so the
    # backup flag does not change a decision; reports read it from the decision log.
    water = [delivery(stored.received_at, stored.result.pulses) for stored in results.values()]
    water += [
        delivery(record.sent_at, record.target_pulses)
        for record in _requests_that_may_have_watered(commands, now, BED, is_synthetic)
        if record.req_id not in results
    ]
    if manual is not None:  # measured pours, in mm of this bed's area (B2, #103)
        water += manual.history(BED, area_m2=hydraulics.area_m2, now=now).deliveries
    return water


class BedBRule:
    """Decide for bed B once per decision period and keep the trail in the decision log."""

    def __init__(
        self,
        *,
        config: BedBConfig,
        hydraulics: BedHydraulics,
        store: SQLiteMeasurementStore,
        events: SQLiteEventLog,
        commands: SQLiteCommandLog,
        decisions: SQLiteDecisionLog,
        modes: SQLiteModeLog,
        sender: CommandSender | None,
        backup: BedTimer,
        is_synthetic: bool,
        manual: SQLiteManualWateringLog | None = None,
        advisory: bool = False,
    ) -> None:
        if type(advisory) is not bool:
            raise ValueError("advisory must be a boolean")
        if advisory is not (sender is None):
            raise ValueError("normal mode needs a sender; advisory mode must have no sender")
        if type(is_synthetic) is not bool or (
                sender is not None and sender.is_synthetic is not is_synthetic):
            raise ValueError("is_synthetic must be a boolean that matches the sender")
        if backup.bed != BED or backup.policy != "backup_dose":
            raise ValueError("backup must be bed B's backup_dose timer")
        if backup.advisory is not advisory:
            raise ValueError("the backup timer must be in the same mode as the rule")
        if manual is not None and not isinstance(manual, SQLiteManualWateringLog):
            raise ValueError("manual must be the manual watering log")
        if advisory and manual is None:
            raise ValueError("advisory mode needs the manual watering log")
        if advisory and is_synthetic:
            raise ValueError("advisory mode decides from real pours only")
        # The dose fits the pump flow only where a pump gives it; B2 pours by hand.
        if not advisory and not hydraulics.fits_part(config.dose_mm, DEFAULT_PART_S):
            raise ValueError("dose_mm must fit one dose part of the measured flow")
        self._config = config
        self._hydraulics = hydraulics
        self._store = store
        self._events = events
        self._commands = commands
        self._decisions = decisions
        self._modes = modes
        self._limits = None if advisory else RunLimits(
            bed=BED, commands=commands, events=events, is_synthetic=is_synthetic)
        self._sender = sender
        self._backup = backup
        self._is_synthetic = is_synthetic
        # Pours are real water; a synthetic run never sees them (AGENTS.md code rule 4).
        self._manual = None if is_synthetic else manual
        self._advisory = advisory
        self._ml = hydraulics.mm_to_ml(config.dose_mm)
        self._pulses = None if advisory else hydraulics.mm_to_pulses(config.dose_mm)
        self._max_run_s = None if advisory else max_run_s_for(hydraulics, config.dose_mm)

    def tick(self, now: datetime) -> CommandOutcome | None:
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise ValueError("now must be a timezone-aware datetime")
        if self._modes.measurement_only():
            return self._wait(now, None, {}, MEASUREMENT_ONLY_REASON)
        if self._config.threshold_pct is None:
            return self._wait(now, "normal", {}, (
                "no moisture threshold yet (E1 calibration pending); "
                "bed B gets no automatic water, backup dose included"))
        readings = self._readings(now - self._config.window, now)
        pump_off = self._pump_off(readings, now)
        if readings and not pump_off:
            return self._wait(now, None, {}, (
                "every reading in the window was taken while a pump ran: "
                "no decision until both pumps are off"))
        healthy = {
            probe: ([m.sensors[f"{probe}_adc"] for m in pump_off if self._ok(m, probe)]
                    if pump_off and self._ok(pump_off[-1], probe) else [])
            for probe in PROBES
        }
        used = [probe for probe in PROBES if healthy[probe]]
        suspect = [probe for probe in PROBES if not healthy[probe]]

        if not used:
            return self._standby(now)

        percents = {probe: None for probe in PROBES}
        for probe in used:
            calibration = self._config.calibration[probe]
            values = [calibration.percent(adc) for adc in healthy[probe]]
            percents[probe] = sum(values) / len(values)
        moisture = sum(percents[probe] for probe in used) / len(used)
        deliveries = self._deliveries(now)
        inputs = {
            **{f"{probe}_pct": percents[probe] for probe in PROBES},
            "probes": ",".join(used),
            "moisture_pct": moisture,
            "threshold_pct": self._config.threshold_pct,
            "window_mm": self._config.budget.window_mm(now, deliveries),
            "remaining_mm": self._config.budget.remaining_mm(now, deliveries),
        }
        note = f"; {', '.join(suspect)} suspect, decided with {', '.join(used)}" if suspect else ""
        level = f"moisture {moisture:.1f} % vs threshold {self._config.threshold_pct} %{note}"

        if moisture > self._config.threshold_pct:
            return self._wait(now, "normal", inputs, f"{level}: above the threshold")
        settling = self._settling(now)
        if settling is not None:
            return self._wait(now, "izleme", inputs, f"{level}: {settling}")
        over_budget = self._over_budget(self._config.dose_mm, now, deliveries)
        if over_budget is not None:
            state = "kritik_su" if self._config.dose_mm > inputs["remaining_mm"] else None
            return self._wait(now, state, inputs, f"{level}: {over_budget}")

        if self._advisory:
            return self._advise(now, inputs, level)
        limited = self._limits.reason(now, self._pulses)
        if limited is not None:
            logger.warning("Bed %s dose held back: %s", BED, limited)
            return self._wait(now, None, inputs, f"{level}: {limited}")

        decision_id = self._open_decision()
        if decision_id is None:
            decision_id = self._record(now, "irrigate", "sulama", inputs, (
                f"{level}: {self._config.dose_mm} mm asked from the MCU; "
                "its answer is in the command log"))
        try:
            return self._sender.irrigate(
                IrrigationRequest(bed=BED, target_pulses=self._pulses, max_run_s=self._max_run_s),
                before_send=partial(self._decisions.attach_command, decision_id),
                gate=partial(self._modes.sending, since=now),
            )
        except MeasurementOnlyActive:  # maintenance since the check at the start
            return self._wait(now, None, inputs, MEASUREMENT_ONLY_REASON)

    def _advise(self, now: datetime, inputs: dict, level: str) -> None:
        """Advise one dose to pour by hand, unless an earlier advice still waits for it."""
        advised_at = self._open_advice(now)
        if advised_at is not None:
            return self._wait(now, "sulama", {**inputs, "advised_at": advised_at.isoformat()}, (
                f"{level}: the advice of {advised_at:%H:%M} UTC ({self._ml:.0f} mL) is "
                "waiting for a recorded pour; not advised again"))
        try:
            with self._modes.sending(since=now):  # the mode cannot change meanwhile (#83)
                self._record(now, "advise", "sulama", {**inputs, "ml": self._ml}, (
                    f"{level}: {self._config.dose_mm} mm ({self._ml:.0f} mL) advised: "
                    "advisory mode (B2), pour it by hand and record it with "
                    "app.record_watering; nothing is asked from the MCU"))
        except MeasurementOnlyActive:  # maintenance since the check at the start
            return self._wait(now, None, inputs, MEASUREMENT_ONLY_REASON)
        # A warning, so the advice stands out among the measurement lines of the log.
        logger.warning("Bed %s advice: pour %.0f mL (%s mm) by hand, then record it with "
                       "app.record_watering (moisture %.1f %%)", BED, self._ml,
                       self._config.dose_mm, inputs["moisture_pct"])
        return None

    def _open_advice(self, now: datetime) -> datetime | None:
        """When the advice still waiting for a pour was given, if there is one.

        Open: the latest rule decision is an advice, or a wait that kept one open,
        and since it was given no bed B pour was recorded and measurement-only mode
        was not on, however briefly (Hilal's review of #111).
        """
        stored = [item.decision for item in self._decisions.read(
            bed=BED, is_synthetic=self._is_synthetic) if item.decision.policy == POLICY]
        if not stored:
            return None
        latest = stored[-1]
        if latest.action == "advise":
            advised_at = latest.decided_at
        elif latest.action == "wait" and isinstance(latest.inputs.get("advised_at"), str):
            advised_at = datetime.fromisoformat(latest.inputs["advised_at"])
        else:
            return None
        if any(pour.at >= advised_at for pour in self._pours(now)):
            return None
        if self._modes.measurement_only_during(advised_at, now):
            return None
        return advised_at

    def _open_decision(self) -> int | None:
        """The latest rule decision, if it is an irrigate decision nothing has carried out yet.

        Open: none of its commands went out (a storage error) or all were answered
        BUSY. A decision followed by any other rule decision is never reused.
        """
        stored = [item for item in self._decisions.read(bed=BED, is_synthetic=self._is_synthetic)
                  if item.decision.policy == POLICY]
        if not stored or stored[-1].decision.action != "irrigate":
            return None
        latest = stored[-1]
        answers = {record.req_id: record.answer
                   for record in self._commands.read(is_synthetic=self._is_synthetic)}
        if all(answers.get(req_id) == "BUSY" for req_id in latest.req_ids):
            return latest.decision_id
        return None

    # --- sensor health -------------------------------------------------------

    def _readings(self, start: datetime, now: datetime) -> list[Measurement]:
        return [m for m in self._store.read(bed_id=BED, is_synthetic=self._is_synthetic,
                                            start=start)
                if m.timestamp <= now]

    def _pump_off(self, readings: list[Measurement], now: datetime) -> list[Measurement]:
        """Readings taken while neither bed's pump ran.

        A run lasts from the request until its result, but no longer than its
        max_run_s, when the MCU stops the pump even if the result is late or lost.
        """
        ended = {
            stored.result.req_id: stored.received_at
            for stored in self._events.read_results(is_synthetic=self._is_synthetic)
        }
        runs = []
        for bed in BEDS:
            for record in self._may_have_watered(now, bed):
                latest = record.sent_at + timedelta(seconds=record.max_run_s)
                runs.append((record.sent_at, min(latest, ended.get(record.req_id, latest))))
        return [
            m for m in readings
            if check_soil(m) is not None
            and not any(start <= m.timestamp <= end for start, end in runs)
        ]

    @staticmethod
    def _ok(measurement: Measurement, probe: str) -> bool:
        health = check_soil(measurement)
        if health is None:
            return False
        return not (health.shallow_suspect if probe == "soil_5cm" else health.deep_suspect)

    def _standby(self, now: datetime) -> CommandOutcome | None:
        since = self._suspect_since(now)
        if since is None or now - since <= self._config.backup_after:
            return self._wait(now, "guvenli_bekleme", {}, (
                "both moisture probes suspect or without fresh readings: no irrigation (#14)"))
        level = f"both moisture probes suspect for over {self._config.backup_after}"
        settling = self._settling(now)
        if settling is not None:  # the slot stays open; the timer is asked again next tick
            return self._wait(now, "guvenli_bekleme", {}, f"{level}: {settling}")
        over_budget = self._over_budget(self._backup.dose_mm, now, self._deliveries(now))
        before = len(self._decisions.read(bed=BED, is_synthetic=self._is_synthetic))
        outcome = self._backup.tick(now, held_back=over_budget)
        if outcome is not None:
            return outcome
        added = self._decisions.read(bed=BED, is_synthetic=self._is_synthetic)[before:]
        if any(item.decision.policy == self._backup.policy and item.decision.action == "advise"
               for item in added):
            return None
        return self._wait(now, "guvenli_bekleme", {}, (
            f"{level}: no irrigation by the rule; backup dose at the timer slots (#14, #34)"
            + (f", held back now: {over_budget}" if over_budget else "")))

    def _suspect_since(self, now: datetime) -> datetime | None:
        """The first reading since which both probes have been suspect, if they are now.

        Looks back one hour more than backup_after, enough to tell whether it passed.
        """
        since = None
        start = now - self._config.backup_after - timedelta(hours=1)
        for reading in self._pump_off(self._readings(start, now), now):
            if any(self._ok(reading, probe) for probe in PROBES):
                since = None
            elif since is None:
                since = reading.timestamp
        return since

    # --- water budget --------------------------------------------------------

    def _over_budget(
        self, dose_mm: float, now: datetime, deliveries: list[Delivery],
    ) -> str | None:
        """Why the dose may not be given now, or None if the budget allows it."""
        budget = self._config.budget
        if budget.allows(dose_mm, now, deliveries):
            return None
        remaining = budget.remaining_mm(now, deliveries)
        if dose_mm > remaining:
            return f"{dose_mm} mm exceeds the remaining budget of {remaining:.2f} mm"
        return (f"{dose_mm} mm would exceed the 72-hour window "
                f"({budget.window_mm(now, deliveries):.2f} mm given)")

    # --- water history -------------------------------------------------------

    def _deliveries(self, now: datetime) -> list[Delivery]:
        return bed_b_water(now, hydraulics=self._hydraulics, commands=self._commands,
                           events=self._events, manual=self._manual,
                           is_synthetic=self._is_synthetic, advisory=self._advisory)

    def _may_have_watered(self, now: datetime, bed: str) -> list[CommandRecord]:
        return _requests_that_may_have_watered(self._commands, now, bed, self._is_synthetic)

    def _settling(self, now: datetime) -> str | None:
        """Why a new dose must wait for the soil to respond to the last water, if it must."""
        last = self._last_accepted(now)
        if last is None or now - last >= self._config.settle:
            return None
        return (f"last water at {last:%H:%M} UTC, waiting {self._config.settle} "
                "for the soil to respond")

    def _last_accepted(self, now: datetime) -> datetime | None:
        """Latest bed B request that may have watered, or recorded pour."""
        if self._advisory:
            return max((pour.at for pour in self._pours(now)), default=None)
        return max([record.sent_at for record in self._may_have_watered(now, BED)]
                   + [pour.at for pour in self._pours(now)], default=None)

    def _pours(self, now: datetime) -> list:
        """Bed B's recorded pours up to now (none in a synthetic run)."""
        if self._manual is None:
            return []
        return [pour for pour in self._manual.read(BED) if pour.at <= now]

    # --- decision log --------------------------------------------------------

    def _wait(self, now: datetime, state: str | None, inputs: dict, reason: str) -> None:
        self._record(now, "wait", state, inputs, reason)
        return None

    def _record(
        self, now: datetime, action: str, state: str | None, inputs: dict, reason: str,
    ) -> int:
        return self._decisions.record(Decision(
            decided_at=now,
            bed=BED,
            policy=POLICY,
            action=action,
            state=state,
            dose_mm=self._config.dose_mm if action in ("irrigate", "advise") else None,
            reason=reason,
            inputs=inputs,
            confidence=None,
            shadow=False,
            is_synthetic=self._is_synthetic,
        ))
