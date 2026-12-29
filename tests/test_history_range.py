"""Tests for the history-based range. Every number here is made up."""

import numpy as np
import pandas as pd
import pytest

from macro.models.history_range import coverage_backtest, history_range


def made_up_series(months: int, step: float = 0.0, seed: int = 1) -> pd.Series:
    """A monthly random walk with a fixed drift each month."""
    rng = np.random.default_rng(seed)
    index = pd.period_range("1990-01", periods=months, freq="M").to_timestamp(how="end")
    return pd.Series(5.0 + np.cumsum(rng.normal(step, 0.2, months)), index=index)


def test_the_range_is_centred_on_today_unless_drift_is_kept():
    series = made_up_series(360, step=-0.02)
    centred = history_range(series, 6, levels=(float(series.iloc[-1]),))
    drifting = history_range(series, 6, keep_drift=True)
    today = centred["today"]
    assert centred["range"][10] < today < centred["range"][90]
    assert abs(centred["odds_above"][today] - 0.5) < 0.1  # no view on direction
    assert drifting["range"][50] < centred["range"][50]  # the past fall is carried on


def test_a_short_history_gives_no_range():
    assert history_range(made_up_series(100), 12) is None


def test_the_backtest_finds_an_honest_width_on_a_plain_random_walk():
    result = coverage_backtest(made_up_series(480), 6, first_year=2005)
    assert result["forecasts"] > 100
    assert 0.65 < result["inside"] < 0.95
    assert result["inside"] + result["below"] + result["above"] == pytest.approx(1.0)
