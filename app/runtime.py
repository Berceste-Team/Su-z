"""Run Suİz inside the UNO Q App Lab Python environment.

The runtime records real measurements and the MCU's irrigation results and
safety events, sends the heartbeat, and runs the decision loop: bed A's
timer and bed B's rule with its sensor-fault backup dose (#34). In
measurement-only mode (app/mode.py, #81) the loop asks for no irrigation.
In advisory mode (settings [control], B2, #103) the policies get no sender,
so no irrigation request can reach the MCU: bed A's slots and bed B's rule
advise a dose to pour by hand, and recorded pours count as bed B's water.
"""

import argparse
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime, timezone
from functools import partial
import logging
from pathlib import Path
import signal
import sqlite3
from threading import Event, Thread

from app.control.commands import CommandSender
from app.control.heartbeat import HeartbeatSender, StopSignal
from app.ingest.calibration import calibrated_soil, pulses_to_liters
from app.ingest.contract import HEARTBEAT_PERIOD_S
from app.ingest.bridge_adapter import (
    BridgeEventRecorder,
    BridgeRecorder,
    BridgeTransport,
    board_bridge,
)
from app.policy.loop import run_policies
from app.policy.rules import BedBRule
from app.policy.timer import BedTimer
from app.settings import DEFAULT_SETTINGS, Settings, load_settings
from app.storage.backup import run_daily_backup
from app.storage.commands import SQLiteCommandLog
from app.storage.decisions import SQLiteDecisionLog
from app.storage.events import SQLiteEventLog
from app.storage.manual_watering import SQLiteManualWateringLog
from app.storage.measurement import Measurement
from app.storage.mode import SQLiteModeLog
from app.storage.export_csv import run_nightly_export
from app.storage.sqlite import SQLiteMeasurementStore


DEFAULT_DATABASE = Path("/app/data/suiz.sqlite")
REGISTRATION_RETRY_S = 5
DECISION_LOOP_JOIN_S = 30
# A request goes out only after a heartbeat in the last two periods (#68 review).
READY_HEARTBEAT_S = 2 * HEARTBEAT_PERIOD_S
logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ready_to_irrigate(recorder: BridgeRecorder, heartbeat: HeartbeatSender) -> bool:
    """Fresh writes from A, B and ENV, and a heartbeat sent in the last two periods."""
    return recorder.healthy() and heartbeat.sent_within(READY_HEARTBEAT_S)


def always_ready() -> bool:
    """Advisory mode (B2, #103): no request can be sent, so no gate holds an advice."""
    return True


