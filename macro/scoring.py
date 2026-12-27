"""Scoring: write every forecast down before the outcome, then grade it.

A lens earns weight by forecasting well, not by sounding right. That needs a ledger
that cannot be edited after the fact and scoring rules that reward honest probabilities.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


class ForecastLedger:
    """An append-only file of forecasts, one JSON object per line.

    path  Where the ledger lives. Lines are only ever added. To correct a forecast,
          add a new one. The old line stays, so the record shows what was believed when.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, made_on: str, target: str, due_on: str, source: str,
               quantiles: dict[str, float], note: str = "") -> None:
        """Append one forecast.

        made_on    Date the forecast was made. Only data released by then may inform it.
        target     What is forecast, for example "10y yield".
        due_on     Date the outcome will be known.
        source     Which lens or blend produced it, so lenses can be scored apart.
        quantiles  Probability to value, for example {"0.1": 3.6, "0.5": 4.2, "0.9": 4.9}.
        note       Anything a later reader needs, such as which probabilities are judgement.
        """
        entry = {"made_on": made_on, "target": target, "due_on": due_on, "source": source,
                 "quantiles": quantiles, "note": note}
        with self.path.open("a") as handle:
            handle.write(json.dumps(entry) + "\n")

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]


def pinball_loss(quantiles: dict[float, float], outcome: float) -> float:
    """Average pinball (quantile) loss of a forecast. Lower is better.

    quantiles  Probability to forecast value.
    outcome    What happened.

    It is a proper score: a forecaster minimises it only by stating the quantiles they
    believe. Averaged over many quantiles it approximates the CRPS.
    """
    losses = [max(q * (outcome - value), (q - 1.0) * (outcome - value)) for q, value in quantiles.items()]
    return float(np.mean(losses))


def coverage(lows, highs, outcomes) -> float:
    """Share of outcomes that fell inside their forecast band, 0 to 1."""
    lows, highs, outcomes = map(np.asarray, (lows, highs, outcomes))
    return float(((outcomes >= lows) & (outcomes <= highs)).mean())


def effective_tests(n_forecasts: int, horizon: int, spacing: int = 1) -> float:
    """Roughly how many independent tests a set of overlapping forecasts contains.

    n_forecasts  Number of forecasts scored.
    horizon      Forecast horizon, in periods.
    spacing      Periods between one forecast date and the next.

    Forecasts made a month apart for 12 months ahead share 11 months of outcome, so
    their errors are not independent. Dividing by horizon / spacing gives an honest
    count. Report it beside any coverage number, or the number looks firmer than it is.
    """
    return n_forecasts / max(1.0, horizon / spacing)
