"""Provisional v1 message definitions from docs/yazilim-plani.md §4.

These definitions cover logical arguments. Transport and hardware details
remain subject to the UNO Q proof of concept and team approval.
"""

from collections.abc import Sequence
from sys import float_info
from typing import NamedTuple


VERSION = 1
UNREADABLE = -1
NORMAL = 0
READ_ERROR = 1
ADC_MAX = 4095
ADC_NORMAL_MIN = 50
ADC_NORMAL_MAX = 4000

SUIZ_READING = "suiz_reading"
SUIZ_AMBIENT = "suiz_ambient"
SUIZ_IRRIGATION_RESULT = "suiz_irrigation_result"
SUIZ_SAFETY = "suiz_safety"
SUIZ_IRRIGATE = "suiz_irrigate"
SUIZ_HEARTBEAT = "suiz_heartbeat"
SUIZ_RESET_LOCK = "suiz_reset_lock"

BEDS = ("A", "B")

# §4.4 and §4.1 table: Python sends suiz_heartbeat every 15 s; after 60 s
# without one (three missed, the fourth gone) the MCU stops the pump.
HEARTBEAT_PERIOD_S = 15
HEARTBEAT_TIMEOUT_S = 60
# §4.4 rule 2 and README §8: the MCU stops any single pump run after 60 s.
MCU_MAX_RUN_S = 60
# §4.4 rule 6: the MCU rejects a request within 20 min of the bed's last pump stop.
MCU_MIN_INTERVAL_S = 20 * 60
MCU_DAILY_LIMIT_PULSES = 3000  # per bed in a rolling 24 hours (§4.7 item 2)
MCU_NO_FLOW_LOCK_COUNT = 2  # runs in a row without flow (§4.4)


class Reading(NamedTuple):
    v: int
    bed: str
    seq: int
    up_ms: int
    soil5_adc: int
    soil10_adc: int
    soil5_st: int
    soil10_st: int
    flow_pulses: int
    tank_ok: int
    pump_on: int


class Ambient(NamedTuple):
    v: int
    seq: int
    up_ms: int
    air_temp_c: float
    air_rh_pct: float
    dht_st: int


class IrrigationResult(NamedTuple):
    v: int
    req_id: int
    bed: str
    result: str
    reason: str
    run_ms: int
    pulses: int


class Safety(NamedTuple):
    v: int
    bed: str
    code: str
    up_ms: int


MESSAGE_FIELDS = {
    SUIZ_READING: Reading._fields,
    SUIZ_AMBIENT: Ambient._fields,
    SUIZ_IRRIGATION_RESULT: IrrigationResult._fields,
    SUIZ_SAFETY: Safety._fields,
    SUIZ_IRRIGATE: ("v", "req_id", "bed", "target_pulses", "max_run_s"),
    SUIZ_HEARTBEAT: ("v", "seq"),
    SUIZ_RESET_LOCK: ("v", "bed"),
}
EVENT_CODES = frozenset({
    "OK", "TANK_LOW", "BUSY", "MIN_INTERVAL", "DAILY_LIMIT", "LOCKED",
    "BAD_ARGS", "NO_FLOW", "MAX_RUNTIME", "HEARTBEAT_LOST", "BOOT",
})
# §4.5 codes marked "ret": the immediate answer to a rejected suiz_irrigate.
IRRIGATE_REJECT_CODES = frozenset({
    "TANK_LOW", "BUSY", "MIN_INTERVAL", "DAILY_LIMIT", "LOCKED", "BAD_ARGS",
})
# §4.4: suiz_reset_lock always clears the lock, so LOCKED is not an answer.
RESET_LOCK_ANSWERS = frozenset({"OK", "BAD_ARGS"})

# §4.3 suiz_irrigation_result: only accepted requests end in a result (#11).
RESULT_DONE = "done"
RESULT_ABORTED = "aborted"
# §4.5 codes marked "aborted": why an accepted irrigation stopped early.
ABORT_REASONS = frozenset({"TANK_LOW", "NO_FLOW", "MAX_RUNTIME", "HEARTBEAT_LOST"})
# §4.3 leaves the reason of a finished irrigation open; "OK" pending hardware confirmation.
DONE_REASON = "OK"
# §4.5 codes marked "safety", and the bed value for events that concern no single bed.
SAFETY_CODES = frozenset({"TANK_LOW", "LOCKED", "NO_FLOW", "MAX_RUNTIME", "HEARTBEAT_LOST", "BOOT"})
GENERAL_BED = "-"
# §4.4 rule 3: req_id fits a signed 32-bit integer on the MCU.
REQ_ID_MAX = 2**31 - 1


