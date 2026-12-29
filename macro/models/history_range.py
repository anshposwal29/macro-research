#!/usr/bin/env python3
"""A range and odds for where a series will be some months ahead, from its own past changes.

This is the plainest forecast there is, and it is here as the baseline that every
cleverer view has to beat. It says: the series is at today's value, and over the next
h months it will change by about as much as it has changed over past h-month spans.
It has no opinion about direction unless told to keep the past drift.

Usage
  python3 -m macro.models.history_range --root PATH --series ID [--months 6 12]

How it works
  1. Take the last reading of each month, as the store knew it on the run date.
  2. List every change over h months in the history window. A change is a difference
     in the series' own units, so for a rate in percent it is in percentage points.
  3. By default subtract the average change, so the range is centred on today's value.
     A long fall or rise in the history would otherwise be assumed to continue.
  4. Add those changes to today's value. Their 10th, 50th and 90th percentiles are the
     range. The share of them above any level is the odds of ending above that level.

How far to trust it
  coverage_backtest replays the method through history, each time using only what was
  known then, and counts how often the outcome fell inside the range. A range that
  claims 80% and holds the outcome 80% of the time is honest about its width. The
  backtest does not say the middle of the range is right. Nothing here does.

Limits, stated plainly
  Past spans of h months overlap, so there are far fewer independent spans than rows.
  The method assumes the future is as changeable as the window it was given. It is
  slow to notice a calm or a storm. A policy rate moves in steps, so its range is rougher.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from macro.store import reader

RANGE_PERCENTILES = (10, 50, 90)  # the range reported: an 80% band and its middle
WINDOW_YEARS = 30  # how much history the past changes are drawn from
MINIMUM_YEARS = 10  # under this much history, no range is given


def month_end_values(series: pd.Series) -> pd.Series:
    """Reduce a series to the last reading of each month.

    series  Values indexed by period date, at any frequency. A monthly or quarterly
            series passes through with one value for each month it has.
    """
    return series.dropna().groupby(series.dropna().index.to_period("M")).last()


def past_changes(monthly: pd.Series, horizon_months: int, window_years: int, keep_drift: bool) -> np.ndarray:
    """List the changes over a horizon inside the history window.

    monthly         Month-end values, oldest first, ending at the run date.
    horizon_months  The span each change covers.
    window_years    Only spans ending in the last this-many years are used.
    keep_drift      False subtracts the average change, so the changes centre on zero.
                    True leaves it in, which assumes the past direction continues.
    """
    changes = (monthly - monthly.shift(horizon_months)).dropna().iloc[-window_years * 12 :].to_numpy(dtype=float)
    return changes if keep_drift else changes - changes.mean()


def history_range(
    series: pd.Series,
    horizon_months: int,
    levels: tuple[float, ...] = (),
    window_years: int = WINDOW_YEARS,
    keep_drift: bool = False,
) -> dict | None:
    """Give the range and odds for a series a number of months ahead.

    series          Values indexed by period date, as known on the run date. The caller
                    gets this from reader.as_of, so nothing later than the run date is used.
    horizon_months  How far ahead, in months.
    levels          Levels to give odds for. Each gets the chance of ending above it.
    window_years    How much history the past changes are drawn from.
    keep_drift      See past_changes. The default, False, centres the range on today.

    Returns None when the history is shorter than MINIMUM_YEARS. Otherwise a record with
    today's value and its month, the percentiles in RANGE_PERCENTILES, the odds for each
    level, and how many past spans were used, of which how many do not overlap.
    """
    monthly = month_end_values(series)
    if len(monthly) < MINIMUM_YEARS * 12 + horizon_months:
        return None
    changes = past_changes(monthly, horizon_months, window_years, keep_drift)
    today = float(monthly.iloc[-1])
    outcomes = today + changes
    return {
        "today": today,
        "as_of_month": str(monthly.index[-1]),
        "horizon_months": horizon_months,
        "range": {p: float(np.percentile(outcomes, p)) for p in RANGE_PERCENTILES},
        "odds_above": {level: float((outcomes > level).mean()) for level in levels},
        "spans_used": int(len(changes)),
        "independent_spans": int(len(changes) // horizon_months),
    }


def coverage_backtest(
    series: pd.Series,
    horizon_months: int,
    first_year: int,
    window_years: int = WINDOW_YEARS,
    keep_drift: bool = False,
) -> dict | None:
    """Replay the method through history and count how often the outcome fell in the range.

    series          The full series, as known today.
    horizon_months  The horizon to test.
    first_year      The first year a forecast is made. Earlier years serve as history.
    window_years    Passed to history_range.
    keep_drift      Passed to history_range.

    Each month from first_year on, the range is made from readings up to that month only,
    and compared with the value horizon_months later. Returns the number of forecasts,
    the share of outcomes inside the 10th to 90th percentile band (80% if the width is
    honest), and the shares that fell below and above it (10% each if it is centred).
    This uses today's values for the past, so it ignores revisions. That is exact for
    market rates, which are not revised, and approximate for survey series.
    """
    monthly = month_end_values(series)
    inside = below = above = count = 0
    for t in range(len(monthly) - horizon_months):
        if monthly.index[t].year < first_year:
            continue
        result = history_range(monthly.iloc[: t + 1].to_timestamp(how="end"), horizon_months, (), window_years, keep_drift)
        if result is None:
            continue
        outcome = float(monthly.iloc[t + horizon_months])
        low, high = result["range"][RANGE_PERCENTILES[0]], result["range"][RANGE_PERCENTILES[-1]]
        count += 1
        below += outcome < low
        above += outcome > high
        inside += low <= outcome <= high
    if not count:
        return None
    return {"forecasts": count, "inside": inside / count, "below": below / count, "above": above / count}


def main() -> int:
    parser = argparse.ArgumentParser(description="Range and odds for a series from its own past changes.")
    parser.add_argument("--root", required=True, help="The data folder.")
    parser.add_argument("--series", required=True, nargs="+", help="One or more series ids.")
    parser.add_argument("--months", type=int, nargs="+", default=[6, 12], help="Horizons in months.")
    parser.add_argument("--first-year", type=int, default=2005, help="First forecast year in the backtest.")
    args = parser.parse_args()
    for series_id in args.series:
        series = reader.latest(Path(args.root), series_id)
        for months in args.months:
            result = history_range(series, months)
            if result is None:
                print(f"{series_id}, {months} months: history is shorter than {MINIMUM_YEARS} years, so no range is given.")
                continue
            r = result["range"]
            line = (
                f"{series_id}, {months} months: today {result['today']:.2f} ({result['as_of_month']}). "
                f"Range {r[10]:.2f} to {r[90]:.2f}, middle {r[50]:.2f}. "
                f"From {result['spans_used']} past spans, about {result['independent_spans']} of them independent."
            )
            for keep in (False, True):
                test = coverage_backtest(series, months, args.first_year, keep_drift=keep)
                if test:
                    line += (
                        f" Backtest {'with' if keep else 'without'} drift, {test['forecasts']} forecasts from {args.first_year}: "
                        f"{test['inside'] * 100:.0f}% inside, {test['below'] * 100:.0f}% below, {test['above'] * 100:.0f}% above."
                    )
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
