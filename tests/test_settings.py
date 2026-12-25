from datetime import datetime, time, timedelta

import pytest

from app.ingest.calibration import ProbeCalibration
from app.policy.budget import BedHydraulics, WaterBudget
from app.policy.timer import TURKEY
from app.settings import DEFAULT_SETTINGS, load_settings


VALID = """
decision_period_s = 600

[control]
advisory = false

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

[bed_b]
dose_mm = 2.0
settle_min = 60
window_min = 10
backup_after_h = 24
budget_mm = 34.0
budget_start = 2026-12-21T00:00:00+03:00
budget_end = 2027-01-06T00:00:00+03:00
"""

E1 = """threshold_pct = 40.0

[bed_b.calibration.soil_5cm]
dry_adc = 2600
wet_adc = 1100

[bed_b.calibration.soil_10cm]
dry_adc = 2550
wet_adc = 1150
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
    assert settings.timer.end == settings.bed_b.budget.end  # both beds stop before the harvest
    assert settings.decision_period_s == 600
    bed_b = settings.bed_b
    assert bed_b.dose_mm == 2.0
    assert bed_b.settle == timedelta(minutes=60)
    assert bed_b.window == timedelta(minutes=10)
    assert bed_b.backup_after == timedelta(hours=24)
    # #104 (25 Dec 2026): 23.4 mm for the 11-day E5, 26 Dec - 5 Jan (34 mm × 11 / 16)
    assert bed_b.budget == WaterBudget(
        bed="B", total_mm=23.4,
        start=datetime(2026, 12, 26, tzinfo=TURKEY), end=datetime(2027, 1, 6, tzinfo=TURKEY),
    )


def test_packaged_settings_turn_on_advisory_mode_for_b2():
    """B2 (#103, 25 Dec 2026): no pumps, so the board never asks the MCU to water."""
    assert load_settings(DEFAULT_SETTINGS).advisory is True


def test_normal_mode_is_read(tmp_path):
    assert load_settings(write(tmp_path, VALID)).advisory is False


@pytest.mark.parametrize("control", [
    "",                                    # missing table: the mode must be chosen explicitly
    "[control]\n",                         # missing key
    '[control]\nadvisory = "true"\n',
    "[control]\nadvisory = 1\n",
    "[control]\nadvisory = 0\n",
    "[control]\nadvisory = true\nadvise = true\n",
])
def test_an_unclear_control_mode_is_rejected(tmp_path, control):
    text = VALID.replace("[control]\nadvisory = false\n", control, 1)
    assert "advisory = false" not in text
    with pytest.raises(ValueError, match="control"):
        load_settings(write(tmp_path, text))


@pytest.mark.parametrize("old, new", [
    ("flow_l_per_min = 0.41", "flow_l_per_min = 0.135"),
    ("flow_l_per_min = 0.40\n", "flow_l_per_min = 0.135\n"),
])
def test_in_advisory_mode_the_pump_flow_does_not_limit_the_dose(tmp_path, old, new):
    """Water is poured by hand, so the flow of a removed pump must not stop the runtime."""
    text = VALID.replace("advisory = false", "advisory = true").replace(old, new)
    assert load_settings(write(tmp_path, text)).advisory is True


def test_packaged_settings_include_measured_e1_for_both_beds():
    settings = load_settings(DEFAULT_SETTINGS)
    assert settings.bed_b.threshold_pct == 40.0
    assert dict(settings.probe_calibrations) == {
        ("A", 5): ProbeCalibration(2760, 1860),
        ("A", 10): ProbeCalibration(2750, 1830),
        ("B", 5): ProbeCalibration(2750, 1850),
        ("B", 10): ProbeCalibration(2750, 1850),
    }
    assert settings.bed_b.calibration["soil_5cm"].percent(2390) == pytest.approx(40)
    assert settings.bed_b.calibration["soil_10cm"].percent(2390) == pytest.approx(40)


def test_settings_without_e1_still_disable_bed_b(tmp_path):
    settings = load_settings(write(tmp_path, VALID))
    assert settings.bed_b.threshold_pct is None
    assert settings.bed_b.calibration is None
    assert not settings.probe_calibrations


@pytest.mark.parametrize("invalid", [
    "[bed_a_calibration.soil_5cm]\ndry_adc = 2760\nwet_adc = 1860\n",
    "[bed_a_calibration.soil_5cm]\ndry_adc = 2760\nwet_adc = 2760\n"
    "[bed_a_calibration.soil_10cm]\ndry_adc = 2750\nwet_adc = 1830\n",
])
def test_invalid_bed_a_calibration_is_rejected(tmp_path, invalid):
    with pytest.raises(ValueError):
        load_settings(write(tmp_path, VALID + invalid))


def test_probe_calibrations_are_immutable():
    settings = load_settings(DEFAULT_SETTINGS)
    with pytest.raises(TypeError):
        settings.probe_calibrations[("A", 5)] = ProbeCalibration(3000, 1000)


def test_e1_threshold_and_calibration_are_read(tmp_path):
    bed_b = load_settings(write(tmp_path, VALID + E1)).bed_b
    assert bed_b.threshold_pct == 40.0
    assert dict(bed_b.calibration) == {
        "soil_5cm": ProbeCalibration(dry_adc=2600, wet_adc=1100),
        "soil_10cm": ProbeCalibration(dry_adc=2550, wet_adc=1150),
    }


@pytest.mark.parametrize("old, new", [
    ("threshold_pct = 40.0\n", ""),
    ("[bed_b.calibration.soil_10cm]\ndry_adc = 2550\nwet_adc = 1150\n", ""),
    ("wet_adc = 1150", "wet_adc = 1150\nwet = 1"),
    ("threshold_pct = 40.0", "threshold_pct = 140.0"),
    ("dry_adc = 2600", "dry_adc = 4095"),
])
def test_invalid_e1_values_are_rejected(tmp_path, old, new):
    text = VALID + E1
    assert old in text
    with pytest.raises(ValueError):
        load_settings(write(tmp_path, text.replace(old, new, 1)))


def test_packaged_settings_ship_inside_the_deployed_app_package():
    assert DEFAULT_SETTINGS.parent.name == "app"
    assert DEFAULT_SETTINGS.is_file()


def test_custom_file_is_read(tmp_path):
    text = VALID.replace('times = ["08:00", "18:00"]', 'times = ["18:30", "07:15"]')
    text = text.replace("decision_period_s = 600", "decision_period_s = 300")
    settings = load_settings(write(tmp_path, text))
    assert settings.timer.times == (time(7, 15), time(18, 30))
    assert settings.decision_period_s == 300


@pytest.mark.parametrize("old, new", [
    ("flow_l_per_min = 0.41", "flow_l_per_min = 0.408"),  # bed B, 2 mm in exactly 50 s (#78)
    ("flow_l_per_min = 0.40\n", "flow_l_per_min = 0.204\n"),  # bed A, 1 mm in exactly 50 s
])
def test_a_flow_that_gives_the_dose_in_exactly_fifty_seconds_is_accepted(tmp_path, old, new):
    assert VALID.count(old) == 1
    load_settings(write(tmp_path, VALID.replace(old, new)))


@pytest.mark.parametrize("old, new, where", [
    ("flow_l_per_min = 0.41", "flow_l_per_min = 0.4079", "bed_b"),
    ("flow_l_per_min = 0.41", "flow_l_per_min = 0.135", "bed_b"),
    ("flow_l_per_min = 0.40\n", "flow_l_per_min = 0.2039\n", "timer"),
    ("flow_l_per_min = 0.40\n", "flow_l_per_min = 0.135\n", "timer"),
])
def test_a_flow_too_slow_for_the_dose_is_rejected(tmp_path, old, new, where):
    with pytest.raises(ValueError, match=where):
        load_settings(write(tmp_path, VALID.replace(old, new)))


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
    ("dose_mm = 2.0", "dose_mm = 2.5"),
    ("settle_min = 60", "settle_min = 0"),
    ("window_min = 10", "window_min = 10.5"),
    ("backup_after_h = 24", "backup_after_h = -24"),
    ("budget_mm = 34.0", "budget_mm = 0"),
    ("budget_end = 2027-01-06T00:00:00+03:00", "budget_end = 2026-12-20T00:00:00+03:00"),
    ("budget_end = 2027-01-06T00:00:00+03:00", "budget_end = 2027-01-06T00:00:00"),
    ("budget_end = 2027-01-06T00:00:00+03:00", 'budget_end = "2027-01-06"'),
    ("[bed_b]", "[bed_c]"),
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


def test_packaged_and_legacy_settings_use_separate_freshness_limits(tmp_path):
    for settings in (load_settings(), load_settings(write(tmp_path, VALID))):
        assert settings.bed_stale_after_s == 90
        assert settings.ambient_stale_after_s == 150


def test_custom_freshness_limits_are_loaded(tmp_path):
    settings = load_settings(write(tmp_path, VALID + """
[telemetry]
bed_stale_after_s = 80
ambient_stale_after_s = 140
"""))
    assert settings.bed_stale_after_s == 80
    assert settings.ambient_stale_after_s == 140


@pytest.mark.parametrize("values", [
    "bed_stale_after_s = 90\nambient_stale_after_s = 0",
    "bed_stale_after_s = 0\nambient_stale_after_s = 150",
    "bed_stale_after_s = 90\nambient_stale_after_s = true",
    "bed_stale_after_s = 90\nambient_stale_after_s = -1",
    "bed_stale_after_s = 90",
])
def test_invalid_freshness_settings_are_rejected(tmp_path, values):
    with pytest.raises(ValueError):
        load_settings(write(tmp_path, VALID + "\n[telemetry]\n" + values + "\n"))


def test_manual_volume_limit_is_configurable(tmp_path):
    text = VALID.replace("advisory = false", "advisory = false\nmax_manual_ml = 750")
    assert load_settings(write(tmp_path, text)).max_manual_ml == 750


@pytest.mark.parametrize("value", ["0", "-1", "true", "1.5"])
def test_invalid_manual_volume_limit_is_rejected(tmp_path, value):
    text = VALID.replace("advisory = false", f"advisory = false\nmax_manual_ml = {value}")
    with pytest.raises(ValueError, match="max_manual_ml"):
        load_settings(write(tmp_path, text))


def test_timer_end_is_optional_and_checked(tmp_path):
    assert load_settings(write(tmp_path, VALID)).timer.end is None
    for value in ('"2027-01-06"', "2027-01-06T00:00:00"):
        text = VALID.replace("grace_min = 120", f"grace_min = 120\nend = {value}")
        with pytest.raises(ValueError, match="end"):
            load_settings(write(tmp_path, text))


def test_the_first_weekend_keeps_bed_a_water_unchanged():
    """The four slots of 26-27 Dec hold 4 mm in all, like any other two days."""
    settings = load_settings(DEFAULT_SETTINGS)
    doses = {at.strftime("%d %H"): mm for at, mm in settings.timer.slot_doses}
    assert doses == {"26 08": 2.0, "26 18": 0.0, "27 08": 0.0, "27 18": 2.0}
    assert sum(doses.values()) == 2 * len(settings.timer.times) * settings.timer.dose_mm
    assert settings.schedule_for("A") is settings.timer
    backup = settings.schedule_for("B")
    assert backup.slot_doses == () and backup.end == settings.timer.end


def test_slot_doses_are_checked(tmp_path):
    special = "\n[[timer.slot_doses]]\nslot = 2026-12-26T08:00:00+03:00\ndose_mm = 2.0\n"
    advisory = VALID.replace("advisory = false", "advisory = true")
    assert len(load_settings(write(tmp_path, advisory + special)).timer.slot_doses) == 1
    for text in (VALID + special, advisory + special.replace("08:00:00", "09:00:00"),
                 advisory + special.replace("dose_mm", "dose")):
        with pytest.raises(ValueError, match="slot_doses"):
            load_settings(write(tmp_path, text))
