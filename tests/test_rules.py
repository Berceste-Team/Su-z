from datetime import datetime, timedelta, timezone

import pytest

from app.control.commands import CommandSender
from app.ingest.calibration import ProbeCalibration
from app.ingest.contract import SUIZ_IRRIGATE, SUIZ_READING, IrrigationResult, Reading
from app.ingest.mock_adapter import v1_to_measurement
from app.policy.budget import BedHydraulics, WaterBudget
from app.policy.rules import BedBConfig, BedBRule
from app.policy.timer import TURKEY, BedTimer, TimerSchedule
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.sqlite import SQLiteMeasurementStore


NOW = datetime(2026, 12, 22, 13, 0, tzinfo=TURKEY)  # outside timer slots
AT_0805 = datetime(2026, 12, 22, 8, 5, tzinfo=TURKEY)
HYDRAULICS_B = BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=0.41)
CALIBRATION = ProbeCalibration(dry_adc=2600, wet_adc=1100)
DRY, WET = 2300, 1500  # 20 % and ≈ 73 %
DOSE_PULSES = 645  # 2.0 mm × 0.17 m² × 1896 pulses/L
BACKUP_PULSES = 322  # 1.0 mm
BUDGET = WaterBudget(
    bed="B", total_mm=34.0,
    start=datetime(2026, 12, 21, tzinfo=TURKEY), end=datetime(2027, 1, 6, tzinfo=TURKEY),
)


def config(**changes):
    values = dict(
        threshold_pct=40.0,
        calibration={"soil_5cm": CALIBRATION, "soil_10cm": CALIBRATION},
        dose_mm=2.0,
        settle=timedelta(minutes=60),
        window=timedelta(minutes=10),
        backup_after=timedelta(hours=24),
        budget=BUDGET,
    )
    values.update(changes)
    return BedBConfig(**values)


class FakeBridge:
    def __init__(self):
        self.calls = []
        self.answers = []

    def call(self, *args):
        self.calls.append(args)
        return self.answers.pop(0) if self.answers else "OK"


class Setup:
    def __init__(self, path, rule_config=None):
        self.store = SQLiteMeasurementStore(path)
        self.store.initialize()
        self.events = SQLiteEventLog(path)
        self.events.initialize()
        self.commands = SQLiteCommandLog(path)
        self.commands.initialize()
        self.decisions = SQLiteDecisionLog(path)
        self.decisions.initialize()
        self.bridge = FakeBridge()
        self.clock = NOW
        sender = CommandSender(self.bridge, self.commands, is_synthetic=False,
                               clock=lambda: self.clock)
        backup = BedTimer(
            bed="B", schedule=TimerSchedule(), hydraulics=HYDRAULICS_B, sender=sender,
            decisions=self.decisions, policy="backup_dose", is_synthetic=False,
        )
        self.rule = BedBRule(
            config=rule_config or config(), hydraulics=HYDRAULICS_B, store=self.store,
            events=self.events, commands=self.commands, decisions=self.decisions,
            sender=sender, backup=backup, is_synthetic=False,
        )
        self.seq = 0

    def reading(self, at, adc5, adc10, *, st5=0, st10=0, pump_on=0, is_synthetic=False):
        self.seq += 1
        sample = Reading(1, "B", self.seq, self.seq * 60_000, adc5, adc10, st5, st10, 0, 1, pump_on)
        if st5:
            sample = sample._replace(soil5_adc=4095)
        if st10:
            sample = sample._replace(soil10_adc=4095)
        self.store.save(v1_to_measurement(
            {"name": SUIZ_READING, "args": sample, "timestamp": at.isoformat(),
             "is_synthetic": is_synthetic},
            source="test",
        ))

    def readings(self, end, adc5, adc10, *, span=timedelta(minutes=10),
                 step=timedelta(minutes=1), **flags):
        at = end - span
        while at <= end:
            self.reading(at, adc5, adc10, **flags)
            at += step

    def tick(self, now=NOW):
        self.clock = now
        return self.rule.tick(now)

    def last(self):
        return self.decisions.read(bed="B")[-1]


@pytest.fixture
def setup(tmp_path):
    return Setup(tmp_path / "suiz.sqlite")


def test_dry_soil_asks_for_one_dose_part_and_records_why(setup):
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "B", DOSE_PULSES, 60)]
    stored = setup.last()
    assert stored.req_ids == (1,)
    decision = stored.decision
    assert (decision.policy, decision.action, decision.state) == ("rules", "irrigate", "sulama")
    assert decision.dose_mm == 2.0
    assert decision.inputs["moisture_pct"] == pytest.approx(20.0)
    assert decision.inputs["threshold_pct"] == 40.0
    assert decision.inputs["probes"] == "soil_5cm,soil_10cm"
    assert "accepted" in decision.reason


