"""One small function for each kind of source. Every fetcher returns the same shape.

Each source here is the agency that publishes the data, so the readings may be stored
and shared. Data taken from an aggregator's site is avoided, because aggregators often
do not allow their content to be stored.

A fetcher takes the series' registry row and the data folder, and returns a list of
(period, value) pairs, with the period written as YYYY-MM-DD.
"""

from __future__ import annotations

import csv
import io
import json
import re
import ssl
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

Reading = tuple[str, float]  # (period as YYYY-MM-DD, value)

FIRST_YEAR = 1990  # history is loaded from this year on
CLIENT_NAME = "macro-research-store"  # sent to each source so it can tell who is calling

# Downloads already made in this run, so two series from one file cost one download.
_downloaded: dict[str, object] = {}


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


def _download(url: str, body: dict | None = None) -> str:
    """Fetch one address and return its text.

    url   The address to fetch.
    body  None for a plain download. A dictionary is sent as JSON, which is how the
          Bureau of Labor Statistics takes a request for several series at once.
    """
    headers = {"User-Agent": CLIENT_NAME}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=60, context=_secure_context()) as response:
        return response.read().decode("utf-8")


def _is_first_load(entry: dict, root: Path) -> bool:
    """Say whether the store holds nothing yet for a series, so its whole history is needed."""
    return not (Path(root) / "series" / f"{entry['series_id']}.csv").exists()


# ---------------------------------------------------------------- a file on this machine


def parse_two_column_csv(text: str) -> list[Reading]:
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


def fetch_local_csv(entry: dict, root: Path) -> list[Reading]:
    """Read a series from a file on this machine.

    entry  The registry row. Its locator is the file path, taken from the data folder
           when it is not absolute.
    root   The data folder.

    This kind is for series a person maintains by hand, and for tests.
    """
    path = Path(entry["locator"])
    path = path if path.is_absolute() else Path(root) / path
    return parse_two_column_csv(path.read_text())


# ---------------------------------------------------------------- U.S. Treasury yields

TREASURY_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
    "{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv"
)


def parse_treasury_csv(text: str, column: str) -> list[Reading]:
    """Read one maturity out of a Treasury daily par yield file.

    text    The file's text. Its first column is the date as MM/DD/YYYY, and each other
            column is one maturity.
    column  The maturity wanted, exactly as the file heads it, for example "10 Yr".
    """
    rows = []
    for line in csv.DictReader(io.StringIO(text)):
        value = (line.get(column) or "").strip()
        if not value:
            continue
        month, day, year = line["Date"].split("/")
        try:
            rows.append((f"{year}-{month}-{day}", float(value)))
        except ValueError:
            continue
    return sorted(rows)


def fetch_treasury_par_yield(entry: dict, root: Path) -> list[Reading]:
    """Download a daily Treasury par yield from the Treasury's own site.

    entry  The registry row. Its locator is the maturity column, for example "5 Yr".
    root   The data folder, used to tell a first load from a later run.

    The Treasury publishes one file for each year. A first load reads every year from
    FIRST_YEAR. A later run reads this year and last year, which is enough to catch a
    correction to a recent value.
    """
    this_year = date.today().year
    years = range(FIRST_YEAR, this_year + 1) if _is_first_load(entry, root) else (this_year - 1, this_year)
    rows: list[Reading] = []
    for year in years:
        key = f"treasury:{year}"
        if key not in _downloaded:
            _downloaded[key] = _download(TREASURY_URL.format(year=year))
        rows += parse_treasury_csv(_downloaded[key], entry["locator"])
    return rows


# ---------------------------------------------------------------- Bureau of Labor Statistics

BLS_URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_YEARS_PER_REQUEST = 10  # the limit for requests made without a registration key
BLS_SERIES_PER_REQUEST = 25  # the limit for requests made without a registration key


