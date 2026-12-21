"""Water budget in mm (README §4.1, §4.3, §7.5; #11 dose parts; #34 backup dose)."""

from datetime import datetime, timedelta, timezone

import pytest

from app.ingest.contract import MCU_MAX_RUN_S
from app.policy.budget import (
    BedHydraulics,
    Delivery,
    WaterBudget,
    is_critical,
    split_dose,
)


TR = timezone(timedelta(hours=3))
START = datetime(2026, 12, 17, tzinfo=TR)
END = datetime(2027, 1, 6, tzinfo=TR)  # A/B: 17 Dec – 5 Jan, 20 days
# Measured on 10 Dec 2026 (#21): A 1971 pulses/L, B 1896 pulses/L, 0.40 L/min.
BED_A = BedHydraulics(area_m2=0.17, pulses_per_liter=1971, flow_l_per_min=0.40)
BED_B = BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=0.41)


def budget(**changes):
    values = dict(bed="B", total_mm=42.0, start=START, end=END)
    values.update(changes)
    return WaterBudget(**values)


def delivered(hours_after_start, mm, *, bed="B", backup=False, synthetic=False):
    return Delivery(
        at=START + timedelta(hours=hours_after_start), bed=bed, mm=mm,
        backup=backup, is_synthetic=synthetic,
    )


def test_deliveries_of_another_bed_are_rejected():
    water = budget(bed="B")
    with pytest.raises(ValueError, match="bed"):
        water.used_mm(START + timedelta(days=1), [delivered(1, 1.0, bed="A")])
    with pytest.raises(ValueError, match="bed"):
        water.allows(0.5, START + timedelta(days=1), [delivered(1, 1.0, bed="A")])


def test_parts_never_exceed_the_mcu_runtime_limit():
    assert MCU_MAX_RUN_S == 60  # plan §4.4 rule 2, README §8
    assert BED_A.max_part_mm(MCU_MAX_RUN_S) == pytest.approx(0.40 / 0.17)
    with pytest.raises(ValueError, match="60"):
        BED_A.max_part_mm(61)


def test_millimetres_litres_and_pulses():
    assert BED_A.mm_to_ml(1.0) == pytest.approx(170.0)
    # Süleyman's numbers on #21: 1 mm ≈ 335 pulses (A), ≈ 322 pulses (B).
    assert BED_A.mm_to_pulses(1.0) == 335
    assert BED_B.mm_to_pulses(1.0) == 322
    assert BED_A.pulses_to_mm(335) == pytest.approx(1.0, abs=0.001)
    assert BED_B.pulses_to_mm(0) == 0.0


def test_a_requested_dose_is_at_least_one_pulse():
    assert BED_A.mm_to_pulses(0.0001) == 1


def test_largest_part_fits_fifty_seconds_of_measured_flow():
    # #11: parts of about 50 s; Süleyman: ≈ 335 mL ≈ 2.0 mm at 0.40 L/min.
    assert BED_A.max_part_mm(50) == pytest.approx(0.40 * 50 / 60 / 0.17)
    assert BED_A.max_part_mm(50) == pytest.approx(1.96, abs=0.01)


@pytest.mark.parametrize(("flow", "dose", "fits"), [
    (0.408, 2.0, True),    # exactly 50 s; floats give 1.9999999999999998 mm (#78)
    (0.204, 1.0, True),
    (0.41, 2.0, True),
    (0.4079, 2.0, False),  # really too slow
    (0.40799999, 2.0, False),
    (0.2039, 1.0, False),
    (0.135, 1.0, False),   # bed B's flow on 20 Dec 2026
    (0.135, 2.0, False),
])
def test_dose_fits_a_part_at_the_exact_limit_but_not_below_it(flow, dose, fits):
    bed = BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=flow)
    assert bed.fits_part(dose, 50) is fits


@pytest.mark.parametrize("dose", [0, -1.0, float("nan"), float("inf"), True, "2"])
def test_fits_part_rejects_a_dose_that_is_not_a_positive_number(dose):
    with pytest.raises(ValueError, match="dose_mm"):
        BED_B.fits_part(dose, 50)


@pytest.mark.parametrize(("dose", "limit", "parts"), [
    (1.0, 1.96, [1.0]),
    (1.96, 1.96, [1.96]),
    (4.0, 1.96, [4 / 3] * 3),
    (5.0, 2.5, [2.5, 2.5]),
])
def test_split_dose_into_equal_parts_no_larger_than_the_limit(dose, limit, parts):
    result = split_dose(dose, max_part_mm=limit)
    assert result == pytest.approx(parts)
    assert sum(result) == pytest.approx(dose)
    assert all(part <= limit + 1e-9 for part in result)


@pytest.mark.parametrize(("dose", "limit"), [
    (0.0, 2.0), (-1.0, 2.0), (float("nan"), 2.0), (2.0, 0.0), (2.0, float("inf")), (True, 2.0),
])
def test_split_dose_rejects_nonsense(dose, limit):
    with pytest.raises(ValueError):
        split_dose(dose, max_part_mm=limit)


def test_full_budget_rate_matches_readme():
    # README §4.3: 42 mm over 20 days ≈ 2.1 mm/day.
    assert budget().rate_mm_per_day(START, []) == pytest.approx(2.1)


