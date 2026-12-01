# Incremental loads and reruns

Every load must give the same table after one run or two.

| Pattern | Safe to rerun? | Use when |
|---|---|---|
| `INSERT INTO t SELECT ...` alone | No, duplicates | Never for scheduled loads |
| `TRUNCATE` + insert | Yes, but table is empty mid-run | Small tables, with consumers tolerant of a gap |
| Delete slice + insert slice (one transaction) | Yes | Date-partitioned facts |
| Partition overwrite | Yes | Partitioned warehouse tables |
| MERGE on a unique key | Yes, if source is unique on key | Mutable dimensions, upserts |

## Watermark filters
`WHERE updated_at > (SELECT MAX(updated_at) FROM target)` loses rows that arrive late with an older timestamp. Prefer a lookback: `WHERE updated_at > (SELECT MAX(updated_at) FROM target) - INTERVAL <n> <unit>` (syntax varies by warehouse, see the warehouse reference) plus a MERGE or delete+insert so reprocessed rows replace, not duplicate.

## dbt
An incremental model needs `unique_key` (or a partition strategy). `is_incremental()` with append and no key duplicates on rerun.

## Before trusting a load
Run `make_checks.py` with `--grain <keys>`: duplicate keys after a rerun mean the load is not idempotent.
