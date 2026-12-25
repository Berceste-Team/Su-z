"""Air dryness from the DHT22's temperature and humidity (#103).

The vapor pressure deficit (VPD) is how much more water vapor the air could
hold: the higher it is, the faster plants lose water. It needs no hardware of
its own. It is shown for information; bed B's rule does not use it (#105).
"""

from math import exp


def _number(value: object) -> bool:
    return type(value) in (int, float)


def vpd_kpa(air_temperature_c: float, relative_humidity_pct: float) -> float:
    """VPD in kPa: FAO-56 equation 11's saturation pressure times the missing humidity."""
    if not _number(air_temperature_c) or not -40 <= air_temperature_c <= 80:
        raise ValueError("air_temperature_c must be within the DHT22's -40 to 80 C")
    if not _number(relative_humidity_pct) or not 0 <= relative_humidity_pct <= 100:
        raise ValueError("relative_humidity_pct must be between 0 and 100")
    saturation = 0.6108 * exp(17.27 * air_temperature_c / (air_temperature_c + 237.3))
    return saturation * (1 - relative_humidity_pct / 100)
