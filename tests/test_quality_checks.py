from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.ingest.contract import SUIZ_AMBIENT, SUIZ_READING, Reading
from app.ingest.mock_adapter import v1_to_measurement
from app.quality.checks import SoilHealth, check_soil
from app.storage.sqlite import SQLiteMeasurementStore


START = datetime(2026, 12, 17, 9, tzinfo=timezone.utc)
READING = Reading(1, "B", 0, 0, 2000, 2100, 0, 0, 12, 1, 0)


def measurement(reading=READING, *, timestamp=START, is_synthetic=False):
    return v1_to_measurement(
        {
            "name": SUIZ_READING,
            "args": reading,
            "timestamp": timestamp.isoformat(),
            "is_synthetic": is_synthetic,
        },
        source="test-sensor",
    )


@pytest.mark.parametrize(("shallow_status", "deep_status"), [(0, 0), (1, 0), (0, 1), (1, 1)])
def test_status_flags_make_each_probe_suspect_independently(shallow_status, deep_status):
    sample = measurement(READING._replace(soil5_st=shallow_status, soil10_st=deep_status))
    # The explicit MCU flag also wins when a stored record has a numeric ADC.
    sample = replace(sample, sensors={**sample.sensors, "soil_5cm_adc": 2000, "soil_10cm_adc": 2100})

    health = check_soil(sample)
    assert health == SoilHealth(
        shallow_suspect=shallow_status == 1,
        deep_suspect=deep_status == 1,
    )


def test_missing_diagnostic_flags_allow_existing_usable_adc_and_mark_missing_probe():
    sample = replace(measurement(), sensors={"soil_5cm_adc": 2000, "soil_10cm_adc": None})

    assert check_soil(sample) == SoilHealth(shallow_suspect=False, deep_suspect=True)


@pytest.mark.parametrize("is_synthetic", [False, True])
def test_pump_on_excludes_the_entire_reading(is_synthetic):
    sample = measurement(READING._replace(pump_on=1), is_synthetic=is_synthetic)

    assert check_soil(sample) is None


def test_storage_preserves_pump_readings_but_quality_excludes_them_from_decisions(tmp_path):
    store = SQLiteMeasurementStore(tmp_path / "suiz.sqlite")
    store.initialize()
    pumping = measurement(READING._replace(pump_on=1))
    idle = measurement(
        READING._replace(seq=1, up_ms=60_000, soil5_adc=-1, soil5_st=1),
        timestamp=START + timedelta(minutes=1),
    )
    assert store.save(pumping)
    assert store.save(idle)

    stored = store.read(bed_id="B")
    assert stored == [pumping, idle]
    usable = [health for sample in stored if (health := check_soil(sample)) is not None]
    assert usable == [SoilHealth(shallow_suspect=True, deep_suspect=False)]


def test_ambient_has_no_soil_health():
    ambient = v1_to_measurement(
        {
            "name": SUIZ_AMBIENT,
            "args": (1, 0, 0, 20.0, 55.0, 0),
            "timestamp": START.isoformat(),
            "is_synthetic": False,
        },
        source="test-sensor",
    )

    assert check_soil(ambient) is None
