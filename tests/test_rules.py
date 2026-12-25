from datetime import datetime, timedelta, timezone
import sqlite3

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
from app.storage.manual_watering import SQLiteManualWateringLog
from app.storage.mode import SQLiteModeLog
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
    def __init__(self, path, rule_config=None, *, advisory=False, hydraulics=HYDRAULICS_B):
        self.store = SQLiteMeasurementStore(path)
        self.store.initialize()
        self.events = SQLiteEventLog(path)
        self.events.initialize()
        self.commands = SQLiteCommandLog(path)
        self.commands.initialize()
        self.decisions = SQLiteDecisionLog(path)
        self.decisions.initialize()
        self.modes = SQLiteModeLog(path)
        self.modes.initialize()
        self.manual = SQLiteManualWateringLog(path)
        self.bridge = FakeBridge()
        self.clock = NOW
        sender = None if advisory else CommandSender(
            self.bridge, self.commands, is_synthetic=False, clock=lambda: self.clock)
        self.backup = BedTimer(
            bed="B", schedule=TimerSchedule(), hydraulics=hydraulics, sender=sender,
            decisions=self.decisions, events=self.events, modes=self.modes,
            policy="backup_dose", is_synthetic=False, advisory=advisory,
        )
        self.rule = BedBRule(
            config=rule_config or config(), hydraulics=hydraulics, store=self.store,
            events=self.events, commands=self.commands, decisions=self.decisions,
            modes=self.modes, sender=sender, backup=self.backup, is_synthetic=False,
            manual=self.manual, advisory=advisory,
        )
        self.seq = 0

    def pour(self, at, ml, bed="B"):
        """A measured pour recorded with app.record_watering (B2, #103)."""
        self.manual.record(bed, ml, at=at)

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
    assert "asked from the MCU" in decision.reason
    command, = setup.commands.read()
    assert command.answer == "OK"


def test_a_lock_the_mcu_forgot_in_a_restart_still_holds_the_rule(setup, caplog):  # #76
    for hours in (6, 3):
        setup.clock = NOW - timedelta(hours=hours)
        setup.readings(setup.clock, DRY, DRY)
        req_id = setup.tick(setup.clock).req_id
        setup.events.save_result(
            IrrigationResult(1, req_id, "B", "aborted", "NO_FLOW", 3000, 0),
            received_at=setup.clock + timedelta(seconds=3), is_synthetic=False)
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 2  # the fake MCU would have said OK
    decision = setup.last().decision
    assert decision.action == "wait" and "locked" in decision.reason
    assert "Bed B dose held back" in caplog.text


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


def test_no_healthy_probe_is_safe_standby_without_water(setup):
    setup.readings(NOW, DRY, DRY, st5=1, st10=1)
    setup.tick()
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert (decision.action, decision.state) == ("wait", "guvenli_bekleme")
    assert "no irrigation" in decision.reason


# --- measurement-only mode (#81) ---

def test_measurement_only_mode_stops_the_rule_until_normal_mode(setup):
    setup.modes.set_measurement_only(True, at=NOW - timedelta(minutes=5))
    setup.readings(NOW, DRY, DRY)
    assert setup.tick() is None
    assert setup.bridge.calls == []
    assert setup.commands.read() == []
    decision = setup.last().decision
    assert (decision.policy, decision.action, decision.state) == ("rules", "wait", None)
    assert "measurement-only mode" in decision.reason

    later = NOW + timedelta(minutes=10)
    setup.modes.set_measurement_only(False, at=later)
    setup.readings(later, DRY, DRY, span=timedelta(minutes=9))
    setup.tick(later)  # a new decision from fresh readings
    assert [call[3:5] for call in setup.bridge.calls] == [("B", DOSE_PULSES)]


def test_a_mode_set_while_the_request_is_prepared_stops_the_rule(setup, monkeypatch):
    link = setup.decisions.attach_command

    def link_and_switch(decision_id, req_id):
        link(decision_id, req_id)
        setup.modes.set_measurement_only(True, at=NOW)

    monkeypatch.setattr(setup.decisions, "attach_command", link_and_switch)
    setup.readings(NOW, DRY, DRY)
    assert setup.tick() is None
    assert setup.bridge.calls == []
    command, = setup.commands.read()
    assert command.error.startswith("not sent") and "measurement-only" in command.error
    assert setup.last().decision.action == "wait"
    assert "measurement-only mode" in setup.last().decision.reason

    monkeypatch.undo()
    later = NOW + timedelta(minutes=10)
    setup.modes.set_measurement_only(False, at=later)
    setup.readings(later, DRY, DRY, span=timedelta(minutes=9))
    setup.tick(later)  # the unsent request counts neither as water nor for settle
    assert len(setup.bridge.calls) == 1
    assert setup.last().decision.inputs["window_mm"] == 0.0


def test_a_short_maintenance_while_the_request_is_prepared_stops_the_rule(setup, monkeypatch):
    link = setup.decisions.attach_command

    def link_and_switch_twice(decision_id, req_id):
        link(decision_id, req_id)
        setup.modes.set_measurement_only(True, at=NOW + timedelta(seconds=1))
        setup.modes.set_measurement_only(False, at=NOW + timedelta(seconds=2))

    monkeypatch.setattr(setup.decisions, "attach_command", link_and_switch_twice)
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    monkeypatch.undo()
    assert setup.bridge.calls == []
    assert setup.last().decision.action == "wait"

    later = NOW + timedelta(minutes=10)
    setup.readings(later, DRY, DRY, span=timedelta(minutes=9))
    setup.tick(later)  # decided again from fresh readings
    assert len(setup.bridge.calls) == 1


