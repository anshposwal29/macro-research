#!/usr/bin/env python3
"""Keeps sources healthy. It separates a source that cannot be read from one that is quiet.

Usage
  python3 -m macro.store.health --root PATH

States
  working  The last attempt read the source, and it has published when expected.
  broken   The last attempt could not read the source. This needs fixing now, because a
           source that cannot be read looks the same as one with nothing to say.
  overdue  The source reads fine, and no new reading has arrived for longer than its
           cadence allows. It may be late, or the source may have stopped. Look at it.
  never    No attempt has been logged yet.

This script only reports. It never retires a source. A person does that in the registry.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path

from .registry import CADENCES, load_registry

OVERDUE_AFTER_CADENCES = 3  # no new reading for this many publishing intervals counts as overdue


def source_health(root: Path, now: datetime | None = None) -> list[dict]:
    """Return one health record for each active series.

    root  The data folder.
    now   The moment to judge from. None means the present. A test passes a fixed time.

    Each record has series_id, state, last_read (the last attempt that read the source),
    last_new (the last attempt that brought a new reading) and failures_in_a_row.
    """
    now = now or datetime.now()
    attempts: dict[str, list[dict]] = {}
    log_path = Path(root) / "runs" / "run_log.csv"
    if log_path.exists():
        with log_path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                attempts.setdefault(row["series_id"], []).append(row)

    records = []
    for entry in load_registry(root):
        rows = attempts.get(entry["series_id"], [])
        read = [r["run_at"] for r in rows if r["result"] != "failed"]
        new = [r["run_at"] for r in rows if r["result"] == "new"]
        failures = 0
        for row in reversed(rows):
            if row["result"] != "failed":
                break
            failures += 1
        allowed_days = OVERDUE_AFTER_CADENCES * CADENCES[entry["cadence"]]
        if not rows:
            state = "never"
        elif failures:
            state = "broken"
        elif new and (now - datetime.fromisoformat(new[-1])).days > allowed_days:
            state = "overdue"
        else:
            state = "working"
        records.append({
            "series_id": entry["series_id"], "state": state, "last_read": read[-1] if read else "",
            "last_new": new[-1] if new else "", "failures_in_a_row": failures,
            "detail": rows[-1]["detail"] if failures else "",
        })
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="Report the health of every source.")
    parser.add_argument("--root", required=True, help="The data folder.")
    args = parser.parse_args()
    for record in sorted(source_health(Path(args.root)), key=lambda r: r["state"] != "broken"):
        print(f"{record['state']:8} {record['series_id']}  last read {record['last_read'] or 'never'}  "
              f"last new {record['last_new'] or 'never'}  {record['detail']}".rstrip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
