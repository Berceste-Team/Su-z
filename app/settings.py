"""Load runtime hydraulics, soil calibration, irrigation policy and timing settings.

The file is TOML (tomllib, standard library) and sits inside the app package,
because scripts/deploy.sh copies only app/ to the board. Every value is
checked here, so a typo stops the runtime at start instead of watering wrong.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import time, timedelta
from pathlib import Path
from types import MappingProxyType
import tomllib

from app.ingest.bridge_adapter import DEFAULT_AMBIENT_STALE_AFTER_S, DEFAULT_STALE_AFTER_S
from app.ingest.calibration import ProbeCalibration
from app.ingest.contract import BEDS
from app.policy.budget import BedHydraulics, WaterBudget
from app.policy.rules import PROBES, BedBConfig
from app.policy.timer import DEFAULT_PART_S, TimerSchedule

DEFAULT_SETTINGS = Path(__file__).with_name("settings.toml")
_TOP_KEYS = {"decision_period_s", "control", "beds", "timer", "bed_b"}
_CONTROL_KEYS = {"advisory"}
_BED_KEYS = {"area_m2", "pulses_per_liter", "flow_l_per_min"}
_TIMER_KEYS = {"bed", "times", "dose_mm", "grace_min"}
_BED_B_KEYS = {"dose_mm", "settle_min", "window_min", "backup_after_h",
               "budget_mm", "budget_start", "budget_end"}
_E1_KEYS = {"threshold_pct", "calibration"}  # optional until E1 is measured
_CALIBRATION_KEYS = {"dry_adc", "wet_adc"}
_TELEMETRY_KEYS = {"bed_stale_after_s", "ambient_stale_after_s"}


@dataclass(frozen=True)
class Settings:
    hydraulics: Mapping[str, BedHydraulics]
    timer_bed: str
    timer: TimerSchedule
    decision_period_s: int
    bed_b: BedBConfig
    # B2 (#103): water is poured by hand and no irrigation request goes to the MCU.
    advisory: bool
    bed_a_calibration: Mapping[str, ProbeCalibration] | None = None
    bed_stale_after_s: float = DEFAULT_STALE_AFTER_S
    ambient_stale_after_s: float = DEFAULT_AMBIENT_STALE_AFTER_S
    max_manual_ml: int | None = None

    def schedule_for(self, bed: str) -> TimerSchedule:
        """Special slot doses are the timer bed's; bed B's backup dose keeps the plain slots."""
        return self.timer if bed == self.timer_bed else replace(self.timer, slot_doses=())

    @property
    def probe_calibrations(self) -> Mapping[tuple[str, int], ProbeCalibration]:
        """Use the same measured endpoints for logging and bed B's decisions."""
        return MappingProxyType({
            (bed, depth): probes[f"soil_{depth}cm"]
            for bed, probes in (
                ("A", self.bed_a_calibration), ("B", self.bed_b.calibration)
            )
            if probes is not None
            for depth in (5, 10)
        })


def _table(value: object, keys: set[str], where: str, optional: set[str] = frozenset()) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be a table")
    if not keys <= set(value) <= keys | optional:
        unknown, missing = sorted(set(value) - keys), sorted(keys - set(value))
        raise ValueError(f"{where}: unknown keys {unknown}, missing keys {missing}")
    return value


