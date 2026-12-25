"""Measured manual pours in the existing Suİz database (B2, #103)."""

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
            connection.execute("""
                INSERT INTO manual_waterings (bed, ml, watered_at_utc, is_synthetic)
                VALUES (?, ?, ?, 0)
            """, (pour.bed, pour.ml, pour.at.isoformat(timespec="microseconds")))
        return pour

    def read(self, bed: str) -> list[ManualWatering]:
        """Read real pours in time order, including databases from before B2."""
        if bed not in BEDS:
            raise ValueError("bed must be A or B")
        with closing(self._connect("ro")) as connection:
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'manual_waterings'"
            ).fetchone() is None:
                return []
            rows = connection.execute("""
                SELECT ml, watered_at_utc FROM manual_waterings
                WHERE bed = ? AND is_synthetic = 0
                ORDER BY watered_at_utc, watering_id
            """, (bed,))
            return [ManualWatering(bed, ml, datetime.fromisoformat(at)) for ml, at in rows]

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
