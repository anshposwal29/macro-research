"""Reads that are used and then discarded, for sources whose terms forbid keeping a copy.

Everything else in the store keeps what it fetches. This file is the exception. FRED's
terms of use do not allow its content to be stored, cached or archived, and some of its
series belong to private owners. So a series that is only available through FRED is
fetched when an analysis needs it, held in memory, and never written to disk.

Do not save what these functions return, in this repository or anywhere else.
"""

from __future__ import annotations

import json
import os
import urllib.parse

import pandas as pd

from .fetchers import _download

FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"
KEY_VARIABLE = "FRED_API_KEY"  # the environment variable that holds your own key


def parse_fred_observations(text: str, series_id: str) -> pd.Series:
    """Read FRED's reply into a series indexed by date.

    text       The reply, as JSON text. A value of "." means no reading for that date.
    series_id  The series id, used to name the result.
    """
    reply = json.loads(text)
    if "observations" not in reply:
        raise RuntimeError(f"FRED refused the request: {reply.get('error_message', 'no reason given')}")
    rows = {item["date"]: float(item["value"]) for item in reply["observations"] if item["value"] != "."}
    series = pd.Series(rows, name=series_id, dtype=float)
    series.index = pd.to_datetime(series.index)
    return series.sort_index()


def fetch_fred_live(series_id: str, start: str | None = None) -> pd.Series:
    """Fetch one series from FRED with your own key, to use now and not keep.

    series_id  The FRED series id, for example "MORTGAGE30US".
    start      The first date wanted, as YYYY-MM-DD. None asks for the whole history.
               Ask only for the span the analysis needs.

    The key is read from the environment variable FRED_API_KEY. It is never written into
    a file in this repository. A series FRED marks as copyrighted may need its owner's
    permission for anything beyond personal use: check the series' own notes on FRED.
    """
    key = os.environ.get(KEY_VARIABLE)
    if not key:
        raise RuntimeError(f"Set the environment variable {KEY_VARIABLE} to your own FRED API key.")
    query = {"series_id": series_id, "api_key": key, "file_type": "json"}
    if start:
        query["observation_start"] = start
    return parse_fred_observations(_download(FRED_API_URL + "?" + urllib.parse.urlencode(query)), series_id)