def _require_counter(field: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a nonnegative integer")


def _require_binary(field: str, value: int) -> None:
    if type(value) is not int or value not in (0, 1):
        raise ValueError(f"{field} must be an integer 0 or 1")


def validate_message(name: str, args: Sequence) -> Reading | Ambient:
    """Validate one reading or ambient message and return its named arguments.

    Sequence and uptime are checked per message. Tracking a stream across
    messages (gaps or reboot detection) is the responsibility of its consumer.
    """
    if name not in (SUIZ_READING, SUIZ_AMBIENT):
        raise ValueError(f"unsupported measurement message: {name!r}")
    if not isinstance(args, Sequence) or isinstance(args, (str, bytes, bytearray)):
        raise ValueError("message arguments must be a positional sequence")
    fields = MESSAGE_FIELDS[name]
    if len(args) != len(fields):
        raise ValueError(f"{name} requires {len(fields)} arguments")
    if type(args[0]) is not int or args[0] != VERSION:
        raise ValueError(f"v must be the integer {VERSION}")

    if name == SUIZ_READING:
        reading = Reading(*args)
        if reading.bed not in ("A", "B"):
            raise ValueError("bed must be A or B")
        _require_counter("seq", reading.seq)
        _require_counter("up_ms", reading.up_ms)
        _require_counter("flow_pulses", reading.flow_pulses)
        _require_binary("tank_ok", reading.tank_ok)
        _require_binary("pump_on", reading.pump_on)
        for adc_field, adc, status_field, status in (
            ("soil5_adc", reading.soil5_adc, "soil5_st", reading.soil5_st),
            ("soil10_adc", reading.soil10_adc, "soil10_st", reading.soil10_st),
        ):
            _require_binary(status_field, status)
            if type(adc) is not int or not UNREADABLE <= adc <= ADC_MAX:
                raise ValueError(f"{adc_field} must be a 12-bit ADC count or -1")
            if status == NORMAL and not ADC_NORMAL_MIN <= adc <= ADC_NORMAL_MAX:
                raise ValueError(
                    f"{adc_field} and {status_field} disagree: "
                    f"normal ADC must be between {ADC_NORMAL_MIN} and {ADC_NORMAL_MAX}"
                )
        return reading

    ambient = Ambient(*args)
    _require_counter("seq", ambient.seq)
    _require_counter("up_ms", ambient.up_ms)
    _require_binary("dht_st", ambient.dht_st)
    for field, value in (("air_temp_c", ambient.air_temp_c), ("air_rh_pct", ambient.air_rh_pct)):
        if type(value) not in (int, float) or not -float_info.max <= value <= float_info.max:
            raise ValueError(f"{field} must be a finite number")
    if ambient.dht_st == READ_ERROR:
        if (ambient.air_temp_c, ambient.air_rh_pct) != (UNREADABLE, UNREADABLE):
            raise ValueError("dht_st=1 requires both air_temp_c and air_rh_pct to be -1")
    elif not 0 <= ambient.air_rh_pct <= 100:
        raise ValueError("air_rh_pct must be between 0 and 100")
    return ambient


def _require_args(name: str, args: Sequence) -> None:
    if not isinstance(args, Sequence) or isinstance(args, (str, bytes, bytearray)):
        raise ValueError("message arguments must be a positional sequence")
    fields = MESSAGE_FIELDS[name]
    if len(args) != len(fields):
        raise ValueError(f"{name} requires {len(fields)} arguments")
    if type(args[0]) is not int or args[0] != VERSION:
        raise ValueError(f"v must be the integer {VERSION}")


def validate_event(name: str, args: Sequence) -> IrrigationResult | Safety:
    """Validate one suiz_irrigation_result or suiz_safety message (§4.3, §4.5)."""
    if name not in (SUIZ_IRRIGATION_RESULT, SUIZ_SAFETY):
        raise ValueError(f"unsupported event message: {name!r}")
    _require_args(name, args)

    if name == SUIZ_IRRIGATION_RESULT:
        result = IrrigationResult(*args)
        if type(result.req_id) is not int or not 0 < result.req_id <= REQ_ID_MAX:
            raise ValueError("req_id must be a positive 32-bit integer")
        if result.bed not in BEDS:
            raise ValueError("bed must be A or B")
        if result.result == RESULT_DONE:
            if result.reason != DONE_REASON:
                raise ValueError(f"reason of a done irrigation must be {DONE_REASON}")
        elif result.result == RESULT_ABORTED:
            if not isinstance(result.reason, str) or result.reason not in ABORT_REASONS:
                raise ValueError(f"reason of an aborted irrigation must be one of {sorted(ABORT_REASONS)}")
        else:
            raise ValueError(f"result must be {RESULT_DONE} or {RESULT_ABORTED}")
        _require_counter("run_ms", result.run_ms)
        _require_counter("pulses", result.pulses)
        return result

    safety = Safety(*args)
    if safety.bed not in (*BEDS, GENERAL_BED):
        raise ValueError(f"bed must be A, B or {GENERAL_BED}")
    if not isinstance(safety.code, str) or safety.code not in SAFETY_CODES:
        raise ValueError(f"code must be one of {sorted(SAFETY_CODES)}")
    _require_counter("up_ms", safety.up_ms)
    return safety
