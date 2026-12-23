"""Restart the App if no reading arrives, so an unattended run does not end unnoticed.

    python3 -m app.keepalive --app-dir ~/ArduinoApps/suiz

Runs on the board's Linux, outside the container, every 2 minutes from a
systemd timer (scripts/install-keepalive.sh). After a crash the MCU's watchdog
turns the pumps off, but the board's loader then waits until the App is started
again; a stopped container has the same effect. This check starts the App when
no real measurement was stored for 10 minutes.

- In measurement-only mode it does nothing: that is the maintenance mode, and
  someone may be working on the wiring.
- Time is counted with the uptime, so a wrong clock neither hides nor fakes an
  outage. After a boot the App first gets 10 minutes.
- It tries again after 20 minutes, and every 2 hours after three attempts.
The irrigation limits survive the restart in Python's history (#76).
"""

import argparse
from collections.abc import Callable, Sequence
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from app.storage.mode import SQLiteModeLog

APP = "user:suiz"
STALE_S = 10 * 60
RETRY_S = 20 * 60
SLOW_RETRY_S = 2 * 60 * 60
QUICK_ATTEMPTS = 3
STOP_TIMEOUT_S = 90
START_TIMEOUT_S = 6 * 60


def _uptime() -> float:
    return float(Path("/proc/uptime").read_text(encoding="ascii").split()[0])


def _boot_id() -> str:
    return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()


def _execute(command: list[str], timeout: float) -> int:
    return subprocess.run(command, timeout=timeout, stdin=subprocess.DEVNULL).returncode


def _last_row(database: Path) -> int:
    """Number of the newest real measurement, 0 if there is none."""
    uri = f"{database.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=30)) as connection:
        return connection.execute(
            "SELECT COALESCE(MAX(rowid), 0) FROM measurements WHERE is_synthetic = 0"
        ).fetchone()[0]


def _read_state(path: Path) -> dict | None:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return {"boot": str(state["boot"]), "row": int(state["row"]),
                "since": float(state["since"]), "attempts": int(state["attempts"]),
                "tried": float(state["tried"])}
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return None


def _write_state(path: Path, state: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state), encoding="utf-8")
    os.replace(temporary, path)


def main(
    argv: Sequence[str] | None = None,
    *,
    uptime: Callable[[], float] = _uptime,
    boot_id: Callable[[], str] = _boot_id,
    execute: Callable[[list[str], float], int] = _execute,
) -> int:
    parser = argparse.ArgumentParser(description="Restart the App if no reading arrives.")
    parser.add_argument("--app-dir", type=Path, required=True)
    parser.add_argument("--cli", default="arduino-app-cli")
    options = parser.parse_args(argv)
    try:
        return _check(options.app_dir / "data", options.cli, uptime(), boot_id(), execute)
    except (OSError, sqlite3.Error) as error:
        print(f"keepalive: nothing done: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


def _check(
    data: Path, cli: str, now: float, boot: str, execute: Callable[[list[str], float], int],
) -> int:
    database, state_path = data / "suiz.sqlite", data / "keepalive.json"
    if not database.is_file():
        raise FileNotFoundError(f"{database} does not exist")
    maintenance = SQLiteModeLog(database).measurement_only()
    row = _last_row(database)
    state = _read_state(state_path)
    if maintenance or state is None or state["boot"] != boot or state["row"] != row:
        _write_state(state_path, {"boot": boot, "row": row, "since": now,
                                  "attempts": 0, "tried": now})
        return 0
    if now - state["since"] < STALE_S:
        return 0
    attempts = state["attempts"]
    pause = SLOW_RETRY_S if attempts >= QUICK_ATTEMPTS else RETRY_S
    if attempts and now - state["tried"] < pause:
        return 0

    # Stored first: an interrupted attempt must not be repeated every 2 minutes.
    _write_state(state_path, {**state, "attempts": attempts + 1, "tried": now})
    print(f"keepalive: no new measurement for {(now - state['since']) / 60:.0f} minutes, "
          f"restarting the App (attempt {attempts + 1})", file=sys.stderr, flush=True)
    _app(cli, "stop", STOP_TIMEOUT_S, execute)  # the start below matters, not this result
    if SQLiteModeLog(database).measurement_only():
        print("keepalive: measurement-only mode was set meanwhile, the App stays stopped",
              file=sys.stderr)
        return 0
    return 0 if _app(cli, "start", START_TIMEOUT_S, execute) else 1


def _app(
    cli: str, action: str, timeout: float, execute: Callable[[list[str], float], int],
) -> bool:
    try:
        code = execute([cli, "app", action, APP], timeout)
        problem = None if code == 0 else f"exit code {code}"
    except (OSError, subprocess.SubprocessError) as error:
        problem = f"{type(error).__name__}: {error}"
    if problem is not None:
        print(f"keepalive: app {action} failed: {problem}", file=sys.stderr)
    return problem is None


if __name__ == "__main__":
    raise SystemExit(main())
