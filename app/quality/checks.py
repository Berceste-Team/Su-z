"""Screen stored soil measurements before using them in irrigation decisions."""

from typing import NamedTuple

from app.ingest.contract import BEDS, NORMAL
from app.storage.measurement import Measurement


class SoilHealth(NamedTuple):
    """Suspect status for the 5 cm and 10 cm probes, respectively."""

    shallow_suspect: bool
    deep_suspect: bool


def check_soil(measurement: Measurement) -> SoilHealth | None:
    """Return per-probe health, or skip non-soil and pump-on measurements.

    Older records without status flags can still provide a usable ADC value.
    An explicit fault status or missing usable ADC makes its probe suspect.
    """
    sensors = measurement.sensors
    if measurement.bed_id not in BEDS or sensors.get("pump_on") == 1:
        return None

    return SoilHealth(
        shallow_suspect=(
            sensors.get("soil_5cm_st", NORMAL) != NORMAL
            or sensors.get("soil_5cm_adc") is None
        ),
        deep_suspect=(
            sensors.get("soil_10cm_st", NORMAL) != NORMAL
            or sensors.get("soil_10cm_adc") is None
        ),
    )
