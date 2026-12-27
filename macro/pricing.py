"""Pricing: turn driver values into a price, and read what the market already implies.

Pricing is kept apart from lenses on purpose. If a lens could adjust the arithmetic,
two lenses could disagree because of their models rather than their views, and the
disagreement would stop being informative.
"""

from __future__ import annotations


def long_yield(current_long_yield: float, drivers: dict[str, float]) -> float:
    """The long yield at the horizon, in percent.

    current_long_yield  Today's long yield, in percent.
    drivers             "short_change": change in the short yield over the horizon, a proxy
                        for the change in the expected policy path.
                        "slope_change": change in the long-minus-short spread over the
                        horizon, which holds the term premium and longer-run expectations.

    The identity is exact: long = short + slope. It is deliberately the simplest model
    that separates "the policy path moved" from "the compensation for duration moved".
    """
    return current_long_yield + drivers["short_change"] + drivers["slope_change"]


def bond_return(yield_now: float, yield_then: float, duration: float, horizon_years: float) -> float:
    """Approximate total return of a bond over the horizon, in percent.

    yield_now      Yield today, in percent.
    yield_then     Yield at the horizon, in percent.
    duration       Modified duration in years. About 8 for a 10-year par bond near 4 percent.
    horizon_years  Holding period in years.

    Return = carry (yield earned) minus duration times the yield change. Convexity and
    roll-down are left out. That is acceptable for small moves and is recorded as a limit.
    """
    return yield_now * horizon_years - duration * (yield_then - yield_now)


def implied_forward(short_yield: float, short_years: float, long_yield_now: float, long_years: float) -> float:
    """The forward rate the curve implies between two maturities, in percent a year.

    short_yield     Zero-coupon yield to the nearer maturity, in percent.
    short_years     That maturity, in years.
    long_yield_now  Zero-coupon yield to the farther maturity, in percent.
    long_years      That maturity, in years.

    A forward is not a forecast. It equals the expected future rate plus a term premium,
    and the term premium is itself a model estimate, not an observation. So the gap
    between a lens's view and the forward is "view versus priced", and calling it
    mispricing needs a stated term-premium estimate with its uncertainty.
    """
    grow_long = (1.0 + long_yield_now / 100.0) ** long_years
    grow_short = (1.0 + short_yield / 100.0) ** short_years
    return ((grow_long / grow_short) ** (1.0 / (long_years - short_years)) - 1.0) * 100.0
