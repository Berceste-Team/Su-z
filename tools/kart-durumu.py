"""Print the latest readings, commands, results and alarms from the board (read only).

    ssh arduino@berceste "date; python3 -" < tools/kart-durumu.py
"""

import json
from pathlib import Path
import sqlite3
import sys

FIELDS = ("seq", "up_ms", "soil_5cm_adc", "soil_10cm_adc", "flow_pulses_total",
          "tank_ok", "pump_on", "air_temperature_c", "dht_st")
path = (Path(sys.argv[1]) if len(sys.argv) > 1
        else Path.home() / "ArduinoApps/suiz/data/suiz.sqlite").resolve()
connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=30)
print("measurements (UTC)")
for bed, time, text in reversed(connection.execute(
        "SELECT bed_id, timestamp_utc, sensors_json FROM measurements "
        "WHERE is_synthetic = 0 ORDER BY rowid DESC LIMIT 12").fetchall()):
    sensors = json.loads(text)
    print(" ", time[:19], bed, {key: sensors[key] for key in FIELDS if key in sensors})
for table in ("commands", "irrigation_results", "safety_events", "mode_changes"):
    print(table)
    try:
        rows = connection.execute(f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT 5").fetchall()
    except sqlite3.OperationalError as error:
        rows = [error]
    for row in rows:
        print(" ", row)