def test_used_remaining_and_rate_after_deliveries():
    water = budget()
    history = [delivered(10, 2.0), delivered(30, 1.0, backup=True)]
    now = START + timedelta(days=5)

    assert water.used_mm(now, history) == pytest.approx(3.0)
    assert water.remaining_mm(now, history) == pytest.approx(39.0)
    assert water.rate_mm_per_day(now, history) == pytest.approx(39.0 / 15)


def test_only_deliveries_up_to_now_and_in_the_season_count():
    water = budget()
    history = [
        delivered(-5, 3.0),              # before the A/B period (trial data)
        delivered(1, 1.0),
        delivered(200, 2.0),             # in the future of "now"
    ]
    assert water.used_mm(START + timedelta(days=2), history) == pytest.approx(1.0)


def test_window_rule_from_readme():
    water = budget()
    now = START + timedelta(days=4)
    rate = water.rate_mm_per_day(now, [])
    limit = 1.5 * 3 * rate  # README §7.5 condition 3

    assert water.allows(limit, now, []) is True
    assert water.allows(limit + 0.01, now, []) is False


def test_window_counts_only_the_last_72_hours_including_backup_water():
    water = budget()
    now = START + timedelta(days=6)
    old = delivered(6 * 24 - 73, 5.0)          # just outside 72 h
    two_days_ago = delivered(6 * 24 - 60, 1.0)  # inside 72 h, outside 48 h
    recent_backup = delivered(6 * 24 - 10, 3.0, backup=True)
    history = [old, two_days_ago, recent_backup]

    assert water.window_mm(now, history) == pytest.approx(4.0)
    limit = 1.5 * 3 * water.rate_mm_per_day(now, history)
    assert water.allows(limit - 4.0, now, history) is True
    assert water.allows(limit - 3.9, now, history) is False


def test_a_dose_cannot_exceed_the_remaining_budget():
    water = budget(total_mm=5.0)
    now = START + timedelta(days=19, hours=12)  # rate is large near the end
    history = [delivered(24, 4.0)]

    assert water.remaining_mm(now, history) == pytest.approx(1.0)
    assert water.allows(1.0, now, history) is True
    assert water.allows(1.01, now, history) is False


def test_nothing_is_allowed_outside_the_season():
    water = budget()
    assert water.allows(0.5, END, []) is False
    assert water.allows(0.5, END + timedelta(days=1), []) is False
    assert water.rate_mm_per_day(END, []) == 0.0


def test_before_the_season_the_rate_uses_the_full_period():
    assert budget().rate_mm_per_day(START - timedelta(days=3), []) == pytest.approx(2.1)


def test_overspent_budget_never_goes_negative():
    water = budget(total_mm=2.0)
    history = [delivered(1, 1.5, backup=True), delivered(2, 1.5, backup=True)]
    now = START + timedelta(days=1)

    assert water.used_mm(now, history) == pytest.approx(3.0)
    assert water.remaining_mm(now, history) == 0.0
    assert water.allows(0.1, now, history) is False


def test_real_and_synthetic_deliveries_are_never_mixed():
    water = budget()
    with pytest.raises(ValueError, match="synthetic"):
        water.used_mm(START + timedelta(days=1), [delivered(1, 1.0), delivered(2, 1.0, synthetic=True)])
    # A mock run alone is fine.
    mock = [delivered(1, 1.0, synthetic=True)]
    assert water.used_mm(START + timedelta(days=1), mock) == pytest.approx(1.0)


def test_critical_water_below_seventy_percent_of_need():
    # README §7.5: rate below 70 % of the expected need.
    assert is_critical(rate_mm_per_day=1.39, need_mm_per_day=2.0) is True
    assert is_critical(rate_mm_per_day=1.40, need_mm_per_day=2.0) is False
    with pytest.raises(ValueError):
        is_critical(rate_mm_per_day=1.0, need_mm_per_day=0.0)


@pytest.mark.parametrize("changes", [
    {"bed": "C"}, {"bed": "ENV"},
    {"total_mm": 0.0}, {"total_mm": -1.0}, {"total_mm": float("nan")},
    {"start": datetime(2026, 12, 17)}, {"end": START}, {"end": START - timedelta(days=1)},
])
def test_invalid_budgets_are_rejected(changes):
    with pytest.raises(ValueError):
        budget(**changes)


@pytest.mark.parametrize("changes", [
    {"area_m2": 0.0}, {"pulses_per_liter": 0}, {"pulses_per_liter": 1971.5},
    {"flow_l_per_min": float("nan")}, {"area_m2": True},
])
def test_invalid_hydraulics_are_rejected(changes):
    values = dict(area_m2=0.17, pulses_per_liter=1971, flow_l_per_min=0.40)
    values.update(changes)
    with pytest.raises(ValueError):
        BedHydraulics(**values)


@pytest.mark.parametrize("changes", [
    {"at": datetime(2026, 12, 18)}, {"bed": "C"}, {"mm": -0.1}, {"mm": float("inf")},
    {"backup": 1}, {"is_synthetic": None},
])
def test_invalid_deliveries_are_rejected(changes):
    values = dict(at=START, bed="A", mm=1.0, backup=False, is_synthetic=False)
    values.update(changes)
    with pytest.raises(ValueError):
        Delivery(**values)


def test_now_must_be_aware():
    with pytest.raises(ValueError, match="now"):
        budget().allows(1.0, datetime(2026, 12, 20), [])
