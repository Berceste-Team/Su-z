"""The status command (#103): what to pour now, from the runtime's own records."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
import sqlite3

import pytest

from app import plan_status
from app.control.commands import CommandSender, IrrigationRequest
from app.ingest.calibration import calibrated_soil
from app.ingest.contract import (
    SUIZ_AMBIENT,
    SUIZ_READING,
    Ambient,
    IrrigationResult,
    Reading,
)
from app.ingest.mock_adapter import v1_to_measurement
from app.policy.rules import BedBRule
from app.policy.timer import TURKEY, BedTimer
from app.record_watering import main as record_watering
from app.settings import DEFAULT_SETTINGS, load_settings
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import Decision, SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.manual_watering import SQLiteManualWateringLog
from app.storage.mode import SQLiteModeLog
from app.storage.sqlite import SQLiteMeasurementStore


PACKAGED = load_settings(DEFAULT_SETTINGS)
# Plain daily slots at 08:00 and 18:00; the packaged times and weekend are tested below.
SETTINGS = replace(PACKAGED, timer=replace(
    PACKAGED.timer, times=(time(8), time(18)), slot_doses=()))
SLOT_A = datetime(2026, 12, 27, 8, 5, tzinfo=TURKEY)
NOON = datetime(2026, 12, 27, 13, 0, tzinfo=TURKEY)
DRY, WET = 2570, 2030  # 20 % and 80 % with the E1 endpoints of bed B
MINUTE = timedelta(minutes=1)


class Board:
    """The runtime's stores and policies in advisory mode, without a board."""

    def __init__(self, path, settings=SETTINGS):
        self.settings = settings
        self.path = path
        self.store = SQLiteMeasurementStore(path)
        self.events = SQLiteEventLog(path)
        self.commands = SQLiteCommandLog(path)
        self.decisions = SQLiteDecisionLog(path)
        self.modes = SQLiteModeLog(path)
        for log in (self.store, self.events, self.commands, self.decisions, self.modes):
            log.initialize()
        self.manual = SQLiteManualWateringLog(path)
        self.timer = self._timer("A", "timer")
        self.rule = BedBRule(
            config=SETTINGS.bed_b, hydraulics=SETTINGS.hydraulics["B"], store=self.store,
            events=self.events, commands=self.commands, decisions=self.decisions,
            modes=self.modes, sender=None, backup=self._timer("B", "backup_dose"),
            is_synthetic=False, manual=self.manual, advisory=True)
        self.seq = 0

    def _timer(self, bed, policy):
        return BedTimer(
            bed=bed, schedule=self.settings.schedule_for(bed), hydraulics=SETTINGS.hydraulics[bed], sender=None,
            decisions=self.decisions, events=self.events, modes=self.modes, policy=policy,
            is_synthetic=False, advisory=True, manual=self.manual)

    def read(self, bed, at, adc, *, status=0, is_synthetic=False):
        self.seq += 1
        value = 4095 if status else adc
        sample = Reading(1, bed, self.seq, self.seq * 1000, value, value, status, status, 0, 1, 0)
        self.store.save(calibrated_soil(v1_to_measurement(
            {"name": SUIZ_READING, "args": sample, "timestamp": at.isoformat(),
             "is_synthetic": is_synthetic}, source="test"), SETTINGS.probe_calibrations))

    def air(self, at, temperature, humidity, *, status=0, is_synthetic=False):
        self.seq += 1
        sample = Ambient(1, self.seq, self.seq * 1000, temperature, humidity, status)
        self.store.save(v1_to_measurement(
            {"name": SUIZ_AMBIENT, "args": sample, "timestamp": at.isoformat(),
             "is_synthetic": is_synthetic}, source="test"))

    def decide_b(self, at, adc):
        for minute in range(9, -1, -1):
            self.read("B", at - minute * MINUTE, adc)
        self.rule.tick(at)

    def suspect_for_a_day(self, end):
        at = end - timedelta(hours=25)
        while at <= end:
            self.read("B", at, DRY, status=1)
            at += timedelta(minutes=10)

    def pour(self, bed, ml, at):
        assert record_watering(["--bed", bed, "--ml", str(ml), "--database", str(self.path)],
                               clock=lambda: at) == 0


