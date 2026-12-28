"""The store: dated readings kept as plain files that only grow.

Layout of a data folder (the "root"). It is meant to be its own git repository.

  registry.csv         one row for each series: what it is and how to fetch it
  series/<id>.csv      every reading of one series, with the date each became known
  runs/run_log.csv     one row for each attempt to update a series

What calls what: update.py reads the registry, calls fetchers.py and adds rows.
reader.py is the only way the rest of the code reads readings. health.py reads the run log.
"""
