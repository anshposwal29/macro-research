"""Signals: read a series for level and for change, as two separate questions.

"Rates are high" is a level. "Rates rose a point this year" is a change. They answer
different questions and a reader needs to know which one is being claimed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Reading:
    """Where one series stands.

    latest             The newest value.
    change             The change over the horizon (latest minus the value `step` readings ago).
    level_percentile   Share of readings in the long window below the latest, 0 to 100.
    level_percentile_short  The same on the short window. If the two disagree, any claim
                       about the level depends on the window, and the report must say so.
    change_percentile  Share of past changes of the same horizon below this change.
    moved              True when the change is in a tail and has stayed in the same tail
                       for `hold` readings in a row.
    """

    latest: float
    change: float
    level_percentile: float
    level_percentile_short: float
    change_percentile: float
    moved: bool


def _percentile_of_last(values: np.ndarray) -> float:
    return float((values < values[-1]).mean() * 100.0)


def tail_flags(values: np.ndarray, step: int, tail: float, window: int) -> np.ndarray:
    """Flag each reading whose `step`-period change is in a tail of the changes known then.

    values  The series as an array, oldest first.
    step    Readings in the change horizon (12 for a 12-month change on monthly data).
    tail    Tail size in percent. 5 flags changes beyond the 5th or 95th percentile.
    window  How many past changes define "normal". Only changes up to each reading's own
            date are used, so the flags are free of look-ahead.

    Returns +1 (upper tail), -1 (lower tail) or 0 per reading. The sign matters: a spike
    followed by its reversal is two tail changes of opposite sign, not a move that held.
    """
    flags = np.zeros(len(values), dtype=int)
    for t in range(2 * step, len(values)):
        changes = (values[step : t + 1] - values[: t + 1 - step])[-window:]
        low, high = np.percentile(changes, [tail, 100.0 - tail])
        flags[t] = 1 if changes[-1] > high else (-1 if changes[-1] < low else 0)
    return flags


def read(series: pd.Series, step: int = 12, long_window: int = 360, short_window: int = 180,
         tail: float = 5.0, hold: int = 3) -> Reading:
    """Read a series for level and change.

    series        Values indexed by period, oldest first, as known on the date of interest
                  (pass VintageStore.as_of output to keep the reading point-in-time).
    step          Readings in the change horizon. Default 12 (monthly data, 12-month change).
    long_window   Readings in the long window. Default 360 (30 years of months).
    short_window  Readings in the short window, used to test window dependence.
    tail          Tail size in percent that defines an unusual change.
    hold          Readings in a row the change must stay in the same tail to count as a move.

    The defaults are a starting point, not a finding. DECISIONS.md records how to test them.
    """
    values = series.dropna().to_numpy(dtype=float)
    if len(values) < 3 * step:
        raise ValueError("too little history to say what a normal change is")
    flags = tail_flags(values, step, tail, long_window)
    moved = flags[-1] != 0 and bool((flags[-hold:] == flags[-1]).all())
    changes = (values[step:] - values[:-step])[-long_window:]
    return Reading(
        latest=float(values[-1]),
        change=float(values[-1] - values[-1 - step]),
        level_percentile=_percentile_of_last(values[-long_window:]),
        level_percentile_short=_percentile_of_last(values[-short_window:]),
        change_percentile=_percentile_of_last(changes),
        moved=moved,
    )
