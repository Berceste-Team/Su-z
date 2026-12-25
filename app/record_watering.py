"""Log water already poured by hand: python -m app.record_watering --bed A --ml 170."""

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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bed", required=True, choices=BEDS)
    parser.add_argument("--ml", required=True, type=_milliliters)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    options = parser.parse_args(argv)
    try:
        pour = SQLiteManualWateringLog(options.database).record(options.bed, options.ml, at=clock())
    except (OSError, sqlite3.Error, ValueError) as error:
        print(f"Could not record watering in {options.database}: {error}", file=sys.stderr)
        return 1
    print(f"Recorded bed {pour.bed}: {pour.ml:g} mL at {pour.at:%Y-%m-%d %H:%M:%S} UTC")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