@pytest.fixture
def board(tmp_path):
    return Board(tmp_path / "suiz.sqlite")


@pytest.fixture
def show(board, capsys):
    """Run the command at a time; return each bed's part of the screen."""
    def run(now, settings=SETTINGS):
        capsys.readouterr()
        code = plan_status.main(["--database", str(board.path)], clock=lambda: now,
                                settings=settings)
        out = capsys.readouterr().out
        assert code == 0
        head, rest = out.split("\nBed A\n")
        bed_a, bed_b = rest.split("\nBed B\n")
        return {"head": head, "A": bed_a, "B": bed_b}
    return run


def test_bed_a_advice_is_shown_until_its_pour_is_recorded(board, show):
    board.timer.tick(SLOT_A)
    screen = show(SLOT_A + 10 * MINUTE)
    assert "POUR 170 mL (1.0 mm)" in screen["A"]
    assert "27 Dec 08:05" in screen["A"] and "10 min ago" in screen["A"]
    assert "--bed A --ml 170" in screen["A"]
    assert "POUR" not in screen["B"]

    board.pour("A", 165, SLOT_A + 12 * MINUTE)
    screen = show(SLOT_A + 13 * MINUTE)
    assert "POUR" not in screen["A"] and "Nothing to pour" in screen["A"]
    assert "next advice at 27 Dec 18:00" in screen["A"]
    assert "165 mL at 27 Dec 08:17" in screen["A"]  # what was really poured


@pytest.mark.parametrize("hour, minute, open_", [(9, 59, True), (10, 0, True), (10, 1, False)])
def test_bed_a_dose_is_poured_up_to_two_hours_late(board, show, hour, minute, open_):
    """Team decision (25 Dec 2026): later than grace_min after its slot it is skipped."""
    board.timer.tick(SLOT_A)
    bed = show(SLOT_A.replace(hour=hour, minute=minute))["A"]
    assert ("POUR 170 mL" in bed) is open_
    assert ("pour it by 10:00" in bed) is open_
    assert ("08:00 dose was not recorded by 10:00: skip it" in bed) is not open_
    if not open_:
        assert "next advice at 27 Dec 18:00" in bed


def test_a_late_pour_that_was_recorded_is_not_called_skipped(board, show):
    board.timer.tick(SLOT_A)
    board.pour("A", 170, SLOT_A.replace(hour=10, minute=30))
    bed = show(SLOT_A.replace(hour=11))["A"]
    assert "skip it" not in bed and "170 mL at 27 Dec 10:30" in bed


def test_bed_b_advice_has_no_such_limit(board, show):
    """It comes from the measured moisture, so it holds until the rule changes it."""
    board.decide_b(NOON, DRY)
    board.rule.tick(NOON + 5 * MINUTE)
    assert "POUR 340 mL" in show(NOON + timedelta(hours=3))["B"]


def test_a_cancelled_pour_brings_the_advice_back(board, show):
    board.timer.tick(SLOT_A)
    board.pour("A", 17, SLOT_A + MINUTE)
    assert "POUR" not in show(SLOT_A + 2 * MINUTE)["A"]
    board.manual.cancel_last("A", at=SLOT_A + 3 * MINUTE)
    assert "POUR 170 mL" in show(SLOT_A + 4 * MINUTE)["A"]


def test_cancelling_an_early_pour_says_the_advice_is_coming(board, show):
    """The wait written for the wrong entry must not point to the evening dose."""
    board.pour("A", 170, SLOT_A - 4 * MINUTE)
    board.timer.tick(SLOT_A)
    bed = show(SLOT_A + MINUTE)["A"]
    assert "already recorded" in bed and "next advice at 27 Dec 18:00" in bed
    board.manual.cancel_last("A", at=SLOT_A + 2 * MINUTE)
    bed = show(SLOT_A + 3 * MINUTE)["A"]
    assert "already recorded" not in bed and "08:00 advice is not given yet" in bed
    board.timer.tick(SLOT_A + 10 * MINUTE)
    assert "POUR 170 mL" in show(SLOT_A + 11 * MINUTE)["A"]


