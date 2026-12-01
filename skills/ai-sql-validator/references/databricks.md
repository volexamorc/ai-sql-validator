# Databricks (Spark SQL, Delta) notes

Verify against current Databricks docs before relying on a detail.

- String comparison is case sensitive.
- MERGE on Delta: if several source rows match one target row, the merge errors. Dedupe the source first.
- Division: `try_divide(a, b)` returns NULL on zero. `try_cast(x AS type)` returns NULL on failure. Whether plain `/` errors on zero depends on ANSI mode setting for your runtime, so do not assume.
- Exclude columns with `SELECT * EXCEPT (col)`.
- No `TOP n`: use `LIMIT n`.
- Not Databricks: `SAFE_DIVIDE`, `SAFE_CAST`, `GETDATE`, `DIV0` (other warehouses).
- Idempotent reload: `INSERT OVERWRITE` with dynamic partition overwrite, or `INSERT INTO t REPLACE WHERE <predicate> SELECT ...`, or MERGE on a unique key.