def run(
    database: Path,
    *,
    bridge: BridgeTransport,
    stop: StopSignal,
    stale_after_s: float | None = None,
    ambient_stale_after_s: float | None = None,
    settings: Settings | None = None,
    utcnow: Callable[[], datetime] = _utc_now,
    export_directory: Path | None = None,
    backup_directory: Path | None = None,
) -> None:
    """Open the persistent stores, then receive, decide and beat until stopped."""
    if settings is None:
        settings = load_settings()
    database.parent.mkdir(parents=True, exist_ok=True)
    store = SQLiteMeasurementStore(database)
    store.initialize()
    events = SQLiteEventLog(database)
    events.initialize()
    commands = SQLiteCommandLog(database)
    commands.initialize()
    decisions = SQLiteDecisionLog(database)
    decisions.initialize()
    modes = SQLiteModeLog(database)
    modes.initialize()
    if modes.measurement_only():
        if settings.advisory:
            logger.warning(
                "Mode: measurement-only; B2 watering advice and keepalive restarts are paused")
        else:
            logger.warning("Mode: measurement-only; no automatic irrigation request is sent")
    else:
        logger.info("Mode: normal")

    calibrations = settings.probe_calibrations

    def save_measurement(measurement: Measurement) -> bool:
        measurement = calibrated_soil(measurement, calibrations)
        if measurement.bed_id in settings.hydraulics:
            sensors = dict(measurement.sensors)
            # Keep the MCU's cumulative pulse counter and derive its volume in liters.
            sensors["flow_liters_total"] = pulses_to_liters(
                sensors["flow_pulses_total"],
                pulses_per_liter=settings.hydraulics[measurement.bed_id].pulses_per_liter,
            )
            measurement = replace(measurement, sensors=sensors)
        return store.save(measurement)

    if stale_after_s is None:
        stale_after_s = settings.bed_stale_after_s
    if ambient_stale_after_s is None:
        ambient_stale_after_s = settings.ambient_stale_after_s
    recorder = BridgeRecorder(
        bridge, save_measurement, stale_after_s=stale_after_s,
        ambient_stale_after_s=ambient_stale_after_s,
    )
    logger.info("Measurement freshness limits: A/B=%s s, ENV=%s s",
                stale_after_s, ambient_stale_after_s)
    event_recorder = BridgeEventRecorder(bridge, events, utcnow=utcnow)
    heartbeat = HeartbeatSender(recorder, healthy=recorder.healthy)
    advisory = settings.advisory
    if advisory:
        # B2 (#103): there are no pumps and no sender, so nothing can ask the MCU to water.
        sender = None
        logger.warning("Settings: advisory mode (B2, #103); no irrigation request is sent "
                       "to the MCU, water is poured by hand and recorded")
    else:
        sender = CommandSender(bridge, commands, is_synthetic=False, clock=utcnow)
    manual = SQLiteManualWateringLog(database)
    timer = BedTimer(
        bed=settings.timer_bed,
        schedule=settings.timer,
        hydraulics=settings.hydraulics[settings.timer_bed],
        sender=sender,
        decisions=decisions,
        events=events,
        modes=modes,
        is_synthetic=False,
        advisory=advisory,
        manual=manual,
    )
    bed_b = BedBRule(
        config=settings.bed_b,
        hydraulics=settings.hydraulics["B"],
        store=store,
        events=events,
        commands=commands,
        decisions=decisions,
        modes=modes,
        sender=sender,
        backup=BedTimer(
            bed="B",
            schedule=settings.schedule_for("B"),
            hydraulics=settings.hydraulics["B"],
            sender=sender,
            decisions=decisions,
            events=events,
            modes=modes,
            policy="backup_dose",
            is_synthetic=False,
            advisory=advisory,
        ),
        is_synthetic=False,
        # Recorded pours are bed B's water in both modes (B2, #103).
        manual=manual,
        advisory=advisory,
    )
    policies = (timer, bed_b)
    if settings.bed_b.threshold_pct is None:
        logger.warning("Bed B has no moisture threshold yet (E1 pending); "
                       "its rule gives no water and no advice")
    decision_stop = Event()
    decision_loop = Thread(
        target=run_policies,
        args=(policies,),
        kwargs={
            "stop": decision_stop,
            "period_s": settings.decision_period_s,
            "utcnow": utcnow,
            # The gate keeps requests from the MCU while Python is unhealthy (#68 review).
            # Advisory mode sends none, so an advice never waits for the DHT22 or the
            # link: bed A's comes at its slot, and bed B's rule checks its own readings.
            "ready": (always_ready if advisory
                      else partial(ready_to_irrigate, recorder, heartbeat)),
        },
        name="decision-loop",
        daemon=True,
    )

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
    backup_thread = None
    if backup_directory is not None:
        backup_thread = Thread(
            target=run_daily_backup,
            args=(database, backup_directory),
            kwargs={"stop": export_stop},
            name="daily-database-backup",
        )
        backup_thread.start()

    logger.info("Recording real UNO Q data in %s", database.resolve())
    try:
        while not stop.is_set():
            try:
                recorder.start()
                event_recorder.start()
            except ValueError:
                # The SDK also reports competing handler ownership this way.
                raise
            except Exception as error:
                recorder.close()
                logger.warning(
                    "Bridge registration failed: %s. Retrying in %s seconds.",
                    error, REGISTRATION_RETRY_S,
                )
                stop.wait(REGISTRATION_RETRY_S)
            else:
                logger.info("Bridge handlers registered; decision loop every %s s",
                            settings.decision_period_s)
                decision_loop.start()
                heartbeat.run(stop)
                break
    finally:
        try:
            # Stop deciding before the handlers go, so no request is left without its result.
            decision_stop.set()
            if decision_loop.is_alive():
                decision_loop.join(DECISION_LOOP_JOIN_S)
                if decision_loop.is_alive():
                    logger.error("Decision loop did not stop within %s s", DECISION_LOOP_JOIN_S)
            event_recorder.close()
            recorder.close()
        finally:
            export_stop.set()
            for worker in (export_thread, backup_thread):
                if worker is not None:
                    worker.join()
        logger.info("UNO Q runtime stopped")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument("--stale-after", type=float,
                        help="override A/B maximum successful write age (seconds)")
    parser.add_argument("--ambient-stale-after", type=float,
                        help="override ENV maximum successful write age (seconds)")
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
            ambient_stale_after_s=options.ambient_stale_after,
            settings=load_settings(options.settings),
            export_directory=options.database.parent / "export",
            backup_directory=options.database.parent / "backup",
        )
    except (ImportError, OSError, sqlite3.Error, ValueError) as error:
        logger.error("Cannot run the UNO Q runtime: %s", error)
        return 1
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
