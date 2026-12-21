"""Water budget in millimetres (README §4.1, §4.3, §7.5).

1 mm of water is 1 L/m², so a bed's budget does not depend on its size.
This module only calculates: bed size, pulses per litre, budget and dates
are passed in (AGENTS.md code rule 6); the runtime reads them from config.

- Budget rate (§7.5): remaining budget / remaining days.
- Window rule (§7.5 condition 3): water given in the last 72 hours plus the
  planned dose must not exceed 1.5 × 3 × budget rate. A dose also never
  exceeds the remaining budget (§5.2).
- Dose parts (#11): a large dose is split into equal parts that fit about
  50 s of measured pump flow; the MCU runs the pump for at most 60 s.
- Backup dose (#34, 7 Dec 2026): it is not checked against the budget or
  the window, only against the MCU limits, but its water is counted as used.
  Its water also counts in the 72-hour window of later decisions, because it
  was really given (to be confirmed by the team).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil, isfinite

from app.ingest.contract import BEDS, MCU_MAX_RUN_S

WINDOW = timedelta(hours=72)
WINDOW_FACTOR = 1.5 * 3  # README §7.5 condition 3: 1.5 × 3 days × rate
CRITICAL_SHARE = 0.7     # README §7.5: Kritik Su below 70 % of the expected need
_TOLERANCE = 1e-9


def _positive_number(name: str, value: object) -> float:
    if type(value) not in (int, float) or not isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    return float(value)


def _aware(name: str, value: object) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value


def _require_bed(bed: object) -> None:
    if bed not in BEDS:
        raise ValueError(f"bed must be one of {BEDS}")


@dataclass(frozen=True)
class BedHydraulics:
    """Bed area and the measured flow sensor and pump figures of one bed."""

    area_m2: float
    pulses_per_liter: int
    flow_l_per_min: float

    def __post_init__(self) -> None:
        _positive_number("area_m2", self.area_m2)
        if type(self.pulses_per_liter) is not int or self.pulses_per_liter <= 0:
            raise ValueError("pulses_per_liter must be a positive integer")
        _positive_number("flow_l_per_min", self.flow_l_per_min)

    def mm_to_ml(self, mm: float) -> float:
        return mm * self.area_m2 * 1000

    def mm_to_pulses(self, mm: float) -> int:
        """Pulses the MCU counts for this dose (suiz_irrigate target_pulses)."""
        _positive_number("mm", mm)
        return max(1, round(mm * self.area_m2 * self.pulses_per_liter))

    def pulses_to_mm(self, pulses: int) -> float:
        """Water actually given, from the pulses in suiz_irrigation_result."""
        if type(pulses) is not int or pulses < 0:
            raise ValueError("pulses must be a nonnegative integer")
        return pulses / self.pulses_per_liter / self.area_m2

    def max_part_mm(self, part_s: float) -> float:
        """Largest dose part that fits part_s seconds of measured flow (#11).

        part_s may not exceed the MCU runtime limit; #11 uses about 50 s so a
        slower pump still finishes a part before the MCU stops it.
        """
        _positive_number("part_s", part_s)
        if part_s > MCU_MAX_RUN_S:
            raise ValueError(f"part_s must not exceed the MCU limit of {MCU_MAX_RUN_S} s")
        return self.flow_l_per_min * part_s / 60 / self.area_m2

    def fits_part(self, dose_mm: float, part_s: float) -> bool:
        """Whether a dose fits part_s seconds of flow, ignoring float rounding only (#78)."""
        dose = _positive_number("dose_mm", dose_mm)
        return dose <= self.max_part_mm(part_s) * (1 + _TOLERANCE)


def split_dose(dose_mm: float, *, max_part_mm: float) -> list[float]:
    """Split a dose into the fewest equal parts no larger than max_part_mm."""
    dose = _positive_number("dose_mm", dose_mm)
    limit = _positive_number("max_part_mm", max_part_mm)
    count = max(1, ceil(dose / limit - _TOLERANCE))
    return [dose / count] * count


@dataclass(frozen=True)
class Delivery:
    """Water that reached a bed, measured from the flow sensor pulses."""

    at: datetime
    bed: str
    mm: float
    backup: bool
    is_synthetic: bool

    def __post_init__(self) -> None:
        _aware("at", self.at)
        _require_bed(self.bed)
        if type(self.mm) not in (int, float) or not isfinite(self.mm) or self.mm < 0:
            raise ValueError("mm must be a nonnegative finite number")
        if type(self.backup) is not bool:
            raise ValueError("backup must be a boolean")
        if type(self.is_synthetic) is not bool:
            raise ValueError("is_synthetic must be a boolean")


def _deliveries(now: datetime, deliveries: Iterable[Delivery], bed: str) -> list[Delivery]:
    _aware("now", now)
    items = list(deliveries)
    if any(not isinstance(item, Delivery) for item in items):
        raise ValueError("deliveries must be Delivery records")
    if any(item.bed != bed for item in items):
        raise ValueError(f"deliveries must all be for bed {bed}")
    if len({item.is_synthetic for item in items}) > 1:
        raise ValueError("real and synthetic deliveries must not be mixed (AGENTS.md code rule 4)")
    return [item for item in items if item.at <= now]


@dataclass(frozen=True)
class WaterBudget:
    """One bed's budget for one period, e.g. 42 mm for the A/B period."""

    bed: str
    total_mm: float
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        _require_bed(self.bed)
        _positive_number("total_mm", self.total_mm)
        _aware("start", self.start)
        _aware("end", self.end)
        if self.end <= self.start:
            raise ValueError("end must be after start")

    def used_mm(self, now: datetime, deliveries: Iterable[Delivery]) -> float:
        """Water given in this period up to now, backup doses included."""
        return sum(
            item.mm for item in _deliveries(now, deliveries, self.bed) if self.start <= item.at < self.end
        )

    def remaining_mm(self, now: datetime, deliveries: Iterable[Delivery]) -> float:
        return max(0.0, self.total_mm - self.used_mm(now, deliveries))

    def rate_mm_per_day(self, now: datetime, deliveries: Iterable[Delivery]) -> float:
        """README §7.5: remaining budget / remaining days; 0 once the period is over."""
        _aware("now", now)
        if now >= self.end:
            return 0.0
        days_left = (self.end - max(now, self.start)) / timedelta(days=1)
        return self.remaining_mm(now, deliveries) / days_left

    def window_mm(self, now: datetime, deliveries: Iterable[Delivery]) -> float:
        """Water really given in the last 72 hours, backup doses included."""
        return sum(item.mm for item in _deliveries(now, deliveries, self.bed) if item.at > now - WINDOW)

    def allows(self, planned_mm: float, now: datetime, deliveries: Iterable[Delivery]) -> bool:
        """Whether a regular (not backup) dose fits the budget and the 72-hour window."""
        planned = _positive_number("planned_mm", planned_mm)
        history = _deliveries(now, deliveries, self.bed)
        # After the period the rate is 0, so the window limit below rejects every dose.
        if planned > self.remaining_mm(now, history) + _TOLERANCE:
            return False
        limit = WINDOW_FACTOR * self.rate_mm_per_day(now, history)
        return self.window_mm(now, history) + planned <= limit + _TOLERANCE


def is_critical(*, rate_mm_per_day: float, need_mm_per_day: float) -> bool:
    """README §7.5 Kritik Su: the budget rate is below 70 % of the expected need."""
    need = _positive_number("need_mm_per_day", need_mm_per_day)
    if type(rate_mm_per_day) not in (int, float) or not isfinite(rate_mm_per_day) or rate_mm_per_day < 0:
        raise ValueError("rate_mm_per_day must be a nonnegative finite number")
    return rate_mm_per_day < CRITICAL_SHARE * need
