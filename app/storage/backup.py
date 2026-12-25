"""Daily backup of the whole SQLite database while the runtime keeps writing (#72).

The daily CSV holds measurements only. This copy also keeps commands,
decisions, MCU events and any table added later. Copying the live file with
scp can catch a write half done and give a broken file; SQLite's backup API
copies a consistent snapshot instead.

A backup is written to a temporary file in the backup folder, checked with
integrity_check and for every table of the source, and only then renamed to
suiz-YYYY-MM-DD.sqlite (UTC day). The newest KEEP_DAYS backups are kept. With
too little free space the backup is skipped and the old ones stay. One backup
is made per UTC day: a restart later that day keeps the day's backup, so a
problem that appeared since then cannot replace it.
"""

from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from app.control.heartbeat import StopSignal

logger = logging.getLogger(__name__)
KEEP_DAYS = 14  # E5 lasts 11 days (#104): the whole experiment stays on the board
FREE_RESERVE_BYTES = 256 * 1024 * 1024  # room left for the database and logs after a backup
POLL_S = 60
RETRY_AFTER = timedelta(hours=1)  # after a failure; a full disk must not flood the log
SOURCE_TIMEOUT_S = 20  # wait for a write in progress, as the runtime's own writes do
_NAME = re.compile(r"suiz-\d{4}-\d{2}-\d{2}\.sqlite")
_TEMPORARY = ".suiz-backup-"


def _tables(connection: sqlite3.Connection) -> set[str]:
    return {name for name, in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def _copy(source: sqlite3.Connection, target: sqlite3.Connection) -> None:
    # One step: other connections' writes in the middle would restart a stepped copy.
    source.backup(target)


def _integrity(connection: sqlite3.Connection) -> str:
    return "; ".join(row for row, in connection.execute("PRAGMA integrity_check"))


def _remove(path: Path) -> None:
    """Remove a file of ours; one that cannot be removed is logged, not fatal."""
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        logger.warning("Could not remove %s: %s", path, error)


def _sync_directory(directory: Path) -> None:
    if os.name == "nt":  # Windows cannot open a directory; the board runs Linux
        return
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def backup_database(source: Path, directory: Path, day: date) -> Path:
    """Write and check one backup of source; return its path.

    Raises sqlite3.Error if the source cannot be read or the copy fails a
    check, and OSError if the copy cannot be written. A previous backup of
    the same day is replaced only by a checked one.
    """
    if type(day) is not date:
        raise ValueError("day must be a date")
    if not directory.is_dir():
        directory.mkdir(parents=True)
        os.chmod(directory, 0o755)  # the board's user must enter it to download a backup
    for leftover in directory.glob(_TEMPORARY + "*"):  # from an interrupted backup
        _remove(leftover)
    # Read only: a missing database is an error and never created here.
    uri = Path(source).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=SOURCE_TIMEOUT_S)) as reader:
        tables = _tables(reader)
        size = Path(source).stat().st_size
        free = shutil.disk_usage(directory).free
        if free < size + FREE_RESERVE_BYTES:
            raise OSError(f"not enough free space for a backup: {free} bytes free, "
                          f"{size + FREE_RESERVE_BYTES} needed")
        descriptor, name = tempfile.mkstemp(prefix=_TEMPORARY, suffix=".tmp", dir=directory)
        os.close(descriptor)
        temporary = Path(name)
        try:
            os.chmod(temporary, 0o644)  # the board's user downloads it; the runtime may differ
            with closing(sqlite3.connect(temporary)) as writer:
                _copy(reader, writer)
                result = _integrity(writer)
                if result != "ok":
                    raise sqlite3.DatabaseError(f"backup failed integrity_check: {result}")
                missing = sorted(tables - _tables(writer))
                if missing:
                    raise sqlite3.DatabaseError(f"backup lacks tables: {', '.join(missing)}")
            path = directory / f"suiz-{day.isoformat()}.sqlite"
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                _remove(temporary)
    _sync_directory(directory)
    backups = sorted(entry for entry in directory.iterdir() if _NAME.fullmatch(entry.name))
    for old in backups[:-KEEP_DAYS]:
        _remove(old)
    return path


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def run_daily_backup(
    source: Path,
    directory: Path,
    *,
    stop: StopSignal,
    now: Callable[[], datetime] = _utc_now,
) -> None:
    """Back up once per UTC day, at start if needed; retry a failure an hour later.

    Any error is logged and retried: the thread must not end silently.
    """
    done: date | None = None
    retry_at: datetime | None = None
    while not stop.is_set():
        moment = now().astimezone(timezone.utc)
        day = moment.date()
        if day != done and (directory / f"suiz-{day.isoformat()}.sqlite").exists():
            done = day  # made earlier today, before a restart
        if day != done and (retry_at is None or moment >= retry_at):
            try:
                path = backup_database(source, directory, day)
            except Exception:
                retry_at = moment + RETRY_AFTER
                logger.exception("Database backup failed; next try at %s UTC",
                                 f"{retry_at:%Y-%m-%d %H:%M}")
            else:
                done, retry_at = day, None
                logger.info("Database backup written to %s", path)
        stop.wait(POLL_S)
