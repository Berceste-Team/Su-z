"""Local SQLite log of MCU events: irrigation results and safety events (§4.3)."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.ingest.contract import (
    SUIZ_IRRIGATION_RESULT,
    SUIZ_SAFETY,
    IrrigationResult,
    Safety,
    validate_event,
)
from app.storage.sqlite import BUSY_TIMEOUT_S


@dataclass(frozen=True)
class StoredResult:
    result: IrrigationResult
    received_at: datetime
    is_synthetic: bool


@dataclass(frozen=True)
class StoredSafety:
    safety: Safety
    received_at: datetime
    is_synthetic: bool


def _utc_text(received_at: object) -> str:
    if not isinstance(received_at, datetime) or received_at.utcoffset() is None:
        raise ValueError("received_at must be a timezone-aware datetime")
    return received_at.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _require_flag(is_synthetic: object) -> None:
    if type(is_synthetic) is not bool:
        raise ValueError("is_synthetic must be a boolean")


def _filter(is_synthetic: bool | None) -> tuple[str, tuple[int, ...]]:
    if is_synthetic is None:
        return "", ()
    if type(is_synthetic) is not bool:
        raise ValueError("is_synthetic must be a boolean or None")
    return " WHERE is_synthetic = ?", (int(is_synthetic),)


class SQLiteEventLog:
    """Persist what the MCU reports after a command and on safety events.

    The MCU sends exactly one suiz_irrigation_result per accepted request
    (§4.4 rule 7), so a result is keyed by req_id: an identical repeat is
    ignored and a different one is an error. Safety events are appended.
    Python stamps the receive time in UTC (§4.1 rule 5). Reads return real
    events by default (#39 decision).
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path).resolve()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=BUSY_TIMEOUT_S)

    def initialize(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS irrigation_results (
                    req_id INTEGER NOT NULL,
                    is_synthetic INTEGER NOT NULL CHECK (is_synthetic IN (0, 1)),
                    bed TEXT NOT NULL,
                    result TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    run_ms INTEGER NOT NULL,
                    pulses INTEGER NOT NULL,
                    received_at_utc TEXT NOT NULL,
                    PRIMARY KEY (req_id, is_synthetic)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS safety_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    is_synthetic INTEGER NOT NULL CHECK (is_synthetic IN (0, 1)),
                    bed TEXT NOT NULL,
                    code TEXT NOT NULL,
                    up_ms INTEGER NOT NULL,
                    received_at_utc TEXT NOT NULL
                )
            """)

    def save_result(
        self, result: IrrigationResult, *, received_at: datetime, is_synthetic: bool,
    ) -> bool:
        """Insert once and return True, or return False on an identical repeat."""
        if not isinstance(result, IrrigationResult):
            raise ValueError("result must be a validated IrrigationResult")
        validate_event(SUIZ_IRRIGATION_RESULT, result)
        _require_flag(is_synthetic)
        received = _utc_text(received_at)
        values = (result.bed, result.result, result.reason, result.run_ms, result.pulses)
        with closing(self._connect()) as connection, connection:
            inserted = connection.execute("""
                INSERT INTO irrigation_results (
                    req_id, is_synthetic, bed, result, reason, run_ms, pulses, received_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (req_id, is_synthetic) DO NOTHING
            """, (result.req_id, is_synthetic, *values, received)).rowcount
            if inserted == 1:
                return True
            existing = connection.execute("""
                SELECT bed, result, reason, run_ms, pulses FROM irrigation_results
                WHERE req_id = ? AND is_synthetic = ?
            """, (result.req_id, is_synthetic)).fetchone()
            if existing != values:
                raise ValueError(
                    f"req_id {result.req_id} already has a different irrigation result"
                )
            return False

    def save_safety(self, safety: Safety, *, received_at: datetime, is_synthetic: bool) -> None:
        if not isinstance(safety, Safety):
            raise ValueError("safety must be a validated Safety event")
        validate_event(SUIZ_SAFETY, safety)
        _require_flag(is_synthetic)
        received = _utc_text(received_at)
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                INSERT INTO safety_events (is_synthetic, bed, code, up_ms, received_at_utc)
                VALUES (?, ?, ?, ?, ?)
            """, (is_synthetic, safety.bed, safety.code, safety.up_ms, received))

    def read_results(self, *, is_synthetic: bool | None = False) -> list[StoredResult]:
        where, parameters = _filter(is_synthetic)
        return self._results(where + " ORDER BY received_at_utc, req_id", parameters)

    def result_for(self, req_id: int, *, is_synthetic: bool = False) -> StoredResult | None:
        """The result the MCU sent for one request, if it has arrived."""
        _require_flag(is_synthetic)
        rows = self._results(
            " WHERE req_id = ? AND is_synthetic = ?", (req_id, int(is_synthetic)),
        )
        return rows[0] if rows else None

    def read_safety(self, *, is_synthetic: bool | None = False) -> list[StoredSafety]:
        where, parameters = _filter(is_synthetic)
        query = (
            "SELECT bed, code, up_ms, received_at_utc, is_synthetic FROM safety_events"
            + where + " ORDER BY event_id"
        )
        with closing(self._connect()) as connection:
            return [
                StoredSafety(
                    safety=Safety(1, bed, code, up_ms),
                    received_at=datetime.fromisoformat(received),
                    is_synthetic=bool(synthetic),
                )
                for bed, code, up_ms, received, synthetic in connection.execute(query, parameters)
            ]

    def _results(self, clause: str, parameters: tuple) -> list[StoredResult]:
        query = (
            "SELECT req_id, bed, result, reason, run_ms, pulses, received_at_utc, is_synthetic"
            " FROM irrigation_results" + clause
        )
        with closing(self._connect()) as connection:
            return [
                StoredResult(
                    result=IrrigationResult(1, req_id, bed, result, reason, run_ms, pulses),
                    received_at=datetime.fromisoformat(received),
                    is_synthetic=bool(synthetic),
                )
                for req_id, bed, result, reason, run_ms, pulses, received, synthetic
                in connection.execute(query, parameters)
            ]
