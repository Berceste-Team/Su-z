from datetime import datetime, timezone
from math import copysign

import pytest

from app.ingest.calibration import ProbeCalibration, calibrated_soil, pulses_to_liters
from app.storage.measurement import Measurement


@pytest.mark.parametrize(("adc", "expected"), [(3000, 0), (2000, 50), (1000, 100), (3500, 0), (500, 100)])
def test_two_point_calibration(adc, expected):
    assert ProbeCalibration(dry_adc=3000, wet_adc=1000).percent(adc) == pytest.approx(expected)


def test_calibration_supports_opposite_sensor_direction_and_missing():
    calibration = ProbeCalibration(dry_adc=1000, wet_adc=3000)
    assert calibration.percent(1500) == pytest.approx(25)
    assert calibration.percent(None) is None


@pytest.mark.parametrize(("dry", "wet"), [(1000, 1000), (49, 3000), (3000, 4001), (True, 3000), (2500.0, 1000)])
def test_invalid_calibration_endpoints(dry, wet):
    with pytest.raises(ValueError):
        ProbeCalibration(dry_adc=dry, wet_adc=wet)


@pytest.mark.parametrize("adc", [-1, 49, 4001, True, 2000.0])
def test_invalid_adc_rejected(adc):
    with pytest.raises(ValueError):
        ProbeCalibration(3000, 1000).percent(adc)


def test_calibrate_only_configured_trustworthy_channel_without_altering_raw_measurement():
    source = Measurement("A", datetime(2026, 12, 18, tzinfo=timezone.utc), "uno-q", False, {
        "soil_5cm_adc": 2000, "soil_5cm_raw_adc": 2000, "soil_5cm_st": 0,
        "soil_10cm_adc": None, "soil_10cm_raw_adc": 4050, "soil_10cm_st": 1,
    })
    result = calibrated_soil(source, {
        ("A", 5): ProbeCalibration(3000, 1000),
        ("A", 10): ProbeCalibration(3000, 1000),
        ("B", 5): ProbeCalibration(3500, 1500),
    })
    assert result.sensors["soil_5cm_pct"] == pytest.approx(50)
    assert result.sensors["soil_10cm_pct"] is None
    assert result.sensors["soil_5cm_e1_clip"] == 0
    assert result.sensors["soil_10cm_e1_clip"] is None
    assert result.sensors["soil_10cm_raw_adc"] == 4050
    assert "soil_5cm_pct" not in source.sensors
    assert result.timestamp == source.timestamp
    assert not result.is_synthetic
    assert calibrated_soil(source, {}) == source


def test_flow_calibration_uses_measured_per_bed_coefficient():
    assert pulses_to_liters(1971, pulses_per_liter=1971) == pytest.approx(1)
    assert pulses_to_liters(1896, pulses_per_liter=1896) == pytest.approx(1)
    assert pulses_to_liters(985, pulses_per_liter=1971) == pytest.approx(985 / 1971)
    assert pulses_to_liters(0, pulses_per_liter=1896) == 0


@pytest.mark.parametrize(("pulses", "coefficient"), [(-1, 1971), (True, 1971), (1, 0), (1, True)])
def test_invalid_flow_calibration_values(pulses, coefficient):
    with pytest.raises(ValueError):
        pulses_to_liters(pulses, pulses_per_liter=coefficient)


def test_bad_status_never_calibrates_even_if_adc_is_present():
    source = Measurement("B", datetime(2026, 12, 18, tzinfo=timezone.utc), "uno-q", True,
                         {"soil_5cm_adc": 2000, "soil_5cm_st": 1})
    result = calibrated_soil(source, {("B", 5): ProbeCalibration(3000, 1000)})
    assert result.sensors["soil_5cm_pct"] is None
    assert result.is_synthetic


@pytest.mark.parametrize("bed, depth, dry, wet, adc, pct, clip", [
    ("A", 10, 2750, 1830, 1315, 100, 1),  # S3 in the field
    ("B", 5, 2750, 1850, 1733, 100, 1),   # S7 in the field
    ("A", 5, 2760, 1860, 2800, 0, -1),
    ("A", 5, 2760, 1860, 2760, 0, 0),
    ("A", 5, 2760, 1860, 1860, 100, 0),
    ("B", 10, 2750, 1850, 2300, 50, 0),
    ("B", 10, 1000, 3000, 3500, 100, 1),
    ("B", 10, 1000, 3000, 500, 0, -1),
])
def test_e1_clipping_is_recorded_per_probe(bed, depth, dry, wet, adc, pct, clip):
    channel = f"soil_{depth}cm"
    source = Measurement(bed, datetime(2026, 12, 20, tzinfo=timezone.utc), "uno-q", False, {
        f"{channel}_adc": adc, f"{channel}_raw_adc": adc, f"{channel}_st": 0,
    })
    probe = ProbeCalibration(dry, wet)
    result = calibrated_soil(source, {(bed, depth): probe})
    assert result.sensors[f"{channel}_pct"] == pytest.approx(pct)
    assert result.sensors[f"{channel}_e1_clip"] == clip
    assert result.sensors[f"{channel}_raw_adc"] == adc
    assert result.sensors[f"{channel}_adc"] == adc
    assert result.sensors[f"{channel}_st"] == 0
    assert probe == ProbeCalibration(dry, wet)
    assert probe.percent(adc) == pytest.approx(pct)
    assert f"{channel}_e1_clip" not in source.sensors


def test_missing_or_bad_probe_does_not_claim_clipping():
    source = Measurement("B", datetime(2026, 12, 20, tzinfo=timezone.utc), "uno-q", False, {
        "soil_5cm_adc": None, "soil_5cm_raw_adc": 4095, "soil_5cm_st": 1,
        "soil_10cm_adc": None, "soil_10cm_st": 0,
    })
    result = calibrated_soil(source, {("B", 5): ProbeCalibration(2750, 1850)})
    assert result.sensors["soil_5cm_e1_clip"] is None
    assert "soil_10cm_e1_clip" not in result.sensors
    assert result.sensors["soil_5cm_raw_adc"] == 4095


@pytest.mark.parametrize("dry, wet", [(2760, 1860), (2750, 1830), (2750, 1850), (1000, 3000)])
def test_exact_dry_endpoint_has_positive_zero(dry, wet):
    calibration = ProbeCalibration(dry, wet)
    percent, clip = calibration.percent_with_clip(dry)
    assert percent == 0.0
    assert clip == 0
    assert copysign(1.0, percent) == 1.0
    assert copysign(1.0, calibration.percent(dry)) == 1.0
