from datetime import time, timedelta

import pytest

from app.policy.budget import BedHydraulics
from app.policy.timer import TURKEY
from app.settings import DEFAULT_SETTINGS, load_settings


VALID = """
decision_period_s = 600

[beds.A]
area_m2 = 0.17
pulses_per_liter = 1971
flow_l_per_min = 0.40

[beds.B]
area_m2 = 0.17
pulses_per_liter = 1896
flow_l_per_min = 0.41

[timer]
bed = "A"
times = ["08:00", "18:00"]
dose_mm = 1.0
grace_min = 120
"""


def write(tmp_path, text):
    path = tmp_path / "settings.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_packaged_settings_hold_the_measured_and_decided_values():
    settings = load_settings(DEFAULT_SETTINGS)
    assert settings.hydraulics == {
        "A": BedHydraulics(area_m2=0.17, pulses_per_liter=1971, flow_l_per_min=0.40),
        "B": BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=0.41),
    }
    assert settings.timer_bed == "A"
    assert settings.timer.times == (time(8, 0), time(18, 0))
    assert settings.timer.dose_mm == 1.0
    assert settings.timer.grace == timedelta(hours=2)
    assert settings.timer.tz is TURKEY
    assert settings.decision_period_s == 600


def test_packaged_settings_ship_inside_the_deployed_app_package():
    assert DEFAULT_SETTINGS.parent.name == "app"
    assert DEFAULT_SETTINGS.is_file()


def test_custom_file_is_read(tmp_path):
    text = VALID.replace('times = ["08:00", "18:00"]', 'times = ["18:30", "07:15"]')
    text = text.replace("decision_period_s = 600", "decision_period_s = 300")
    settings = load_settings(write(tmp_path, text))
    assert settings.timer.times == (time(7, 15), time(18, 30))
    assert settings.decision_period_s == 300


def test_hydraulics_cannot_be_changed_after_loading(tmp_path):
    settings = load_settings(write(tmp_path, VALID))
    with pytest.raises(TypeError):
        settings.hydraulics["A"] = settings.hydraulics["B"]


@pytest.mark.parametrize("old, new", [
    ("decision_period_s = 600", "decision_period_s = 0"),
    ("decision_period_s = 600", "decision_period_s = 7200"),  # a slot could pass unseen
    ("decision_period_s = 600", "decision_period_s = 601.5"),
    ("decision_period_s = 600", "decision_period_s = true"),
    ("decision_period_s = 600", ""),
    ("[beds.B]", "[beds.C]"),
    ("pulses_per_liter = 1896", "pulses_per_liter = 1896.0"),
    ("area_m2 = 0.17\npulses_per_liter = 1971", "area_m2 = -0.17\npulses_per_liter = 1971"),
    ('bed = "A"', 'bed = "C"'),
    ('bed = "A"', ""),
    ('"08:00"', '"8"'),
    ('"08:00"', '"25:00"'),
    ('"08:00"', "800"),
    ('times = ["08:00", "18:00"]', "times = []"),
    ('times = ["08:00", "18:00"]', 'times = ["08:00", "08:10"]'),
    ("dose_mm = 1.0", "dose_mm = 0"),
    ("dose_mm = 1.0", "dose_mm = 3.0"),
    ("grace_min = 120", "grace_min = 0"),
    ("grace_min = 120", "grace_min = true"),
    ("grace_min = 120", 'grace_min = "120"'),
])
def test_invalid_settings_are_rejected(tmp_path, old, new):
    assert old in VALID
    with pytest.raises(ValueError):
        load_settings(write(tmp_path, VALID.replace(old, new, 1)))


def test_unknown_keys_are_rejected_so_typos_do_not_pass_silently(tmp_path):
    with pytest.raises(ValueError, match="dose_m"):
        load_settings(write(tmp_path, VALID.replace("dose_mm = 1.0", "dose_mm = 1.0\ndose_m = 2.0")))


def test_malformed_toml_is_a_value_error(tmp_path):
    with pytest.raises(ValueError):
        load_settings(write(tmp_path, "decision_period_s = "))
