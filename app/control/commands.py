"""Send suiz_irrigate and suiz_reset_lock to the MCU (yazılım planı §4.4).

The Bridge is passed in, so this module runs and is tested without the board.
On the UNO Q the runtime passes arduino.app_utils.Bridge; tests pass a fake.
Python never drives the pump: it only asks, and the MCU safety rules decide.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from app.ingest.contract import (
    BEDS,
    IRRIGATE_REJECT_CODES,
    REQ_ID_MAX,
    RESET_LOCK_ANSWERS,
    SUIZ_IRRIGATE,
    SUIZ_RESET_LOCK,
    VERSION,
)
from app.storage.commands import SQLiteCommandLog

IRRIGATE = "irrigate"
RESET_LOCK = "reset_lock"
NOT_SENT = "not sent"  # error prefix of a logged command that never reached the Bridge
_ANSWERS = {
    IRRIGATE: IRRIGATE_REJECT_CODES | {"OK"},
    RESET_LOCK: RESET_LOCK_ANSWERS,
}


class Bridge(Protocol):
    def call(self, name: str, *args: object) -> object: ...


def _require_bed(bed: object) -> None:
    if bed not in BEDS:
        raise ValueError(f"bed must be one of {BEDS}")


def _require_positive_int(field: str, value: object) -> None:
    if type(value) is not int or not 0 < value <= REQ_ID_MAX:
        raise ValueError(f"{field} must be a positive 32-bit integer")


@dataclass(frozen=True)
class IrrigationRequest:
    """One suiz_irrigate request; volume is already converted to pulses (§4.4 rule 1)."""

    bed: str
    target_pulses: int
    max_run_s: int

    def __post_init__(self) -> None:
        _require_bed(self.bed)
        _require_positive_int("target_pulses", self.target_pulses)
        _require_positive_int("max_run_s", self.max_run_s)


@dataclass(frozen=True)
class CommandOutcome:
    """What happened to one command. answer is None when no valid answer came."""

    req_id: int
    kind: str
    answer: str | None
    error: str | None

    @property
    def accepted(self) -> bool:
        return self.answer == "OK"

    @property
    def retry_allowed(self) -> bool:
        """Only BUSY may be asked again, in a later decision period (§4.4 rule 4)."""
        return self.answer == "BUSY"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CommandSender:
    """Log each command, send it once over the Bridge, then log the answer.

    A Bridge failure or an unexpected answer is recorded and never retried:
    the MCU may already have the request, and a resend could water twice.
    """

    def __init__(
        self,
        bridge: Bridge,
        log: SQLiteCommandLog,
        *,
        is_synthetic: bool,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if type(is_synthetic) is not bool:
            raise ValueError("is_synthetic must be a boolean")
        self._bridge = bridge
        self._log = log
        self._is_synthetic = is_synthetic
        self._clock = clock

    @property
    def is_synthetic(self) -> bool:
        """Whether the commands this sender logs are synthetic."""
        return self._is_synthetic

    @property
    def log(self) -> SQLiteCommandLog:
        """The command log this sender writes to."""
        return self._log

    def irrigate(
        self,
        request: IrrigationRequest,
        *,
        before_send: Callable[[int], None] | None = None,
        gate: Callable[[], AbstractContextManager[None]] | None = None,
    ) -> CommandOutcome:
        """Log, send once and log the answer.

        before_send(req_id) runs after the command is logged and before the
        Bridge call, e.g. to link the command to its decision. The Bridge call
        then runs inside gate(), which may refuse it, e.g. in measurement-only
        mode (#81). If either raises, nothing is sent: the command is marked
        "not sent" and the error raised.
        """
        if not isinstance(request, IrrigationRequest):
            raise ValueError("request must be an IrrigationRequest")
        req_id = self._reserve(IRRIGATE, request.bed, request.target_pulses, request.max_run_s)
        call = (SUIZ_IRRIGATE, VERSION, req_id, request.bed, request.target_pulses,
                request.max_run_s)
        try:
            if before_send is not None:
                before_send(req_id)
            with gate() if gate is not None else nullcontext():
                reply = self._ask(IRRIGATE, call)
        except Exception as failure:  # _ask itself never raises
            self._log.record_result(
                req_id, answer=None, error=f"{NOT_SENT}: {type(failure).__name__}: {failure}")
            raise
        return self._record(req_id, IRRIGATE, *reply)

    def reset_lock(self, bed: str) -> CommandOutcome:
        """Clear a bed's lock. Call only on a user's request (§4.4)."""
        _require_bed(bed)
        req_id = self._reserve(RESET_LOCK, bed, None, None)
        return self._record(
            req_id, RESET_LOCK, *self._ask(RESET_LOCK, (SUIZ_RESET_LOCK, VERSION, bed)))

    def _reserve(
        self, kind: str, bed: str, target_pulses: int | None, max_run_s: int | None,
    ) -> int:
        return self._log.reserve(
            kind=kind,
            bed=bed,
            target_pulses=target_pulses,
            max_run_s=max_run_s,
            sent_at=self._clock(),
            is_synthetic=self._is_synthetic,
        )

    def _ask(self, kind: str, call: tuple) -> tuple[str | None, str | None]:
        """Call the Bridge once; return the answer or the error. Never raises."""
        try:
            reply = self._bridge.call(*call)
        except Exception as failure:  # any Bridge failure: record it, never resend
            return None, f"bridge call failed: {type(failure).__name__}: {failure}"
        if isinstance(reply, str) and reply in _ANSWERS[kind]:
            return reply, None
        return None, f"unexpected answer: {reply!r}"

    def _record(
        self, req_id: int, kind: str, answer: str | None, error: str | None,
    ) -> CommandOutcome:
        self._log.record_result(req_id, answer=answer, error=error)
        return CommandOutcome(req_id=req_id, kind=kind, answer=answer, error=error)