def test_measurement_only_mode_stops_the_backup_dose_and_never_makes_it_up(setup):
    setup.modes.set_measurement_only(True, at=AT_0805 - timedelta(hours=1))
    setup.readings(AT_0805 + timedelta(minutes=30), DRY, DRY, st5=1, st10=1,
                   span=timedelta(hours=25), step=timedelta(minutes=10))
    setup.tick(AT_0805)
    setup.modes.set_measurement_only(False, at=AT_0805 + timedelta(minutes=5))
    setup.tick(AT_0805 + timedelta(minutes=10))
    assert setup.bridge.calls == []

    evening = AT_0805.replace(hour=18)
    setup.readings(evening, DRY, DRY, st5=1, st10=1, span=timedelta(hours=9),
                   step=timedelta(minutes=10))
    setup.tick(evening)
    assert [call[3:5] for call in setup.bridge.calls] == [("B", BACKUP_PULSES)]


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


# --- the backup dose keeps to the budget too (team decision, 20 Dec 2026, #34) ---

def suspect_for_a_day(setup, end):
    setup.readings(end, DRY, DRY, st5=1, st10=1, span=timedelta(hours=25),
                   step=timedelta(minutes=10))


def given_water(setup, *mm_and_time):
    for req_id, (mm, at) in enumerate(mm_and_time, start=201):
        setup.events.save_result(
            IrrigationResult(1, req_id, "B", "done", "OK", 50_000, round(mm * 0.17 * 1896)),
            received_at=at, is_synthetic=False)


def backup_decisions(setup):
    return [d.decision for d in setup.decisions.read(bed="B") if d.decision.policy == "backup_dose"]


@pytest.mark.parametrize("given_mm, sent", [(9.4, True), (9.5, False)])
def test_the_backup_dose_keeps_to_the_72_hour_window(setup, given_mm, sent):
    # Water from before the period leaves the total budget whole, so the limit on
    # 22 Dec 08:05 is 4.5 × 34 mm / 14.66 days ≈ 10.4 mm; the backup dose is 1 mm.
    before_period = datetime(2026, 12, 20, 23, 0, tzinfo=TURKEY)
    given_water(setup, (given_mm, before_period))
    suspect_for_a_day(setup, AT_0805)
    setup.tick(AT_0805)
    assert bool(setup.bridge.calls) is sent
    decision, = backup_decisions(setup)
    assert decision.action == ("irrigate" if sent else "wait")
    if not sent:
        assert "72-hour window" in decision.reason
        assert "not made up later" in decision.reason


def test_the_backup_dose_keeps_to_the_total_budget_and_warns(setup, caplog):
    late = datetime(2027, 1, 5, 8, 5, tzinfo=TURKEY)
    given_water(setup, (33.5, datetime(2026, 12, 26, 13, 0, tzinfo=TURKEY)))
    suspect_for_a_day(setup, late)
    setup.tick(late)
    assert setup.bridge.calls == []
    assert setup.commands.read() == []
    decision, = backup_decisions(setup)
    assert "remaining budget of 0.50 mm" in decision.reason
    assert "remaining budget of 0.50 mm" in caplog.text
    assert setup.last().decision.state == "guvenli_bekleme"
    assert "held back" in setup.last().decision.reason


def test_an_unanswered_backup_dose_counts_in_the_next_ones_window(setup):
    given_water(setup, (8.7, datetime(2026, 12, 20, 23, 0, tzinfo=TURKEY)))
    setup.commands.reserve(kind="irrigate", bed="B", target_pulses=BACKUP_PULSES, max_run_s=38,
                           sent_at=AT_0805 - timedelta(hours=14), is_synthetic=False)
    suspect_for_a_day(setup, AT_0805)
    setup.tick(AT_0805)
    assert setup.bridge.calls == []  # 8.7 + 1 reserved + 1 > 10.4 mm at most


def test_a_held_back_backup_slot_is_closed_once_and_the_next_slot_is_checked_again(setup):
    given_water(setup, (9.8, AT_0805 - timedelta(hours=71, minutes=55)))  # leaves at 08:10
    evening = AT_0805.replace(hour=18)
    setup.readings(evening, DRY, DRY, st5=1, st10=1, span=timedelta(hours=35),
                   step=timedelta(minutes=10))
    for minutes in (0, 10, 130):
        setup.tick(AT_0805 + timedelta(minutes=minutes))
    assert setup.bridge.calls == []
    assert len(backup_decisions(setup)) == 1
    setup.tick(evening)
    assert [call[3:5] for call in setup.bridge.calls] == [("B", BACKUP_PULSES)]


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
    setup.tick(NOW + timedelta(minutes=1))
    assert len(setup.bridge.calls) == 2
    stored, = setup.decisions.read(bed="B")  # the retry joins the same decision
    assert stored.decision.action == "irrigate"
    assert stored.req_ids == (1, 2)


def test_a_rejection_is_recorded_and_not_resent(setup):
    setup.bridge.answers = ["TANK_LOW"]
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    stored = setup.last()
    assert stored.req_ids == (1,)
    command, = setup.commands.read()
    assert command.answer == "TANK_LOW"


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


@pytest.mark.parametrize("flow, dose, fits", [
    (0.408, 2.0, True), (0.204, 1.0, True), (0.4079, 2.0, False),
    (0.135, 1.0, False), (0.135, 2.0, False),
])
def test_the_rule_dose_must_fit_fifty_seconds_of_flow(tmp_path, flow, dose, fits):
    setup = Setup(tmp_path / "suiz.sqlite")
    sender = CommandSender(setup.bridge, setup.commands, is_synthetic=False)
    backup = BedTimer(bed="B", schedule=TimerSchedule(), hydraulics=HYDRAULICS_B, sender=sender,
                      decisions=setup.decisions, events=setup.events,
                      modes=setup.modes, policy="backup_dose",
                      is_synthetic=False)
    values = dict(
        config=config(dose_mm=dose),
        hydraulics=BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=flow),
        store=setup.store, events=setup.events, commands=setup.commands,
        decisions=setup.decisions, modes=setup.modes, sender=sender, backup=backup,
        is_synthetic=False,
    )
    if fits:
        BedBRule(**values)
    else:
        with pytest.raises(ValueError, match="fit one dose part"):
            BedBRule(**values)


