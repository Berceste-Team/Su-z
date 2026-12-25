"""Log water already poured by hand, or correct the last entry (B2, #103).

    python -m app.record_watering --bed A --ml 170
    python -m app.record_watering --bed A --ml 170 --correct-last   (wrong amount)
    python -m app.record_watering --bed A --cancel-last             (wrong bed, entered twice)

A correction keeps the time of the pour. Nothing is deleted: the wrong entry
stays in the database, marked cancelled, and no longer counts as water.
"""

import argparse
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
import sqlite3
import sys

from app.ingest.contract import BEDS
from app.settings import load_settings
from app.storage.manual_watering import SQLiteManualWateringLog

DEFAULT_DATABASE = Path("/app/data/suiz.sqlite")


def _milliliters(text: str) -> float:
    ml = float(text)
    if not isfinite(ml) or ml <= 0:
        raise argparse.ArgumentTypeError("ml must be positive and finite")
    try:
        limit = load_settings().max_manual_ml
    except (OSError, ValueError) as error:
        raise argparse.ArgumentTypeError(f"cannot read manual watering limit: {error}") from error
    if limit is None:
        raise argparse.ArgumentTypeError("missing [control] max_manual_ml in settings.toml")
    if ml > limit:
        raise argparse.ArgumentTypeError(f"ml must be at most {limit} mL")
    return ml


def main(
    argv: Sequence[str] | None = None,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bed", required=True, choices=BEDS)
    parser.add_argument("--ml", type=_milliliters, help="what was really poured")
    change = parser.add_mutually_exclusive_group()
    change.add_argument("--correct-last", action="store_true",
                        help="replace the amount of the bed's last entry by --ml")
    change.add_argument("--cancel-last", action="store_true",
                        help="the bed's last entry does not count")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    options = parser.parse_args(argv)
    if options.cancel_last is not (options.ml is None):
        parser.error("--ml is needed, except with --cancel-last")
    log = SQLiteManualWateringLog(options.database)
    try:
        if options.cancel_last:
            pour = log.cancel_last(options.bed, at=clock())
        elif options.correct_last:
            old, pour = log.correct_last(options.bed, options.ml, at=clock())
        else:
            pour = log.record(options.bed, options.ml, at=clock())
    except (OSError, sqlite3.Error, ValueError) as error:
        print(f"Could not record watering in {options.database}: {error}", file=sys.stderr)
        return 1
    what = f"bed {pour.bed}: {pour.ml:g} mL at {pour.at:%Y-%m-%d %H:%M:%S} UTC"
    if options.cancel_last:
        print(f"Cancelled {what}")
    elif options.correct_last:
        print(f"Corrected {what} (was {old.ml:g} mL)")
    else:
        print(f"Recorded {what}")
        print("Wrong amount? Repeat with the right --ml and --correct-last")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