def test_wet_soil_waits(setup):
    setup.readings(NOW, WET, WET)
    setup.tick()
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert (decision.policy, decision.action, decision.state) == ("rules", "wait", "normal")
    assert decision.inputs["moisture_pct"] == pytest.approx(73.33, abs=0.01)
    assert "above the threshold" in decision.reason


def test_the_mean_of_both_probes_decides(setup):
    setup.readings(NOW, DRY, WET)  # 20 % and 73 % → 46.7 %
    setup.tick()
    assert setup.bridge.calls == []
    assert setup.last().decision.inputs["moisture_pct"] == pytest.approx(46.67, abs=0.01)


def test_a_reading_at_the_threshold_irrigates(setup):
    setup.readings(NOW, 2000, 2000)  # exactly 40 %
    setup.tick()
    assert len(setup.bridge.calls) == 1


@pytest.mark.parametrize("old, new, calls", [(DRY, WET, 0), (WET, DRY, 1)])
def test_only_the_last_window_counts(setup, old, new, calls):
    setup.readings(NOW - timedelta(minutes=11), old, old, span=timedelta(minutes=30))
    setup.readings(NOW, new, new, span=timedelta(minutes=9))
    setup.tick()
    assert len(setup.bridge.calls) == calls


def test_readings_after_now_are_not_used(setup):
    setup.readings(NOW, DRY, DRY)
    setup.readings(NOW + timedelta(minutes=9), WET, WET, span=timedelta(minutes=8))
    setup.tick()
    assert len(setup.bridge.calls) == 1


def test_one_suspect_probe_leaves_the_decision_to_the_healthy_one(setup):
    setup.readings(NOW, DRY, DRY, st5=1)
    setup.tick()
    assert len(setup.bridge.calls) == 1
    decision = setup.last().decision
    assert decision.inputs["probes"] == "soil_10cm"
    assert decision.inputs["soil_5cm_pct"] is None
    assert "soil_5cm suspect" in decision.reason


def test_one_suspect_probe_and_a_wet_healthy_one_wait(setup):
    setup.readings(NOW, DRY, WET, st5=1)
    setup.tick()
    assert setup.bridge.calls == []


@pytest.mark.parametrize("flags", [dict(st5=1, st10=1), dict(pump_on=1)])
def test_no_healthy_probe_is_safe_standby_without_water(setup, flags):
    setup.readings(NOW, DRY, DRY, **flags)
    setup.tick()
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert (decision.action, decision.state) == ("wait", "guvenli_bekleme")
    assert "no irrigation" in decision.reason


