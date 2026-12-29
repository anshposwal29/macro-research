#!/usr/bin/env python3
"""The scheduled update. It adds what is new to each series file and changes nothing else.

Usage
  python3 -m macro.store.update --root PATH            Update every active series.
  python3 -m macro.store.update --root PATH --only ID  Update one series.
  python3 -m macro.store.update --root PATH --due      Update only the series that are due.
                                                       The scheduled run uses this.

When a series is due
  A series is fetched when any of these is true:
    it has never been loaded;
    the last attempt failed;
    its next reading could be out, which is its latest period plus one publishing
    interval plus the registry's lag_days;
    it was last read REVISION_RECHECK_DAYS or more ago, so a revision is not missed.
  Otherwise the run leaves the source alone and writes nothing to the log for it.

How a reading is dated
  A series file has four columns: period, value, released, basis.
  "released" is the date the value became known. Most sources do not publish that date,
  so this script records what it can honestly know:
    basis "assumed"     The reading was already in the source the first time the series
                        was loaded. Its release date is taken as the period plus the
                        registry's lag_days, and never later than the day of the load.
                        This is an estimate and is labelled as one.
    basis "first_seen"  The reading appeared in a later run. Its release date is the day
                        of that run, which is the day this store first knew it.
  A changed value for a period already held is a revision. It is added as a new row.
  The earlier row stays, so the store can still say what was known before the revision.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta
from pathlib import Path

from .fetchers import FETCHERS
from .registry import CADENCES, load_registry

SERIES_COLUMNS = ["period", "value", "released", "basis"]
LOG_COLUMNS = ["run_at", "series_id", "result", "rows_added", "detail"]

# A series that is not expecting a new reading is still read again after this many days,
# because sources revise old values without notice.
REVISION_RECHECK_DAYS = 7


def _append(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Add rows to the end of a CSV, creating it with its header if it is absent.

    path     The file to add to. It is opened in append mode, so earlier rows cannot change.
    columns  The file's columns, in order.
    rows     The rows to add.
    """
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with path.open("a", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)


def latest_known(path: Path) -> dict[str, float]:
    """Return the most recently recorded value for each period in a series file.

    path  The series file. A missing file means the series has never been loaded.
    """
    known: dict[str, float] = {}
    if path.exists():
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                known[row["period"]] = float(row["value"])  # later rows overwrite earlier ones
    return known


def last_attempts(root: Path) -> dict[str, dict]:
    """Return the most recent run-log line for each series.

    root  The data folder. A missing log means nothing has been attempted.
    """
    last: dict[str, dict] = {}
    log_path = Path(root) / "runs" / "run_log.csv"
    if log_path.exists():
        with log_path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                last[row["series_id"]] = row  # later lines overwrite earlier ones
    return last


def is_due(root: Path, entry: dict, today: date, last_attempt: dict | None) -> tuple[bool, str]:
    """Say whether a series should be fetched in this run, and why.

    root          The data folder.
    entry         The series' registry row. Its cadence and lag_days set when the next
                  reading is expected.
    today         The run date.
    last_attempt  The series' most recent run-log line, or None if there is none.

    Returns (due, reason). The reason is one of "never loaded", "last attempt failed",
    "next reading expected", "recheck for revisions" or "not due".
    """
    known = latest_known(Path(root) / "series" / f"{entry['series_id']}.csv")
    if not known or last_attempt is None:
        return True, "never loaded"
    if last_attempt["result"] == "failed":
        return True, "last attempt failed"
    expected = date.fromisoformat(max(known)) + timedelta(days=CADENCES[entry["cadence"]] + entry["lag_days"])
    if today >= expected:
        return True, "next reading expected"
    last_read = datetime.fromisoformat(last_attempt["run_at"]).date()
    if (today - last_read).days >= REVISION_RECHECK_DAYS:
        return True, "recheck for revisions"
    return False, "not due"


def update_series(root: Path, entry: dict, today: date) -> tuple[str, int, str]:
    """Fetch one series and add any reading the store does not already hold.

    root   The data folder.
    entry  The series' registry row.
    today  The run date. It becomes the release date of readings first seen in this run.

    Returns (result, rows_added, detail). The result is "new", "nothing_new" or "failed".
    A failure is returned, not raised, so one broken source cannot stop the others.
    """
    path = Path(root) / "series" / f"{entry['series_id']}.csv"
    try:
        readings = FETCHERS[entry["kind"]](entry, Path(root))
    except Exception as error:  # any fetch problem means the source could not be read
        return "failed", 0, f"{type(error).__name__}: {error}"
    if not readings:
        return "failed", 0, "the source returned no readings"

    first_load = not path.exists()
    known = latest_known(path)
    rows = []
    for period, value in readings:
        if period in known and abs(known[period] - value) < 1e-12:
            continue
        if first_load:
            # A reading the source already shows is public by today, whatever the usual lag says.
            released = min(date.fromisoformat(period) + timedelta(days=entry["lag_days"]), today)
            rows.append({"period": period, "value": value, "released": released.isoformat(), "basis": "assumed"})
        else:
            rows.append({"period": period, "value": value, "released": today.isoformat(), "basis": "first_seen"})
    _append(path, SERIES_COLUMNS, rows)
    return ("new" if rows else "nothing_new"), len(rows), ""


def run(root: Path, only: str | None = None, today: date | None = None, only_due: bool = False) -> list[dict]:
    """Update every active series and write one line to the run log for each.

    root   The data folder.
    only   A series id, to update just that one. None updates all active series.
    today  The run date. None means the real date. A test passes a fixed date.
    only_due  True skips every series that is_due says is not due. False, the default,
              fetches every series. A skipped series is returned with the result
              "not_due" and is not written to the run log, because nothing was attempted.
    """
    today = today or date.today()
    stamp = datetime.combine(today, datetime.min.time()).isoformat() if today != date.today() else datetime.now().isoformat(timespec="seconds")
    log, skipped = [], []
    attempts = last_attempts(root) if only_due else {}
    for entry in load_registry(root):
        if only and entry["series_id"] != only:
            continue
        if only_due:
            due, _ = is_due(root, entry, today, attempts.get(entry["series_id"]))
            if not due:
                skipped.append({"run_at": stamp, "series_id": entry["series_id"], "result": "not_due", "rows_added": 0, "detail": ""})
                continue
        result, added, detail = update_series(root, entry, today)
        log.append({"run_at": stamp, "series_id": entry["series_id"], "result": result, "rows_added": added, "detail": detail})
    _append(Path(root) / "runs" / "run_log.csv", LOG_COLUMNS, log)
    return log + skipped


def main() -> int:
    parser = argparse.ArgumentParser(description="Add new readings to the store.")
    parser.add_argument("--root", required=True, help="The data folder.")
    parser.add_argument("--only", help="Update one series id.")
    parser.add_argument("--due", action="store_true", help="Update only the series that are due.")
    args = parser.parse_args()
    for line in run(Path(args.root), args.only, only_due=args.due):
        print(f"{line['series_id']}: {line['result']}, {line['rows_added']} rows added. {line['detail']}".rstrip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
