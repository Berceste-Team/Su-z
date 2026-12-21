"""Local SQLite log of the operating mode: normal or measurement-only (#81).

In measurement-only mode the runtime records, beats and exports as usual but
sends no automatic irrigation request. Every change is kept with its time, so
the mode survives a restart and the record shows when it was active. Without
any change the mode is normal.
"""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


def _utc(name: str, value: object) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class ModeChange:
    changed_at: datetime
    measurement_only: bool


class SQLiteModeLog:
    """Keep every mode change; the last one is the current mode."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path).resolve()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path)

    def initialize(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS mode_changes (
                    change_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    changed_at_utc TEXT NOT NULL,
                    measurement_only INTEGER NOT NULL CHECK (measurement_only IN (0, 1))
                )
            """)

    def set_measurement_only(self, value: bool, *, at: datetime) -> bool:
        """Store a change and return True, or return False if the mode is already set."""
        if type(value) is not bool:
            raise ValueError("value must be a boolean")
        changed_at = _utc("at", at).isoformat(timespec="microseconds")
        if self.measurement_only() is value:
            return False
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO mode_changes (changed_at_utc, measurement_only) VALUES (?, ?)",
                (changed_at, value),
            )
        return True

    def read(self) -> list[ModeChange]:
        """All changes in the order they were made."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT changed_at_utc, measurement_only FROM mode_changes ORDER BY change_id"
            ).fetchall()
        return [ModeChange(datetime.fromisoformat(at), bool(value)) for at, value in rows]

    def measurement_only(self) -> bool:
        changes = self.read()
        return bool(changes) and changes[-1].measurement_only

    def measurement_only_during(self, start: datetime, end: datetime) -> bool:
        """Whether the mode was active at any time from start to end."""
        start, end = _utc("start", start), _utc("end", end)
        changes = self.read()
        return any(
            change.measurement_only and change.changed_at <= end
            and (following is None or following.changed_at > start)
            for change, following in zip(changes, [*changes[1:], None])
        )
