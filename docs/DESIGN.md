# data-pipeline: design

Status: implemented (v0.9). Owner: data platform team.

## 1. Problem

The orders service drops one CSV export per day. Finance and analytics need
those orders in the warehouse every morning: clean, deduplicated, and safe to
reload when something goes wrong.

## 2. Goals and non-goals

Goals
- Load yesterday's orders by 03:30 UTC (DAG starts 02:00, SLA 90 min).
- Reruns and backfills must never create duplicates (idempotent loads).
- Bad rows must not silently disappear. They go to a quarantine file with a reason.
- Stop the load if the source looks broken (too many bad rows).

Non-goals (for v0.9)
- Streaming or intra-day loads.
- Currency conversion. Amounts are stored in their original currency.
- Multiple source systems. Only the orders export is handled.

## 3. Shape of the solution

A classic four-step batch ETL. Each step is a plain Python module with no
third-party dependencies, so it runs anywhere Python 3.11 runs.

| Step | Module | What it does |
|---|---|---|
| extract | `pipeline/extract.py` | Reads `data/raw/orders/<YYYY-MM-DD>.csv`, checks required columns |
| transform | `pipeline/transform.py` | Validates each row, normalises values, keeps the latest version of each order |
| load | `pipeline/load.py` | Writes to the SQLite warehouse in one transaction; records the run |
| verify | `pipeline/verify.py` | Checks row counts and integrity after the load |

`jobs/nightly_load.py` runs the four steps for one day and returns an exit
code. `dags/warehouse_dag.py` tells the scheduler when and how to call it.

```mermaid
flowchart LR
    SRC[orders export CSV] --> E[extract]
    E --> T[transform]
    T -->|bad rows| Q[quarantine CSV]
    T -->|reject ratio over limit| STOP[exit 3, no load]
    T --> L[load: fact_orders + load_runs]
    L --> V[verify]
    V -->|fail| X[exit 4]
    V -->|ok| OK[exit 0]
```

## 4. Data model

Source columns: `order_id, customer_id, status, currency, amount, updated_at`.

Warehouse tables (SQLite at `PIPELINE_WAREHOUSE`):

`fact_orders`, one row per order (latest known version)

| Column | Type | Notes |
|---|---|---|
| order_id | TEXT PK | |
| customer_id | TEXT | required |
| status | TEXT | placed, paid, shipped, cancelled, refunded |
| currency | TEXT | USD, EUR, GBP |
| amount_cents | INTEGER | `>= 0`; stored as integer cents to avoid float rounding |
| updated_at | TEXT | ISO-8601, UTC |
| load_date | TEXT | which daily run wrote this row; indexed |

`load_runs` is the watermark: one row per loaded day with row count,
reject count and finish time. `next_window()` uses it to pick the next day
to load.

## 5. Transform rules

A row is rejected (and quarantined with a reason) if:
- `order_id` or `customer_id` is empty
- `status` is not one of the five known values
- `currency` is not supported
- `amount` is not a number, or is negative
- `updated_at` is not ISO-8601

Normalisation: status lower-cased, currency upper-cased, amount turned into
integer cents using `Decimal`, timestamps converted to UTC (naive timestamps
are assumed UTC).

Duplicates: the export can contain several versions of one order. We keep
the one with the newest `updated_at`.

## 6. Idempotency: why reruns are safe

`load()` runs in one SQLite transaction:

1. Delete every row whose `load_date` is the day being loaded.
2. Insert the day's orders. If an `order_id` already exists from another
   day, update it only when the incoming `updated_at` is newer or equal.
3. Upsert the `load_runs` row.

So running the same day twice gives the same result. If an order changes
on a later day, it moves to that later day's partition. Rerunning the
earlier day will not drag it back, because its older `updated_at` loses.

If the job crashes mid-load, the transaction rolls back and the warehouse
is untouched.

## 7. Failure handling

| Situation | Exit code | What happens |
|---|---|---|
| Success | 0 | Data loaded, run recorded |
| Source file missing | 2 | Nothing loaded. Usually the export is late; scheduler retries |
| Reject ratio over `PIPELINE_MAX_REJECT_RATIO` (default 5%) | 3 | Nothing loaded; quarantine file written for triage |
| Verification failed | 4 | Data is loaded but suspect; page on-call |

The DAG retries twice, 15 minutes apart. Retries are safe because of
section 6.

Why block on a reject ratio instead of loading the good rows? A sudden
spike in bad rows usually means the upstream export changed format. Loading
a partial day would give finance wrong totals that look right. Failing loudly
is better.

## 8. Operations

Run one day:
```
python -m jobs.nightly_load --date 2026-12-01
```

Backfill a range (stops at the first failing day):
```
python -m jobs.nightly_load --date 2026-11-01 --until 2026-11-30
```

No `--date` loads the day after the last successful run, capped at
yesterday. So after an outage, repeated runs catch up one day at a time.

## 9. Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PIPELINE_RAW_DIR` | `data/raw` | Where daily exports land |
| `PIPELINE_WAREHOUSE` | `data/warehouse.db` | SQLite warehouse file |
| `PIPELINE_QUARANTINE_DIR` | `data/quarantine` | Rejected rows with reasons |
| `PIPELINE_MAX_REJECT_RATIO` | `0.05` | Max share of bad rows before the load is blocked |

## 10. Trade-offs and limits

- **SQLite warehouse.** Zero setup, and good for one writer and a few GB.
  It will not handle concurrent writers or heavy BI queries. Moving to
  Postgres or a cloud warehouse only touches `pipeline/load.py` and `pipeline/verify.py`.
- **Whole-file reads.** Each day is read into memory. Fine up to a few
  million rows a day; beyond that, switch to chunked reads.
- **Daily partitions by load date, not order date.** Simple to reload, but
  "orders placed on day X" needs a query on `updated_at`, not `load_date`.

## 11. Testing

```
pip install -r requirements-dev.txt
python -m pytest
```

`tests/fixtures/orders/2026-12-01.csv` has 15 rows covering every reject
reason, a duplicate, mixed-case values and a non-UTC timestamp.
`tests/test_transform.py` checks the rules. `tests/test_nightly_load.py`
runs the whole job against a temp warehouse: load, quarantine, idempotent
rerun, missing source, reject threshold and watermark.

## 12. Roadmap

- v1.0: incremental loads by `updated_at` watermark (branch `feature/incremental-load`).
- v1.1: Postgres warehouse target.
- v1.2: currency conversion using daily FX rates.
