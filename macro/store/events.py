#!/usr/bin/env python3
"""Reads the events file: dated things that were observed, which no series records.

An event is one row that a person or an assistant wrote down: a lease signed, a store
closing, a zoning vote. A series says how much. An event says what happened and when.

Usage
  python3 -m macro.store.events --root PATH    List the rows that were refused, and why.

The file
  root/events.csv, with these twelve columns. Rows are only ever added.
    event_id           A unique id. A correction is a new row with a new id, and its
                       notes name the id it corrects.
    date_observed      The day the event became known, as YYYY-MM-DD. Required.
    date_effective     The day it takes effect, if different. May be empty.
    submarket          Where. Free text for now.
    space_type         What kind of space. Free text for now.
    family             Which group of causes it belongs to.
    event_type         What happened, in a few words.
    direction          Which way it pushes: one of DIRECTIONS below.
    magnitude_band     Rough size: one of MAGNITUDE_BANDS below. Never a figure.
    grade              How good the evidence is.
    confirmation_test  What later reading would confirm it.
    notes              Free text. It may hold no money figure. See MONEY_PATTERN.

What is checked
  A row is refused, and reported with its line number, when a required field is empty,
  a date is not a real date, the direction or size is not in its list, the id repeats
  an earlier one, or any field holds a money figure. The effective date may fall before
  or after the observed date, because an event can be learned of late.
  A refused row is never dropped silently. load_events returns it in the problems list.

What is not settled
  The lists for family, grade, submarket and space_type are not fixed yet, so those
  columns are only checked for being filled in. Add a list to ALLOWED when one is agreed.
"""

from __future__ import annotations

import argparse
import csv
import re
from datetime import date
from pathlib import Path

COLUMNS = [
    "event_id", "date_observed", "date_effective", "submarket", "space_type", "family",
    "event_type", "direction", "magnitude_band", "grade", "confirmation_test", "notes",
]
REQUIRED = ["event_id", "date_observed", "family", "event_type", "direction", "magnitude_band", "grade"]

DIRECTIONS = {"up", "down", "mixed", "unclear"}
MAGNITUDE_BANDS = {"small", "medium", "large", "unknown"}

# Columns whose value must come from a fixed list. Add a column here when its list is agreed.
ALLOWED: dict[str, set[str]] = {"direction": DIRECTIONS, "magnitude_band": MAGNITUDE_BANDS}

# What counts as a money figure: a currency sign or word, or a number followed by a
# unit that only money or rent uses. A year or a plain count, such as "3 tenants", passes.
MONEY_PATTERN = re.compile(
    r"[$€£]|\b(usd|dollars?)\b|\b\d[\d,.]*\s*(k|mm?|bn|million|billion|thousand|psf|/\s*sf|per\s+sf|per\s+square\s+foot)\b",
    re.IGNORECASE,
)


def _real_date(text: str) -> bool:
    """Say whether text is a real calendar date written as YYYY-MM-DD."""
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def check_row(row: dict[str, str], seen_ids: set[str]) -> list[str]:
    """Return the reasons one row is refused. An empty list means the row is accepted.

    row       One row of the events file, by column name.
    seen_ids  The ids of the rows accepted before this one, to catch a repeat.
    """
    reasons = [f"{column} is empty" for column in REQUIRED if not (row.get(column) or "").strip()]
    if row.get("event_id") in seen_ids:
        reasons.append("event_id repeats an earlier row")
    for column in ("date_observed", "date_effective"):
        value = (row.get(column) or "").strip()
        if value and not _real_date(value):
            reasons.append(f"{column} is not a date written as YYYY-MM-DD")
    for column, allowed in ALLOWED.items():
        value = (row.get(column) or "").strip()
        if value and value not in allowed:
            reasons.append(f"{column} must be one of {sorted(allowed)}")
    for column in COLUMNS:
        if MONEY_PATTERN.search(row.get(column) or ""):
            reasons.append(f"{column} holds a money figure")
    return reasons


def load_events(root: Path) -> tuple[list[dict[str, str]], list[str]]:
    """Read the events file and return the accepted rows and the problems found.

    root  The data folder. The file is root/events.csv. A missing file is no events.

    Returns (events, problems). Events are in file order. Each problem is one sentence
    that names the line it came from, so the person who wrote the row can fix it.
    """
    path = Path(root) / "events.csv"
    if not path.exists():
        return [], []
    events, problems, seen = [], [], set()
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            return [], [f"The events file lacks these columns: {', '.join(missing)}."]
        for line, row in enumerate(reader, start=2):
            reasons = check_row(row, seen)
            if reasons:
                problems.append(f"Line {line} was refused: {'; '.join(reasons)}.")
                continue
            seen.add(row["event_id"])
            events.append({column: (row[column] or "").strip() for column in COLUMNS})
    return events, problems


def events_as_of(root: Path, on: date) -> list[dict[str, str]]:
    """Return the events that were known on a date.

    root  The data folder.
    on    The knowledge date. An event observed after it is left out, so an analysis
          dated in the past cannot use something learned later.
    """
    events, _ = load_events(root)
    return [event for event in events if date.fromisoformat(event["date_observed"]) <= on]


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the events file.")
    parser.add_argument("--root", required=True, help="The data folder.")
    args = parser.parse_args()
    events, problems = load_events(Path(args.root))
    print(f"{len(events)} events accepted, {len(problems)} rows refused.")
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
