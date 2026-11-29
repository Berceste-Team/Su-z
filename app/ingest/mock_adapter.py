"""Translate the provisional mock message into the application measurement model."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from app.storage.measurement import Measurement

from .contract import NORMAL, READ_ERROR, UNREADABLE, Reading, validate_message


MOCK_SCHEMA = "suiz.mock-sensors.provisional.v1"


def _required_fields(record: Mapping, *fields: str) -> tuple[Any, ...]:
    if not isinstance(record, Mapping):
        raise ValueError("record must be a mapping")
    try:
        return tuple(record[field] for field in fields)
    except KeyError as error:
        raise ValueError(f"missing required field: {error.args[0]}") from error


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO 8601 string")
    try:
        return datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError("timestamp must be an ISO 8601 string") from error


def mock_to_measurement(
    record: Mapping, *, source: str = "mock-sensors"
) -> Measurement:
    """Convert a mock v1 record while preserving missing channel values.

    Absent channels stay absent and explicit nulls become None. Probe status
    labels belong to the mock payload and have no field in Measurement.
    Reuse source when retrying a stream. Give independent runs distinct
    source identifiers when their timestamps and beds may overlap.
    """
    schema, is_synthetic, bed_id, timestamp, soil = _required_fields(
        record, "schema", "is_synthetic", "bed_id", "timestamp", "soil"
    )
    if schema != MOCK_SCHEMA:
        raise ValueError("unsupported mock sensor schema")
    if is_synthetic is not True:
        raise ValueError("mock sensor records must be marked synthetic")
    if not isinstance(soil, Sequence) or isinstance(soil, (str, bytes, bytearray)):
        raise ValueError("soil must be a sequence of probe mappings")

    sensors = {
        field: record[field]
        for field in ("air_temperature_c", "relative_humidity_pct")
        if field in record
    }
    depths = set()
    for probe in soil:
        depth, = _required_fields(probe, "depth_cm")
        if type(depth) is not int or depth <= 0 or depth in depths:
            raise ValueError("mock probe depths must be distinct positive integers")
        depths.add(depth)
        for field, suffix in (("raw_adc", "adc"), ("moisture_pct", "pct")):
            if field in probe:
                value = probe[field]
                if field == "raw_adc" and value is not None and type(value) is not int:
                    raise ValueError("raw_adc must be an integer or None")
                sensors[f"soil_{depth}cm_{suffix}"] = value

    return Measurement(
        bed_id=bed_id,
        timestamp=_parse_timestamp(timestamp),
        source=source,
        is_synthetic=is_synthetic,
        sensors=sensors,
    )


def v1_to_measurement(message: Mapping, *, source: str) -> Measurement:
    """Map draft v1 args plus Python metadata into a storage measurement.

    The caller supplies the timestamp and provenance outside the ordered args.
    Raw ADC and status are diagnostic channels. The existing ADC channels used
    for calibration or decisions only expose normal readings.
    """
    name, args, timestamp, is_synthetic = _required_fields(
        message, "name", "args", "timestamp", "is_synthetic"
    )
    sample = validate_message(name, args)
    if isinstance(sample, Reading):
        bed_id = sample.bed
        sensors = {
            "soil_5cm_adc": sample.soil5_adc if sample.soil5_st == NORMAL else None,
            "soil_10cm_adc": sample.soil10_adc if sample.soil10_st == NORMAL else None,
            "soil_5cm_raw_adc": None if sample.soil5_adc == UNREADABLE else sample.soil5_adc,
            "soil_10cm_raw_adc": None if sample.soil10_adc == UNREADABLE else sample.soil10_adc,
            "soil_5cm_st": sample.soil5_st,
            "soil_10cm_st": sample.soil10_st,
            "flow_pulses_total": sample.flow_pulses,
            "tank_ok": sample.tank_ok,
            "pump_on": sample.pump_on,
        }
    else:
        bed_id = "ENV"
        unreadable = sample.dht_st == READ_ERROR
        sensors = {
            "air_temperature_c": None if unreadable and sample.air_temp_c == UNREADABLE else sample.air_temp_c,
            "relative_humidity_pct": None if unreadable and sample.air_rh_pct == UNREADABLE else sample.air_rh_pct,
        }
    sensors.update(seq=sample.seq, up_ms=sample.up_ms)
    return Measurement(
        bed_id=bed_id,
        timestamp=_parse_timestamp(timestamp),
        source=source,
        is_synthetic=is_synthetic,
        sensors=sensors,
    )
