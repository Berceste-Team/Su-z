"""Measured manual pours in the existing Suİz database (B2, #103).

A wrong entry is never deleted: it is marked cancelled and no longer read, so
the experiment's record shows what was entered and when it was corrected.
"""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
import sqlite3

from app.ingest.contract import BEDS
from app.policy.budget import Delivery
from app.storage.sqlite import BUSY_TIMEOUT_S


def _utc(at: datetime) -> datetime:
    if not isinstance(at, datetime) or at.utcoffset() is None:
        raise ValueError("a timezone-aware timestamp is required")
    return at.astimezone(timezone.utc)


@dataclass(frozen=True)
class ManualWatering:
    """A measured pour, independent of any recommendation or pump command."""

    bed: str
    ml: float
    at: datetime
    is_synthetic: bool = False

    def __post_init__(self) -> None:
        if self.bed not in BEDS:
            raise ValueError("bed must be A or B")
        if type(self.ml) not in (float, int) or not 0 < self.ml < float("inf"):
            raise ValueError("ml must be positive and finite")
        if self.is_synthetic is not False:
            raise ValueError("manual watering must be real")
        object.__setattr__(self, "at", _utc(self.at))


@dataclass(frozen=True)
class WateringHistory:
    """Inputs for WaterBudget and the soil settling interval at one decision time."""

    deliveries: tuple[Delivery, ...]
    last_watering: datetime | None


class SQLiteManualWateringLog:
    """Keep measured mL as the source of truth, including pours outside a budget."""

    def __init__(self, path: str | Path) -> None:
        self._uri = Path(path).resolve().as_uri()

    def _connect(self, mode: str) -> sqlite3.Connection:
        return sqlite3.connect(f"{self._uri}?mode={mode}", uri=True, timeout=BUSY_TIMEOUT_S)

    def record(self, bed: str, ml: float, *, at: datetime) -> ManualWatering:
        """Append one real pour, creating only the new table on first use."""
        pour = ManualWatering(bed, ml, at)
        with closing(self._connect("rw")) as connection, connection:
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'measurements'"
            ).fetchone() is None:
                raise ValueError("not a Suİz measurements database")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS manual_waterings (
                    watering_id INTEGER PRIMARY KEY,
                    bed TEXT NOT NULL CHECK (bed IN ('A', 'B')),
                    ml REAL NOT NULL CHECK (ml > 0),
                    watered_at_utc TEXT NOT NULL,
                    is_synthetic INTEGER NOT NULL CHECK (is_synthetic = 0)
                )
            """)
            self._insert(connection, pour)
        return pour

    @staticmethod
    def _insert(connection: sqlite3.Connection, pour: ManualWatering) -> None:
        connection.execute("""
            INSERT INTO manual_waterings (bed, ml, watered_at_utc, is_synthetic)
            VALUES (?, ?, ?, 0)
        """, (pour.bed, pour.ml, pour.at.isoformat(timespec="microseconds")))

    def cancel_last(self, bed: str, *, at: datetime) -> ManualWatering:
        """Cancel the bed's last entry (wrong bed, entered twice) and return it."""
        return self._replace_last(bed, None, at)[0]

    def correct_last(
        self, bed: str, ml: float, *, at: datetime,
    ) -> tuple[ManualWatering, ManualWatering]:
        """Replace the bed's last entry by one of ml with the same pour time; return both."""
        ManualWatering(bed, ml, at)  # a bad volume must not reach the database
        return self._replace_last(bed, ml, at)

    def _replace_last(
        self, bed: str, ml: float | None, at: datetime,
    ) -> tuple[ManualWatering, ManualWatering | None]:
        if bed not in BEDS:
            raise ValueError("bed must be A or B")
        cancelled_at = _utc(at).isoformat(timespec="microseconds")
        with closing(self._connect("rw")) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")  # two commands never take the same entry
            row = self._rows(connection, bed, "ORDER BY watering_id DESC LIMIT 1")
            if not row:
                raise ValueError(f"bed {bed} has no recorded pour")
            watering_id, old_ml, old_at = row[0]
            connection.execute("""
                CREATE TABLE IF NOT EXISTS manual_watering_cancellations (
                    watering_id INTEGER PRIMARY KEY REFERENCES manual_waterings (watering_id),
                    cancelled_at_utc TEXT NOT NULL
                )
            """)
            connection.execute("INSERT INTO manual_watering_cancellations VALUES (?, ?)",
                               (watering_id, cancelled_at))
            old = ManualWatering(bed, old_ml, datetime.fromisoformat(old_at))
            new = None if ml is None else ManualWatering(bed, ml, old.at)
            if new is not None:
                self._insert(connection, new)
        return old, new

    @staticmethod
    def _rows(connection: sqlite3.Connection, bed: str, order: str) -> list[tuple]:
        """The bed's entries that are not cancelled; none in a database from before B2."""
        tables = {name for name, in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "manual_waterings" not in tables:
            return []
        valid = ("" if "manual_watering_cancellations" not in tables else
                 "AND watering_id NOT IN (SELECT watering_id FROM manual_watering_cancellations)")
        return connection.execute(f"""
            SELECT watering_id, ml, watered_at_utc FROM manual_waterings
            WHERE bed = ? AND is_synthetic = 0 {valid} {order}
        """, (bed,)).fetchall()

    def read(self, bed: str) -> list[ManualWatering]:
        """Read real pours that are not cancelled, in time order."""
        if bed not in BEDS:
            raise ValueError("bed must be A or B")
        with closing(self._connect("ro")) as connection:
            rows = self._rows(connection, bed, "ORDER BY watered_at_utc, watering_id")
        return [ManualWatering(bed, ml, datetime.fromisoformat(at)) for _, ml, at in rows]

    def history(self, bed: str, *, area_m2: float, now: datetime) -> WateringHistory:
        """Convert actual pours to mm without using pump flow or pulse calibration."""
        if type(area_m2) not in (float, int) or not isfinite(area_m2) or area_m2 <= 0:
            raise ValueError("area_m2 must be positive and finite")
        cutoff = _utc(now)
        deliveries = tuple(
            Delivery(at=pour.at, bed=bed, mm=pour.ml / (1000 * area_m2),
                     backup=False, is_synthetic=False)
            for pour in self.read(bed) if pour.at <= cutoff
        )
        return WateringHistory(deliveries, deliveries[-1].at if deliveries else None)
