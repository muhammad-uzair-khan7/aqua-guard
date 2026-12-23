"""Runs the AquaGuard monitor without the web page, so alerts go out on their own.

Watch data/live/readings.csv for new rows:
    .venv\\Scripts\\python monitor.py

Replay a period of the benchmark:
    .venv\\Scripts\\python monitor.py --replay "2018-10-26" --hours 48
"""
from __future__ import annotations

import argparse
import time
import warnings
from datetime import datetime

import pandas as pd

from services.incident_service import IncidentService
from services.monitor_service import Monitor, read_new_rows
from services.notification_service import NotificationService
from services.pipeline import processed_path
from utils.constants import LIVE_FILE


def show(reading) -> None:
    if reading.problem:
        print(f"{reading.timestamp}  {reading.problem}")
    for event in reading.events:
        print(f"{reading.timestamp}  ALERT [{event.severity}] {event.title}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--replay", metavar="DATE", help="start of a benchmark period")
    parser.add_argument("--hours", type=float, default=24, help="length of the replay")
    parser.add_argument("--pause", type=float, default=0, help="seconds between replayed readings")
    parser.add_argument("--check-every", type=float, default=10, help="seconds between checks of the live file")
    args = parser.parse_args()
    warnings.simplefilter("ignore")

    incidents = IncidentService()
    notifier = NotificationService(incidents.db)
    print(f"Alert mode: {notifier.settings.mode}")
    replay = args.replay is not None
    monitor = Monitor(
        source="Replay of historical data" if replay else "Live readings",
        # Live events keep one key, so restarting the monitor does not repeat an alert.
        run_id=f"replay-{datetime.now():%Y%m%d%H%M%S}" if replay else "live",
        notifier=notifier,
        incidents=incidents,
        quiet_hours=notifier.settings.quiet_hours,
    )

    if replay:
        start = pd.Timestamp(args.replay)
        telemetry = pd.read_parquet(processed_path(start.year, "telemetry"))
        for timestamp, values in telemetry.loc[start:start + pd.Timedelta(hours=args.hours)].iterrows():
            show(monitor.process(timestamp, values))
            time.sleep(args.pause)
        print("Replay finished.")
        return

    print(f"Watching {LIVE_FILE}. Press Ctrl+C to stop.")
    if not LIVE_FILE.is_file():
        print("That file does not exist yet. Waiting for your sensor program to create it.")
    last = None
    try:
        while True:
            try:
                rows = read_new_rows(LIVE_FILE, last)
            except (OSError, ValueError) as problem:
                print(f"Could not read the live file: {problem}")
                rows = pd.DataFrame()
            for timestamp, values in rows.iterrows():
                show(monitor.process(timestamp, values))
                last = timestamp
            time.sleep(args.check_every)
    except KeyboardInterrupt:
        print("Monitor stopped.")


if __name__ == "__main__":
    main()
