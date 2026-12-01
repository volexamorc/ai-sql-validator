# ai-sql-validator

Validates AI-generated warehouse SQL. A reconciliation step for coding agents that write it.

After the agent writes a query, ai-sql-validator parses it for known defects, then prints read-only queries that recompute the result from the source tables. The agent runs them and compares the numbers with the model's output.

Snowflake, BigQuery, Databricks. Claude Code, Codex, Cursor. MIT.

## Who it's for

Data engineers, analytics engineers and analysts who let a coding agent write or edit warehouse SQL. Most useful when the output feeds dashboards, finance or revenue reporting, reverse ETL or ML features, where a wrong number can sit unnoticed.

Use it when the agent is:

- writing a new dbt model or pipeline query
- editing a model that other tables depend on
- adding an incremental load or running a backfill
- translating SQL from one warehouse dialect to another

Not for query cost tuning, orchestration or monitoring of tables already in production.

## Checks

- Join fan-out and grain: row count after each join, duplicate and NULL keys
- Filter literals against the values stored in the column
- Base-table totals against the model's totals
- Rerun and backfill safety (idempotency)
- Incremental watermarks and late-arriving rows
- Schema snapshot for drift
- Dialect functions, `NOT IN` with NULLs, `= NULL`, `LEFT JOIN` filtered in `WHERE`, cross joins, unfiltered `DELETE` and `UPDATE`

## Install

```bash
npx skills add volexamorc/ai-sql-validator
```

Needs Python 3 and `pip install sqlglot`.

## Use

The agent runs both scripts itself. To run them by hand:

```bash
python3 skills/ai-sql-validator/scripts/check_sql.py -d snowflake model.sql
python3 skills/ai-sql-validator/scripts/make_checks.py -d snowflake --grain order_date model.sql
```

`check_sql.py` needs no data. `make_checks.py` prints SELECT statements only. Neither script connects to a database.

Local demo on DuckDB, no warehouse: `python examples/demo.py`

## Notes

- The agent runs the printed queries with its own credentials. Use a read-only role.
- Each model produces about 7 to 9 queries. On large tables, add a date range.

## Limits

- Correctness only, not cost. For cost, use your warehouse's dry run or EXPLAIN.
- A clean result means no known pattern matched. Business rules are yours to define.
- Jinja-heavy dbt files that cannot be parsed are skipped with a note.

## Contributing

Query flagged wrongly, or a defect it misses? Open an issue with the SQL, the dialect and the expected result.

## License

MIT