def test_a_corrected_pour_corrects_the_budget(board, show):
    board.decide_b(NOON, DRY)
    board.pour("B", 680, NOON + MINUTE)
    assert "19.4 of 23.4 mm left" in show(NOON + 2 * MINUTE)["B"]
    board.manual.correct_last("B", 340, at=NOON + 3 * MINUTE)
    bed = show(NOON + 4 * MINUTE)["B"]
    assert "21.4 of 23.4 mm left" in bed and "340 mL at 27 Dec 13:01" in bed


def test_after_the_last_slot_the_next_advice_is_tomorrow(show):
    assert "next advice at 28 Dec 08:00" in show(NOON.replace(hour=21))["A"]


@pytest.mark.parametrize("minutes, pending", [(0, True), (9, True), (120, True), (121, False)])
def test_a_slot_without_its_decision_yet_says_look_again(board, show, minutes, pending):
    """Between 18:00 and the loop's next tick the screen must not point to tomorrow."""
    board.timer.tick(SLOT_A)
    board.pour("A", 170, SLOT_A + MINUTE)
    bed = show(NOON.replace(hour=18) + minutes * MINUTE)["A"]
    assert ("18:00 advice is not given yet" in bed) is pending
    assert ("next advice at 28 Dec 08:00" in bed) is not pending


def test_bed_b_advice_stays_on_the_screen_while_it_waits(board, show):
    board.decide_b(NOON, DRY)
    board.decide_b(NOON + 10 * MINUTE, DRY)  # a wait that keeps the advice open
    screen = show(NOON + 12 * MINUTE)
    assert "POUR 340 mL (2.0 mm)" in screen["B"]
    assert "27 Dec 13:00" in screen["B"] and "12 min ago" in screen["B"]
    assert "--bed B --ml 340" in screen["B"]
    assert "POUR" not in screen["A"]
    assert "UTC" not in screen["B"]  # the waiting decision repeats the advice in UTC


def test_a_recorded_pour_clears_bed_b_at_once_and_lowers_the_budget(board, show):
    board.decide_b(NOON, DRY)
    assert "23.4 of 23.4 mm left" in show(NOON)["B"]
    board.rule.tick(NOON + 4 * MINUTE)  # "waiting for a recorded pour"
    board.pour("B", 340, NOON + 5 * MINUTE)
    bed = show(NOON + 6 * MINUTE)["B"]  # before the next decision
    assert "POUR" not in bed and "Nothing to pour" in bed
    assert "waiting for a recorded pour" not in bed
    assert "21.4 of 23.4 mm left (3638 mL)" in bed
    assert "2.0 mm in the last 72 h" in bed
    assert "340 mL at 27 Dec 13:05" in bed


def test_wet_soil_drops_the_advice_from_the_screen(board, show):
    board.decide_b(NOON, DRY)
    board.decide_b(NOON + 20 * MINUTE, WET)
    bed = show(NOON + 21 * MINUTE)["B"]
    assert "POUR" not in bed
    assert "above the threshold" in bed


def test_an_unpoured_backup_advice_is_shown_until_the_rule_decides_again(board, show):
    board.suspect_for_a_day(SLOT_A)
    board.rule.tick(SLOT_A)
    board.read("B", SLOT_A + 10 * MINUTE, DRY, status=1)
    board.rule.tick(SLOT_A + 10 * MINUTE)
    bed = show(SLOT_A + 11 * MINUTE)["B"]
    assert "POUR 170 mL (1.0 mm)" in bed and "backup" in bed
    assert "both moisture probes suspect" in bed  # the faulty probes are visible too

    board.decide_b(SLOT_A + 40 * MINUTE, DRY)  # recovered: only the latest advice counts
    bed = show(SLOT_A + 41 * MINUTE)["B"]
    assert bed.count("POUR") == 1 and "POUR 340 mL" in bed


