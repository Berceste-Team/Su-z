"""Record validated UNO Q measurements and MCU events through the Arduino Bridge."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from functools import partial
import logging
from math import isfinite
import sqlite3
from threading import Lock
import time
from typing import Protocol

from app.control.heartbeat import NotifyBridge
from app.storage.events import SQLiteEventLog
from app.storage.measurement import Measurement

from .contract import (
    Ambient,
    BEDS,
    SUIZ_AMBIENT,
    SUIZ_IRRIGATION_RESULT,
    SUIZ_READING,
    SUIZ_SAFETY,
    VERSION,
    validate_event,
)
from .mock_adapter import v1_to_measurement


logger = logging.getLogger(__name__)
DEFAULT_STALE_AFTER_S = 90
# DHT can be deferred for a full 60 s pump run in addition to its 60 s period.
DEFAULT_AMBIENT_STALE_AFTER_S = 150


class BridgeTransport(NotifyBridge, Protocol):
    def call(self, name: str, *args: object) -> object: ...

    def provide(self, name: str, handler: Callable[..., None]) -> None: ...

    def unprovide(self, name: str) -> None: ...


def board_bridge() -> BridgeTransport:
    """Load the App Lab SDK only for the on-board runtime."""
    from arduino.app_utils import Bridge

    return Bridge


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class BridgeRecorder:
    """Save real messages and expose recent ingress and write health.

    The MCU has no UTC timestamp or boot ID. For a retry of the latest frame
    on a stream, reuse its receipt time and let SQLite check the payload.
    Freshness advances only after a new row is committed.
    """

    def __init__(
        self,
        bridge: BridgeTransport,
        save: Callable[[Measurement], bool],
        *,
        stale_after_s: float = DEFAULT_STALE_AFTER_S,
        ambient_stale_after_s: float = DEFAULT_AMBIENT_STALE_AFTER_S,
        utcnow: Callable[[], datetime] = _utc_now,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        for name, value in (("stale_after_s", stale_after_s),
                            ("ambient_stale_after_s", ambient_stale_after_s)):
            if type(value) not in (int, float) or not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a positive finite duration")
        self._bridge = bridge
        self._save = save
        self._max_age_by_bed = dict.fromkeys(BEDS, stale_after_s)
        self._max_age_by_bed["ENV"] = ambient_stale_after_s
        self._utcnow = utcnow
        self._monotonic = monotonic
        self._write_lock = Lock()
        self._health_lock = Lock()
        self._active = False
        self._registered: list[str] = []
        self._latest: dict[str, Measurement] = {}
        self._saved_at: dict[str, float] = {}

    def start(self) -> None:
        """Install handlers. The Arduino SDK re-registers them on reconnect."""
        with self._health_lock:
            self._active = True
        try:
            for name in (SUIZ_READING, SUIZ_AMBIENT):
                self._bridge.provide(name, partial(self._receive, name))
                self._registered.append(name)
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        """Wait for an in-flight write and turn off handlers and health."""
        with self._write_lock, self._health_lock:
            self._active = False
            self._saved_at.clear()
        while self._registered:
            name = self._registered.pop()
            try:
                self._bridge.unprovide(name)
            except Exception:
                logger.exception("Could not unregister Bridge handler %s", name)

    def _receive(self, name: str, *args: object) -> None:
        received_at = self._monotonic()
        try:
            measurement = v1_to_measurement(
                {
                    "name": name,
                    "args": args,
                    "timestamp": self._utcnow().isoformat(),
                    "is_synthetic": False,
                },
                source="uno-q-bridge",
            )
        except ValueError as error:
            logger.warning("Rejected Bridge message %s: %s", name, error)
            return

        sensors = {**measurement.sensors, "v": VERSION}
        if name == SUIZ_AMBIENT:
            sensors["dht_st"] = Ambient(*args).dht_st

        bed = measurement.bed_id
        with self._write_lock:
            with self._health_lock:
                if not self._active:
                    return
            previous = self._latest.get(bed)
            if previous is not None and (
                sensors["seq"], sensors["up_ms"]
            ) == (previous.sensors["seq"], previous.sensors["up_ms"]):
                measurement = replace(measurement, timestamp=previous.timestamp, sensors=sensors)
            else:
                measurement = replace(measurement, sensors=sensors)
            try:
                inserted = self._save(measurement)
            except Exception as error:
                # A SQLite write failure leaves the last committed frame valid until it expires.
                # Identity conflicts and unexpected errors still invalidate recorder health.
                if not isinstance(error, sqlite3.Error):
                    with self._health_lock:
                        self._saved_at.clear()
                logger.exception("Could not store Bridge message %s for bed %s", name, bed)
                return

            self._latest[bed] = measurement
            if inserted:
                with self._health_lock:
                    self._saved_at[bed] = received_at

        if inserted:
            logger.info("Stored real measurement: bed=%s seq=%s", bed, sensors["seq"])

    def healthy(self) -> bool:
        """Require a recent successful write from each bed and the ambient stream.

        Ambient telemetry has its own allowance for MCU DHT deferral during
        irrigation. All streams still require an initial successful write.
        """
        # Checking freshness must not wait for SQLite to finish writing.
        with self._health_lock:
            now = self._monotonic()
            return self._active and all(
                bed in self._saved_at and now - self._saved_at[bed] < max_age
                for bed, max_age in self._max_age_by_bed.items()
            )

    def notify(self, name: str, *args: object) -> None:
        """Forward heartbeat notifications and invalidate health on send errors."""
        try:
            self._bridge.notify(name, *args)
        except Exception:
            with self._health_lock:
                self._saved_at.clear()
            raise


class BridgeEventRecorder:
    """Save the MCU's suiz_irrigation_result and suiz_safety messages (§4.3, §4.5).

    Every message is validated, stamped with its UTC receipt time and stored as
    real data. A bad message or a storage failure is logged; nothing is raised
    back into the Bridge.
    """

    def __init__(
        self,
        bridge: BridgeTransport,
        events: SQLiteEventLog,
        *,
        utcnow: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._bridge = bridge
        self._events = events
        self._utcnow = utcnow
        self._lock = Lock()
        self._active = False
        self._registered: list[str] = []

    def start(self) -> None:
        with self._lock:
            self._active = True
        try:
            for name in (SUIZ_IRRIGATION_RESULT, SUIZ_SAFETY):
                self._bridge.provide(name, partial(self._receive, name))
                self._registered.append(name)
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._active = False
        while self._registered:
            name = self._registered.pop()
            try:
                self._bridge.unprovide(name)
            except Exception:
                logger.exception("Could not unregister Bridge handler %s", name)

    def _receive(self, name: str, *args: object) -> None:
        received_at = self._utcnow()
        try:
            event = validate_event(name, args)
        except ValueError as error:
            logger.warning("Rejected Bridge message %s: %s", name, error)
            return
        with self._lock:
            if not self._active:
                return
            try:
                if name == SUIZ_IRRIGATION_RESULT:
                    self._events.save_result(event, received_at=received_at, is_synthetic=False)
                else:
                    self._events.save_safety(event, received_at=received_at, is_synthetic=False)
            except Exception:
                logger.exception("Could not store Bridge message %s: %s", name, args)
                return
        logger.info("Stored MCU message %s: %s", name, args)
