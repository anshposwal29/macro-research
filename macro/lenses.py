"""Lenses: explicit causal views that set the same drivers and can be proved wrong.

A lens is named for its mechanism, not for a person. It states a claim, sets every
driver in a small number of cases with probabilities, and names the data that would
falsify it. Lenses never do pricing arithmetic. They only supply driver values.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Case:
    """One scenario inside a lens.

    name         A short label, for example "base".
    probability  The lens's own weight on this case, 0 to 1. This is judgement, and
                 every report must label it as judgement.
    drivers      Driver name to value. Every case in every lens sets the same drivers,
                 so cases are comparable and one pricing model can price them all.
    """

    name: str
    probability: float
    drivers: dict[str, float]


@dataclass(frozen=True)
class Falsifier:
    """A measurable condition that would make the lens change its view.

    series     The series to read.
    direction  "above" or "below": the side of the threshold that counts against the lens.
    threshold  The level that matters.
    hold       Readings in a row the condition must hold. One reading past a threshold is
               usually noise, so the default asks for three.
    """

    series: str
    direction: str
    threshold: float
    hold: int = 3

    def is_met(self, values) -> bool:
        """True when the last `hold` values all sit on the falsifying side of the threshold."""
        recent = list(values)[-self.hold :]
        if len(recent) < self.hold:
            return False
        if self.direction == "above":
            return all(value > self.threshold for value in recent)
        return all(value < self.threshold for value in recent)


@dataclass(frozen=True)
class Lens:
    """A causal view of what drives prices.

    name        Mechanism name, for example "policy reaction".
    claim       One sentence: what causes what. If it cannot be said in a sentence it is
                not yet a lens.
    cases       The scenarios. Probabilities must sum to 1.
    falsifiers  Conditions that would change the view. A lens with none is not allowed,
                because a view that nothing could contradict carries no information.
    """

    name: str
    claim: str
    cases: tuple[Case, ...]
    falsifiers: tuple[Falsifier, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        total = sum(case.probability for case in self.cases)
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"lens '{self.name}': case probabilities sum to {total}, expected 1")
        if not self.falsifiers:
            raise ValueError(f"lens '{self.name}': needs at least one falsifier")
        names = {tuple(sorted(case.drivers)) for case in self.cases}
        if len(names) != 1:
            raise ValueError(f"lens '{self.name}': every case must set the same drivers")

    def expected_drivers(self) -> dict[str, float]:
        """Probability-weighted driver values across the lens's cases."""
        drivers = self.cases[0].drivers.keys()
        return {d: sum(case.probability * case.drivers[d] for case in self.cases) for d in drivers}
