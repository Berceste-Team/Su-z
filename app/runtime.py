"""Run the real-data recorder inside the UNO Q App Lab Python environment."""

import argparse
from collections.abc import Sequence
import logging
from pathlib import Path
import signal
import sqlite3
from threading import Event, Thread

from app.control.heartbeat import HeartbeatSender, StopSignal
from app.ingest.bridge_adapter import (
    DEFAULT_STALE_AFTER_S,
    BridgeRecorder,
    BridgeTransport,
    board_bridge,
)
from app.storage.export_csv import run_nightly_export
from app.storage.sqlite import SQLiteMeasurementStore


DEFAULT_DATABASE = Path("/app/data/suiz.sqlite")
REGISTRATION_RETRY_S = 5
logger = logging.getLogger(__name__)


def run(
    database: Path,
    *,
    bridge: BridgeTransport,
    stop: StopSignal,
    stale_after_s: float = DEFAULT_STALE_AFTER_S,
    export_directory: Path | None = None,
) -> None:
    """Open the persistent store and receive real data until stopped."""
    database.parent.mkdir(parents=True, exist_ok=True)
    store = SQLiteMeasurementStore(database)
    store.initialize()
    recorder = BridgeRecorder(bridge, store.save, stale_after_s=stale_after_s)
    heartbeat = HeartbeatSender(recorder, healthy=recorder.healthy)

    export_stop = Event()
    export_thread = None
    if export_directory is not None:
        export_thread = Thread(
            target=run_nightly_export,
            args=(store, export_directory),
            kwargs={"stop": export_stop},
            name="daily-csv-export",
        )
        export_thread.start()

    logger.info("Recording real UNO Q measurements in %s", database.resolve())
    try:
        while not stop.is_set():
            try:
                recorder.start()
            except ValueError:
                # The SDK also reports competing handler ownership this way.
                raise
            except Exception as error:
                logger.warning(
                    "Bridge registration failed: %s. Retrying in %s seconds.",
                    error, REGISTRATION_RETRY_S,
                )
                stop.wait(REGISTRATION_RETRY_S)
            else:
                logger.info("Bridge handlers registered for suiz_reading and suiz_ambient")
                heartbeat.run(stop)
                break
    finally:
        try:
            recorder.close()
        finally:
            export_stop.set()
            if export_thread is not None:
                export_thread.join()
        logger.info("UNO Q recorder stopped")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--stale-after", type=float, default=DEFAULT_STALE_AFTER_S,
                        help="maximum age of a successful write per stream, in seconds")
    options = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    stop = Event()

    def request_stop(_signum, _frame) -> None:
        stop.set()

    previous = {
        sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        run(
            options.database, bridge=board_bridge(), stop=stop,
            stale_after_s=options.stale_after,
            export_directory=options.database.parent / "export",
        )
    except (ImportError, OSError, sqlite3.Error, ValueError) as error:
        logger.error("Cannot run the UNO Q recorder: %s", error)
        return 1
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
