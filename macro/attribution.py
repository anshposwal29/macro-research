"""Attribution: trace a difference in outcome back to the drivers that differ.

Two tools that answer different questions.
- one_at_a_time: "what does one unit of this driver do?" It gives a size in real units.
- shapley: "of the gap between two cases, how much traces to each driver?" It gives a
  fair split when drivers interact.

Neither proves cause. Both describe the pricing model, not the world.
"""

from __future__ import annotations

import itertools
import math
from typing import Callable

Model = Callable[[dict[str, float]], float]


def one_at_a_time(model: Model, base: dict[str, float], driver: str, step: float) -> dict[str, float]:
    """Move one driver up and down by `step` with the rest held at `base`.

    model   A function from driver values to one outcome.
    base    The driver values to hold the other drivers at.
    driver  The driver to move.
    step    The size of the move, in the driver's own unit.

    Returns the outcome change for a rise and for a fall. If the two are not mirror
    images, the effect is not linear and must not be scaled to larger moves.
    """
    def outcome(shift: float) -> float:
        moved = dict(base)
        moved[driver] = base[driver] + shift
        return model(moved)

    centre = outcome(0.0)
    return {"up": outcome(step) - centre, "down": outcome(-step) - centre}


def shapley(model: Model, case: dict[str, float], reference: dict[str, float]) -> dict[str, float]:
    """Split model(case) - model(reference) across drivers, exactly.

    model      A function from driver values to one outcome.
    case       The driver values being explained.
    reference  The driver values they are compared with.

    Every ordering of the drivers is weighted equally, so no driver gains credit from
    being switched first. The cost doubles with each driver, which is fine below about 15.
    The shares sum to the gap between the two outcomes.
    """
    names = list(case)
    n = len(names)
    cache: dict[frozenset, float] = {}

    def value(switched: frozenset) -> float:
        if switched not in cache:
            cache[switched] = model({d: (case[d] if d in switched else reference[d]) for d in names})
        return cache[switched]

    shares = {d: 0.0 for d in names}
    for d in names:
        others = [o for o in names if o != d]
        for size in range(n):
            weight = math.factorial(size) * math.factorial(n - size - 1) / math.factorial(n)
            for subset in itertools.combinations(others, size):
                without = frozenset(subset)
                shares[d] += weight * (value(without | {d}) - value(without))
    return shares
