"""One small function for each kind of source. Every fetcher returns the same shape."""

from __future__ import annotations

import csv
import io
import ssl
import urllib.request
from pathlib import Path

Reading = tuple[str, float]  # (period as YYYY-MM-DD, value)


def _parse_two_column_csv(text: str) -> list[Reading]:
    """Read a CSV whose first column is a date and second column is a number.

    text  The CSV text, with a header line. A row whose value is not a number, which
          some sources use for a missing reading, is skipped.
    """
    rows = []
    reader = csv.reader(io.StringIO(text))
    next(reader, None)
    for line in reader:
        if len(line) < 2:
            continue
        try:
            rows.append((line[0].strip()[:10], float(line[1])))
        except ValueError:
            continue
    return rows


def _secure_context() -> ssl.SSLContext:
    """Return the settings for a verified secure connection.

    Some Python installs on a Mac ship without root certificates, and every download
    then fails. When the certifi package is present its certificates are used. The
    connection is always verified. Verification is never switched off.
    """
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch_local_csv(locator: str, root: Path) -> list[Reading]:
    """Read a series from a file on this machine.

    locator  The file path. A relative path is taken from the data folder.
    root     The data folder.

    This kind is for series a person maintains by hand, and for tests.
    """
    path = Path(locator)
    path = path if path.is_absolute() else Path(root) / path
    return _parse_two_column_csv(path.read_text())


def fetch_fred_csv(locator: str, root: Path) -> list[Reading]:
    """Download a series from FRED's public CSV address.

    locator  The FRED series id, for example "GS10".
    root     Not used. Every fetcher takes it so they can all be called the same way.

    This returns the latest revised history. It does not return past vintages, so a
    revision shows up here only as a changed value, which update.py records with the
    date it was first seen.
    """
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={locator}"
    with urllib.request.urlopen(url, timeout=30, context=_secure_context()) as response:
        return _parse_two_column_csv(response.read().decode("utf-8"))


# The kinds a registry row may name. A new kind of source is one new function and one line here.
FETCHERS = {"local_csv": fetch_local_csv, "fred_csv": fetch_fred_csv}