def test_stale_readings_count_as_suspect(setup):
    setup.readings(NOW - timedelta(minutes=30), DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []
    assert setup.last().decision.state == "guvenli_bekleme"


def test_synthetic_readings_never_drive_a_real_decision(setup):
    setup.readings(NOW, DRY, DRY, is_synthetic=True)
    setup.tick()
    assert setup.bridge.calls == []
    assert setup.last().decision.state == "guvenli_bekleme"


def test_both_probes_suspect_for_24_hours_give_the_backup_dose_at_a_timer_slot(setup):
    setup.readings(AT_0805, DRY, DRY, st5=1, st10=1, span=timedelta(hours=24, minutes=10), step=timedelta(minutes=10))
    setup.tick(AT_0805)
    assert setup.bridge.calls == [(SUIZ_IRRIGATE, 1, 1, "B", BACKUP_PULSES, 38)]
    decision = setup.last().decision
    assert (decision.policy, decision.action) == ("backup_dose", "irrigate")


def test_backup_dose_waits_for_a_slot(setup):
    setup.readings(NOW, DRY, DRY, st5=1, st10=1, span=timedelta(hours=25), step=timedelta(minutes=10))
    setup.tick(NOW)
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert (decision.policy, decision.state) == ("rules", "guvenli_bekleme")
    assert "backup dose" in decision.reason


def test_no_backup_dose_before_24_hours_of_suspect_readings(setup):
    setup.readings(AT_0805, DRY, DRY, st5=1, st10=1, span=timedelta(hours=23, minutes=50), step=timedelta(minutes=10))
    setup.tick(AT_0805)
    assert setup.bridge.calls == []


def test_one_healthy_reading_in_the_last_24_hours_prevents_the_backup_dose(setup):
    setup.readings(AT_0805, DRY, DRY, st5=1, st10=1, span=timedelta(hours=25), step=timedelta(minutes=10))
    setup.reading(AT_0805 - timedelta(hours=23, seconds=30), DRY, DRY, st5=1)
    setup.tick(AT_0805)
    assert setup.bridge.calls == []


def test_a_recent_request_waits_for_the_soil_to_respond(setup):
    setup.readings(NOW + timedelta(minutes=1), DRY, DRY, span=timedelta(minutes=80))
    setup.tick(NOW - timedelta(minutes=59))
    assert len(setup.bridge.calls) == 1
    setup.tick(NOW)
    assert len(setup.bridge.calls) == 1
    assert setup.last().decision.state == "izleme"
    setup.tick(NOW + timedelta(minutes=1))
    assert len(setup.bridge.calls) == 2


def test_a_rejected_request_does_not_delay_the_next_one(setup):
    setup.bridge.answers = ["MIN_INTERVAL"]
    setup.readings(NOW + timedelta(minutes=10), DRY, DRY, span=timedelta(minutes=20))
    setup.tick(NOW)
    setup.tick(NOW + timedelta(minutes=10))
    assert len(setup.bridge.calls) == 2


def test_requests_for_bed_a_do_not_delay_bed_b(setup):
    setup.commands.reserve(kind="irrigate", bed="A", target_pulses=335, max_run_s=39,
                           sent_at=NOW - timedelta(minutes=5), is_synthetic=False)
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 1


def test_the_72_hour_window_limits_water(setup):
    # 9 mm in the last 72 h; the limit before the period is 1.5 × 3 × 34/16 ≈ 9.56 mm.
    for req_id, hours in ((101, 10), (102, 30), (103, 50)):
        pulses = round(3.0 * 0.17 * 1896)
        setup.events.save_result(
            IrrigationResult(1, req_id, "B", "done", "OK", 50_000, pulses),
            received_at=NOW - timedelta(hours=hours), is_synthetic=False,
        )
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []
    decision = setup.last().decision
    # A full window is not Kritik Su (README §7.5): the budget itself is far from spent.
    assert (decision.action, decision.state) == ("wait", None)
    assert decision.inputs["window_mm"] == pytest.approx(9.0, abs=0.01)
    assert "72-hour window" in decision.reason


def test_a_spent_budget_is_kritik_su(setup):
    later = datetime(2026, 12, 30, 13, 0, tzinfo=TURKEY)
    pulses = round(33.0 * 0.17 * 1896)  # 33 of 34 mm used on 25 Dec, outside the window
    setup.events.save_result(
        IrrigationResult(1, 101, "B", "done", "OK", 50_000, pulses),
        received_at=datetime(2026, 12, 25, 13, 0, tzinfo=TURKEY), is_synthetic=False,
    )
    setup.readings(later, DRY, DRY)
    setup.tick(later)
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert (decision.action, decision.state) == ("wait", "kritik_su")
    assert "remaining budget" in decision.reason


def test_bed_a_water_does_not_count_for_bed_b(setup):
    setup.events.save_result(
        IrrigationResult(1, 101, "A", "done", "OK", 50_000, 3000),
        received_at=NOW - timedelta(hours=1), is_synthetic=False,
    )
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 1


def test_busy_keeps_the_decision_open_for_the_next_tick(setup):
    setup.bridge.answers = ["BUSY"]
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.decisions.read(bed="B") == []
    setup.tick(NOW + timedelta(minutes=1))
    assert len(setup.bridge.calls) == 2
    assert setup.last().decision.action == "irrigate"


def test_a_rejection_is_recorded_and_not_resent(setup):
    setup.bridge.answers = ["TANK_LOW"]
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    stored = setup.last()
    assert stored.req_ids == (1,)
    assert "rejected by the MCU: TANK_LOW" in stored.decision.reason


def test_without_a_threshold_the_rule_never_waters(tmp_path):
    setup = Setup(tmp_path / "suiz.sqlite", config(threshold_pct=None, calibration=None))
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert decision.action == "wait"
    assert "E1" in decision.reason


@pytest.mark.parametrize("changes", [
    dict(dose_mm=2.5),  # does not fit one 50 s part at 0.41 L/min
    dict(dose_mm=0),
    dict(threshold_pct=40.0, calibration=None),
    dict(threshold_pct=None),
    dict(threshold_pct=101.0),
    dict(threshold_pct=-1.0),
    dict(calibration={"soil_5cm": CALIBRATION}),
    dict(settle=timedelta(0)),
    dict(window=timedelta(0)),
    dict(backup_after=timedelta(0)),
    dict(budget=WaterBudget(bed="A", total_mm=34.0, start=BUDGET.start, end=BUDGET.end)),
])
def test_invalid_configuration_is_rejected(tmp_path, changes):
    with pytest.raises(ValueError):
        Setup(tmp_path / "suiz.sqlite", config(**changes))


def test_backup_timer_must_be_bed_b_backup_dose(tmp_path):
    setup = Setup(tmp_path / "suiz.sqlite")
    sender = CommandSender(setup.bridge, setup.commands, is_synthetic=False)
    for bed, policy in (("A", "backup_dose"), ("B", "timer")):
        backup = BedTimer(bed=bed, schedule=TimerSchedule(), hydraulics=HYDRAULICS_B,
                          sender=sender, decisions=setup.decisions, policy=policy,
                          is_synthetic=False)
        with pytest.raises(ValueError):
            BedBRule(config=config(), hydraulics=HYDRAULICS_B, store=setup.store,
                     events=setup.events, commands=setup.commands, decisions=setup.decisions,
                     sender=sender, backup=backup, is_synthetic=False)
