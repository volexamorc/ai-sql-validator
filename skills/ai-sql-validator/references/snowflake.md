# Snowflake notes

Verify against current Snowflake docs before relying on a detail.

- String comparison is case sensitive: `status = 'completed'` does not match `'Completed'`. Use the lookup check for real values, or `ILIKE` when case really varies.
- MERGE: if several source rows match one target row, Snowflake raises an error by default (`ERROR_ON_NONDETERMINISTIC_MERGE`). If that parameter is set false, the result is arbitrary. Dedupe the source first (`QUALIFY ROW_NUMBER() OVER (PARTITION BY key ORDER BY updated_at DESC) = 1`).
- Division: `DIV0(a, b)` returns 0, `DIV0NULL(a, b)` returns NULL, plain `/` errors on zero. Pick on purpose.
- Casting: `TRY_CAST(x AS type)` returns NULL on failure instead of erroring.
- Exclude columns with `SELECT * EXCLUDE (col)`. `EXCEPT` is not the Snowflake keyword for this.
- `QUALIFY` filters on window functions without a subquery.
- Not Snowflake: `SAFE_DIVIDE`, `SAFE_CAST`, `GENERATE_DATE_ARRAY`, `TIMESTAMP_SUB`, `FORMAT_DATE` (BigQuery habits).
- Idempotent reload of a slice: `DELETE FROM t WHERE load_date = :d;` then `INSERT ... SELECT ... WHERE load_date = :d;` in one transaction, or `INSERT OVERWRITE` for a full table.
