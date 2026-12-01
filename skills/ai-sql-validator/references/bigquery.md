# BigQuery notes

Verify against current BigQuery docs before relying on a detail.

- String comparison is case sensitive by default. There is no `ILIKE`: use `LOWER(col) LIKE ...`.
- MERGE: if several source rows match one target row for an UPDATE or DELETE, the statement errors. Dedupe the source first.
- Division: `SAFE_DIVIDE(a, b)` returns NULL on zero; plain `/` errors. `SAFE_CAST(x AS type)` returns NULL on failure.
- Exclude columns with `SELECT * EXCEPT (col)`. `EXCLUDE` is not the BigQuery keyword for this.
- Intervals are unquoted: `INTERVAL 30 DAY`, not `INTERVAL '30 days'`. Add with `DATE_ADD` / `TIMESTAMP_ADD`, subtract with `DATE_SUB` / `TIMESTAMP_SUB`.
- `CURRENT_TIMESTAMP()` and `CURRENT_DATE()`; `NOW()`, `GETDATE()`, `DATEADD`, `ISNULL`, `NVL`, `IFF` do not exist.
- No `::` cast operator: use `CAST(x AS type)`.
- `QUALIFY` must be used with a window function in the query.
- Partitioned table reload: filter on the partition column in both the DELETE and the SELECT so only that slice is scanned and replaced. In dbt use the `insert_overwrite` strategy with `partition_by`.
- Cost: select only needed columns. `SELECT *` bills every column read.
- Cost check before running a big query: `bq query --dry_run` reports bytes that would be processed without running it.
