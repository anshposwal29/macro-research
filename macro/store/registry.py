"""Reads the list of sources. Adding a series means adding one row to registry.csv."""

from __future__ import annotations

import csv
from pathlib import Path

COLUMNS = ["series_id", "title", "unit", "kind", "locator", "cadence", "lag_days", "status", "status_reason"]
CADENCES = {"daily": 1, "weekly": 7, "monthly": 31, "quarterly": 92, "annual": 366}  # days between readings


def load_registry(root: Path, include_retired: bool = False) -> list[dict]:
    """Return the registry rows, checked.

    root             The data folder. The registry is root/registry.csv.
    include_retired  False, the default, returns only rows whose status is "active".
                     A person retires a series by editing its status and writing the
                     reason beside it. No code does that.

    Each row has these fields.
      series_id      A short unique name, used as the file name. Letters, digits, _ and -.
      title          What the series is, in plain words.
      unit           The unit of the value, for example "%" or "index".
      kind           Which fetcher reads it. See fetchers.FETCHERS.
      locator        What that fetcher needs to find it: the agency's own series id, a
                     column name or a file path.
      cadence        How often it publishes: daily, weekly, monthly, quarterly or annual.
      lag_days       The usual days from a period's date to its release. A monthly period
                     is dated at the first of its month, so a figure for January that
                     comes out in mid February has a lag of about 45. It dates readings
                     loaded from history, whose true release dates are not known. Set it
                     too long sooner than too short: too short lets a backtest see a
                     reading before it was public.
      status         "active" or "retired".
      status_reason  Why, with a date, when the status is "retired".
    """
    path = Path(root) / "registry.csv"
    rows, seen = [], set()
    with path.open(newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            series_id = (row.get("series_id") or "").strip()
            if not series_id or not all(c.isalnum() or c in "_-" for c in series_id):
                raise ValueError(f"registry line {line}: series_id {series_id!r} must use letters, digits, _ or -")
            if series_id in seen:
                raise ValueError(f"registry line {line}: {series_id} appears twice")
            if row.get("cadence") not in CADENCES:
                raise ValueError(f"registry line {line}: cadence must be one of {sorted(CADENCES)}")
            if row.get("status") not in ("active", "retired"):
                raise ValueError(f"registry line {line}: status must be active or retired")
            if row["status"] == "retired" and not (row.get("status_reason") or "").strip():
                raise ValueError(f"registry line {line}: a retired series needs a status_reason")
            seen.add(series_id)
            row["lag_days"] = int(row.get("lag_days") or 0)
            if include_retired or row["status"] == "active":
                rows.append(row)
    return rows