def test_a_recovered_wet_bed_drops_the_backup_advice(board, show):
    board.suspect_for_a_day(SLOT_A)
    board.rule.tick(SLOT_A)
    board.decide_b(SLOT_A + 40 * MINUTE, WET)
    assert "POUR" not in show(SLOT_A + 41 * MINUTE)["B"]


def test_a_held_back_backup_dose_is_not_advised(board, show):
    board.pour("B", 850, SLOT_A - timedelta(hours=30))
    board.pour("B", 765, SLOT_A - timedelta(hours=30) + MINUTE)  # 9.5 mm in all
    board.suspect_for_a_day(SLOT_A)
    board.rule.tick(SLOT_A)
    assert "POUR" not in show(SLOT_A + MINUTE)["B"]


def test_a_skipped_slot_says_why(board, show):
    board.timer.tick(SLOT_A + timedelta(hours=3))  # the runtime was off at 08:00
    bed = show(SLOT_A + timedelta(hours=3))["A"]
    assert "POUR" not in bed and "08:00" in bed and "missed" in bed


def test_nothing_is_to_be_poured_in_measurement_only_mode(board, show):
    board.timer.tick(SLOT_A)
    board.decide_b(SLOT_A, DRY)
    board.modes.set_measurement_only(True, at=SLOT_A + MINUTE)
    screen = show(SLOT_A + 2 * MINUTE)
    assert "measurement-only" in screen["head"]
    assert "POUR" not in screen["A"] + screen["B"]


def test_moisture_of_both_beds_is_shown_with_its_age(board, show):
    board.read("A", NOON - 4 * MINUTE, DRY)
    board.read("A", NOON - 3 * MINUTE, 2300)  # the latest one counts
    board.read("B", NOON - 2 * MINUTE, DRY)
    screen = show(NOON)
    assert "5 cm 51 %, 10 cm 49 % (3 min ago)" in screen["A"]
    assert "5 cm 20 %, 10 cm 20 % (2 min ago)" in screen["B"]
    assert "threshold 40 %" in screen["B"]


def test_old_or_synthetic_readings_are_not_shown_as_moisture(board, show):
    board.read("A", NOON - timedelta(hours=2), DRY)
    board.read("B", NOON - MINUTE, DRY, is_synthetic=True)
    screen = show(NOON)
    assert "no reading in the last hour" in screen["A"]
    assert "no reading in the last hour" in screen["B"]


def test_the_air_and_its_vapor_pressure_deficit_are_shown(board, show):
    board.air(NOON - 5 * MINUTE, 10.0, 90.0)
    board.air(NOON - 3 * MINUTE, 25.0, 50.0)
    head = show(NOON)["head"]
    assert "Air: 25.0 C, 50 % humidity, VPD 1.58 kPa (3 min ago)" in head
    assert "not used for watering" in head


def test_the_last_readable_air_values_are_shown(board, show):
    """A single failed DHT22 read (dht_st = 1) or an impossible value hides nothing."""
    board.air(NOON - 3 * MINUTE, 25.0, 50.0)
    board.air(NOON - 2 * MINUTE, -1, -1, status=1)
    board.air(NOON - 1 * MINUTE, 500.0, 50.0)
    assert "VPD 1.58 kPa (3 min ago)" in show(NOON)["head"]


def test_old_future_or_synthetic_air_is_not_shown(board, show):
    board.air(NOON - timedelta(hours=2), 25.0, 50.0)
    board.air(NOON + MINUTE, 25.0, 50.0)
    board.air(NOON - MINUTE, 25.0, 50.0, is_synthetic=True)
    head = show(NOON)["head"]
    assert "Air: no reading in the last hour" in head and "VPD" not in head


