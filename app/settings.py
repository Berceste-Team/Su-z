"""Load the runtime settings: bed hydraulics, the timer and the decision period.

The file is TOML (tomllib, standard library) and sits inside the app package,
because scripts/deploy.sh copies only app/ to the board. Every value is
checked here, so a typo stops the runtime at start instead of watering wrong.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time, timedelta
from pathlib import Path
from types import MappingProxyType
import tomllib

from app.ingest.contract import BEDS
from app.policy.budget import BedHydraulics
from app.policy.timer import DEFAULT_PART_S, TimerSchedule

DEFAULT_SETTINGS = Path(__file__).with_name("settings.toml")
_TOP_KEYS = {"decision_period_s", "beds", "timer"}
_BED_KEYS = {"area_m2", "pulses_per_liter", "flow_l_per_min"}
_TIMER_KEYS = {"bed", "times", "dose_mm", "grace_min"}


@dataclass(frozen=True)
class Settings:
    hydraulics: Mapping[str, BedHydraulics]
    timer_bed: str
    timer: TimerSchedule
    decision_period_s: int


def _table(value: object, keys: set[str], where: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be a table")
    if set(value) != keys:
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


def load_settings(path: Path = DEFAULT_SETTINGS) -> Settings:
    with open(path, "rb") as file:
        data = tomllib.load(file)  # TOMLDecodeError is a ValueError
    data = _table(data, _TOP_KEYS, "settings")

    beds = _table(data["beds"], set(BEDS), "[beds]")
    hydraulics = {
        bed: BedHydraulics(**_table(beds[bed], _BED_KEYS, f"[beds.{bed}]")) for bed in BEDS
    }

    timer = _table(data["timer"], _TIMER_KEYS, "[timer]")
    if timer["bed"] not in BEDS:
        raise ValueError(f"[timer] bed must be one of {BEDS}")
    if not isinstance(timer["times"], list):
        raise ValueError("[timer] times must be a list of HH:MM strings")
    schedule = TimerSchedule(
        times=tuple(_clock_time(value) for value in timer["times"]),
        dose_mm=timer["dose_mm"],
        grace=timedelta(minutes=_whole(timer["grace_min"], "[timer] grace_min")),
    )
    if schedule.dose_mm > hydraulics[timer["bed"]].max_part_mm(DEFAULT_PART_S):
        raise ValueError("[timer] dose_mm must fit one dose part of the measured flow")

    period = _whole(data["decision_period_s"], "decision_period_s")
    if timedelta(seconds=period) >= schedule.grace:
        raise ValueError("decision_period_s must be shorter than the timer grace period")

    return Settings(
        hydraulics=MappingProxyType(hydraulics),
        timer_bed=timer["bed"],
        timer=schedule,
        decision_period_s=period,
    )
