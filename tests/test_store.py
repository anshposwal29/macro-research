"""Tests for the store. Every number here is made up."""

from datetime import date, datetime
from pathlib import Path

import pytest

from macro.store import events, health, reader, update
from macro.store.registry import load_registry

HEADER = "series_id,title,unit,kind,locator,cadence,lag_days,status,status_reason\n"


def make_root(tmp_path: Path, source_rows: str, extra_registry: str = "") -> Path:
    """Build a data folder with one hand-kept series called RATE."""
    (tmp_path / "incoming").mkdir()
    (tmp_path / "incoming" / "rate.csv").write_text("date,value\n" + source_rows)
    (tmp_path / "registry.csv").write_text(
        HEADER + "RATE,A made-up rate,%,local_csv,incoming/rate.csv,monthly,30,active,\n" + extra_registry
    )
    return tmp_path


def test_second_run_adds_nothing(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n2024-02-01,4.1\n")
    assert update.run(root, today=date(2024, 3, 15))[0]["result"] == "new"
    before = (root / "series" / "RATE.csv").read_text()
    assert update.run(root, today=date(2024, 3, 16))[0]["result"] == "nothing_new"
    assert (root / "series" / "RATE.csv").read_text() == before


def test_new_reading_is_dated_when_first_seen(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n")
    update.run(root, today=date(2024, 2, 10))
    (root / "incoming" / "rate.csv").write_text("date,value\n2024-01-01,4.0\n2024-02-01,4.1\n")
    update.run(root, today=date(2024, 3, 12))
    assert list(reader.as_of(root, "RATE", "2024-03-11").values) == [4.0]  # not known the day before
    assert list(reader.as_of(root, "RATE", "2024-03-12").values) == [4.0, 4.1]


def test_revision_is_added_and_the_old_value_stays_readable(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n")
    update.run(root, today=date(2024, 2, 10))
    (root / "incoming" / "rate.csv").write_text("date,value\n2024-01-01,4.3\n")
    update.run(root, today=date(2024, 4, 1))
    assert reader.as_of(root, "RATE", "2024-03-31").iloc[0] == 4.0
    assert reader.as_of(root, "RATE", "2024-04-01").iloc[0] == 4.3
    assert len(reader.all_rows(root, "RATE")) == 2  # nothing was overwritten


def test_history_loaded_first_is_dated_by_the_lag_and_labelled(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n")
    update.run(root, today=date(2024, 6, 1))
    row = reader.all_rows(root, "RATE").iloc[0]
    assert str(row["released"].date()) == "2024-01-31" and row["basis"] == "assumed"
    assert reader.as_of(root, "RATE", "2024-01-30").empty  # no look-ahead inside the lag


def test_a_broken_source_is_logged_and_does_not_stop_the_others(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n", "GONE,A missing file,%,local_csv,incoming/none.csv,monthly,30,active,\n")
    results = {line["series_id"]: line["result"] for line in update.run(root, today=date(2024, 2, 10))}
    assert results == {"RATE": "new", "GONE": "failed"}
    states = {r["series_id"]: r["state"] for r in health.source_health(root, now=datetime(2024, 2, 11))}
    assert states == {"RATE": "working", "GONE": "broken"}


def test_a_source_with_nothing_new_for_long_is_overdue_not_broken(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n")
    update.run(root, today=date(2024, 2, 10))
    update.run(root, today=date(2024, 9, 1))
    state = health.source_health(root, now=datetime(2024, 9, 2))[0]
    assert state["state"] == "overdue" and state["failures_in_a_row"] == 0


def test_retiring_needs_a_reason_and_is_never_automatic(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n", "OLD,Retired series,%,local_csv,incoming/rate.csv,monthly,30,retired,\n")
    with pytest.raises(ValueError, match="status_reason"):
        load_registry(root)


def test_treasury_file_is_read_by_maturity_column():
    from macro.store.fetchers import parse_treasury_csv

    text = 'Date,"5 Yr","10 Yr"\n01/03/2024,3.90,4.00\n01/02/2024,3.95,\n'
    assert parse_treasury_csv(text, "5 Yr") == [("2024-01-02", 3.95), ("2024-01-03", 3.90)]
    assert parse_treasury_csv(text, "10 Yr") == [("2024-01-03", 4.00)]  # an empty cell is skipped


def test_labor_statistics_reply_skips_annual_averages_and_missing_values():
    import json

    from macro.store.fetchers import parse_bls_payload

    reply = {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"seriesID": "X1", "data": [
        {"year": "2024", "period": "M13", "value": "9.9"},
        {"year": "2024", "period": "M02", "value": "2.5"},
        {"year": "2024", "period": "M01", "value": "-"},
        {"year": "2023", "period": "Q04", "value": "7.0"},
    ]}]}}
    assert parse_bls_payload(json.dumps(reply)) == {"X1": [("2023-10-01", 7.0), ("2024-02-01", 2.5)]}


def test_a_refused_labor_statistics_request_is_an_error():
    import json

    from macro.store.fetchers import parse_bls_payload

    with pytest.raises(RuntimeError, match="refused"):
        parse_bls_payload(json.dumps({"status": "REQUEST_NOT_PROCESSED", "message": ["daily limit reached"]}))


def test_new_york_fed_reply_is_read_and_sorted():
    from macro.store.fetchers import parse_nyfed_rates

    text = '{"refRates": [{"effectiveDate": "2024-01-03", "percentRate": 5.31}, {"effectiveDate": "2024-01-02", "percentRate": 5.30}, {"effectiveDate": "2024-01-01"}]}'
    assert parse_nyfed_rates(text) == [("2024-01-02", 5.30), ("2024-01-03", 5.31)]


def test_census_county_file_sums_homes_over_building_sizes():
    from macro.store.fetchers import parse_census_county_permits

    text = (
        "Survey,FIPS,FIPS,Region,Division,County,,1-unit,,,2-units,,,3-4 units,,,5+ units\n"
        "Date,State,County,Code,Code,Name,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value\n"
        "\n"
        "2024,99,001,1,1,Made-up County,10,10,1000,2,4,500,1,3,300,1,20,2000\n"
    )
    assert parse_census_county_permits(text, "99001") == 37.0
    assert parse_census_county_permits(text, "99002") is None


def test_board_release_file_gives_the_named_series_only():
    from macro.store.fetchers import parse_frb_series

    xml = (
        '<kf:Series CURRENCY="NA" SERIES_NAME="AAA.Q" ><frb:Obs OBS_STATUS="A" OBS_VALUE="1.5" TIME_PERIOD="2024-03-31" />'
        '<frb:Obs OBS_STATUS="ND" OBS_VALUE="ND" TIME_PERIOD="2024-06-30" /></kf:Series>'
        '<kf:Series SERIES_NAME="BBB.Q" ><frb:Obs OBS_STATUS="A" OBS_VALUE="9" TIME_PERIOD="2024-03-31" /></kf:Series>'
    )
    assert parse_frb_series(xml, "AAA.Q") == [("2024-03-31", 1.5)]
    with pytest.raises(KeyError):
        parse_frb_series(xml, "CCC.Q")


def test_history_already_published_is_never_dated_in_the_future(tmp_path):
    root = make_root(tmp_path, "2024-05-01,4.0\n")
    update.run(root, today=date(2024, 5, 10))  # the usual lag would say May 31
    assert str(reader.all_rows(root, "RATE").iloc[0]["released"].date()) == "2024-05-10"
    assert list(reader.as_of(root, "RATE", "2024-05-10").values) == [4.0]


def test_economic_analysis_file_matches_the_whole_series_code():
    from macro.store.fetchers import parse_bea_monthly

    text = '%SeriesCode,Period,Value\nABC,2024M01,"1,234.5"\nABCM,2024M01,"0.3"\nABC,2024M02,"1,240.0"\nABC,1980M01,"9.0"\n'
    assert parse_bea_monthly(text, "ABC") == [("2024-01-01", 1234.5), ("2024-02-01", 1240.0)]  # years before 1990 are left out


def test_fred_reply_is_read_into_memory_and_missing_days_are_dropped():
    from macro.store.live import parse_fred_observations

    text = '{"observations": [{"date": "2024-01-04", "value": "6.5"}, {"date": "2024-01-11", "value": "."}, {"date": "2024-01-18", "value": "6.6"}]}'
    series = parse_fred_observations(text, "MADE_UP")
    assert list(series.values) == [6.5, 6.6] and str(series.index[-1].date()) == "2024-01-18"


def test_fred_live_fetch_needs_your_own_key(monkeypatch=None):
    import os

    from macro.store import live

    saved = os.environ.pop(live.KEY_VARIABLE, None)
    try:
        with pytest.raises(RuntimeError, match="FRED_API_KEY"):
            live.fetch_fred_live("MADE_UP")
    finally:
        if saved is not None:
            os.environ[live.KEY_VARIABLE] = saved


def test_a_series_not_yet_expected_is_left_alone_until_the_weekly_recheck(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n2024-02-01,4.1\n")
    update.run(root, today=date(2024, 3, 15), only_due=True)  # never loaded, so it is fetched
    log_before = (root / "runs" / "run_log.csv").read_text()
    # The next reading is expected on 2024-02-01 plus 31 plus 30 days, which is 2 April.
    assert update.run(root, today=date(2024, 3, 16), only_due=True)[0]["result"] == "not_due"
    assert (root / "runs" / "run_log.csv").read_text() == log_before
    assert update.run(root, today=date(2024, 3, 22), only_due=True)[0]["result"] == "nothing_new"  # 7 days on
    assert update.run(root, today=date(2024, 4, 2), only_due=True)[0]["result"] == "nothing_new"  # expected


def test_a_series_whose_last_attempt_failed_is_always_due(tmp_path):
    root = make_root(tmp_path, "2024-01-01,4.0\n")
    update.run(root, today=date(2024, 1, 20), only_due=True)
    (root / "incoming" / "rate.csv").rename(root / "incoming" / "moved.csv")
    assert update.run(root, today=date(2024, 1, 27), only_due=True)[0]["result"] == "failed"
    (root / "incoming" / "moved.csv").rename(root / "incoming" / "rate.csv")
    assert update.run(root, today=date(2024, 1, 28), only_due=True)[0]["result"] == "nothing_new"


EVENT_HEADER = ",".join(events.COLUMNS) + "\n"


def test_events_known_on_a_date_leave_out_later_ones(tmp_path):
    (tmp_path / "events.csv").write_text(
        EVENT_HEADER
        + "E1,2024-03-01,2024-06-01,Northside,retail,demand,anchor store announces closing,down,large,B,vacancy rises next year,made-up row\n"
        + "E2,2024-05-10,,Northside,office,supply,permit filed for 3 buildings,up,medium,A,permits series rises,made-up row from 2024\n"
    )
    accepted, problems = events.load_events(tmp_path)
    assert [e["event_id"] for e in accepted] == ["E1", "E2"] and problems == []
    assert [e["event_id"] for e in events.events_as_of(tmp_path, date(2024, 4, 1))] == ["E1"]


def test_an_event_row_with_a_money_figure_or_a_bad_field_is_refused_and_reported(tmp_path):
    good = "E1,2024-03-01,,Northside,retail,demand,store closing,down,large,B,,made-up row\n"
    (tmp_path / "events.csv").write_text(
        EVENT_HEADER
        + good
        + "E2,2024-03-02,,Northside,retail,demand,lease signed,up,small,B,,rent of $22 a foot\n"
        + "E3,2024-03-03,,Northside,retail,demand,lease signed,up,small,B,,about 1.2 million in work\n"
        + "E4,03/04/2024,,Northside,retail,demand,lease signed,up,small,B,,made-up row\n"
        + "E5,2024-03-05,,Northside,retail,demand,lease signed,sideways,small,B,,made-up row\n"
        + good
    )
    accepted, problems = events.load_events(tmp_path)
    assert [e["event_id"] for e in accepted] == ["E1"]
    assert len(problems) == 5 and problems[0].startswith("Line 3") and "money figure" in problems[1]
    assert "repeats" in problems[4]
