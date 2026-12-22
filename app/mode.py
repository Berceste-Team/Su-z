"""Switch measurement-only mode on or off, or show it (#81).

    python -m app.mode measurement-only --database <path to suiz.sqlite>
    python -m app.mode normal --database <path to suiz.sqlite>
    python -m app.mode status --database <path to suiz.sqlite>

The mode is kept in the runtime's database, so it takes effect without a
restart, can be set while the runtime is stopped, and survives restarts and
deploys. Once the command has succeeded, no new automatic request reaches the
MCU; it waits for one that is just being sent. It does not stop a pump that is
already running, and the mode goes back to normal if the database file is
replaced by a new one.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path
import sqlite3
import sys

from app.storage.mode import SQLiteModeLog

DEFAULT_DATABASE = Path("/app/data/suiz.sqlite")
MEASUREMENT_ONLY = "measurement-only"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show or switch the measurement-only mode.")
    parser.add_argument("mode", choices=(MEASUREMENT_ONLY, "normal", "status"))
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    options = parser.parse_args(argv)
    modes = SQLiteModeLog(options.database)
    done = "mode not changed"
    try:
        if not options.database.is_file():
            raise FileNotFoundError("the database does not exist")
        modes.initialize()
        if options.mode != "status":
            modes.set_measurement_only(options.mode == MEASUREMENT_ONLY)
            done = f"mode set to {options.mode}, but it could not be read back"
        changes = modes.read()
    except (OSError, sqlite3.Error) as error:
        print(f"{options.database}: {error}; {done}", file=sys.stderr)
        return 1
    if not changes:
        print("Mode: normal")
        return 0
    name = MEASUREMENT_ONLY if changes[-1].measurement_only else "normal"
    print(f"Mode: {name} since {changes[-1].changed_at:%Y-%m-%d %H:%M:%S} UTC")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