def test_the_air_does_not_change_bed_b_s_decision(tmp_path):
    """#105: bed B's rule uses moisture, budget and settle; VPD is only information."""
    decisions = []
    for name, temperature, humidity in (("humid", 10.0, 100.0), ("dry", 40.0, 5.0)):
        board = Board(tmp_path / f"{name}.sqlite")
        board.air(NOON - MINUTE, temperature, humidity)
        board.decide_b(NOON, DRY)
        decisions.append(board.decisions.read(bed="B")[-1].decision)
    assert decisions[0] == decisions[1]


@pytest.mark.parametrize("minutes, warned", [(20, False), (31, True)])
def test_a_stopped_runtime_is_flagged(board, show, minutes, warned):
    board.decide_b(NOON, DRY)
    screen = show(NOON + minutes * MINUTE)
    assert ("WARNING" in screen["head"]) is warned
    assert "POUR 340 mL" in screen["B"]


def test_a_database_without_decisions_is_flagged(show):
    assert "WARNING" in show(NOON)["head"]


def test_water_asked_from_the_mcu_counts_as_in_the_rule(board, show):
    """#112: B2 advisory ignores pre-B2 pump tests; normal mode counts results and lost commands."""
    class Bridge:
        def call(self, *args):
            return "OK"

    before = NOON - timedelta(days=1)
    sender = CommandSender(Bridge(), board.commands, is_synthetic=False, clock=lambda: before)
    for _ in range(2):
        sender.irrigate(IrrigationRequest(bed="B", target_pulses=322, max_run_s=38))
    board.events.save_result(IrrigationResult(1, 1, "B", "done", "OK", 25_000, 645),
                             received_at=before, is_synthetic=False)
    board.decide_b(NOON, DRY)
    decision = board.decisions.read(bed="B")[-1].decision
    assert decision.inputs["window_mm"] == 0.0
    bed_b2 = show(NOON)["B"]
    assert "0.0 mm in the last 72 h" in bed_b2
    assert f"{decision.inputs['remaining_mm']:.1f} of 23.4 mm left" in bed_b2
    bed_normal = show(NOON, replace(SETTINGS, advisory=False))["B"]
    assert "3.0 mm in the last 72 h" in bed_normal


def test_normal_settings_give_no_advice_and_say_so(board, show):
    """An advice from before the switch must not be poured on top of the pumps' water."""
    board.timer.tick(SLOT_A)
    board.decide_b(SLOT_A, DRY)
    screen = show(SLOT_A + MINUTE, replace(SETTINGS, advisory=False))
    assert "pumps" in screen["head"]
    for bed in ("A", "B"):
        assert "POUR" not in screen[bed] and "record_watering" not in screen[bed]
        assert "next advice" not in screen[bed]


@pytest.mark.parametrize("hour, minute, begun", [(17, 59, False), (18, 0, True), (18, 1, True)])
def test_the_next_slot_ends_the_dose_before_it(board, show, hour, minute, begun):
    """Hilal's review of #111: the evening decision may come a few minutes after 18:00."""
    board.timer.tick(SLOT_A)
    bed = show(SLOT_A.replace(hour=hour, minute=minute))["A"]
    assert "POUR" not in bed
    assert ("18:00 advice is not given yet" in bed) is begun
    assert ("08:00 dose was not recorded by 10:00" in bed) is not begun


def test_the_evening_advice_replaces_the_morning_one(board, show):
    board.timer.tick(SLOT_A)
    evening = SLOT_A.replace(hour=18)
    board.timer.tick(evening)
    bed = show(evening + MINUTE)["A"]
    assert bed.count("POUR") == 1 and "timer advice of 27 Dec 18:05" in bed


@pytest.mark.parametrize("hour, minute, shown", [(17, 59, True), (18, 1, False)])
def test_a_backup_dose_also_ends_at_the_next_slot(board, show, hour, minute, shown):
    board.suspect_for_a_day(SLOT_A)
    board.rule.tick(SLOT_A)
    bed = show(SLOT_A.replace(hour=hour, minute=minute))["B"]
    assert ("POUR 170 mL" in bed) is shown


