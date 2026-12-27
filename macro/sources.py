"""Point-in-time data: every observation remembers when it became known.

Most macro series are revised after first release. A backtest that reads today's
revised history sees numbers nobody had at the time. This module stores each
observation with its release date, so any question can be asked "as of" a date.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Observation:
    """One published number.

    series    The series id, for example "CPI".
    period    The date the number describes (the reference period), for example 2024-03-01.
    value     The number as published in this release.
    released  The date this value became public. A revision of the same period is a new
              Observation with a later `released` date. Nothing is ever overwritten.
    """

    series: str
    period: pd.Timestamp
    value: float
    released: pd.Timestamp


class VintageStore:
    """Holds every release of every series and answers "what was known on date D?"."""

    def __init__(self) -> None:
        self._rows: list[Observation] = []

    def add(self, series: str, period, value: float, released) -> None:
        """Record one release.

        series    Series id.
        period    Reference period of the value.
        value     The published value.
        released  Publication date. It must not be earlier than the period it describes.
        """
        period, released = pd.Timestamp(period), pd.Timestamp(released)
        if released < period:
            raise ValueError(f"{series} {period.date()}: released {released.date()} is before the period")
        self._rows.append(Observation(series, period, float(value), released))

    def as_of(self, series: str, date) -> pd.Series:
        """The series exactly as a reader would have seen it on `date`.

        series  Series id.
        date    The knowledge date. Releases after it are invisible. For each period the
                latest release on or before `date` wins, so revisions known by then apply.

        Returns values indexed by period. Periods not yet published on `date` are absent,
        which is how publication lag shows up.
        """
        date = pd.Timestamp(date)
        known: dict[pd.Timestamp, Observation] = {}
        for row in self._rows:
            if row.series != series or row.released > date:
                continue
            held = known.get(row.period)
            if held is None or row.released > held.released:
                known[row.period] = row
        return pd.Series({period: row.value for period, row in sorted(known.items())}, dtype=float)

    def latest(self, series: str) -> pd.Series:
        """The series with every revision applied: what we know today."""
        return self.as_of(series, pd.Timestamp.max)

    def first_release(self, series: str) -> pd.Series:
        """The series as first published, period by period, before any revision."""
        first: dict[pd.Timestamp, Observation] = {}
        for row in self._rows:
            if row.series == series and (row.period not in first or row.released < first[row.period].released):
                first[row.period] = row
        return pd.Series({period: row.value for period, row in sorted(first.items())}, dtype=float)

    def revision_size(self, series: str) -> float:
        """Mean absolute gap between first release and latest value, in the series' units.

        This is the test of whether point-in-time handling matters for a series. A gap
        near zero means revised history is a safe stand-in. A large gap means it is not.
        """
        first, final = self.first_release(series), self.latest(series)
        return float((final - first).abs().mean())
