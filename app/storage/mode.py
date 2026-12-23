"""Local SQLite log of the operating mode: normal or measurement-only (#81).

In measurement-only mode the runtime records, beats and exports as usual but
sends no automatic irrigation request. Every change is kept with its time, so
the mode survives a restart and the record shows when it was active. Without
any change the mode is normal.

A mode change and the sending of an automatic request take the same lock, also
across processes (Hilal's review of #83): once a change to measurement-only is
stored, no request is on its way and none follows. The lock is an exclusive
transaction on a separate, empty SQLite file, so the measurements database is
never locked during a Bridge call and a crashed process frees the lock. Do not
delete that file while the runtime is on.
"""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.storage.sqlite import BUSY_TIMEOUT_S

# A send holds the lock while it reads the mode, which may wait BUSY_TIMEOUT_S
# during a backup (#72), and while it calls the Bridge.
LOCK_TIMEOUT_S = BUSY_TIMEOUT_S + 30


class MeasurementOnlyActive(Exception):
    """An automatic request was refused because measurement-only mode is on."""

    def __init__(self) -> None:
        super().__init__("measurement-only mode")


class NormalModeActive(Exception):
    """A supervised request was refused because automatic irrigation is on."""

    def __init__(self) -> None:
        super().__init__("not in measurement-only mode")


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
        self._lock_path = self._path.with_name(self._path.name + ".mode-lock")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=BUSY_TIMEOUT_S)

    def initialize(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS mode_changes (
                    change_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    changed_at_utc TEXT NOT NULL,
                    measurement_only INTEGER NOT NULL CHECK (measurement_only IN (0, 1))
                )
            """)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """Hold the lock shared by mode changes and automatic requests.

        Raises sqlite3.OperationalError if it stays taken for LOCK_TIMEOUT_S or
        the lock file cannot be written.
        """
        try:
            self._lock_path.touch(exist_ok=False)
            self._lock_path.chmod(0o666)  # the container and the board's user may differ
        except FileExistsError:
            pass
        connection = sqlite3.connect(self._lock_path, timeout=LOCK_TIMEOUT_S, isolation_level=None)
        with closing(connection):  # closing ends the transaction and frees the lock
            connection.execute("BEGIN EXCLUSIVE")
            # On a read-only file SQLite begins without an exclusive lock and without an
            # error; a write, undone when the connection closes, reveals it.
            connection.execute("PRAGMA user_version = 1")
            yield

    @contextmanager
    def sending(self, *, since: datetime | None = None) -> Iterator[None]:
        """Send one automatic request inside this block; the mode cannot change meanwhile.

        Raises MeasurementOnlyActive, before the block runs, if the mode is on
        or, with since, was on at any time from then: a short maintenance that
        is already over still cancels a dose decided before it.
        """
        with self._locked():
            if self.measurement_only() or (
                since is not None and self.measurement_only_during(since)
            ):
                raise MeasurementOnlyActive()
            yield

    @contextmanager
    def supervised(self) -> Iterator[None]:
        """Send one supervised request inside this block, only in measurement-only mode.

        Raises NormalModeActive before the block runs. The mode cannot change meanwhile.
        """
        with self._locked():
            if not self.measurement_only():
                raise NormalModeActive()
            yield

    def set_measurement_only(self, value: bool, *, at: datetime | None = None) -> bool:
        """Store a change and return True, or return False if the mode is already set.

        Waits for a request that is being sent. at defaults to the time after that wait.
        """
        if type(value) is not bool:
            raise ValueError("value must be a boolean")
        if at is not None:
            at = _utc("at", at)
        with self._locked():
            if self.measurement_only() is value:
                return False
            changed_at = (at or datetime.now(timezone.utc)).isoformat(timespec="microseconds")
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

    def measurement_only_during(self, start: datetime, end: datetime | None = None) -> bool:
        """Whether the mode was active at any time from start to end (or until now)."""
        start = _utc("start", start)
        end = None if end is None else _utc("end", end)
        changes = self.read()
        return any(
            change.measurement_only and (end is None or change.changed_at <= end)
            and (following is None or following.changed_at > start)
            for change, following in zip(changes, [*changes[1:], None])
        )
