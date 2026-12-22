"""Unit conversions with measured, explicitly supplied calibration endpoints."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from app.ingest.contract import ADC_NORMAL_MAX, ADC_NORMAL_MIN, NORMAL
from app.storage.measurement import Measurement


def _normal_adc(value: object) -> bool:
    return type(value) is int and ADC_NORMAL_MIN <= value <= ADC_NORMAL_MAX


@dataclass(frozen=True)
class ProbeCalibration:
    """Two-point relative moisture scale: measured dry = 0%, saturated = 100%."""

    dry_adc: int
    wet_adc: int

    def __post_init__(self) -> None:
        if not _normal_adc(self.dry_adc) or not _normal_adc(self.wet_adc):
            raise ValueError("calibration endpoints must be normal ADC counts")
        if self.dry_adc == self.wet_adc:
            raise ValueError("dry and wet ADC calibration endpoints must differ")

    def percent(self, adc: int | None) -> float | None:
        """Map a valid ADC count to a bounded relative moisture percentage."""
        percent, _ = self.percent_with_clip(adc)
        return percent

    def percent_with_clip(self, adc: int | None) -> tuple[float | None, int | None]:
        """Return relative moisture and E1 clipping direction.

        -1 means drier than the measured dry endpoint, 1 wetter than the
        saturated endpoint, 0 within the inclusive endpoints, and None
        for an unavailable reading. Clipping alone is not a sensor fault.
        """
        if adc is None:
            return None, None
        if not _normal_adc(adc):
            raise ValueError("ADC must be a normal count or None")
        percent = 100 * (adc - self.dry_adc) / (self.wet_adc - self.dry_adc)
        if percent < 0.0:
            return 0.0, -1
        if percent > 100.0:
            return 100.0, 1
        return percent + 0.0, 0


def calibrated_soil(
    measurement: Measurement,
    calibrations: Mapping[tuple[str, int], ProbeCalibration],
) -> Measurement:
    """Add percentages and E1 clipping diagnostics for calibrated probes; preserve raw data."""
    sensors = dict(measurement.sensors)
    for depth in (5, 10):
        calibration = calibrations.get((measurement.bed_id, depth))
        if calibration is None:
            continue
        channel = f"soil_{depth}cm"
        adc = sensors.get(f"{channel}_adc")
        if sensors.get(f"{channel}_st", NORMAL) != NORMAL:
            adc = None
        percent, clip = calibration.percent_with_clip(adc)
        sensors[f"{channel}_pct"] = percent
        sensors[f"{channel}_e1_clip"] = clip
    return replace(measurement, sensors=sensors)


def pulses_to_liters(pulses: int, *, pulses_per_liter: int) -> float:
    """Convert a pulse count to liters using this flow sensor's measured factor."""
    if type(pulses) is not int or pulses < 0:
        raise ValueError("pulses must be a nonnegative integer")
    if type(pulses_per_liter) is not int or pulses_per_liter <= 0:
        raise ValueError("pulses_per_liter must be a positive integer")
    return pulses / pulses_per_liter
