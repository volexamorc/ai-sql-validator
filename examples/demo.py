"""Two silent failures, reproduced locally with DuckDB. No warehouse, no account.

    pip install sqlglot duckdb
    python examples/demo.py

The model runs without error both times. The generated checks are what show the problem.
"""
import os, subprocess, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get("SCRIPTS", os.path.join(HERE, "..", "skills", "ai-sql-validator", "scripts"))
MODEL = os.path.join(HERE, "daily_revenue.sql")


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args],
                          capture_output=True, text=True, check=True).stdout


def checks():
    out = run("make_checks.py", "-d", "duckdb", "--grain", "order_date", MODEL)
    blocks, cur = [], None
    for line in out.splitlines():
        if line.startswith("-- CHECK"):
            cur = {"title": line, "sql": []}
            blocks.append(cur)
        elif cur is not None and not line.startswith("--") and line.strip():
            cur["sql"].append(line)
    return {b["title"].split("(")[1].split(",")[0]: " ".join(b["sql"]) for b in blocks}


def show(con, title, sql):
    print(f"\n  {title}")
    for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
        for row in con.execute(stmt).fetchall():
            print("   ", row)


def setup(status_in_table):
    con = duckdb.connect()
    con.execute("create schema raw; create schema analytics")
    con.execute("create table raw.orders(id int, order_date date, status varchar, amount double)")
    con.execute("create table raw.order_items(order_id int, sku varchar)")
    con.execute(f"insert into raw.orders values (1,'2026-01-01','{status_in_table}',100),(2,'2026-01-01','{status_in_table}',50)")
    con.execute("insert into raw.order_items values (1,'a'),(1,'b'),(1,'c'),(2,'a')")
    con.execute("create table analytics.daily_revenue(order_date date, revenue double)")
    return con


def pipeline(con):
    con.execute(open(MODEL).read())
    return con.execute("select * from analytics.daily_revenue").fetchall()


print("static check on the model:")
print(run("check_sql.py", "-d", "duckdb", MODEL) or "  (no findings)")
c = checks()

print("=" * 60, "\nCase 1: the table stores 'Completed', the model filters on 'completed'")
con = setup("Completed")
rows = pipeline(con)
print("  job result: success, rows written =", len(rows), "->", rows)
show(con, "literal_values", c["literal_values"])
show(con, "literal_lookup", c["literal_lookup"])

print("=" * 60, "\nCase 2: casing is right, but order_items has several rows per order")
con = setup("completed")
print("  job result: success, daily_revenue =", pipeline(con))
show(con, "base_totals", c["base_totals"])
show(con, "join_progression", c["join_progression"])