def _whole(value: object, where: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{where} must be a positive whole number")
    return value


def _clock_time(value: object) -> time:
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise ValueError(f"timer time {value!r} must be written HH:MM")
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise ValueError(f"timer time {value!r} is not a valid HH:MM time") from None


def _calibration(value: object, where: str) -> Mapping[str, ProbeCalibration]:
    probes = _table(value, set(PROBES), where)
    return MappingProxyType({
        probe: ProbeCalibration(**_table(probes[probe], _CALIBRATION_KEYS, f"{where}.{probe}"))
        for probe in PROBES
    })


def _bed_b(value: object) -> BedBConfig:
    table = _table(value, _BED_B_KEYS, "[bed_b]", optional=_E1_KEYS)
    calibration = None
    if "calibration" in table:
        calibration = _calibration(table["calibration"], "bed_b.calibration")
    return BedBConfig(
        threshold_pct=table.get("threshold_pct"),
        calibration=calibration,
        dose_mm=table["dose_mm"],
        settle=timedelta(minutes=_whole(table["settle_min"], "[bed_b] settle_min")),
        window=timedelta(minutes=_whole(table["window_min"], "[bed_b] window_min")),
        backup_after=timedelta(hours=_whole(table["backup_after_h"], "[bed_b] backup_after_h")),
        budget=WaterBudget(
            bed="B",
            total_mm=table["budget_mm"],
            start=table["budget_start"],  # WaterBudget requires a UTC offset
            end=table["budget_end"],
        ),
    )


def load_settings(path: Path = DEFAULT_SETTINGS) -> Settings:
    with open(path, "rb") as file:
        data = tomllib.load(file)  # TOMLDecodeError is a ValueError
    data = _table(data, _TOP_KEYS, "settings", optional={"bed_a_calibration", "telemetry"})

    # Required, so the mode is always chosen in the file and never by a default.
    control = _table(data["control"], _CONTROL_KEYS, "[control]", optional={"max_manual_ml"})
    advisory = control["advisory"]
    if type(advisory) is not bool:
        raise ValueError("[control] advisory must be true or false")

    max_manual_ml = None
    if "max_manual_ml" in control:
        max_manual_ml = _whole(control["max_manual_ml"], "[control] max_manual_ml")

    beds = _table(data["beds"], set(BEDS), "[beds]")
    hydraulics = {
        bed: BedHydraulics(**_table(beds[bed], _BED_KEYS, f"[beds.{bed}]")) for bed in BEDS
    }

    timer = _table(data["timer"], _TIMER_KEYS, "[timer]", optional={"end", "slot_doses"})
    if timer["bed"] not in BEDS:
        raise ValueError(f"[timer] bed must be one of {BEDS}")
    if not isinstance(timer["times"], list):
        raise ValueError("[timer] times must be a list of HH:MM strings")
    schedule = TimerSchedule(
        times=tuple(_clock_time(value) for value in timer["times"]),
        dose_mm=timer["dose_mm"],
        grace=timedelta(minutes=_whole(timer["grace_min"], "[timer] grace_min")),
        end=timer.get("end"),  # TimerSchedule requires a UTC offset
        slot_doses=tuple(
            (item["slot"], item["dose_mm"]) for item in (
                _table(entry, {"slot", "dose_mm"}, "[[timer.slot_doses]]")
                for entry in timer.get("slot_doses", ()))),
    )
    if schedule.slot_doses and not advisory:
        raise ValueError("[[timer.slot_doses]] are only for advisory mode")
    # A dose part must fit the pump flow only when a pump gives it (B2: poured by hand).
    if not advisory and not hydraulics[timer["bed"]].fits_part(schedule.dose_mm, DEFAULT_PART_S):
        raise ValueError("[timer] dose_mm must fit one dose part of the measured flow")

    period = _whole(data["decision_period_s"], "decision_period_s")
    if timedelta(seconds=period) >= schedule.grace:
        raise ValueError("decision_period_s must be shorter than the timer grace period")

    bed_b = _bed_b(data["bed_b"])
    if not advisory and not hydraulics["B"].fits_part(bed_b.dose_mm, DEFAULT_PART_S):
        raise ValueError("[bed_b] dose_mm must fit one dose part of the measured flow")

    bed_a_calibration = None
    if "bed_a_calibration" in data:
        bed_a_calibration = _calibration(data["bed_a_calibration"], "bed_a_calibration")

    telemetry = _table(data.get("telemetry", {
        "bed_stale_after_s": DEFAULT_STALE_AFTER_S,
        "ambient_stale_after_s": DEFAULT_AMBIENT_STALE_AFTER_S,
    }), _TELEMETRY_KEYS, "[telemetry]")

    return Settings(
        hydraulics=MappingProxyType(hydraulics),
        timer_bed=timer["bed"],
        timer=schedule,
        decision_period_s=period,
        bed_b=bed_b,
        advisory=advisory,
        max_manual_ml=max_manual_ml,
        bed_a_calibration=bed_a_calibration,
        bed_stale_after_s=_whole(telemetry["bed_stale_after_s"], "[telemetry] bed_stale_after_s"),
        ambient_stale_after_s=_whole(telemetry["ambient_stale_after_s"],
                                     "[telemetry] ambient_stale_after_s"),
    )