def test_backup_timer_must_be_bed_b_backup_dose(tmp_path):
    setup = Setup(tmp_path / "suiz.sqlite")
    sender = CommandSender(setup.bridge, setup.commands, is_synthetic=False)
    for bed, policy in (("A", "backup_dose"), ("B", "timer")):
        backup = BedTimer(bed=bed, schedule=TimerSchedule(), hydraulics=HYDRAULICS_B,
                          sender=sender, decisions=setup.decisions, events=setup.events,
                      modes=setup.modes, policy=policy,
                          is_synthetic=False)
        with pytest.raises(ValueError):
            BedBRule(config=config(), hydraulics=HYDRAULICS_B, store=setup.store,
                     events=setup.events, commands=setup.commands, decisions=setup.decisions,
                     modes=setup.modes, sender=sender, backup=backup, is_synthetic=False)



# --- Hilal's review of #69 ---------------------------------------------------

# 1. Without E1 there is no automatic water at all, the backup dose included.

def test_without_e1_no_backup_dose_either(tmp_path):
    setup = Setup(tmp_path / "suiz.sqlite", config(threshold_pct=None, calibration=None))
    setup.readings(AT_0805, DRY, DRY, st5=1, st10=1, span=timedelta(hours=25),
                   step=timedelta(minutes=10))
    setup.tick(AT_0805)
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert (decision.policy, decision.action) == ("rules", "wait")
    assert "E1" in decision.reason


# 2. A probe counts by its latest pump-off reading; only its healthy samples are averaged.

def test_both_probes_failing_now_is_standby_despite_healthy_samples_before(setup):
    setup.readings(NOW - timedelta(minutes=1), DRY, DRY, span=timedelta(minutes=8))
    setup.reading(NOW, DRY, DRY, st5=1, st10=1)
    setup.tick()
    assert setup.bridge.calls == []
    assert setup.last().decision.state == "guvenli_bekleme"


def test_a_probe_that_just_failed_is_left_out_of_the_mean(setup):
    setup.readings(NOW - timedelta(minutes=1), WET, DRY, span=timedelta(minutes=8))
    setup.reading(NOW, WET, DRY, st5=1)  # 5 cm fails now; with it the mean would be 46.7 %
    setup.tick()
    assert len(setup.bridge.calls) == 1
    decision = setup.last().decision
    assert decision.inputs["probes"] == "soil_10cm"
    assert decision.inputs["soil_5cm_pct"] is None


def test_a_recovered_probe_counts_with_its_healthy_samples_only(setup):
    setup.readings(NOW - timedelta(minutes=5), WET, DRY, st5=1, span=timedelta(minutes=4))
    setup.readings(NOW, DRY, DRY, span=timedelta(minutes=4))
    setup.tick()
    assert len(setup.bridge.calls) == 1
    decision = setup.last().decision
    assert decision.inputs["probes"] == "soil_5cm,soil_10cm"
    assert decision.inputs["soil_5cm_pct"] == pytest.approx(20.0)


def test_a_pump_on_reading_does_not_hide_the_latest_health(setup):
    setup.readings(NOW - timedelta(minutes=1), DRY, DRY, span=timedelta(minutes=8))
    setup.reading(NOW, WET, WET, st5=1, st10=1, pump_on=1)  # skipped: pump on
    setup.tick()
    assert len(setup.bridge.calls) == 1


# 3. Water asked but without a result is reserved in the budget until its result arrives.

def given_results(setup, *mm_and_hours):
    for req_id, (mm, hours) in enumerate(mm_and_hours, start=101):
        setup.events.save_result(
            IrrigationResult(1, req_id, "B", "done", "OK", 50_000, round(mm * 0.17 * 1896)),
            received_at=NOW - timedelta(hours=hours), is_synthetic=False,
        )


def given_command(setup, *, answer="OK", error=None, hours=2, pulses=DOSE_PULSES):
    req_id = setup.commands.reserve(kind="irrigate", bed="B", target_pulses=pulses, max_run_s=60,
                                    sent_at=NOW - timedelta(hours=hours), is_synthetic=False)
    setup.commands.record_result(req_id, answer=answer, error=error)
    return req_id


def test_an_accepted_request_without_a_result_is_reserved_in_the_window(setup):
    given_results(setup, (3.0, 10), (3.0, 30))  # 6 mm given
    given_command(setup)  # 2 mm accepted 2 h ago, no result yet
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []  # 6 + 2 reserved + 2 > 9.56 mm
    decision = setup.last().decision
    assert decision.inputs["window_mm"] == pytest.approx(8.0, abs=0.01)
    assert "72-hour window" in decision.reason


def test_an_unconfirmed_request_is_reserved_too(setup):
    given_results(setup, (3.0, 10), (3.0, 30))
    given_command(setup, answer=None, error="bridge call failed: TimeoutError: no answer")
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []


def test_a_late_result_replaces_the_reservation_and_is_counted_once(setup):
    given_results(setup, (3.0, 10), (3.0, 30))
    req_id = given_command(setup)
    setup.events.save_result(  # the late result: the pump ran but no water flowed
        IrrigationResult(1, req_id, "B", "aborted", "NO_FLOW", 3_000, 0),
        received_at=NOW - timedelta(hours=1), is_synthetic=False,
    )
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 1  # 6 + 0 + 2 ≤ 9.56 mm
    assert setup.last().decision.inputs["window_mm"] == pytest.approx(6.0, abs=0.01)


@pytest.mark.parametrize("answer, error", [
    ("TANK_LOW", None),
    ("BUSY", None),
    (None, "not sent: OperationalError: database is locked"),
])
def test_requests_that_did_not_water_are_not_reserved(setup, answer, error):
    given_results(setup, (3.0, 10), (3.0, 30))
    given_command(setup, answer=answer, error=error, hours=0.5)
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 1  # no settle wait and nothing reserved
    assert setup.last().decision.inputs["window_mm"] == pytest.approx(6.0, abs=0.01)


