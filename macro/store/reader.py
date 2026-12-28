"""The only code that reads readings. Its main question: what was known on a given date?"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def all_rows(root: Path, series_id: str) -> pd.DataFrame:
    """Return every row ever recorded for a series, including superseded values.

    root       The data folder.
    series_id  The series to read.
    """
    table = pd.read_csv(Path(root) / "series" / f"{series_id}.csv", parse_dates=["period", "released"])
    return table.reset_index(names="row_order")  # row order breaks ties between rows released the same day


def as_of(root: Path, series_id: str, date) -> pd.Series:
    """Return the series exactly as the store knew it on a date.

    root       The data folder.
    series_id  The series to read.
    date       The knowledge date. A reading released after it is left out. Where a
               period has more than one value released by then, the latest one is used,
               so a revision applies only from the day it became known.

    Returns values indexed by period. A period not yet released on the date is absent.
    """
    table = all_rows(root, series_id)
    table = table[table["released"] <= pd.Timestamp(date)]
    table = table.sort_values(["released", "row_order"]).groupby("period").tail(1)
    return table.set_index("period")["value"].sort_index().rename(series_id)


def latest(root: Path, series_id: str) -> pd.Series:
    """Return the series as the store knows it now."""
    return as_of(root, series_id, pd.Timestamp.max)


def sql(root: Path, query: str) -> pd.DataFrame:
    """Run a SQL query straight over the series files, for your own analyses.

    root   The data folder.
    query  SQL in which the name `readings` is a table of every row of every series,
           with columns series_id, period, value, released and basis.

    This needs the duckdb package. The rest of the store works without it.
    Not yet run: duckdb was not installed where this was written. Run it once on a
    machine that has duckdb before relying on it, then delete this note.
    """
    try:
        import duckdb
    except ImportError as error:
        raise ImportError("sql() needs duckdb. Install it with: pip install duckdb") from error
    files = str(Path(root) / "series" / "*.csv")
    source = (
        "(SELECT regexp_extract(filename, '([^/]+)\\.csv$', 1) AS series_id, period, value, released, basis "
        f"FROM read_csv('{files}', filename=true, header=true))"
    )
    return duckdb.sql(query.replace("readings", source)).df()
