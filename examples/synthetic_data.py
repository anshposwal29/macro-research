"""A made-up economy for the example and the tests. None of these numbers is real.

The repository ships no downloaded data. This generator stands in for it, so the
example runs offline and nothing here can be mistaken for a published series. It
produces three monthly series with the properties the tools must handle:
- "SHORT" and "LONG": yields whose monthly changes are correlated and persistent.
- "CPI_YOY": inflation that is published a month late and revised twice afterwards.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from macro.sources import VintageStore


def build_store(months: int = 420, seed: int = 7) -> VintageStore:
    """Generate the synthetic economy and load it into a VintageStore.

    months  Length of history, in months.
    seed    Random seed. The same seed always gives the same economy.
    """
    rng = np.random.default_rng(seed)
    periods = pd.date_range("1990-01-01", periods=months, freq="MS")

    inflation = np.zeros(months)
    short = np.zeros(months)
    slope = np.zeros(months)
    inflation[0], short[0], slope[0] = 3.0, 5.0, 1.0
    for t in range(1, months):
        shock = rng.standard_t(df=5) * 0.18  # fat-tailed inflation surprises
        inflation[t] = inflation[t - 1] + 0.05 * (2.5 - inflation[t - 1]) + shock
        # The short yield leans against inflation, with its own persistent noise.
        target = 1.0 + 1.3 * inflation[t]
        short[t] = short[t - 1] + 0.06 * (target - short[t - 1]) + rng.normal(0, 0.16)
        # The slope flattens when the short yield rises: the two are negatively linked.
        slope[t] = slope[t - 1] + 0.04 * (1.2 - slope[t - 1]) - 0.35 * (short[t] - short[t - 1]) + rng.normal(0, 0.10)

    store = VintageStore()
    for t, period in enumerate(periods):
        month_end = period + pd.offsets.MonthEnd(0)
        # Yields are market prices: known at month end and never revised.
        store.add("SHORT", period, short[t], month_end)
        store.add("LONG", period, short[t] + slope[t], month_end)
        # Inflation: first print a month late with error, revised after 3 and 12 months.
        first_error, second_error = rng.normal(0, 0.25), rng.normal(0, 0.10)
        store.add("CPI_YOY", period, inflation[t] + first_error, month_end + pd.DateOffset(months=1))
        store.add("CPI_YOY", period, inflation[t] + second_error, month_end + pd.DateOffset(months=3))
        store.add("CPI_YOY", period, inflation[t], month_end + pd.DateOffset(months=12))
    return store