def test_reserved_water_counts_against_the_total_budget(setup):
    later = datetime(2026, 12, 30, 13, 0, tzinfo=TURKEY)
    setup.events.save_result(
        IrrigationResult(1, 101, "B", "done", "OK", 50_000, round(31.0 * 0.17 * 1896)),
        received_at=datetime(2026, 12, 25, 13, 0, tzinfo=TURKEY), is_synthetic=False,
    )
    setup.commands.reserve(kind="irrigate", bed="B", target_pulses=DOSE_PULSES, max_run_s=60,
                           sent_at=datetime(2026, 12, 25, 18, 0, tzinfo=TURKEY),
                           is_synthetic=False)  # answer never stored
    setup.readings(later, DRY, DRY)
    setup.tick(later)
    assert setup.bridge.calls == []  # 31 + 2 reserved leaves 1 mm < 2 mm
    assert setup.last().decision.state == "kritik_su"


def test_a_result_received_after_now_does_not_cancel_the_reservation_yet(setup):
    given_results(setup, (3.0, 10), (3.0, 30))
    req_id = given_command(setup)
    setup.events.save_result(
        IrrigationResult(1, req_id, "B", "aborted", "NO_FLOW", 3_000, 0),
        received_at=NOW + timedelta(minutes=5), is_synthetic=False,
    )
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []
    assert setup.last().decision.inputs["window_mm"] == pytest.approx(8.0, abs=0.01)



# --- decision first, as in the timer (#60): the trail survives storage errors ---

