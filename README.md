# data-pipeline

Sample repository for workload UI testing.

Nightly ETL that loads the daily orders export into the warehouse:
extract, transform (validate, dedupe, quarantine bad rows), load
(idempotent, one transaction) and verify. Standard library only.
See [docs/DESIGN.md](docs/DESIGN.md).

## Run

```
python -m jobs.nightly_load --date 2026-12-01
```

## Test

```
pip install -r requirements-dev.txt
python -m pytest
```

## Status

Stable. See releases for the current version.
