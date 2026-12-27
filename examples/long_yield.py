"""One thin run, end to end: where is the long yield headed, and what is already priced?

Run from the repository root:
    python3 -m examples.long_yield

It uses the synthetic economy in synthetic_data.py, so every number it prints is
made up. The point is the path a question takes through the toolkit:

  sources   read inflation and yields as they were known on the forecast date
  signals   say whether anything has moved
  lenses    two views that disagree about what drives the long yield
  simulate  resample history, tilt it to each lens case, mix by case probability
  pricing   turn drivers into a yield, and read the forward the curve implies
  attribution  what one unit of each driver does, and what separates the lenses
  scoring   log the forecast, then walk forward through history and grade the method
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from examples.synthetic_data import build_store
from macro import attribution, pricing, scoring, signals, simulate
from macro.lenses import Case, Falsifier, Lens
from macro.sources import VintageStore

DRIVERS = ("short_change", "slope_change")
N_PATHS = 4000
BLOCK_MONTHS = 3


def build_lenses(inflation_now: float, slope_now: float, horizon: int) -> list[Lens]:
    """Two lenses that set the same two drivers from different causes.

    inflation_now  Latest inflation as known on the forecast date, in percent.
    slope_now      Long yield minus short yield on the forecast date, in points.
    horizon        Forecast horizon in months. Views scale with it.

    The numbers are toy judgement, written out so the mechanics are visible. A real
    lens would justify each one.
    """
    years = horizon / 12.0
    # Policy reaction: the central bank moves the short rate toward inflation. The slope
    # is a by-product, and flattens when the short rate rises.
    lean = 0.6 * (inflation_now - 2.5) * years
    policy = Lens(
        name="policy reaction",
        claim="Inflation away from target moves the policy path, and the long yield follows the short yield.",
        cases=(
            Case("inflation persists", 0.30, {"short_change": lean + 0.75 * years, "slope_change": -0.25 * years}),
            Case("base", 0.50, {"short_change": lean, "slope_change": 0.0}),
            Case("inflation fades", 0.20, {"short_change": lean - 0.75 * years, "slope_change": 0.20 * years}),
        ),
        falsifiers=(Falsifier("CPI_YOY", "below", 2.0, hold=3),) if inflation_now > 2.5
        else (Falsifier("CPI_YOY", "above", 3.0, hold=3),),
    )
    # Mean reversion: the slope returns toward its long-run norm, whatever policy does.
    pull = 0.5 * (1.2 - slope_now) * years
    reversion = Lens(
        name="mean reversion",
        claim="The gap between long and short yields returns toward its long-run norm.",
        cases=(
            Case("slow", 0.25, {"short_change": 0.0, "slope_change": 0.4 * pull}),
            Case("base", 0.50, {"short_change": 0.0, "slope_change": pull}),
            Case("fast", 0.25, {"short_change": -0.25 * years, "slope_change": 1.6 * pull}),
        ),
        falsifiers=(Falsifier("SLOPE", "below" if slope_now < 1.2 else "above", slope_now, hold=6),),
    )
    return [policy, reversion]


def forecast(store: VintageStore, as_of: pd.Timestamp, horizon: int, seed: int) -> dict:
    """Make one forecast of the long yield using only what was known on `as_of`.

    store    The point-in-time data store.
    as_of    The forecast date. No release after it is read.
    horizon  Months ahead.
    seed     Seed for the bootstrap, so the forecast can be reproduced.

    Returns the long yield now, quantiles per lens and for the equal-weight blend, the
    effective sample size after tilting, and the pieces needed for attribution.
    """
    short = store.as_of("SHORT", as_of)
    long_ = store.as_of("LONG", as_of)
    inflation = store.as_of("CPI_YOY", as_of)
    history = np.column_stack([short.diff().dropna().to_numpy(), (long_ - short).diff().dropna().to_numpy()])
    rng = np.random.default_rng(seed)
    paths = simulate.block_bootstrap(history, horizon, N_PATHS, BLOCK_MONTHS, rng)

    lenses = build_lenses(float(inflation.iloc[-1]), float(long_.iloc[-1] - short.iloc[-1]), horizon)
    long_now = float(long_.iloc[-1])
    outcomes = long_now + paths.sum(axis=1)  # pricing.long_yield applied to every path

    result = {"long_now": long_now, "lenses": {}, "min_effective_paths": float(N_PATHS)}
    blend = np.zeros(N_PATHS)
    for lens in lenses:
        lens_weights = np.zeros(N_PATHS)
        for case in lens.cases:
            target = np.array([case.drivers[d] for d in DRIVERS])
            weights = simulate.tilt_to_mean(paths, target)
            result["min_effective_paths"] = min(result["min_effective_paths"], simulate.effective_sample_size(weights))
            lens_weights += case.probability * weights
        blend += lens_weights / len(lenses)  # equal lens weight until scores justify otherwise
        result["lenses"][lens.name] = {
            "quantiles": simulate.weighted_quantiles(outcomes, lens_weights, (0.1, 0.5, 0.9)),
            "expected_drivers": lens.expected_drivers(),
            "claim": lens.claim,
        }
    result["blend"] = simulate.weighted_quantiles(outcomes, blend, (0.1, 0.5, 0.9))
    return result


def main() -> None:
    store = build_store()
    horizon = 12
    as_of = store.latest("LONG").index[-1] + pd.offsets.MonthEnd(0)
    print("All numbers below come from a synthetic economy. None is real.\n")

    # Sources: does point-in-time handling matter here?
    print(f"Revision size, first release against final: inflation {store.revision_size('CPI_YOY'):.2f} points, "
          f"long yield {store.revision_size('LONG'):.2f}. Inflation needs point-in-time data. The yield does not.")

    # Signals: level and change, separately.
    reading = signals.read(store.as_of("LONG", as_of))
    print(f"Long yield {reading.latest:.2f}%. 12-month change {reading.change:+.2f} points "
          f"({reading.change_percentile:.0f}th percentile of past changes). Level at the "
          f"{reading.level_percentile:.0f}th percentile on 30 years and the {reading.level_percentile_short:.0f}th on 15. "
          f"Moved: {reading.moved}.")

    # Lenses, simulation, pricing.
    run = forecast(store, as_of, horizon, seed=11)
    print(f"\nLong yield in {horizon} months (10th, 50th, 90th percentile). Case probabilities are judgement.")
    for name, lens in run["lenses"].items():
        low, mid, high = lens["quantiles"]
        print(f"  {name:16} {low:.2f}  {mid:.2f}  {high:.2f}   {lens['claim']}")
    low, mid, high = run["blend"]
    print(f"  {'equal blend':16} {low:.2f}  {mid:.2f}  {high:.2f}")
    print(f"  Smallest effective sample after tilting: {run['min_effective_paths']:.0f} of {N_PATHS} paths.")

    # What the curve implies. The 1-year and 10-year points stand in for a zero curve.
    short_now = float(store.as_of("SHORT", as_of).iloc[-1])
    forward = pricing.implied_forward(short_now, 1.0, run["long_now"], 10.0)
    print(f"\nForward the curve implies for the 9 years starting in 1 year: {forward:.2f}%. Blend median: {mid:.2f}%. "
          "The gap is view against priced. A forward also holds a term premium, so the gap alone is not mispricing.")

    # Attribution.
    names = list(run["lenses"])
    first, second = (run["lenses"][n]["expected_drivers"] for n in names)
    model = lambda drivers: pricing.long_yield(run["long_now"], drivers)  # noqa: E731
    split = attribution.shapley(model, first, second)
    effect = attribution.one_at_a_time(model, second, "short_change", 0.25)
    print(f"\n{names[0]} sits {sum(split.values()):+.2f} points from {names[1]}: "
          + ", ".join(f"{d} {v:+.2f}" for d, v in split.items()) + ".")
    print(f"A 0.25 point rise in the short yield moves the long yield {effect['up']:+.2f}, a fall {effect['down']:+.2f}. "
          f"On a bond with 8 years of duration that is a return of "
          f"{pricing.bond_return(run['long_now'], run['long_now'] + effect['up'], 8.0, 1.0) - run['long_now']:+.1f} points against carry.")

    # Scoring: log today's forecast, then grade the method by walking forward through history.
    ledger = scoring.ForecastLedger(Path("out") / "forecasts.jsonl")
    due = (as_of + pd.DateOffset(months=horizon)).date()
    ledger.record(str(as_of.date()), "LONG", str(due), "equal blend",
                  {"0.1": round(low, 3), "0.5": round(mid, 3), "0.9": round(high, 3)},
                  note="synthetic example; case probabilities are judgement")
    final_long = store.latest("LONG")
    print("\nWalk-forward check of the 10th to 90th percentile band. Each forecast used only data released by its date.")
    for test_horizon in (3, 12):
        lows, highs, actual = [], [], []
        dates = final_long.index[240 : len(final_long) - test_horizon : 3]  # a forecast every 3 months
        for date in dates:
            past = forecast(store, date + pd.offsets.MonthEnd(0), test_horizon, seed=int(date.strftime("%Y%m")))
            lows.append(past["blend"][0])
            highs.append(past["blend"][2])
            actual.append(final_long.loc[date + pd.DateOffset(months=test_horizon)])
        share = scoring.coverage(lows, highs, actual)
        tests = scoring.effective_tests(len(dates), test_horizon, spacing=3)
        print(f"  {test_horizon:>2}-month horizon: {share * 100:.0f}% of outcomes inside the band (80% is the aim), "
              f"{len(dates)} forecasts, about {tests:.0f} independent tests.")
    print(f"\nForecast written to {ledger.path}.")


if __name__ == "__main__":
    main()
