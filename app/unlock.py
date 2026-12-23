"""Unlock a bed after two runs without flow, once the cause is fixed (§4.4, #76).

    python -m app.unlock --bed A

Run it inside the app container. It sends suiz_reset_lock to the MCU; the
stored OK also ends the lock that Python keeps from its own history. It does
not start a pump.
"""

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
import sqlite3
import sys

from app.control.commands import Bridge, CommandSender
from app.ingest.bridge_adapter import board_bridge
from app.ingest.contract import BEDS
from app.storage.commands import SQLiteCommandLog

DEFAULT_DATABASE = Path("/app/data/suiz.sqlite")


def main(
    argv: Sequence[str] | None = None, *, bridge: Callable[[], Bridge] = board_bridge,
) -> int:
    parser = argparse.ArgumentParser(description="Unlock a bed after the fault is fixed.")
    parser.add_argument("--bed", choices=BEDS, required=True)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    options = parser.parse_args(argv)
    try:
        if not options.database.is_file():
            raise FileNotFoundError(f"{options.database} does not exist")
        sender = CommandSender(bridge(), SQLiteCommandLog(options.database), is_synthetic=False)
        outcome = sender.reset_lock(options.bed)
    except (ImportError, OSError, sqlite3.Error) as error:
        print(f"Not confirmed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    if not outcome.accepted:
        print(f"Bed {options.bed} is not unlocked: {outcome.answer or outcome.error}",
              file=sys.stderr)
        return 1
    print(f"Bed {options.bed} unlocked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
