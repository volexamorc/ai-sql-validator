#!/usr/bin/env python3
"""make_checks.py: generate independent reconciliation checks for a SQL model.

Reads a SELECT, CREATE TABLE AS, INSERT ... SELECT or dbt model and PRINTS check
queries. It never connects to a database and never runs anything. Run the
printed checks yourself (read-only), then compare against the model output.

Checks written (each is independent of the filters it audits):
  1. literal values   do the string values in your filters exist, spelled exactly?
  2. join progression row count after each join: a jump means fan-out
  3. base totals      SUM over the base table, raw and with base-only filters
  4. grain            duplicate and NULL keys in the output (needs --grain)

Usage:
    make_checks.py model.sql --dialect snowflake [--grain order_id,line_no] [--json]
For dbt, run `dbt compile` and pass the compiled file so relation names are real.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_sql  # noqa: E402  (same folder)
import sqlglot  # noqa: E402
from sqlglot import exp  # noqa: E402

MAX_SCOPES = 6
MAX_LITERALS = 8


def cte_names(node):
    w = node.args.get("with_") or node.args.get("with")
    return {c.alias_or_name for c in w.expressions} if w else set()


def top_of(node):
    while node.parent is not None:
        node = node.parent
    return node


def all_ctes(top):
    names = set()
    for w in top.find_all(exp.With):
        names |= {c.alias_or_name for c in w.expressions}
    return names


def phys_tables(select, ctes):
    """alias -> exp.Table for physical tables in FROM and JOINs of this select."""
    out = {}
    frm = select.args.get("from_") or select.args.get("from")
    items = [frm.this] if frm is not None else []
    items += [j.this for j in (select.args.get("joins") or [])]
    for t in items:
        if isinstance(t, exp.Table) and isinstance(t.this, exp.Identifier) and t.name not in ctes:
            out[t.alias_or_name] = t
    return out


def table_sql(t, dialect):
    c = t.copy()
    c.set("alias", None)
    return c.sql(dialect=dialect)


def col_sql(col, dialect):
    return exp.column(col.name).sql(dialect=dialect)


def lit_sql(value, dialect):
    return exp.Literal.string(value).sql(dialect=dialect)


def resolve(col, tables):
    if col.table:
        return tables.get(col.table)
    return next(iter(tables.values())) if len(tables) == 1 else None


def string_predicates(select):
    """Yield (column, [string values]) for col = 'x', col IN ('x','y'), col LIKE 'x'."""
    where = select.args.get("where")
    nodes = list(where.find_all(exp.EQ, exp.NEQ, exp.In, exp.Like)) if where else []
    for j in select.args.get("joins") or []:
        if j.args.get("on"):
            nodes += list(j.args["on"].find_all(exp.EQ, exp.NEQ, exp.In, exp.Like))
    for n in nodes:
        if isinstance(n, exp.In):
            col, lits = n.this, n.expressions
        else:
            col, other = n.left, n.right
            if isinstance(col, exp.Literal):
                col, other = other, col
            lits = [other]
        if isinstance(col, exp.Column) and lits and all(isinstance(x, exp.Literal) and x.is_string for x in lits):
            yield col, [x.name for x in lits]


def with_prefix(select, top, dialect):
    w = select.args.get("with_")
    if w is None:
        tw = top.args.get("with_")
        if tw is None and isinstance(top, (exp.Create, exp.Insert)) and top.expression is not None:
            tw = top.expression.args.get("with_")
        w = tw
    return (w.sql(dialect=dialect) + "\n") if w is not None else ""


def base_only_filter(select, base_alias, single):
    where = select.args.get("where")
    keep = []
    for c in check_sql._conjuncts(where):
        cols = list(c.find_all(exp.Column))
        if cols and all((col.table == base_alias) or (not col.table and single) for col in cols) \
                and not c.find(exp.Subquery):
            keep.append(c)
    return keep


def scopes_for(stmt):
    q = check_sql._outer_query(stmt)
    if q is None:
        return []
    selects = [q] + [s for s in stmt.find_all(exp.Select) if s is not q]
    return selects[:MAX_SCOPES]


def schema_sql(t, dialect):
    """Read-only query listing columns and types of a physical table."""
    name = t.name
    schema = t.args.get("db")
    schema = schema.name if schema is not None else None
    if dialect in ("databricks", "spark"):
        return "DESCRIBE TABLE %s;" % table_sql(t, dialect)
    if dialect == "bigquery":
        ds = (schema + ".") if schema else ""
        return ("SELECT column_name, data_type FROM %s`INFORMATION_SCHEMA`.COLUMNS WHERE table_name = '%s' "
                "ORDER BY ordinal_position;" % (ds, name)).replace("`INFORMATION_SCHEMA`", "INFORMATION_SCHEMA")
    if dialect == "snowflake":
        sch = (" AND table_schema = UPPER('%s')" % schema) if schema else ""
        return ("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = UPPER('%s')%s "
                "ORDER BY ordinal_position;" % (name, sch))
    sch = (" AND table_schema = '%s'" % schema) if schema else ""
    return ("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = '%s'%s "
            "ORDER BY ordinal_position;" % (name, sch))


def build(sql_text, dialect, grain):
    sql, _ctx = check_sql.strip_jinja(sql_text)
    stmts = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    checks = []
    seen_lit = set()
    seen_schema = set()
    for si, stmt in enumerate(stmts, 1):
        top = top_of(stmt)
        ctes = all_ctes(top)
        for select in scopes_for(stmt):
            tables = phys_tables(select, ctes)
            label = "stmt %d" % si
            # 1. literal values
            for col, lits in string_predicates(select):
                t = resolve(col, tables)
                if t is None:
                    continue
                key = (table_sql(t, dialect), col.name)
                if key in seen_lit:
                    continue
                seen_lit.add(key)
                ts, cs = table_sql(t, dialect), col_sql(col, dialect)
                branches = ["SELECT %s AS literal, COUNT(*) AS matching_rows FROM %s WHERE %s = %s"
                            % (lit_sql(v, dialect), ts, cs, lit_sql(v, dialect)) for v in lits[:MAX_LITERALS]]
                checks.append(dict(
                    kind="literal_values", scope=label,
                    title="Do the filter values for %s.%s exist, spelled exactly?" % (t.name, col.name),
                    expect="matching_rows > 0 for every literal. 0 means a typo, wrong casing or invented value (silent empty or NULL result).",
                    sql="\nUNION ALL\n".join(branches) + ";"))
                checks.append(dict(
                    kind="literal_lookup", scope=label,
                    title="Actual values of %s.%s" % (t.name, col.name),
                    expect="Compare against your literals (case, spaces, spelling).",
                    sql="SELECT %s AS value, COUNT(*) AS n FROM %s GROUP BY 1 ORDER BY n DESC LIMIT 50;" % (cs, ts)))
            # 1b. schema snapshot (drift)
            for t in list(tables.values())[:4]:
                key = table_sql(t, dialect)
                if key in seen_schema or len(seen_schema) >= 4:
                    continue
                seen_schema.add(key)
                checks.append(dict(
                    kind="schema_snapshot", scope=label,
                    title="Columns and types of %s (schema drift)" % t.name,
                    expect="Save this output. Added, removed or retyped columns versus the last run, or versus what the model assumes, are schema drift.",
                    sql=schema_sql(t, dialect)))
            # 2. join progression
            joins = select.args.get("joins") or []
            if joins and len(joins) <= 6:
                frm = select.args.get("from_") or select.args.get("from")
                if frm is not None:
                    branches = []
                    for k in range(len(joins) + 1):
                        s = select.copy()
                        s.set("joins", [j.copy() for j in joins[:k]])
                        for arg in ("where", "group", "having", "qualify", "order", "limit", "distinct", "with_", "with"):
                            s.set(arg, None)
                        s.set("expressions", [exp.alias_(exp.Count(this=exp.Star()), "n")])
                        branch = s.sql(dialect=dialect)
                        branches.append(branch.replace("SELECT COUNT(*) AS n", "SELECT %d AS joins_applied, COUNT(*) AS n" % k, 1))
                    names = [j.this.alias_or_name if j.this is not None else "?" for j in joins]
                    checks.append(dict(
                        kind="join_progression", scope=label,
                        title="Row count after each join (joins in order: %s)" % ", ".join(names),
                        expect="n should not grow on joins meant to be 1:1 lookups. A jump means fan-out and inflates SUM/COUNT.",
                        sql=with_prefix(select, top, dialect) + "\nUNION ALL\n".join(branches) + ";"))
            # 2b. row retention of base-only filters
            frm0 = select.args.get("from_") or select.args.get("from")
            base0 = frm0.this if frm0 is not None else None
            if isinstance(base0, exp.Table) and base0.alias_or_name in tables:
                filt0 = base_only_filter(select, base0.alias_or_name, len(tables) == 1)
                if filt0:
                    cond0 = " AND ".join(f.copy().transform(
                        lambda n: exp.column(n.name) if isinstance(n, exp.Column) else n).sql(dialect=dialect) for f in filt0)
                    checks.append(dict(
                        kind="row_retention", scope=label,
                        title="Rows of %s kept by the filters on it" % base0.name,
                        expect="kept_rows should be the share you expect. kept_rows = 0, or far lower than expected, means the filters drop valid rows.",
                        sql="SELECT COUNT(*) AS base_rows, COUNT(CASE WHEN %s THEN 1 END) AS kept_rows FROM %s;"
                            % (cond0, table_sql(base0, dialect))))
            # 3. base totals
            frm = select.args.get("from_") or select.args.get("from")
            base = frm.this if frm is not None else None
            if isinstance(base, exp.Table) and base.alias_or_name in tables:
                alias = base.alias_or_name
                single = len(tables) == 1
                done = 0
                for agg in select.find_all(exp.Sum):
                    c = agg.this
                    if not isinstance(c, exp.Column) or (c.table and c.table != alias) or (not c.table and not single):
                        continue
                    ts, cs = table_sql(base, dialect), col_sql(c, dialect)
                    filt = base_only_filter(select, alias, single)
                    w = ""
                    if filt:
                        cond = " AND ".join(f.copy().transform(
                            lambda n: exp.column(n.name) if isinstance(n, exp.Column) else n).sql(dialect=dialect) for f in filt)
                        w = " WHERE " + cond
                    checks.append(dict(
                        kind="base_totals", scope=label,
                        title="Base total of %s.%s, raw and with base-only filters" % (base.name, c.name),
                        expect="The model's SUM of this column (with the same filters, summed across output rows) must equal base_filtered_total. A larger model total means join fan-out.",
                        sql="SELECT SUM(%s) AS raw_total FROM %s;\nSELECT SUM(%s) AS base_filtered_total FROM %s%s;" % (cs, ts, cs, ts, w)))
                    done += 1
                    if done >= 3:
                        break
        # 4. grain
        if grain:
            q = check_sql._outer_query(stmt)
            if q is not None:
                cols = ", ".join(exp.column(g.strip()).sql(dialect=dialect) for g in grain)
                nulls = " OR ".join("%s IS NULL" % exp.column(g.strip()).sql(dialect=dialect) for g in grain)
                inner = q.sql(dialect=dialect)
                checks.append(dict(
                    kind="grain_duplicates", scope="stmt %d" % si,
                    title="Duplicate rows at the declared grain (%s)" % ", ".join(grain),
                    expect="Zero rows. Any row means the output is not unique at this grain (fan-out or missing de-duplication).",
                    sql="SELECT %s, COUNT(*) AS n FROM (\n%s\n) AS q GROUP BY %s HAVING COUNT(*) > 1 ORDER BY n DESC LIMIT 20;"
                        % (cols, inner, cols)))
                checks.append(dict(
                    kind="grain_nulls", scope="stmt %d" % si,
                    title="NULL keys at the declared grain",
                    expect="rows_with_null_key = 0.",
                    sql="SELECT COUNT(*) AS rows_with_null_key FROM (\n%s\n) AS q WHERE %s;" % (inner, nulls)))
    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(description="Print independent reconciliation checks for a SQL model (read-only).")
    ap.add_argument("path", help="SQL file, or - for stdin")
    ap.add_argument("--dialect", "-d", required=True)
    ap.add_argument("--grain", help="comma-separated output key columns, enables duplicate and NULL key checks")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        text = sys.stdin.read() if args.path == "-" else open(args.path, encoding="utf-8").read()
    except OSError as e:
        sys.stderr.write("Cannot read %s: %s\n" % (args.path, e))
        return 2
    try:
        checks = build(text, args.dialect, [g for g in (args.grain or "").split(",") if g.strip()])
    except Exception as e:  # parse failures
        sys.stderr.write("Cannot build checks: %s\n" % str(e).splitlines()[0][:200])
        return 2
    if args.json:
        print(json.dumps(checks, indent=2))
        return 0
    if not checks:
        print("-- No checks generated (no string filters, joins, SUMs or --grain found).")
        return 0
    print("-- Generated checks. Read-only SELECTs. Nothing has been run.")
    print("-- Placeholders like ref_x or src_a__b come from dbt: compile first for real names.\n")
    for i, c in enumerate(checks, 1):
        print("-- CHECK %d (%s, %s): %s" % (i, c["kind"], c["scope"], c["title"]))
        print("-- expect: %s" % c["expect"])
        print(c["sql"] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