def test_maintenance_cancels_the_advice_from_before_it(board, show):
    """Also when it began and ended between two decisions (Hilal's review of #111)."""
    board.timer.tick(SLOT_A)
    board.decide_b(SLOT_A, DRY)
    board.modes.set_measurement_only(True, at=SLOT_A + MINUTE)
    board.modes.set_measurement_only(False, at=SLOT_A + 2 * MINUTE)
    screen = show(SLOT_A + 3 * MINUTE)
    for bed in ("A", "B"):
        assert "POUR" not in screen[bed]
        assert ("advice of 27 Dec 08:05 (3 min ago) is cancelled: "
                "measurement-only mode was on after it") in screen[bed]
    assert "next advice at 27 Dec 18:00" in screen["A"]

    board.rule.tick(SLOT_A + 5 * MINUTE)  # bed B is still dry: a new advice, not a wait
    bed = show(SLOT_A + 6 * MINUTE)["B"]
    assert "moisture rule advice of 27 Dec 08:10" in bed and "cancelled" not in bed


def test_maintenance_after_a_waiting_decision_cancels_the_advice_too(board, show):
    board.decide_b(NOON, DRY)
    board.rule.tick(NOON + 5 * MINUTE)  # "waiting for a recorded pour"
    board.modes.set_measurement_only(True, at=NOON + 6 * MINUTE)
    board.modes.set_measurement_only(False, at=NOON + 7 * MINUTE)
    bed = show(NOON + 8 * MINUTE)["B"]
    assert "POUR" not in bed and "cancelled" in bed
    assert "waiting for a recorded pour" not in bed


def test_a_cancelled_dose_is_not_also_called_skipped(board, show):
    board.timer.tick(SLOT_A)
    board.modes.set_measurement_only(True, at=SLOT_A + MINUTE)
    board.modes.set_measurement_only(False, at=SLOT_A + 2 * MINUTE)
    bed = show(SLOT_A + timedelta(hours=3))["A"]
    assert "cancelled" in bed and "skip it" not in bed


def test_maintenance_before_the_advice_does_not_cancel_it(board, show):
    board.modes.set_measurement_only(True, at=SLOT_A - 60 * MINUTE)
    board.modes.set_measurement_only(False, at=SLOT_A - 30 * MINUTE)
    board.timer.tick(SLOT_A)
    assert "POUR 170 mL" in show(SLOT_A + MINUTE)["A"]


def test_a_poured_advice_is_not_called_cancelled(board, show):
    board.timer.tick(SLOT_A)
    board.pour("A", 170, SLOT_A + MINUTE)
    board.modes.set_measurement_only(True, at=SLOT_A + 2 * MINUTE)
    board.modes.set_measurement_only(False, at=SLOT_A + 3 * MINUTE)
    assert "cancelled" not in show(SLOT_A + 4 * MINUTE)["A"]


def test_the_command_only_reads(board, show):
    board.decide_b(NOON, DRY)

    def content():
        with closing(sqlite3.connect(board.path)) as connection:
            return list(connection.iterdump())

    before = content()
    show(NOON)
    assert content() == before


def test_the_screen_is_plain_ascii(board, show):
    """docker exec may give Python an ASCII terminal; pump-time reasons have a "\u2248"."""
    board.decisions.record(Decision(
        decided_at=SLOT_A, bed="A", policy="timer", action="irrigate", state=None, dose_mm=1.0,
        reason="timer dose (\u2248 1.0 mm) asked from the MCU", inputs={}, confidence=None,
        shadow=False, is_synthetic=False))
    screen = show(SLOT_A + MINUTE)
    assert "(about 1.0 mm)" in screen["A"]
    assert "".join(screen.values()).isascii()