def parse_bls_payload(text: str) -> dict[str, list[Reading]]:
    """Read the Bureau's reply into readings for each series.

    text  The reply, as JSON text. Monthly periods are coded M01 to M12. M13 is an
          annual average and is skipped. Quarterly periods are coded Q01 to Q04 and are
          dated at the first month of the quarter. A value of "-" means not available.
    """
    reply = json.loads(text)
    if reply.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(f"The Bureau of Labor Statistics refused the request: {reply.get('message')}")
    result: dict[str, list[Reading]] = {}
    for series in reply["Results"]["series"]:
        rows = []
        for item in series["data"]:
            code = item["period"]
            if code.startswith("M") and code != "M13":
                month = int(code[1:])
            elif code.startswith("Q") and code != "Q05":
                month = 3 * int(code[1:]) - 2
            else:
                continue
            try:
                rows.append((f"{item['year']}-{month:02d}-01", float(item["value"])))
            except ValueError:
                continue
        result[series["seriesID"]] = sorted(rows)
    return result


def _bls_request(series_ids: list[str], first_year: int, last_year: int) -> dict[str, list[Reading]]:
    """Ask the Bureau for several series over a span of years, within its request limits.

    series_ids  The Bureau's ids for the series wanted.
    first_year  The first year wanted.
    last_year   The last year wanted. The span is cut into pieces the Bureau accepts.
    """
    result: dict[str, list[Reading]] = {series_id: [] for series_id in series_ids}
    for start in range(first_year, last_year + 1, BLS_YEARS_PER_REQUEST):
        end = min(start + BLS_YEARS_PER_REQUEST - 1, last_year)
        for index in range(0, len(series_ids), BLS_SERIES_PER_REQUEST):
            batch = series_ids[index : index + BLS_SERIES_PER_REQUEST]
            reply = _download(BLS_URL, {"seriesid": batch, "startyear": str(start), "endyear": str(end)})
            for series_id, rows in parse_bls_payload(reply).items():
                result[series_id] += rows
    return result


def fetch_bls(entry: dict, root: Path) -> list[Reading]:
    """Download a series from the Bureau of Labor Statistics.

    entry  The registry row. Its locator is the Bureau's series id.
    root   The data folder. The registry there is read so that every Bureau series is
           requested together, because the Bureau limits the number of requests in a day.

    The first Bureau series asked for in a run triggers one batch for all of them: the
    whole history for series the store does not hold yet, and the last ten years for
    the rest. Later calls in the same run are answered from that batch.
    """
    if "bls" not in _downloaded:
        from .registry import load_registry  # imported here because registry.py does not need fetchers

        entries = [row for row in load_registry(root) if row["kind"] == "bls"]
        this_year = date.today().year
        new = [row["locator"] for row in entries if _is_first_load(row, root)]
        held = [row["locator"] for row in entries if not _is_first_load(row, root)]
        batch: dict[str, list[Reading]] = {}
        if new:
            batch.update(_bls_request(new, FIRST_YEAR, this_year))
        if held:
            batch.update(_bls_request(held, this_year - BLS_YEARS_PER_REQUEST + 1, this_year))
        _downloaded["bls"] = batch
    return sorted(_downloaded["bls"].get(entry["locator"], []))


# ---------------------------------------------------------------- Federal Reserve Bank of New York

NYFED_URL = "https://markets.newyorkfed.org/api/rates/{path}/search.json?startDate={start}&endDate={end}"
NYFED_RECENT_DAYS = 90  # a later run rereads this many days, to catch a revised rate


def parse_nyfed_rates(text: str) -> list[Reading]:
    """Read the New York Fed's reply into daily readings.

    text  The reply, as JSON text. Each entry has an effective date and a rate in percent.
          An entry with no rate is skipped.
    """
    rows = []
    for item in json.loads(text).get("refRates", []):
        if item.get("percentRate") is not None:
            rows.append((item["effectiveDate"], float(item["percentRate"])))
    return sorted(rows)


