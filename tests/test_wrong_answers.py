#!/usr/bin/env python3
"""Dynamic tests on DuckDB (NOT Snowflake/BigQuery): each silent-wrong-answer
failure is reproduced, then we assert the tool flags the SQL and/or the generated
check exposes the wrong number. Run: python3 -I tests/test_wrong_answers.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "ai-sql-validator", "scripts"))
import duckdb, check_sql, make_checks  # noqa: E402

fails = []
def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + detail) if detail else ""))
    if not cond: fails.append(name)

def rules(sql, d="duckdb"): return {r["rule"] for r in check_sql.check(sql, d)}
def run_checks(con, sql, grain=None):
    out = {}
    for c in make_checks.build(sql, "duckdb", grain):
        rows = []
        for stmt in [x for x in c["sql"].split(";") if x.strip()]:
            rows.append(con.execute(stmt).fetchall())
        out[(c["kind"], c["title"])] = rows
    return out

# 1. wrong literal casing: filter returns zero rows silently
con = duckdb.connect()
con.execute("create table orders as select * from (values (1,'Completed',10.0),(2,'Completed',20.0),(3,'Cancelled',5.0)) t(id,status,amount)")
q = "select sum(amount) as rev from orders where status = 'completed'"
ok("1a model silently returns NULL", con.execute(q).fetchone()[0] is None)
res = run_checks(con, q)
lit = [v[0] for (k, t), v in res.items() if k == "literal_values"]
ok("1b literal check exposes 0 matching rows", any(r[0][1] == 0 for r in lit), str(lit)[:120])
ok("1c literal check lists real spelling", any("Completed" in str(v) for v in res.values()))

# 2. join fan-out inflates SUM
con = duckdb.connect()
con.execute("create table orders as select * from (values (1,100.0),(2,50.0)) t(id,amount)")
con.execute("create table items as select * from (values (1,'a'),(1,'b'),(1,'c'),(2,'a')) t(order_id,sku)")
q = "select sum(o.amount) as rev from orders o join items i on i.order_id = o.id"
wrong = con.execute(q).fetchone()[0]; right = con.execute("select sum(amount) from orders").fetchone()[0]
ok("2a fan-out inflates revenue", wrong != right, "%s vs %s" % (wrong, right))
res = run_checks(con, q)
prog = [v[0] for (k, t), v in res.items() if k == "join_progression"]
counts = [r[1] for v in prog for r in v]
ok("2b join progression shows row jump", counts and max(counts) > min(counts), str(prog)[:150])
base = [v for (k, t), v in res.items() if k == "base_totals"]
ok("2c base total equals true figure, differs from model", any(abs(float(st[0][0]) - float(right)) < 1e-9 for v in base for st in v) and wrong != right, str(base)[:150])

# 3. non-idempotent insert duplicates on rerun
con = duckdb.connect()
con.execute("create table src as select * from (values (1,'2026-01-01'),(2,'2026-01-01')) t(id,d)")
con.execute("create table tgt(id int, d varchar)")
q = "insert into tgt select id, d from src"
for _ in range(2): con.execute(q)
ok("3a rerun duplicates rows", con.execute("select count(*) from tgt").fetchone()[0] == 4)
ok("3b tool flags NON_IDEMPOTENT_INSERT", "NON_IDEMPOTENT_INSERT" in rules(q))
q2 = "delete from tgt where d = '2026-01-01'; insert into tgt select id, d from src where d = '2026-01-01'"
con.execute("delete from tgt")
for _ in range(2):
    for s in q2.split(";"): con.execute(s)
ok("3c delete+insert slice is idempotent and not flagged", con.execute("select count(*) from tgt").fetchone()[0] == 2 and "NON_IDEMPOTENT_INSERT" not in rules(q2))

# 4. high-watermark filter misses a late-arriving row
con = duckdb.connect()
con.execute("create table src(id int, updated_at timestamp)")
con.execute("create table tgt(id int, updated_at timestamp)")
con.execute("insert into src values (1,'2026-01-01 10:00'),(2,'2026-01-01 12:00')")
inc = "insert into tgt select * from src where updated_at > (select max(updated_at) from tgt)"
con.execute("insert into tgt select * from src")
con.execute("insert into src values (3,'2026-01-01 11:00')")  # arrives late, older timestamp
con.execute(inc)
ok("4a late row is silently lost", con.execute("select count(*) from tgt").fetchone()[0] == 2 and con.execute("select count(*) from src").fetchone()[0] == 3)
ok("4b tool flags HIGH_WATERMARK", any(r.startswith("HIGH_WATERMARK") for r in rules(inc)), str(rules(inc)))

# 5. clean production-style SQL stays quiet and runs
con = duckdb.connect()
con.execute("create table orders as select * from (values (1,'Completed',10.0)) t(id,status,amount)")
good = "select status, sum(amount) as rev from orders where status = 'Completed' group by status"
ok("5 clean SQL: no ERROR/WARN", not [r for r in check_sql.check(good, "duckdb") if r["severity"] in ("ERROR", "WARN")])


# 6. (research: "filter meant for bad rows also removed valid ones, 12% lost") retention check exposes it
con = duckdb.connect()
con.execute("create table users as select * from (values (1,'a@x.com'),(2,'b@y.org'),(3,'c@z.org'),(4,'d@w.io')) t(id,email)")
q = "select id, email from users where email like '%.com'"
res = run_checks(con, q)
ret = [v[0][0] for (k, t), v in res.items() if k == "row_retention"]
ok("6 retention check shows 3 of 4 rows silently dropped", ret and ret[0][0] == 4 and ret[0][1] == 1, str(ret))

# 7. (research: "joins silently drop a large share of records") inner join loses rows
con = duckdb.connect()
con.execute("create table orders as select * from (values (1,1),(2,2),(3,3),(4,9)) t(id,customer_id)")
con.execute("create table customers as select * from (values (1),(2)) t(id)")
q = "select o.id from orders o join customers c on c.id = o.customer_id"
res = run_checks(con, q)
prog = [v[0] for (k, t), v in res.items() if k == "join_progression"][0]
ok("7 join progression shows rows dropping 4 -> 2", prog[0][1] == 4 and prog[1][1] == 2, str(prog))

# 8. (research: schema drift, 38% of postmortems) upstream adds a column; snapshot differs, SELECT * is flagged
con = duckdb.connect()
con.execute("create table src(id int, amount decimal(10,2))")
q = "select id, amount from src"
before = [v[0] for (k, t), v in run_checks(con, q).items() if k == "schema_snapshot"][0]
con.execute("alter table src add column discount decimal(10,2)")
after = [v[0] for (k, t), v in run_checks(con, q).items() if k == "schema_snapshot"][0]
ok("8a schema snapshot detects added column", before != after and len(after) == len(before) + 1, "%d -> %d columns" % (len(before), len(after)))
ok("8b CTAS select * flagged as drift-prone", "SELECT_STAR_INTO_TABLE" in rules("create table t2 as select * from src"))

# 9. T-SQL (Microsoft stack): clean idiomatic T-SQL must not false-alarm
tsql_clean = [
    "select top 10 id, isnull(amount, 0) as amount from dbo.orders order by id",
    "select o.id, dateadd(day, -7, getdate()) as d from dbo.orders o left join dbo.items i on i.order_id = o.id",
    "merge dbo.tgt as t using (select id, amt from dbo.src) as s on t.id = s.id when matched then update set t.amt = s.amt when not matched then insert (id, amt) values (s.id, s.amt);",
]
bad = [(q[:40], [r["rule"] for r in check_sql.check(q, "tsql") if r["severity"] in ("ERROR", "WARN")]) for q in tsql_clean]
bad = [b for b in bad if b[1]]
ok("9 clean T-SQL: no false alarms", not bad, str(bad))

print("\n%d failed" % len(fails) if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
