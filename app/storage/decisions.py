"""Local SQLite log of irrigation decisions and the commands that carried them out.

Every decision is kept with its inputs, state, dose, confidence and reason
(README §7.1, §7.5). A large dose is split into parts that are still one
decision (#11), so a decision links to several req_ids. A model decision in
shadow mode is recorded but never sent to the MCU (README §9.2).
"""

from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from math import isfinite
from pathlib import Path
import sqlite3
from types import MappingProxyType

from app.ingest.contract import BEDS, REQ_ID_MAX
from app.storage.sqlite import BUSY_TIMEOUT_S

# Who decided: bed A's timer, bed B's rule, the sensor-fault backup dose (#14, #34),
# or the forecast model, which runs in shadow mode until the team decides otherwise.
POLICIES = frozenset({"timer", "rules", "backup_dose", "model"})
# advise (B2, #103): a dose to pour by hand with a measuring cup; never sent to the MCU.
ACTIONS = frozenset({"irrigate", "advise", "wait"})
DOSE_ACTIONS = frozenset({"irrigate", "advise"})
# README §7.5 decision states.
STATES = frozenset({"normal", "izleme", "sulama", "kritik_su", "guvenli_bekleme", "kilit"})


def _is_number(value: object) -> bool:
    return type(value) in (int, float) and isfinite(value)


def _check_inputs(inputs: object) -> dict:
    if not isinstance(inputs, Mapping):
        raise ValueError("inputs must be a mapping of names to values")
    copied = dict(inputs)
    for name, value in copied.items():
        if not isinstance(name, str) or not name:
            raise ValueError("inputs names must be nonempty strings")
        if value is not None and not isinstance(value, str) and not _is_number(value):
            raise ValueError(f"inputs value {name!r} must be a finite number, text or None")
    return copied


@dataclass(frozen=True)
class Decision:
    """One decision for one bed. dose_mm is set only when the action is irrigate or advise."""

    decided_at: datetime
    bed: str
    policy: str
    action: str
    state: str | None
    dose_mm: float | None
    reason: str
    inputs: Mapping[str, float | int | str | None]
    confidence: float | None
    shadow: bool
    is_synthetic: bool

    def __post_init__(self) -> None:
        if not isinstance(self.decided_at, datetime) or self.decided_at.utcoffset() is None:
            raise ValueError("decided_at must be a timezone-aware datetime")
        if self.bed not in BEDS:
            raise ValueError(f"bed must be one of {BEDS}")
        if not isinstance(self.policy, str) or self.policy not in POLICIES:
            raise ValueError(f"policy must be one of {sorted(POLICIES)}")
        if not isinstance(self.action, str) or self.action not in ACTIONS:
            raise ValueError(f"action must be one of {sorted(ACTIONS)}")
        if self.state is not None and (not isinstance(self.state, str) or self.state not in STATES):
            raise ValueError(f"state must be None or one of {sorted(STATES)}")
        if self.action in DOSE_ACTIONS:
            if not _is_number(self.dose_mm) or self.dose_mm <= 0:
                raise ValueError(f"dose_mm must be a positive finite number for {self.action}")
        elif self.dose_mm is not None:
            raise ValueError("dose_mm must be None unless the action is irrigate or advise")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("reason must be a nonempty text")
        if self.confidence is not None and not (
            _is_number(self.confidence) and 0 <= self.confidence <= 1
        ):
            raise ValueError("confidence must be None or a number between 0 and 1")
        if type(self.shadow) is not bool:
            raise ValueError("shadow must be a boolean")
        if self.policy == "model" and not self.shadow:
            raise ValueError("a model decision runs in shadow mode")
        if self.action == "advise" and self.shadow:
            raise ValueError("a shadow decision is never advised to the team")
        if type(self.is_synthetic) is not bool:
            raise ValueError("is_synthetic must be a boolean")

        object.__setattr__(self, "decided_at", self.decided_at.astimezone(timezone.utc))
        object.__setattr__(self, "inputs", MappingProxyType(_check_inputs(self.inputs)))


@dataclass(frozen=True)
class StoredDecision:
    decision_id: int
    decision: Decision
    req_ids: tuple[int, ...]