def fetch_nyfed_rate(entry: dict, root: Path) -> list[Reading]:
    """Download a daily reference rate from the Federal Reserve Bank of New York.

    entry  The registry row. Its locator is the rate's path on the New York Fed's
           service: "secured/sofr" for the overnight financing rate, or "unsecured/effr"
           for the effective federal funds rate.
    root   The data folder, used to tell a first load from a later run.
    """
    today = date.today()
    start = date(FIRST_YEAR, 1, 1) if _is_first_load(entry, root) else date.fromordinal(today.toordinal() - NYFED_RECENT_DAYS)
    url = NYFED_URL.format(path=entry["locator"], start=start.isoformat(), end=today.isoformat())
    return parse_nyfed_rates(_download(url))


# ---------------------------------------------------------------- Census Bureau building permits

CENSUS_COUNTY_PERMITS_URL = "https://www2.census.gov/econ/bps/County/co{year}a.txt"
CENSUS_UNITS_COLUMNS = (7, 10, 13, 16)  # units in buildings of 1, 2, 3 to 4, and 5 or more homes


def parse_census_county_permits(text: str, county_fips: str) -> float | None:
    """Read one county's permitted homes for one year out of a Census annual file.

    text         The file's text. After two header lines, each line is one county, with
                 the state code in the second column and the county code in the third.
    county_fips  The five-digit code: two digits for the state, three for the county.

    Returns the homes permitted, summed over all building sizes, or None when the county
    is not in the file.
    """
    state, county = county_fips[:2], county_fips[2:]
    for line in csv.reader(io.StringIO(text)):
        if len(line) > max(CENSUS_UNITS_COLUMNS) and line[1].strip() == state and line[2].strip() == county:
            return float(sum(int(line[index]) for index in CENSUS_UNITS_COLUMNS))
    return None


def fetch_census_county_permits(entry: dict, root: Path) -> list[Reading]:
    """Download yearly homes permitted in one county from the Census Bureau.

    entry  The registry row. Its locator is the county's five-digit code, for example
           "33009".
    root   The data folder, used to tell a first load from a later run.

    The Bureau publishes one file for each year, some months after the year ends. A file
    that is not out yet is skipped for the two latest years only. A missing file for any
    earlier year is an error, because that would leave a hole in the history.
    """
    this_year = date.today().year
    years = range(FIRST_YEAR, this_year + 1) if _is_first_load(entry, root) else range(this_year - 2, this_year + 1)
    rows: list[Reading] = []
    for year in years:
        key = f"census_county:{year}"
        if key not in _downloaded:
            try:
                _downloaded[key] = _download(CENSUS_COUNTY_PERMITS_URL.format(year=year))
            except urllib.error.HTTPError as error:
                if error.code == 404 and year >= this_year - 1:
                    _downloaded[key] = ""
                else:
                    raise
        units = parse_census_county_permits(_downloaded[key], entry["locator"])
        if units is not None:
            rows.append((f"{year}-01-01", units))
    return rows


# ---------------------------------------------------------------- Federal Reserve Board releases

FRB_URL = "https://www.federalreserve.gov/datadownload/Output.aspx?rel={release}&filetype=zip"


def parse_frb_series(xml_text: str, series_name: str) -> list[Reading]:
    """Read one series out of a Federal Reserve Board release file.

    xml_text     The text of the release's data file. It holds every series in the
                 release, each as a block of dated observations.
    series_name  The Board's name for the series wanted, for example "SUBLPDRCSC_N.Q".

    An observation with no usable number is skipped. Raises an error when the series is
    not in the file, since that means the name is wrong or the Board has renamed it.
    """
    for attributes, body in re.findall(r"<kf:Series ([^>]*)>(.*?)</kf:Series>", xml_text, flags=re.S):
        name = re.search(r'SERIES_NAME="([^"]*)"', attributes)
        if not name or name.group(1) != series_name:
            continue
        rows = []
        for observation in re.findall(r"<frb:Obs ([^>]*)/>", body):
            value = re.search(r'OBS_VALUE="([^"]*)"', observation)
            period = re.search(r'TIME_PERIOD="([^"]*)"', observation)
            try:
                rows.append((period.group(1)[:10], float(value.group(1))))
            except (AttributeError, ValueError):
                continue
        return sorted(rows)
    raise KeyError(f"The release file has no series named {series_name}")