class FailOnce:
    def __init__(self, monkeypatch, target, name):
        original = getattr(target, name)
        self.calls = 0

        def failing(*args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise sqlite3.OperationalError("database is locked")
            return original(*args, **kwargs)

        monkeypatch.setattr(target, name, failing)


def test_the_decision_is_linked_before_the_bridge_is_called(setup):
    seen = []
    original = setup.bridge.call

    def watching(*args):
        seen.append(setup.decisions.decision_for(args[2]))
        return original(*args)

    setup.bridge.call = watching
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert seen[0] is not None and seen[0].decision.policy == "rules"


def test_a_decision_that_could_not_be_stored_sends_nothing(setup, monkeypatch):
    setup.readings(NOW + timedelta(minutes=1), DRY, DRY, span=timedelta(minutes=11))
    FailOnce(monkeypatch, setup.decisions, "record")
    with pytest.raises(sqlite3.OperationalError):
        setup.tick()
    assert setup.bridge.calls == []
    setup.tick(NOW + timedelta(minutes=1))
    assert len(setup.bridge.calls) == 1
    stored, = setup.decisions.read(bed="B")
    assert stored.req_ids == (setup.bridge.calls[0][2],)


def test_a_failed_link_sends_nothing_and_the_next_tick_reuses_the_decision(setup, monkeypatch):
    setup.readings(NOW + timedelta(minutes=1), DRY, DRY, span=timedelta(minutes=11))
    FailOnce(monkeypatch, setup.decisions, "attach_command")
    with pytest.raises(sqlite3.OperationalError):
        setup.tick()
    assert setup.bridge.calls == []
    setup.tick(NOW + timedelta(minutes=1))
    assert len(setup.bridge.calls) == 1
    stored, = setup.decisions.read(bed="B")
    assert stored.req_ids == (setup.bridge.calls[0][2],)


def test_an_accepted_request_whose_answer_was_not_stored_is_not_resent(setup, monkeypatch):
    setup.readings(NOW + timedelta(minutes=30), DRY, DRY, span=timedelta(minutes=40))
    FailOnce(monkeypatch, setup.commands, "record_result")
    with pytest.raises(sqlite3.OperationalError):
        setup.tick()
    assert len(setup.bridge.calls) == 1
    setup.tick(NOW + timedelta(minutes=30))
    assert len(setup.bridge.calls) == 1  # may have watered: settle and budget hold it
    assert setup.last().decision.state == "izleme"


def test_an_old_busy_decision_is_not_reused_after_other_decisions(setup):
    setup.bridge.answers = ["BUSY"]
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    setup.readings(NOW + timedelta(minutes=10), WET, WET, span=timedelta(minutes=9))
    setup.tick(NOW + timedelta(minutes=10))  # wet: a wait decision in between
    setup.readings(NOW + timedelta(minutes=20), DRY, DRY, span=timedelta(minutes=9))
    setup.tick(NOW + timedelta(minutes=20))
    irrigate = [d for d in setup.decisions.read(bed="B") if d.decision.action == "irrigate"]
    assert [d.req_ids for d in irrigate] == [(1,), (2,)]


def test_a_carried_out_decision_is_not_reused_even_without_decisions_in_between(setup):
    setup.readings(NOW + timedelta(minutes=61), DRY, DRY, span=timedelta(minutes=71))
    setup.tick()  # OK
    setup.tick(NOW + timedelta(minutes=61))  # Python was down in between: no other decision
    irrigate = [d for d in setup.decisions.read(bed="B") if d.decision.action == "irrigate"]
    assert [d.req_ids for d in irrigate] == [(1,), (2,)]


def test_the_rule_does_not_join_a_busy_backup_dose_decision(setup):
    setup.bridge.answers = ["BUSY"]
    setup.readings(AT_0805, DRY, DRY, st5=1, st10=1, span=timedelta(hours=25),
                   step=timedelta(minutes=10))
    setup.tick(AT_0805)  # backup dose answered BUSY
    setup.readings(AT_0805 + timedelta(minutes=10), DRY, DRY, span=timedelta(minutes=9))
    setup.tick(AT_0805 + timedelta(minutes=10))  # sensors healthy again: the rule decides
    stored = setup.decisions.read(bed="B")
    assert [(d.decision.policy, d.req_ids) for d in stored] == [
        ("backup_dose", (1,)), ("rules", (2,)),
    ]


# --- readings taken while either pump runs (#77) ---

def given_run(setup, bed, start, seconds=None, *, answer="OK", error=None, max_run_s=60):
    """One irrigate command and, if seconds is given, its result."""
    req_id = setup.commands.reserve(kind="irrigate", bed=bed, target_pulses=335,
                                    max_run_s=max_run_s, sent_at=start, is_synthetic=False)
    setup.commands.record_result(req_id, answer=answer, error=error)
    if seconds is not None:
        setup.events.save_result(
            IrrigationResult(1, req_id, bed, "done", "OK", seconds * 1000, 335),
            received_at=start + timedelta(seconds=seconds), is_synthetic=False)


def ago(minutes, seconds=0):
    return NOW - timedelta(minutes=minutes) + timedelta(seconds=seconds)


@pytest.mark.parametrize("bed", ["A", "B"])
def test_readings_during_either_pump_run_stay_out_of_the_mean(tmp_path, bed):
    setup = Setup(tmp_path / "suiz.sqlite", config(settle=timedelta(minutes=1)))
    given_run(setup, bed, ago(6), 50)
    for minutes, adc in ((8, WET), (2, WET), (1, WET)):
        setup.reading(ago(minutes), adc, adc)
    for seconds in (0, 20, 50):  # start, middle and end of the run; pump_on is bed B's own flag
        setup.reading(ago(6, seconds), DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []
    assert setup.last().decision.inputs["moisture_pct"] == pytest.approx(100 * 1100 / 1500)
    assert len(setup.store.read(bed_id="B")) == 6  # the raw records stay


def test_readings_just_before_and_after_a_run_count(setup):
    given_run(setup, "A", ago(6), 50)
    setup.reading(ago(6, -1), DRY, DRY)
    setup.reading(ago(6, 51), WET, WET)
    setup.tick()
    assert setup.last().decision.inputs["moisture_pct"] == pytest.approx((20 + 100 * 1100 / 1500) / 2)


def test_a_run_without_a_result_lasts_at_most_max_run_s(setup):
    given_run(setup, "A", ago(6), max_run_s=39)
    setup.reading(ago(6, 39), DRY, DRY)
    setup.reading(ago(6, 40), WET, WET)
    setup.tick()
    assert setup.last().decision.inputs["moisture_pct"] == pytest.approx(100 * 1100 / 1500)


def test_a_late_result_does_not_stretch_the_run(setup):
    given_run(setup, "A", ago(6), 300, max_run_s=39)  # the result arrived 5 minutes late
    setup.reading(ago(6, 39), DRY, DRY)
    setup.reading(ago(6, 40), WET, WET)
    setup.tick()
    assert setup.last().decision.inputs["moisture_pct"] == pytest.approx(100 * 1100 / 1500)


@pytest.mark.parametrize("outcome", [
    dict(answer="BUSY"), dict(answer="TANK_LOW"),
    dict(answer=None, error="not sent: database is locked"),
])
def test_a_request_that_started_no_pump_excludes_nothing(setup, outcome):
    given_run(setup, "A", ago(0, -20), **outcome)
    setup.reading(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 1


def test_a_faulty_looking_reading_during_a_run_does_not_make_the_probe_suspect(setup):
    setup.readings(ago(1), DRY, DRY, span=timedelta(minutes=8))
    given_run(setup, "A", ago(0, -20))
    setup.reading(NOW, DRY, DRY, st5=1, st10=1)
    setup.tick()
    assert len(setup.bridge.calls) == 1
    assert setup.last().decision.inputs["probes"] == "soil_5cm,soil_10cm"


@pytest.mark.parametrize("own_pump", [True, False])
def test_only_excluded_readings_mean_no_decision_not_a_sensor_fault(setup, own_pump):
    if not own_pump:
        given_run(setup, "A", ago(0, -20))
    setup.reading(NOW, DRY, DRY, pump_on=int(own_pump))
    setup.tick()
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert (decision.action, decision.state) == ("wait", None)
    assert "while a pump ran" in decision.reason

    later = NOW + timedelta(minutes=10)
    setup.reading(later, DRY, DRY)  # both pumps off again
    setup.tick(later)
    assert len(setup.bridge.calls) == 1


def test_a_healthy_reading_only_during_a_run_does_not_hold_back_the_backup_dose(setup):
    setup.readings(AT_0805, DRY, DRY, st5=1, st10=1, span=timedelta(hours=25),
                   step=timedelta(minutes=10))
    given_run(setup, "A", AT_0805 - timedelta(hours=14), 30)
    setup.reading(AT_0805 - timedelta(hours=14) + timedelta(seconds=10), DRY, DRY)
    setup.tick(AT_0805)
    assert [call[3:5] for call in setup.bridge.calls] == [("B", BACKUP_PULSES)]


def test_a_bed_a_run_is_not_bed_b_water(setup):
    given_run(setup, "A", ago(5), 30)
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 1  # no settle wait after bed A's run
    assert setup.last().decision.inputs["window_mm"] == 0.0


# --- measured manual pours (B2, #103): they are bed B's real water ------------------

def test_a_recorded_pour_counts_as_water_in_normal_mode_too(setup):
    """A forced manual watering is water the bed got: settle and the window see it."""
    setup.pour(NOW - timedelta(minutes=30), 340.0)  # 2 mm on 0.17 m²
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.bridge.calls == []
    decision = setup.last().decision
    assert decision.state == "izleme"
    assert decision.inputs["window_mm"] == pytest.approx(2.0)


def test_a_synthetic_run_never_counts_real_pours(setup):
    """AGENTS.md code rule 4: real pours stay out of a synthetic decision."""
    sender = CommandSender(setup.bridge, setup.commands, is_synthetic=True,
                           clock=lambda: NOW)
    backup = BedTimer(bed="B", schedule=TimerSchedule(), hydraulics=HYDRAULICS_B,
                      sender=sender, decisions=setup.decisions, events=setup.events,
                      modes=setup.modes, policy="backup_dose", is_synthetic=True)
    rule = BedBRule(config=config(), hydraulics=HYDRAULICS_B, store=setup.store,
                    events=setup.events, commands=setup.commands, decisions=setup.decisions,
                    modes=setup.modes, sender=sender, backup=backup, is_synthetic=True,
                    manual=setup.manual)
    setup.pour(NOW - timedelta(minutes=30), 340.0)
    setup.readings(NOW, DRY, DRY, is_synthetic=True)
    rule.tick(NOW)
    stored, = setup.decisions.read(bed="B", is_synthetic=True)
    assert (stored.decision.action, stored.decision.state) == ("irrigate", "sulama")
    assert stored.decision.inputs["window_mm"] == 0.0


def test_a_bed_a_pour_is_not_bed_b_water(setup):
    setup.pour(NOW - timedelta(minutes=30), 340.0, bed="A")
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert len(setup.bridge.calls) == 1
    assert setup.last().decision.inputs["window_mm"] == 0.0


# --- B2 advisory mode (#103): advise, pour by hand, record --------------------------

SLOW_B = BedHydraulics(area_m2=0.17, pulses_per_liter=1896, flow_l_per_min=0.135)


@pytest.fixture
def advisor(tmp_path):
    return Setup(tmp_path / "suiz.sqlite", advisory=True)


def rule_decisions(setup):
    return [item.decision for item in setup.decisions.read(bed="B")
            if item.decision.policy == "rules"]


def test_dry_soil_is_advised_and_nothing_is_sent(advisor):
    advisor.readings(NOW, DRY, DRY)
    assert advisor.tick() is None
    advice = advisor.last().decision
    assert (advice.policy, advice.action, advice.state) == ("rules", "advise", "sulama")
    assert advice.dose_mm == 2.0
    assert advice.inputs["ml"] == pytest.approx(340.0)
    assert advice.inputs["moisture_pct"] == pytest.approx(20.0)
    assert "pour" in advice.reason and "record" in advice.reason
    assert advisor.bridge.calls == [] and advisor.commands.read() == []


def test_an_open_advice_waits_for_its_pour_instead_of_repeating(advisor, caplog):
    advisor.readings(NOW + timedelta(minutes=20), DRY, DRY, span=timedelta(minutes=30))
    with caplog.at_level("INFO"):
        for minutes in (0, 10, 20):
            advisor.tick(NOW + timedelta(minutes=minutes))
    # The team sees one log line per advice, not one per waiting tick.
    assert caplog.text.count("Bed B advice: pour 340 mL") == 1
    first, *waiting = rule_decisions(advisor)
    assert first.action == "advise"
    assert [d.action for d in waiting] == ["wait", "wait"]
    assert all(d.state == "sulama" and "waiting for a recorded pour" in d.reason
               for d in waiting)
    assert all(d.inputs["advised_at"] == NOW.astimezone(timezone.utc).isoformat()
               for d in waiting)


def test_a_recorded_pour_closes_the_advice_and_starts_the_settle_wait(advisor):
    advisor.readings(NOW + timedelta(minutes=90), DRY, DRY, span=timedelta(minutes=100))
    advisor.tick(NOW)
    advisor.pour(NOW + timedelta(minutes=15), 340.0)
    advisor.tick(NOW + timedelta(minutes=20))
    assert advisor.last().decision.state == "izleme"
    advisor.tick(NOW + timedelta(minutes=74))  # 59 min after the pour
    assert advisor.last().decision.state == "izleme"
    advisor.tick(NOW + timedelta(minutes=76))  # still dry an hour after the pour
    assert [d.action for d in rule_decisions(advisor)] == ["advise", "wait", "wait", "advise"]
    assert advisor.last().decision.inputs["window_mm"] == pytest.approx(2.0)


def test_a_pour_closes_the_advice_even_without_a_tick_before_the_settle_time_ends(advisor):
    """Python stopped after the advice; the pour, made at once, settled meanwhile."""
    advisor.readings(NOW, DRY, DRY)
    advisor.tick(NOW)
    advisor.pour(NOW, 340.0)  # the same minute as the advice
    later = NOW + timedelta(minutes=61)
    advisor.readings(later, DRY, DRY, span=timedelta(minutes=9))
    advisor.tick(later)
    assert [d.action for d in rule_decisions(advisor)] == ["advise", "advise"]


def test_maintenance_between_two_ticks_ends_the_advice(advisor):
    """The screen no longer shows it, so the rule must not wait for its pour (#111)."""
    advisor.readings(NOW + timedelta(minutes=20), DRY, DRY, span=timedelta(minutes=30))
    advisor.tick(NOW)
    advisor.modes.set_measurement_only(True, at=NOW + timedelta(minutes=2))
    advisor.modes.set_measurement_only(False, at=NOW + timedelta(minutes=3))
    advisor.tick(NOW + timedelta(minutes=10))
    advisor.tick(NOW + timedelta(minutes=20))  # the new advice waits as usual
    first, second, waiting = rule_decisions(advisor)
    assert (first.action, second.action, waiting.action) == ("advise", "advise", "wait")
    assert waiting.inputs["advised_at"] == second.decided_at.isoformat()


def test_a_pour_before_the_advice_does_not_close_it(advisor):
    advisor.pour(NOW - timedelta(minutes=61), 340.0)  # settled before the advice
    advisor.readings(NOW + timedelta(minutes=20), DRY, DRY, span=timedelta(minutes=30))
    advisor.tick(NOW)
    advisor.tick(NOW + timedelta(minutes=20))
    assert [(d.action, d.state) for d in rule_decisions(advisor)] == [
        ("advise", "sulama"), ("wait", "sulama")]


def test_a_pour_stamped_after_now_does_not_count_yet(advisor):
    """A clock step back on the board must not let a later pour hold today's advice."""
    advisor.pour(NOW + timedelta(minutes=30), 340.0)
    advisor.readings(NOW, DRY, DRY)
    advisor.tick(NOW)
    advice = advisor.last().decision
    assert (advice.action, advice.state) == ("advise", "sulama")
    assert advice.inputs["window_mm"] == 0.0


@pytest.mark.parametrize("crash_before_the_rule_wait", [False, True])
def test_the_rule_advises_on_its_own_after_an_unpoured_backup_advice(
        advisor, crash_before_the_rule_wait):
    """The probes recover after the backup advice: the newer, measured advice is given.

    The two do not wait for each other; the latest advice is the one to pour (#103).
    A crash right after the backup advice leaves it as bed B's latest decision.
    """
    suspect_for_a_day(advisor, AT_0805)
    if crash_before_the_rule_wait:
        advisor.backup.tick(AT_0805)
    else:
        advisor.tick(AT_0805)
    backup, = backup_decisions(advisor)
    assert backup.action == "advise"
    recovered = AT_0805 + timedelta(minutes=30)
    advisor.readings(recovered, DRY, DRY, span=timedelta(minutes=9))
    advisor.tick(recovered)
    advice = advisor.last().decision
    assert (advice.policy, advice.action, advice.dose_mm) == ("rules", "advise", 2.0)


def test_wet_soil_drops_an_open_advice(advisor):
    advisor.readings(NOW, DRY, DRY)
    advisor.tick(NOW)
    wet = NOW + timedelta(minutes=20)
    advisor.readings(wet, WET, WET, span=timedelta(minutes=9))
    advisor.tick(wet)
    assert advisor.last().decision.state == "normal"
    dry = wet + timedelta(minutes=20)
    advisor.readings(dry, DRY, DRY, span=timedelta(minutes=9))
    advisor.tick(dry)  # a new need: a fresh advice, not the dropped one
    assert [d.action for d in rule_decisions(advisor)] == ["advise", "wait", "advise"]


@pytest.mark.parametrize("poured_ml, advised", [(1445.0, True), (1462.0, False)])
def test_pours_count_in_the_72_hour_window(advisor, poured_ml, advised):
    # Poured before the period, so the budget stays whole: the limit on 22 Dec 13:00 is
    # 4.5 × 34 mm / 14.46 days ≈ 10.58 mm; 8.5 or 8.6 mm poured, then the 2 mm dose.
    advisor.pour(datetime(2026, 12, 20, 23, 0, tzinfo=TURKEY), poured_ml)
    advisor.readings(NOW, DRY, DRY)
    advisor.tick()
    decision = advisor.last().decision
    assert decision.action == ("advise" if advised else "wait")
    assert decision.inputs["window_mm"] == pytest.approx(poured_ml / 170)
    if not advised:
        assert "72-hour window" in decision.reason


def test_pours_count_against_the_total_budget(advisor):
    later = datetime(2026, 12, 30, 13, 0, tzinfo=TURKEY)
    advisor.pour(datetime(2026, 12, 25, 13, 0, tzinfo=TURKEY), 33.0 * 170)
    advisor.readings(later, DRY, DRY)
    advisor.tick(later)
    decision = advisor.last().decision
    assert (decision.action, decision.state) == ("wait", "kritik_su")
    assert decision.inputs["remaining_mm"] == pytest.approx(1.0)


def test_measurement_only_mode_stops_the_advice(advisor):
    advisor.modes.set_measurement_only(True, at=NOW - timedelta(minutes=5))
    advisor.readings(NOW, DRY, DRY)
    advisor.tick()
    decision = advisor.last().decision
    assert decision.action == "wait" and "measurement-only mode" in decision.reason


def test_a_mode_set_while_the_advice_is_prepared_stops_it(advisor, monkeypatch):
    """The mode cannot change between the rule's check and the advice (#83's lock)."""
    advisor.modes.set_measurement_only(True, at=NOW - timedelta(seconds=1))
    real, seen = advisor.modes.measurement_only, []

    def off_at_the_start():
        seen.append(None)
        return False if len(seen) == 1 else real()

    monkeypatch.setattr(advisor.modes, "measurement_only", off_at_the_start)
    advisor.readings(NOW, DRY, DRY)
    advisor.tick()
    assert len(seen) > 1
    assert [d.action for d in rule_decisions(advisor)] == ["wait"]
    assert "measurement-only mode" in advisor.last().decision.reason


def test_the_backup_dose_is_advised_at_a_slot(advisor):
    suspect_for_a_day(advisor, AT_0805)
    advisor.tick(AT_0805)
    advisor.tick(AT_0805 + timedelta(minutes=10))
    backup, = backup_decisions(advisor)
    assert (backup.action, backup.dose_mm) == ("advise", 1.0)
    assert backup.inputs["ml"] == pytest.approx(170.0)
    assert advisor.bridge.calls == [] and advisor.commands.read() == []


@pytest.mark.parametrize("minutes, held", [(5, True), (59, True), (60, False)])
def test_the_backup_dose_waits_for_the_soil_after_a_pour(advisor, minutes, held):
    """Hilal's review of #110: a pour at 08:00 must not bring 170 mL more at 08:05."""
    at = datetime(2026, 12, 22, 8, 0, tzinfo=TURKEY)
    now = at + timedelta(minutes=minutes)
    advisor.pour(at, 170.0)
    suspect_for_a_day(advisor, now)
    advisor.tick(now)
    assert [d.action for d in backup_decisions(advisor)] == ([] if held else ["advise"])
    if held:  # the reason is in the log and the slot stays open
        wait = advisor.last().decision
        assert (wait.policy, wait.action, wait.state) == ("rules", "wait", "guvenli_bekleme")
        assert "last water at 05:00 UTC" in wait.reason


def test_a_slot_held_by_a_pour_is_advised_once_the_soil_had_its_time(advisor):
    at = datetime(2026, 12, 22, 8, 0, tzinfo=TURKEY)
    advisor.pour(at, 170.0)
    suspect_for_a_day(advisor, at + timedelta(minutes=65))
    for minutes in (5, 55, 65):
        advisor.tick(at + timedelta(minutes=minutes))
    backup, = backup_decisions(advisor)
    assert (backup.action, backup.decided_at) == ("advise", at + timedelta(minutes=65))


def test_the_backup_dose_waits_after_a_pour_in_normal_mode_too(setup):
    setup.pour(AT_0805 - timedelta(minutes=5), 170.0)
    suspect_for_a_day(setup, AT_0805)
    setup.tick(AT_0805)
    assert setup.bridge.calls == [] and backup_decisions(setup) == []


DAY = timedelta(hours=24)


@pytest.mark.parametrize("suspect_for, advised", [
    (DAY - timedelta(minutes=1), False), (DAY, False), (DAY + timedelta(seconds=1), True)])
@pytest.mark.parametrize("healthy_before", [False, True])
def test_the_backup_dose_needs_more_than_24_suspect_hours(
        advisor, suspect_for, advised, healthy_before):
    """#105: only when both probes are suspect for more than 24 hours.

    The time runs from the first suspect reading, not from a healthy one before it.
    """
    start = AT_0805 - suspect_for
    if healthy_before:
        advisor.reading(start - timedelta(minutes=10), DRY, DRY)
    at = start
    while at <= AT_0805:
        advisor.reading(at, DRY, DRY, st5=1, st10=1)
        at += timedelta(minutes=10)
    if at - timedelta(minutes=10) != AT_0805:
        advisor.reading(AT_0805, DRY, DRY, st5=1, st10=1)
    advisor.tick(AT_0805)
    assert [d.action for d in backup_decisions(advisor)] == (["advise"] if advised else [])


def test_the_advised_backup_dose_keeps_to_the_window_of_pours(advisor):
    # Poured before the period: on 22 Dec 08:05 the limit is ≈ 10.4 mm, so 9.5 mm
    # leaves no room for the 1 mm backup dose (as for pumped water above).
    advisor.pour(datetime(2026, 12, 20, 23, 0, tzinfo=TURKEY), 9.5 * 170)
    suspect_for_a_day(advisor, AT_0805)
    advisor.tick(AT_0805)
    backup, = backup_decisions(advisor)
    assert backup.action == "wait" and "72-hour window" in backup.reason


def test_the_advice_does_not_depend_on_the_removed_pumps_flow(tmp_path):
    setup = Setup(tmp_path / "suiz.sqlite", advisory=True, hydraulics=SLOW_B)
    setup.readings(NOW, DRY, DRY)
    setup.tick()
    assert setup.last().decision.action == "advise"


def test_advisory_mode_ignores_past_pump_results_and_commands(advisor):
    """#112: pre-B2 pump/cylinder tests in SQLite must not pollute window, budget or settle."""
    advisor.events.save_result(
        IrrigationResult(1, 101, "B", "aborted", "NO_FLOW", 26_291, 30),
        received_at=NOW - timedelta(hours=12), is_synthetic=False,
    )
    req_id = advisor.commands.reserve(
        kind="irrigate", bed="B", target_pulses=DOSE_PULSES, max_run_s=60,
        sent_at=NOW - timedelta(minutes=30), is_synthetic=False,
    )
    advisor.commands.record_result(req_id, answer="OK", error=None)
    advisor.readings(NOW, DRY, DRY)
    advisor.tick(NOW)
    advice = advisor.last().decision
    assert (advice.policy, advice.action, advice.state) == ("rules", "advise", "sulama")
    assert advice.inputs["window_mm"] == 0.0
    assert advice.inputs["remaining_mm"] == pytest.approx(34.0)


def test_backup_advice_is_not_overwritten_by_a_rules_wait_in_the_same_tick(advisor):
    """#112: a backup_dose advice stays bed B's latest decision on the tick it is given."""
    suspect_for_a_day(advisor, AT_0805)
    advisor.tick(AT_0805)
    latest = advisor.last().decision
    assert (latest.policy, latest.action, latest.dose_mm) == ("backup_dose", "advise", 1.0)
    assert rule_decisions(advisor) == []
    # Next tick the slot is already closed, so the rule records standby wait without repeating advice.
    advisor.tick(AT_0805 + timedelta(minutes=10))
    assert len(backup_decisions(advisor)) == 1
    assert advisor.last().decision.policy == "rules"
    assert advisor.last().decision.state == "guvenli_bekleme"


def test_advisory_mode_needs_no_sender_an_advisory_backup_and_real_pours(tmp_path):
    setup = Setup(tmp_path / "suiz.sqlite")
    sender = CommandSender(setup.bridge, setup.commands, is_synthetic=False)

    def backup(advisory):
        return BedTimer(bed="B", schedule=TimerSchedule(), hydraulics=HYDRAULICS_B,
                        sender=None if advisory else sender, decisions=setup.decisions,
                        events=setup.events, modes=setup.modes, policy="backup_dose",
                        is_synthetic=False, advisory=advisory)

    common = dict(config=config(), hydraulics=HYDRAULICS_B, store=setup.store,
                  events=setup.events, commands=setup.commands, decisions=setup.decisions,
                  modes=setup.modes, is_synthetic=False)
    BedBRule(sender=None, backup=backup(True), manual=setup.manual, advisory=True, **common)
    for wrong, message in (
        (dict(sender=sender, backup=backup(True), manual=setup.manual, advisory=True),
         "must have no sender"),
        (dict(sender=None, backup=backup(False), manual=setup.manual, advisory=True),
         "same mode"),
        (dict(sender=None, backup=backup(True), manual=None, advisory=True),
         "needs the manual watering log"),
        (dict(sender=None, backup=backup(True), manual=setup.store, advisory=True),
         "must be the manual watering log"),
        (dict(sender=sender, backup=backup(True), manual=setup.manual, advisory=False),
         "same mode"),
        (dict(sender=None, backup=backup(True), manual=setup.manual, advisory=1),
         "advisory must be a boolean"),
    ):
        with pytest.raises(ValueError, match=message):
            BedBRule(**wrong, **common)
    with pytest.raises(ValueError, match="real"):
        BedBRule(**{**common, "is_synthetic": True}, sender=None, backup=backup(True),
                 manual=setup.manual, advisory=True)
