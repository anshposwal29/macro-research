"""Tests for the properties the toolkit promises. They use the synthetic economy only."""

import numpy as np
import pandas as pd
import pytest

from examples.synthetic_data import build_store
from macro import attribution, scoring, signals, simulate
from macro.lenses import Case, Falsifier, Lens
from macro.sources import VintageStore


def test_as_of_hides_later_releases_and_applies_known_revisions():
    store = VintageStore()
    store.add("X", "2024-01-01", 1.0, "2024-02-15")  # first print
    store.add("X", "2024-01-01", 1.4, "2024-05-15")  # revision
    assert store.as_of("X", "2024-02-01").empty  # not yet published
    assert store.as_of("X", "2024-03-01").iloc[-1] == 1.0  # first print only
    assert store.as_of("X", "2024-06-01").iloc[-1] == 1.4  # revision now known
    assert store.revision_size("X") == pytest.approx(0.4)


def test_release_cannot_precede_its_period():
    with pytest.raises(ValueError):
        VintageStore().add("X", "2024-03-01", 1.0, "2024-02-01")


def test_spike_and_reversal_is_not_a_move():
    values = np.concatenate([np.zeros(200), [10.0], np.zeros(40)])
    values = values + np.random.default_rng(0).normal(0, 0.1, len(values))
    assert not signals.read(pd.Series(values), step=12, hold=3).moved


def test_lens_rejects_bad_probabilities_and_missing_falsifier():
    case = Case("only", 0.9, {"a": 1.0})
    with pytest.raises(ValueError):
        Lens("x", "claim", (case,), (Falsifier("S", "above", 1.0),))
    with pytest.raises(ValueError):
        Lens("x", "claim", (Case("only", 1.0, {"a": 1.0}),), ())


def test_tilt_hits_target_mean_and_reports_strain():
    rng = np.random.default_rng(1)
    paths = rng.normal(0, 1, size=(5000, 2))
    near = simulate.tilt_to_mean(paths, np.array([0.3, -0.2]))
    assert near @ paths == pytest.approx([0.3, -0.2], abs=1e-3)
    far = simulate.tilt_to_mean(paths, np.array([2.5, 0.0]))
    assert simulate.effective_sample_size(far) < simulate.effective_sample_size(near)


def test_block_bootstrap_keeps_cross_driver_correlation():
    rng = np.random.default_rng(2)
    common = rng.normal(0, 1, 600)
    history = np.column_stack([common, -common + rng.normal(0, 0.3, 600)])
    paths = simulate.block_bootstrap(history, horizon=12, n_paths=3000, block=3, rng=rng)
    assert np.corrcoef(paths.T)[0, 1] < -0.8


def test_shapley_shares_sum_to_the_gap():
    model = lambda d: d["a"] * d["b"] + d["c"]  # noqa: E731
    case, reference = {"a": 2.0, "b": 3.0, "c": 1.0}, {"a": 1.0, "b": 1.0, "c": 0.0}
    shares = attribution.shapley(model, case, reference)
    assert sum(shares.values()) == pytest.approx(model(case) - model(reference))


def test_scores_and_effective_tests():
    assert scoring.pinball_loss({0.5: 1.0}, 1.0) == 0.0
    assert scoring.coverage([0, 0], [1, 1], [0.5, 2.0]) == 0.5
    assert scoring.effective_tests(48, horizon=12, spacing=1) == 4.0


def test_synthetic_inflation_is_revised_and_yields_are_not():
    store = build_store(months=120)
    assert store.revision_size("CPI_YOY") > 0.05
    assert store.revision_size("LONG") == 0.0