def fetch_frb_release(entry: dict, root: Path) -> list[Reading]:
    """Download a series from one of the Federal Reserve Board's statistical releases.

    entry  The registry row. Its locator is the release code and the series name joined
           by a colon, for example "SLOOS:SUBLPDRCSC_N.Q". CHGDEL is the release on loan
           charge-offs and delinquencies, and SLOOS is the bank lending survey.
    root   Not used. Every fetcher takes it so they can all be called the same way.

    The Board offers each release as one zipped file holding its whole history, so every
    run reads the full series. The file is unzipped in memory and nothing in it is run.
    """
    release, series_name = entry["locator"].split(":", 1)
    key = f"frb:{release}"
    if key not in _downloaded:
        request = urllib.request.Request(FRB_URL.format(release=release), headers={"User-Agent": CLIENT_NAME})
        with urllib.request.urlopen(request, timeout=120, context=_secure_context()) as response:
            archive = zipfile.ZipFile(io.BytesIO(response.read()))
        data_name = next(name for name in archive.namelist() if name.endswith("_data.xml"))
        _downloaded[key] = archive.read(data_name).decode("utf-8", errors="replace")
    return parse_frb_series(_downloaded[key], series_name)


# ---------------------------------------------------------------- Bureau of Economic Analysis

BEA_MONTHLY_URL = "https://apps.bea.gov/national/Release/TXT/NipaDataM.txt"


def parse_bea_monthly(text: str, series_code: str) -> list[Reading]:
    """Read one series out of the Bureau of Economic Analysis monthly national accounts file.

    text         The file's text. Each line is a series code, a period such as 2024M03,
                 and a value in quotes that may contain commas.
    series_code  The Bureau's code for the series wanted, for example "DPCCRG", the
                 price index for consumer spending excluding food and energy. The match
                 is on the whole code, so "DPCCRG" does not pick up "DPCCRGM".
    """
    rows = []
    prefix = series_code + ","
    for line in text.splitlines():
        if not line.startswith(prefix):
            continue
        _, period, value = next(csv.reader([line]))
        year, month = period.split("M")
        try:
            rows.append((f"{year}-{int(month):02d}-01", float(value.replace(",", ""))))
        except ValueError:
            continue
    return sorted(row for row in rows if int(row[0][:4]) >= FIRST_YEAR)


def fetch_bea_monthly(entry: dict, root: Path) -> list[Reading]:
    """Download a monthly national accounts series from the Bureau of Economic Analysis.

    entry  The registry row. Its locator is the Bureau's series code.
    root   Not used. Every fetcher takes it so they can all be called the same way.

    The Bureau publishes all monthly series in one public file that needs no key. The
    file is large, about 37 megabytes, so it is downloaded once in a run however many of
    its series the registry lists.
    """
    if "bea_monthly" not in _downloaded:
        _downloaded["bea_monthly"] = _download(BEA_MONTHLY_URL)
    return parse_bea_monthly(_downloaded["bea_monthly"], entry["locator"])


# The kinds a registry row may name. A new kind of source is one new function and one line here.
FETCHERS = {
    "local_csv": fetch_local_csv,
    "treasury_par_yield": fetch_treasury_par_yield,
    "bls": fetch_bls,
    "nyfed_rate": fetch_nyfed_rate,
    "census_county_permits": fetch_census_county_permits,
    "frb_release": fetch_frb_release,
    "bea_monthly": fetch_bea_monthly,
}
