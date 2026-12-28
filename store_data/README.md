# Store data

Readings kept by `macro.store`. Files here are only ever added to.

- `registry.csv` lists each series and how it is fetched.
- `series/<id>.csv` holds one series: period, value, the date the value became known, and how that date was set.
- `runs/run_log.csv` records each update attempt.

## Sources

Every series comes straight from the U.S. agency that publishes it: the Treasury, the
Bureau of Labor Statistics, the Bureau of Economic Analysis and the Federal Reserve Board.
Their statistical data is in the public domain. Please cite the agency when you use it.
Nothing here is taken from an aggregator, because aggregators often do not allow their
content to be stored.

## Release dates

History loaded on the first run has no true release date, so it is dated by the series'
usual publication lag and marked `assumed`. Readings added by later runs are dated the
day they were first seen and marked `first_seen`.

## Update

    python3 -m macro.store.update --root store_data
    python3 -m macro.store.health --root store_data
