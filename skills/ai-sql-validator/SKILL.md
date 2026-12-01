---
name: ai-sql-validator
description: Write and check warehouse SQL for data pipelines (Snowflake, BigQuery, Databricks) so it returns the right numbers, not just runs. Use for ETL/ELT queries, MERGE, incremental loads, backfills, dbt model SQL. Not for query tuning only, BI, or schema design.
---

# ai-sql-validator

Goal: SQL that is correct on the real warehouse and safe to rerun. Passing without an error is not enough, because most pipeline bugs return a wrong number silently.

## Defer first
- dbt project detected (`dbt_project.yml`): follow the official dbt skills for project structure and testing; use this skill for the SQL inside models.
- Airflow DAGs: use Astronomer's skills for orchestration; use this skill for the SQL they run.

## Loop (do all steps, then stop)
1. **Confirm the target once.** Ask for the warehouse if it is not obvious (Snowflake, BigQuery, Databricks). Read the real schema (column names, types, grain) before writing. Never guess a column.
2. **Write the SQL.** Read only the one reference for that warehouse: `references/snowflake.md`, `references/bigquery.md`, or `references/databricks.md`. For loads, also read `references/incremental.md`.
3. **Check it.** Run `python3 scripts/check_sql.py model.sql --dialect <snowflake|bigquery|databricks>`. Fix every ERROR and WARN, then rerun. Read NOTEs and decide.
4. **Reconcile.** Run `python3 scripts/make_checks.py model.sql --dialect <d> --grain <keys>`. It prints read-only queries. Run them and compare to the model output:
   - literal check shows 0 matching rows: the filter value is misspelled or wrong case; use the lookup output for the real spelling.
   - row count jumps after a join: fan-out; dedupe or aggregate before joining.
   - base total differs from the model total with no filter explaining it: find out why before reporting.
   - row count after a join goes DOWN, or `row_retention` kept_rows is far below what you expect: a join or filter is silently dropping valid rows.
   - `schema_snapshot` differs from the last run or from what the model assumes: upstream schema drift; avoid `SELECT *` into tables.
   - duplicate or NULL grain keys: the model breaks its own key.
5. **Stop.** Report what was checked, what the checks returned, and what was NOT checked. Do not refactor, rename, or add features nobody asked for.

## Rules that always apply
- Scripts are local and read-only. They print SQL and never connect or execute. Run printed checks yourself, read-only, and ask before running anything that writes.
- Never run DELETE, TRUNCATE, DROP, or MERGE against a real table without the person confirming the target and a backup or time travel path.
- Every load must be safe to run twice. State how (partition overwrite, delete+insert slice, MERGE on a unique key).
- Incremental filters must tolerate late data (lookback window) or say why not.
- Say plainly when a check could not be run, for example no warehouse access. Do not claim the numbers are right without a reconciliation.

## Limits
`check_sql.py` is static: it parses with sqlglot and applies known-trap rules. It cannot see data, types, or warehouse settings. A clean result means no known trap was found, not that the SQL is correct. dbt files that use heavy Jinja may be skipped with a NOTE; compile them with `dbt compile` and check the compiled file.
