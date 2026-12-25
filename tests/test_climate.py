"""Vapor pressure deficit from the DHT22's air temperature and humidity (#103)."""

import pytest

from app.climate import vpd_kpa


@pytest.mark.parametrize("temperature, saturation", [
    # Saturation vapor pressure in kPa, FAO-56 Annex 2, Table 2.3.
    (1.0, 0.657), (10.0, 1.228), (20.0, 2.338), (25.0, 3.168), (30.0, 4.243), (40.0, 7.376),
])
def test_dry_air_lacks_the_whole_saturation_pressure(temperature, saturation):
    assert vpd_kpa(temperature, 0) == pytest.approx(saturation, abs=0.002)


def test_the_deficit_falls_with_humidity_to_zero_in_saturated_air():
    assert vpd_kpa(25.0, 50.0) == pytest.approx(3.168 / 2, abs=0.002)
    assert vpd_kpa(25.0, 100.0) == 0


@pytest.mark.parametrize("temperature, humidity", [
    (None, 50.0), (25.0, None), (True, 50.0), ("25", 50.0), (float("nan"), 50.0),
    (25.0, float("nan")), (25.0, -1), (25.0, 100.1), (-40.1, 50.0), (80.1, 50.0),
])
def test_values_a_dht22_cannot_measure_are_rejected(temperature, humidity):
    with pytest.raises(ValueError):
        vpd_kpa(temperature, humidity)


@pytest.mark.parametrize("temperature", [-40, 80])
def test_the_ends_of_the_dht22_range_are_valid(temperature):
    assert vpd_kpa(temperature, 50) > 0
