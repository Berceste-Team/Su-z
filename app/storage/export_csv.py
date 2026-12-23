"""Export real measurements for a completed UTC day without blocking ingestion."""

import csv
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
import logging
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

from app.control.heartbeat import StopSignal
from app.storage.sqlite import SQLiteMeasurementStore


logger = logging.getLogger(__name__)
POLL_S = 60
METADATA = ("bed_id", "timestamp_utc", "source", "is_synthetic")


def export_day(store: SQLiteMeasurementStore, directory: Path, day: date) -> Path:
    """Write one UTC day's real data atomically, retaining all sensor channels."""
    if type(day) is not date:
        raise ValueError("day must be a date")
    start = datetime.combine(day, time.min, tzinfo=timezone.utc)
    records = store.read(start=start, end=start + timedelta(days=1))
    channels = sorted({channel for record in records for channel in record.sensors})
    if not directory.is_dir():
        directory.mkdir(parents=True)
        os.chmod(directory, 0o755)  # the runtime and the downloading user may differ (#72)
    path = directory / f"{day.isoformat()}.csv"

    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                dir=directory, suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            os.chmod(temporary, 0o644)  # a temporary file starts readable by its owner only
            writer = csv.writer(file)
            writer.writerow([*METADATA, *(f"sensor.{channel}" for channel in channels)])
            for record in records:
                writer.writerow([
                    record.bed_id,
                    record.timestamp.isoformat(timespec="microseconds"),
                    record.source,
                    "false",
                    *(record.sensors.get(channel) for channel in channels),
                ])
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def run_nightly_export(
    store: SQLiteMeasurementStore,
    directory: Path,
    *,
    stop: StopSignal,
    now: Callable[[], datetime] = _utc_now,
) -> None:
    """Export yesterday on startup and after UTC midnight; retry failed exports."""
    exported: date | None = None
    while not stop.is_set():
        day = now().astimezone(timezone.utc).date() - timedelta(days=1)
        if day != exported:
            try:
                path = export_day(store, directory, day)
            except (OSError, sqlite3.Error, ValueError):
                logger.exception("Daily CSV export failed for %s", day)
            else:
                exported = day
                logger.info("Daily CSV written to %s", path)
        stop.wait(POLL_S)
