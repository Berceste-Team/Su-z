"""Local SQLite log of Python → MCU commands and their immediate answers."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.ingest.contract import REQ_ID_MAX
from app.storage.sqlite import BUSY_TIMEOUT_S


@dataclass(frozen=True)
class CommandRecord:
    """One command as sent, with the MCU answer or the failure, if known yet."""

    req_id: int
    kind: str
    bed: str
    target_pulses: int | None
    max_run_s: int | None
    sent_at: datetime
    is_synthetic: bool
    answer: str | None
    error: str | None


class SQLiteCommandLog:
    """Persist commands so that req_id never repeats, even after a restart.

    req_id is the row id. AUTOINCREMENT keeps a deleted id from coming back.
    A row is written before the Bridge call; answer and error both None
    means the call has not returned (or the process died during it).
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path).resolve()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=BUSY_TIMEOUT_S)

    def initialize(self) -> None:
        """Create the command table if it does not already exist."""
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS commands (
                    req_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    bed TEXT NOT NULL,
                    target_pulses INTEGER,
                    max_run_s INTEGER,
                    sent_at_utc TEXT NOT NULL,
                    is_synthetic INTEGER NOT NULL CHECK (is_synthetic IN (0, 1)),
                    answer TEXT,
                    error TEXT
                )
            """)

    def reserve(
        self,
        *,
        kind: str,
        bed: str,
        target_pulses: int | None,
        max_run_s: int | None,
        sent_at: datetime,
        is_synthetic: bool,
    ) -> int:
        """Write a pending command and return its new req_id."""
        if not isinstance(sent_at, datetime) or sent_at.utcoffset() is None:
            raise ValueError("sent_at must be a timezone-aware datetime")
        if type(is_synthetic) is not bool:
            raise ValueError("is_synthetic must be a boolean")
        timestamp = sent_at.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute("""
                INSERT INTO commands (
                    kind, bed, target_pulses, max_run_s, sent_at_utc, is_synthetic
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (kind, bed, target_pulses, max_run_s, timestamp, is_synthetic))
            req_id = cursor.lastrowid
            if req_id > REQ_ID_MAX:
                connection.rollback()
                raise ValueError("req_id would exceed the 32-bit range of the MCU")
            return req_id

    def record_result(self, req_id: int, *, answer: str | None, error: str | None) -> None:
        """Store the MCU answer, or the reason no valid answer arrived."""
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "UPDATE commands SET answer = ?, error = ? WHERE req_id = ?",
                (answer, error, req_id),
            )

    def read(self, *, is_synthetic: bool | None = False) -> list[CommandRecord]:
        """Read commands in req_id order; real ones by default (#39 decision).

        Pass is_synthetic=True for synthetic commands or None for both kinds.
        """
        if is_synthetic is not None and type(is_synthetic) is not bool:
            raise ValueError("is_synthetic must be a boolean or None")
        query = """
            SELECT req_id, kind, bed, target_pulses, max_run_s, sent_at_utc,
                   is_synthetic, answer, error
            FROM commands
        """
        parameters: tuple[int, ...] = ()
        if is_synthetic is not None:
            query += " WHERE is_synthetic = ?"
            parameters = (int(is_synthetic),)
        query += " ORDER BY req_id"
        with closing(self._connect()) as connection:
            return [
                CommandRecord(
                    req_id=req_id,
                    kind=kind,
                    bed=bed,
                    target_pulses=target_pulses,
                    max_run_s=max_run_s,
                    sent_at=datetime.fromisoformat(sent_at),
                    is_synthetic=bool(synthetic),
                    answer=answer,
                    error=error,
                )
                for req_id, kind, bed, target_pulses, max_run_s, sent_at, synthetic, answer, error
                in connection.execute(query, parameters)
            ]
