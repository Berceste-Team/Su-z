"""Ask the MCU for one supervised pump run and show its result (M2/E3 checks).

    python -m app.pump_check --bed A --ml 170
    python -m app.pump_check --bed A --ml 170 --max-run-s 10

Run it inside the app container while the runtime is on: the runtime keeps the
heartbeat and stores the result. It works only in measurement-only mode, so no
automatic dose can mix with the check. All MCU safety rules apply (float
switch, 3 s without flow, 60 s, 20 min per bed, daily limit), and the request
is logged like any other. It is sent once and never repeated. In advisory
mode (settings [control], B2, #103) the pumps are removed and nothing is sent.
"""

import argparse
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import sys
import time

from app.control.commands import Bridge, CommandOutcome, CommandSender, IrrigationRequest
from app.ingest.bridge_adapter import board_bridge
from app.ingest.contract import BEDS
from app.settings import load_settings
from app.storage.commands import SQLiteCommandLog
from app.storage.events import SQLiteEventLog
from app.storage.mode import NormalModeActive, SQLiteModeLog

DEFAULT_DATABASE = Path("/app/data/suiz.sqlite")
MAX_ML = 500
MCU_MAX_RUN_S = 60
RESULT_MARGIN_S = 10
WRONG_MODE = "Not sent: switch to measurement-only mode first (python -m app.mode)."
ADVISORY = ("Not sent: advisory mode (B2, #103), the pumps are removed "
            "(app/settings.toml [control]).")


def _milliliters(text: str) -> float:
    value = float(text)
    if not 0 < value <= MAX_ML:
        raise argparse.ArgumentTypeError(f"must be above 0 and at most {MAX_ML}")
    return value


def _seconds(text: str) -> int:
    value = int(text)
    if not 0 < value <= MCU_MAX_RUN_S:
        raise argparse.ArgumentTypeError(f"must be 1 to {MCU_MAX_RUN_S}")
    return value


def main(
    argv: Sequence[str] | None = None,
    *,
    bridge: Callable[[], Bridge] = board_bridge,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(description="One supervised pump run.")
    parser.add_argument("--bed", choices=BEDS, required=True)
    parser.add_argument("--ml", type=_milliliters, required=True)
    parser.add_argument("--max-run-s", type=_seconds, default=MCU_MAX_RUN_S)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    options = parser.parse_args(argv)
    try:
        return _run(options, bridge, sleep)
    except (ImportError, OSError, ValueError, sqlite3.Error) as error:
        print(f"Pump check failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


def _run(
    options: argparse.Namespace, bridge: Callable[[], Bridge], sleep: Callable[[float], None],
) -> int:
    if not options.database.is_file():
        raise FileNotFoundError(f"{options.database} does not exist")
    settings = load_settings()
    if settings.advisory:
        print(ADVISORY, file=sys.stderr)
        return 1
    modes = SQLiteModeLog(options.database)
    if not modes.measurement_only():
        print(WRONG_MODE, file=sys.stderr)
        return 1
    factor = settings.hydraulics[options.bed].pulses_per_liter
    target = max(1, round(options.ml / 1000 * factor))
    sender = CommandSender(bridge(), SQLiteCommandLog(options.database), is_synthetic=False)
    sent = False

    @contextmanager
    def gate() -> Iterator[None]:
        nonlocal sent
        with modes.supervised():
            sent = True
            yield

    try:
        outcome = sender.irrigate(
            IrrigationRequest(options.bed, target, options.max_run_s), gate=gate)
        return _report(options, outcome, target, factor, sleep)
    except NormalModeActive:  # changed since the check above
        print(WRONG_MODE, file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error) as error:
        if not sent:
            raise
        print(f"The pump may be running, but its result cannot be read: "
              f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1


def _report(
    options: argparse.Namespace, outcome: CommandOutcome, target: int, factor: float,
    sleep: Callable[[float], None],
) -> int:
    if outcome.error is not None:
        print(f"No clear answer, the pump may be running: {outcome.error}", file=sys.stderr)
        return 1
    if not outcome.accepted:
        print(f"The MCU refused: {outcome.answer}", file=sys.stderr)
        return 1
    print(f"Bed {options.bed}: pump on, target {target} pulses, limit {options.max_run_s} s",
          flush=True)
    events = SQLiteEventLog(options.database)
    for _ in range(options.max_run_s + RESULT_MARGIN_S):
        stored = events.result_for(outcome.req_id)
        if stored is not None:
            result = stored.result
            print(f"{result.result} / {result.reason}: {result.run_ms / 1000:.1f} s, "
                  f"{result.pulses} pulses, {result.pulses / factor * 1000:.0f} mL "
                  f"with the current {factor} pulses/L")
            print(f"New factor = {result.pulses} x 1000 / mL in the measuring cylinder")
            return 0
        sleep(1)
    print(f"Accepted, but no result arrived for request {outcome.req_id}. Check the pump.",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