class SQLiteDecisionLog:
    """Persist decisions and link each command (req_id) to at most one decision."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path).resolve()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=BUSY_TIMEOUT_S)

    def initialize(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS decisions (
                    decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    decided_at_utc TEXT NOT NULL,
                    bed TEXT NOT NULL,
                    policy TEXT NOT NULL,
                    action TEXT NOT NULL,
                    state TEXT,
                    dose_mm REAL,
                    reason TEXT NOT NULL,
                    inputs_json TEXT NOT NULL,
                    confidence REAL,
                    shadow INTEGER NOT NULL CHECK (shadow IN (0, 1)),
                    is_synthetic INTEGER NOT NULL CHECK (is_synthetic IN (0, 1))
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS decision_commands (
                    req_id INTEGER PRIMARY KEY,
                    decision_id INTEGER NOT NULL REFERENCES decisions (decision_id),
                    part INTEGER NOT NULL
                )
            """)

    def record(self, decision: Decision) -> int:
        """Store a decision and return its decision_id."""
        if not isinstance(decision, Decision):
            raise ValueError("decision must be a Decision")
        with closing(self._connect()) as connection, connection:
            return connection.execute("""
                INSERT INTO decisions (
                    decided_at_utc, bed, policy, action, state, dose_mm, reason,
                    inputs_json, confidence, shadow, is_synthetic
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                decision.decided_at.isoformat(timespec="microseconds"),
                decision.bed, decision.policy, decision.action, decision.state,
                decision.dose_mm, decision.reason,
                json.dumps(dict(decision.inputs), allow_nan=False, sort_keys=True),
                decision.confidence, decision.shadow, decision.is_synthetic,
            )).lastrowid

    def attach_command(self, decision_id: int, req_id: int) -> None:
        """Link one sent command (a dose part) to the decision it carries out.

        The command must be in the command log (same database file), be an
        irrigate command for the same bed, and be real or synthetic like the
        decision, so mock and real records never mix (AGENTS.md code rule 4).
        """
        if type(req_id) is not int or not 0 < req_id <= REQ_ID_MAX:
            raise ValueError("req_id must be a positive 32-bit integer")
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT action, shadow, bed, is_synthetic FROM decisions WHERE decision_id = ?",
                (decision_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"decision {decision_id} does not exist")
            action, shadow, bed, is_synthetic = row
            if shadow:
                raise ValueError("a shadow decision is never sent to the MCU")
            if action != "irrigate":
                raise ValueError("only an irrigate decision can have commands")
            try:
                command = connection.execute(
                    "SELECT kind, bed, is_synthetic FROM commands WHERE req_id = ?", (req_id,),
                ).fetchone()
            except sqlite3.OperationalError:
                raise ValueError("the command log is not initialized in this database") from None
            if command is None:
                raise ValueError(f"there is no command with req_id {req_id}")
            command_kind, command_bed, command_synthetic = command
            if command_kind != "irrigate":
                raise ValueError(f"req_id {req_id} is not an irrigate command")
            if command_bed != bed:
                raise ValueError(f"req_id {req_id} is for bed {command_bed}, the decision for bed {bed}")
            if command_synthetic != is_synthetic:
                raise ValueError(f"req_id {req_id} and the decision differ in is_synthetic")
            part = connection.execute(
                "SELECT COUNT(*) FROM decision_commands WHERE decision_id = ?", (decision_id,),
            ).fetchone()[0] + 1
            try:
                connection.execute(
                    "INSERT INTO decision_commands (req_id, decision_id, part) VALUES (?, ?, ?)",
                    (req_id, decision_id, part),
                )
            except sqlite3.IntegrityError:
                raise ValueError(f"req_id {req_id} already belongs to a decision") from None

    def read(
        self, *, bed: str | None = None, is_synthetic: bool | None = False,
    ) -> list[StoredDecision]:
        """Decisions in time order; real ones by default (#39 decision)."""
        if is_synthetic is not None and type(is_synthetic) is not bool:
            raise ValueError("is_synthetic must be a boolean or None")
        predicates, parameters = [], []
        if bed is not None:
            predicates.append("bed = ?")
            parameters.append(bed)
        if is_synthetic is not None:
            predicates.append("is_synthetic = ?")
            parameters.append(int(is_synthetic))
        where = (" WHERE " + " AND ".join(predicates)) if predicates else ""
        return self._read(where + " ORDER BY decided_at_utc, decision_id", tuple(parameters))

    def decision_for(self, req_id: int) -> StoredDecision | None:
        """The decision a command belongs to, if any."""
        rows = self._read(
            " WHERE decision_id = (SELECT decision_id FROM decision_commands WHERE req_id = ?)",
            (req_id,),
        )
        return rows[0] if rows else None

    def _read(self, clause: str, parameters: tuple) -> list[StoredDecision]:
        query = """
            SELECT decision_id, decided_at_utc, bed, policy, action, state, dose_mm,
                   reason, inputs_json, confidence, shadow, is_synthetic
            FROM decisions
        """ + clause
        with closing(self._connect()) as connection:
            rows = connection.execute(query, parameters).fetchall()
            parts: dict[int, list[int]] = {}
            for req_id, decision_id in connection.execute(
                "SELECT req_id, decision_id FROM decision_commands ORDER BY decision_id, part"
            ):
                parts.setdefault(decision_id, []).append(req_id)
        return [
            StoredDecision(
                decision_id=decision_id,
                decision=Decision(
                    decided_at=datetime.fromisoformat(decided_at),
                    bed=bed, policy=policy, action=action, state=state, dose_mm=dose_mm,
                    reason=reason, inputs=json.loads(inputs), confidence=confidence,
                    shadow=bool(shadow), is_synthetic=bool(synthetic),
                ),
                req_ids=tuple(parts.get(decision_id, ())),
            )
            for (decision_id, decided_at, bed, policy, action, state, dose_mm,
                 reason, inputs, confidence, shadow, synthetic) in rows
        ]