def test_records_stamped_after_now_are_not_shown_yet(board, show):
    """A clock step back on the board: nothing from the "future" changes the screen."""
    board.decide_b(NOON, DRY)
    later = NOON + timedelta(minutes=30)
    board.decide_b(later, WET)
    board.pour("B", 340, later)
    bed = show(NOON)["B"]
    assert "POUR 340 mL" in bed
    assert "5 cm 20 %, 10 cm 20 % (0 min ago)" in bed
    assert "Last pour: none recorded" in bed
    assert "23.4 of 23.4 mm left" in bed


def test_a_missing_database_is_an_error_and_is_not_created(tmp_path, capsys):
    path = tmp_path / "wrong.sqlite"
    assert plan_status.main(["--database", str(path)]) == 1
    assert "does not exist" in capsys.readouterr().err
    assert not path.exists()


def test_a_file_that_is_not_the_suiz_database_is_an_error(tmp_path, capsys):
    path = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE other (x)")
    assert plan_status.main(["--database", str(path)], clock=lambda: NOON) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and str(path) in captured.err


def test_times_are_shown_in_turkey_time(show):
    utc = NOON.astimezone(timezone.utc)
    assert "27 Dec 2026 13:00" in show(utc)["head"]


def test_after_the_experiment_nothing_more_is_poured(board, show):
    evening = datetime(2027, 1, 5, 18, 5, tzinfo=TURKEY)
    board.timer.tick(evening)
    assert "POUR 170 mL" in show(evening + MINUTE)["A"]
    board.pour("A", 170, evening + 2 * MINUTE)
    for now in (evening + 3 * MINUTE, datetime(2027, 1, 6, 8, 5, tzinfo=TURKEY),
                datetime(2027, 1, 8, 8, 5, tzinfo=TURKEY)):
        board.timer.tick(now)
        bed = show(now)["A"]
        assert "POUR" not in bed and "no more advice: the schedule ends at 06 Jan 00:00" in bed


@pytest.mark.parametrize("backup", [True, False])
def test_an_unpoured_bed_b_advice_ends_with_the_experiment(board, show, backup):
    """Review of #117: no slot follows 5 Jan 18:00, so the next slot cannot end it."""
    given = datetime(2027, 1, 5, 18 if backup else 23, 5, tzinfo=TURKEY)
    if backup:
        board.suspect_for_a_day(given)
        board.rule.tick(given)
    else:
        board.decide_b(given, DRY)
    assert "POUR" in show(datetime(2027, 1, 5, 23, 59, tzinfo=TURKEY))["B"]
    for hour in (0, 8, 23):
        assert "POUR" not in show(datetime(2027, 1, 6, hour, 0, tzinfo=TURKEY))["B"]


def test_the_first_weekend_is_shown_with_its_own_doses(board, show):
    """Süleyman, 26 Dec 2026: only Saturday 07:00 and Sunday 18:00 can be poured."""
    board.__init__(board.path, PACKAGED)
    saturday = datetime(2026, 12, 26, 7, 5, tzinfo=TURKEY)
    board.timer.tick(saturday)
    bed = show(saturday + MINUTE, PACKAGED)["A"]
    assert "POUR 340 mL (2.0 mm)" in bed and "pour it by 09:00" in bed
    board.pour("A", 340, saturday + 2 * MINUTE)
    for later in (3 * MINUTE, timedelta(hours=10), timedelta(hours=24)):
        board.timer.tick(saturday + later)
        assert "Nothing to pour now; next advice at 27 Dec 18:00" in show(
            saturday + later, PACKAGED)["A"]
    sunday = datetime(2026, 12, 27, 18, 5, tzinfo=TURKEY)
    board.timer.tick(sunday)
    assert "POUR 340 mL (2.0 mm)" in show(sunday + MINUTE, PACKAGED)["A"]


def test_bed_b_backup_dose_keeps_the_normal_slots_on_the_first_weekend(board, show):
    board.__init__(board.path, PACKAGED)
    evening = datetime(2026, 12, 26, 18, 5, tzinfo=TURKEY)
    board.suspect_for_a_day(evening)
    board.rule.tick(evening)
    assert "POUR 170 mL (1.0 mm)" in show(evening + MINUTE, PACKAGED)["B"]
