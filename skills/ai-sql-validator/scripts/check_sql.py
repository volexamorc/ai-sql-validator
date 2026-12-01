#!/usr/bin/env python3
"""check_sql.py: local, read-only checker for warehouse and pipeline SQL.

Parses SQL with sqlglot in the target dialect and reports dialect traps and
pipeline anti-patterns. It never connects to a database and never runs SQL.

Usage:
    check_sql.py model.sql --dialect snowflake
    check_sql.py a.sql b.sql --dialect bigquery --json
    cat q.sql | check_sql.py - --dialect databricks

Exit code: 0 no errors, 1 at least one ERROR finding, 2 usage or read failure.
Severities: ERROR (will fail or is destructive), WARN (likely wrong),
NOTE (advisory, verify).
"""
import argparse
import json
import re
import sys

try:
    import sqlglot
    from sqlglot import exp
    from sqlglot.dialects.dialect import Dialect
    from sqlglot.errors import SqlglotError
    from sqlglot.tokens import TokenType
except ImportError:
    sys.stderr.write("sqlglot is required: pip install sqlglot\n")
    sys.exit(2)

# ---------------------------------------------------------------- dbt jinja

def strip_jinja(sql):
    """Make dbt-style SQL parseable. Returns (sql, info). Line count is preserved."""
    info = {"jinja": False, "config": "", "incremental": False}
    if "{{" not in sql and "{%" not in sql and "{#" not in sql:
        return sql, info
    info["jinja"] = True

    def blank(m):  # keep newlines so line numbers stay stable
        return "\n" * m.group(0).count("\n")

    sql = re.sub(r"\{#.*?#\}", blank, sql, flags=re.S)

    def grab_config(m):
        info["config"] += m.group(0)
        return blank(m)

    sql = re.sub(r"\{\{\s*config\(.*?\)\s*\}\}", grab_config, sql, flags=re.S)
    if re.search(r"is_incremental\s*\(", sql):
        info["incremental"] = True

    def ref(m):
        return "ref_" + re.sub(r"\W", "_", m.group(1))

    sql = re.sub(r"\{\{\s*ref\(\s*['\"]([^'\"]+)['\"][^)]*\)\s*\}\}", ref, sql)
    sql = re.sub(r"\{\{\s*source\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}",
                 lambda m: "src_%s__%s" % (re.sub(r"\W", "_", m.group(1)), re.sub(r"\W", "_", m.group(2))), sql)
    sql = re.sub(r"\{\{\s*this\s*\}\}", "this_model", sql)
    TYPES = {"string": "varchar", "int": "int", "bigint": "bigint", "float": "float", "numeric": "numeric",
             "timestamp": "timestamp", "boolean": "boolean"}
    sql = re.sub(r"(?i)\bas\s+\{\{\s*(?:dbt\.)?type_(\w+)\(\)\s*\}\}",
                 lambda m: "as " + TYPES.get(m.group(1).lower(), "varchar"), sql)
    sql = prune_branches(sql)
    sql = re.sub(r"\{\{.*?\}\}", lambda m: "jinja_expr" + "\n" * m.group(0).count("\n"), sql, flags=re.S)
    sql = re.sub(r"\{%.*?%\}", blank, sql, flags=re.S)
    return sql, info


def prune_branches(sql):
    """Keep only the first branch of {% if %}/{% elif %}/{% else %}; keep loop bodies once."""
    tag = re.compile(r"\{%-?\s*(\w+)\b.*?-?%\}", re.S)
    out, pos, stack = [], 0, []  # stack of booleans: True once an elif/else branch is active at that level
    for m in tag.finditer(sql):
        dropping = any(stack)
        seg = sql[pos:m.start()]
        out.append("\n" * seg.count("\n") if dropping else seg)
        kind = m.group(1)
        if kind == "if":
            stack.append(False)
        elif kind in ("elif", "else") and stack:
            stack[-1] = True
        elif kind == "endif" and stack:
            stack.pop()
        out.append(m.group(0) if kind not in ("if", "elif", "else", "endif") else "\n" * m.group(0).count("\n"))
        pos = m.end()
    seg = sql[pos:]
    out.append("\n" * seg.count("\n") if any(stack) else seg)
    return "".join(out)

# ------------------------------------------------------------- dialect traps

# Function names that do not exist in the dialect. Curated: only traps that were
# verified against vendor docs. Extend via pull request, with a doc link.
BAD_FUNCS = {
    "bigquery": {
        "NOW": "CURRENT_TIMESTAMP()", "GETDATE": "CURRENT_TIMESTAMP()",
        "DATEADD": "DATE_ADD / TIMESTAMP_ADD", "ISNULL": "IFNULL or COALESCE",
        "NVL": "IFNULL or COALESCE", "IFF": "IF(cond, a, b)",
    },
    "snowflake": {
        "SAFE_DIVIDE": "DIV0 or DIV0NULL", "SAFE_CAST": "TRY_CAST",
        "GENERATE_DATE_ARRAY": "a date spine via GENERATOR/ROW_NUMBER",
        "TIMESTAMP_SUB": "DATEADD", "FORMAT_DATE": "TO_CHAR",
    },
    "databricks": {
        "SAFE_DIVIDE": "try_divide", "SAFE_CAST": "try_cast", "GETDATE": "current_timestamp()",
        "DIV0": "try_divide or nullif",
    },
}
BAD_FUNCS["spark"] = BAD_FUNCS["databricks"]

def dialect_findings(sql, dialect):
    out = []
    bad = BAD_FUNCS.get(dialect, {})
    try:
        tokens = Dialect.get_or_raise(dialect).tokenize(sql)
    except Exception:
        return out
    for i, t in enumerate(tokens):
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        up = t.text.upper()
        if t.token_type != TokenType.STRING and nxt is not None and nxt.token_type == TokenType.L_PAREN \
                and up in bad:
            out.append(("DIALECT_FUNC", "ERROR", t.line,
                        "%s() does not exist in %s." % (up, dialect), "Use " + bad[up] + "."))
        if dialect == "bigquery":
            if t.token_type == TokenType.ILIKE:
                out.append(("DIALECT_ILIKE", "ERROR", t.line, "BigQuery has no ILIKE operator.",
                            "Use LOWER(col) LIKE LOWER(pattern) or REGEXP_CONTAINS(col, r'(?i)...')."))
            if t.token_type == TokenType.INTERVAL and nxt is not None and nxt.token_type == TokenType.STRING:
                after = tokens[i + 2] if i + 2 < len(tokens) else None
                if after is None or after.token_type != TokenType.VAR:
                    out.append(("DIALECT_INTERVAL_STRING", "ERROR", t.line,
                                "BigQuery needs INTERVAL 30 DAY, not INTERVAL '30 days'.",
                                "Write INTERVAL <integer> <unit>, e.g. INTERVAL 30 DAY."))
            if t.token_type == TokenType.DCOLON:
                out.append(("DIALECT_CAST_OPERATOR", "ERROR", t.line, "BigQuery does not support the :: cast.",
                            "Use CAST(x AS type) or SAFE_CAST."))
        prev = tokens[i - 1] if i > 0 else None
        if dialect in ("bigquery", "databricks", "spark") and up == "TOP" and prev is not None \
                and prev.token_type in (TokenType.SELECT, TokenType.DISTINCT) \
                and nxt is not None and nxt.token_type in (TokenType.NUMBER, TokenType.L_PAREN):
            out.append(("DIALECT_TOP", "ERROR", t.line, "TOP n is not supported in %s." % dialect, "Use LIMIT n."))
    return out

def dialect_ast_findings(stmt, dialect):
    out = []
    if dialect == "snowflake":
        for star in stmt.find_all(exp.Star):
            if star.args.get("except_") or star.args.get("except"):
                out.append(("DIALECT_STAR_EXCEPT", "WARN", None,
                            "Snowflake uses SELECT * EXCLUDE (...), not EXCEPT (...).", "Use EXCLUDE."))
    return out

# ----------------------------------------------------------- pipeline rules

def _is_max_subquery(node):
    if not isinstance(node, exp.Subquery):
        return False
    inner = node.this
    if not isinstance(inner, exp.Select) or len(inner.expressions) != 1:
        return False
    return isinstance(inner.expressions[0].unalias(), exp.Max)

TRANSPARENT = (exp.Paren, exp.Coalesce, exp.Cast, exp.TryCast)
LOOKBACK = (exp.Sub, exp.Add, exp.DateSub, exp.DateAdd, exp.TimestampSub, exp.TimestampAdd)

def _watermark_operand(side):
    """True if `side` is a bare max(...) subquery (optionally wrapped), with no lookback arithmetic."""
    node = side
    while isinstance(node, TRANSPARENT):
        node = node.this
    return _is_max_subquery(node)

def rule_high_watermark(stmt):
    out = []
    for cmp_ in stmt.find_all(exp.GT, exp.GTE):
        if _watermark_operand(cmp_.right) or _watermark_operand(cmp_.left):
            out.append(("HIGH_WATERMARK_ONLY", "WARN", None,
                        "Incremental filter compares to MAX(...) of the target: late or corrected records are skipped silently.",
                        "Subtract a lookback window from the watermark and de-duplicate by key (or MERGE on a unique key)."))
    return out

def _is_overwrite(ins):
    return bool(ins.args.get("overwrite"))

def rule_script_level(stmts):
    out = []
    kinds = [type(s) for s in stmts if s is not None]
    has_reset = any(k in (exp.Delete, exp.TruncateTable, exp.Merge) for k in kinds) or \
        any(isinstance(s, exp.Insert) and _is_overwrite(s) for s in stmts if s is not None) or \
        any(isinstance(s, exp.Create) and s.args.get("replace") for s in stmts if s is not None)
    for i, s in enumerate(stmts, 1):
        if isinstance(s, exp.Insert) and not _is_overwrite(s) and isinstance(s.expression, (exp.Select, exp.Subquery, exp.Union, exp.With)) \
                and not has_reset:
            out.append((i, "NON_IDEMPOTENT_INSERT", "WARN",
                        "INSERT ... SELECT with no DELETE, TRUNCATE, MERGE or OVERWRITE in the script: a rerun duplicates rows.",
                        "Use MERGE on a unique key, DELETE the target slice then INSERT in one transaction, or INSERT OVERWRITE a partition."))
        if isinstance(s, (exp.Drop, exp.TruncateTable)):
            out.append((i, "DESTRUCTIVE_STATEMENT", "WARN", "%s is destructive." % type(s).__name__.upper(),
                        "Confirm the target environment and that a backup or time-travel window exists."))
    return out

def rule_dml(stmt):
    out = []
    if isinstance(stmt, (exp.Update, exp.Delete)) and not stmt.args.get("where"):
        out.append(("UNFILTERED_DML", "ERROR", None, "%s without WHERE changes every row." % type(stmt).__name__.upper(),
                    "Add a WHERE clause, or use TRUNCATE if emptying the table is intended."))
    return out

def _cte_names(stmt):
    w = stmt.args.get("with") or stmt.args.get("with_")
    return {c.alias_or_name for c in w.expressions} if w else set()

def _outer_query(stmt):
    """The SELECT whose columns become the model or table."""
    if isinstance(stmt, exp.Select):
        return stmt
    if isinstance(stmt, (exp.Create, exp.Insert)) and stmt.expression is not None:
        q = stmt.expression
        return q if isinstance(q, exp.Select) else q.find(exp.Select)
    return None

def rule_star(stmt, ctx):
    out = []
    target = isinstance(stmt, (exp.Create, exp.Insert)) or ctx["jinja"]
    if not target:
        return out
    q = _outer_query(stmt)
    if q is None:
        return out
    ctes = _cte_names(stmt) | _cte_names(q)
    has_star = any(isinstance(e, exp.Star) or (isinstance(e, exp.Column) and isinstance(e.this, exp.Star)) for e in q.expressions)
    if not has_star:
        return out
    frm = q.args.get("from") or q.args.get("from_")
    src = frm.this if frm is not None else None
    if isinstance(src, exp.Table) and src.name in ctes and not q.args.get("joins"):
        return out  # "select * from final" idiom
    out.append(("SELECT_STAR_INTO_TABLE", "WARN", None,
                "SELECT * in the final select of a table or model: an upstream column change silently changes this table.",
                "List the columns explicitly."))
    return out

def rule_nulls(stmt):
    out = []
    for node in stmt.find_all(exp.EQ, exp.NEQ):
        if isinstance(node.left, exp.Null) or isinstance(node.right, exp.Null):
            out.append(("NULL_COMPARE", "ERROR", None, "Comparing to NULL with = or <> is never true.",
                        "Use IS NULL / IS NOT NULL (or IS DISTINCT FROM)."))
    for node in stmt.find_all(exp.NEQ):
        r = node.right
        if isinstance(r, exp.All) and r.find(exp.Select) is not None:
            out.append(("NOT_IN_SUBQUERY", "WARN", None,
                        "NOT IN (subquery) returns no rows if the subquery yields any NULL.",
                        "Use NOT EXISTS, or filter NULLs out of the subquery."))
    for node in stmt.find_all(exp.Not):
        inner = node.this
        if isinstance(inner, exp.In) and (inner.args.get("query") is not None or isinstance(inner.args.get("field"), exp.Subquery)):
            out.append(("NOT_IN_SUBQUERY", "WARN",
                        None, "NOT IN (subquery) returns no rows if the subquery yields any NULL.",
                        "Use NOT EXISTS, or filter NULLs out of the subquery."))
    return out

PRED = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Like, exp.ILike, exp.In, exp.Between)

def _conjuncts(where):
    if where is None:
        return []
    stack, out = [where.this], []
    while stack:
        n = stack.pop()
        while isinstance(n, exp.Paren):
            n = n.this
        if isinstance(n, exp.And):
            stack += [n.left, n.right]
        else:
            out.append(n)
    return out

def _is_single_row(select):
    """True for SELECT <aggregates only> with no GROUP BY (always one row)."""
    if not isinstance(select, exp.Select) or select.args.get("group"):
        return False
    projs = select.expressions
    return bool(projs) and all(
        p.find(exp.AggFunc) is not None and p.find(exp.Window) is None for p in projs)


def _single_row_names(stmt):
    names = set()
    for cte in stmt.find_all(exp.CTE):
        if _is_single_row(cte.this):
            names.add(cte.alias_or_name)
    return names


def rule_joins(stmt):
    out = []
    for sel in stmt.find_all(exp.Select):
        joins = sel.args.get("joins") or []
        for j in joins:
            side = (j.args.get("side") or "").upper()
            kind = (j.args.get("kind") or "").upper()
            if side == "LEFT":
                alias = j.this.alias_or_name if j.this is not None else None
                for c in _conjuncts(sel.args.get("where")):
                    if not isinstance(c, PRED):
                        continue
                    if c.find(exp.Is) or c.find(exp.Coalesce) or c.find(exp.Or) or c.find(exp.Case):
                        continue
                    if any(col.table == alias for col in c.find_all(exp.Column)) and alias:
                        out.append(("LEFT_JOIN_FILTERED", "WARN", None,
                                    "WHERE on %s.* after a LEFT JOIN turns it into an inner join (unmatched rows vanish)." % alias,
                                    "Move the predicate into the ON clause, or use an inner join on purpose."))
                        break
            plain = j.this is not None and isinstance(j.this, (exp.Table, exp.Subquery)) \
                and not isinstance(j.this, (exp.Unnest, exp.Lateral)) \
                and not (isinstance(j.this, exp.Table) and isinstance(j.this.this, (exp.Anonymous, exp.Func)))
            old_style = False
            if plain:
                jalias = j.this.alias_or_name
                for c in _conjuncts(sel.args.get("where")):
                    if isinstance(c, exp.EQ) and isinstance(c.left, exp.Column) and isinstance(c.right, exp.Column):
                        tabs = {c.left.table, c.right.table}
                        if jalias in tabs and len(tabs) == 2:
                            old_style = True
            if plain and (isinstance(j.this, exp.Table) and j.this.name in _single_row_names(stmt)
                          or isinstance(j.this, exp.Subquery) and _is_single_row(j.this.this)):
                old_style = True
            if plain and not old_style and not j.args.get("on") and not j.args.get("using") \
                    and kind not in ("CROSS", "NATURAL") and side not in ("LEFT", "RIGHT", "FULL") and kind != "LATERAL":
                out.append(("CARTESIAN_JOIN", "WARN", None, "Join with no ON or USING condition multiplies rows.",
                            "Add a join condition, or write CROSS JOIN if a product is intended."))
    return out

def rule_merge(stmt):
    out = []
    if isinstance(stmt, exp.Merge):
        using = stmt.args.get("using")
        deduped = False
        if isinstance(using, exp.Subquery):
            inner = using.this
            deduped = bool(inner.find(exp.Window) or inner.find(exp.Distinct) or inner.args.get("group")
                           or inner.args.get("qualify"))
        if not deduped:
            out.append(("MERGE_SOURCE_UNIQUENESS", "NOTE", None,
                        "MERGE source is not visibly de-duplicated by key. Snowflake (default), BigQuery and Delta all error, or behave non-deterministically, if two source rows match one target row.",
                        "De-duplicate the source (ROW_NUMBER ... QUALIFY = 1, or GROUP BY key) or test the key is unique."))
    return out

def rule_division(stmt):
    out = []
    for d in stmt.find_all(exp.Div):
        r = d.right
        while isinstance(r, exp.Paren):
            r = r.this
        if isinstance(r, exp.Column):
            out.append(("DIVISION_BY_ZERO", "NOTE", None,
                        "Division by a column errors on zero in Snowflake, BigQuery and Databricks (ANSI).",
                        "Use NULLIF(col, 0), DIV0 (Snowflake), SAFE_DIVIDE (BigQuery) or try_divide (Databricks)."))
            break
    return out

def rule_dbt_config(ctx):
    out = []
    cfg = ctx["config"]
    if not cfg or not re.search(r"materialized\s*=\s*['\"]incremental['\"]", cfg):
        return out
    strat = re.search(r"incremental_strategy\s*=\s*['\"](\w+)['\"]", cfg)
    if strat:
        if strat.group(1) == "append":
            out.append(("INCREMENTAL_APPEND", "WARN", None, "incremental_strategy='append' duplicates rows on rerun.",
                        "Use merge with a unique_key, delete+insert, or insert_overwrite."))
        return out
    if "unique_key" not in cfg:
        out.append(("INCREMENTAL_NO_KEY", "WARN", None,
                    "Incremental model with no unique_key and no incremental_strategy: reruns and overlapping windows append duplicates.",
                    "Set unique_key (and make sure it is actually unique), or pick insert_overwrite/microbatch."))
    return out

# ------------------------------------------------------------------- driver

def check(sql_text, dialect):
    findings = []
    sql, ctx = strip_jinja(sql_text)
    try:
        stmts = [s for s in sqlglot.parse(sql, read=dialect, error_level=sqlglot.ErrorLevel.RAISE)]
    except SqlglotError as e:
        if ctx["jinja"]:
            out = [dict(rule="JINJA_NOT_PARSED", severity="NOTE", stmt=0, line=None,
                        message="This dbt file uses Jinja that cannot be parsed statically, so SQL rules were skipped.",
                        fix="Run `dbt compile` and check the compiled file in target/compiled/.")]
        else:
            out = [dict(rule="PARSE_ERROR", severity="ERROR", stmt=0, line=None,
                        message="Cannot parse as %s: %s" % (dialect, str(e).splitlines()[0][:160]),
                        fix="Fix the syntax, or check the dialect flag.")]
        for rid, sev, line, msg, fix in dialect_findings(sql, dialect):
            out.append(dict(rule=rid, severity=sev, stmt=0, line=line, message=msg, fix=fix))
        return out
    for rid, sev, line, msg, fix in dialect_findings(sql, dialect):
        findings.append(dict(rule=rid, severity=sev, stmt=0, line=line, message=msg, fix=fix))
    live = [s for s in stmts if s is not None]
    for i, s in enumerate(live, 1):
        for group in (dialect_ast_findings(s, dialect), rule_high_watermark(s), rule_dml(s), rule_star(s, ctx),
                      rule_nulls(s), rule_joins(s), rule_merge(s), rule_division(s)):
            for rid, sev, line, msg, fix in group:
                findings.append(dict(rule=rid, severity=sev, stmt=i, line=line, message=msg, fix=fix))
    for i, rid, sev, msg, fix in rule_script_level(live):
        findings.append(dict(rule=rid, severity=sev, stmt=i, line=None, message=msg, fix=fix))
    for rid, sev, line, msg, fix in rule_dbt_config(ctx):
        findings.append(dict(rule=rid, severity=sev, stmt=0, line=line, message=msg, fix=fix))
    seen, uniq = set(), []
    for f in findings:  # one finding per (rule, stmt, message)
        key = (f["rule"], f["stmt"], f["message"])
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    order = {"ERROR": 0, "WARN": 1, "NOTE": 2}
    uniq.sort(key=lambda f: (order[f["severity"]], f["stmt"]))
    return uniq

def main(argv=None):
    ap = argparse.ArgumentParser(description="Check warehouse and pipeline SQL (read-only, no database needed).")
    ap.add_argument("paths", nargs="+", help="SQL files, or - for stdin")
    ap.add_argument("--dialect", "-d", required=True, help="snowflake, bigquery, databricks, spark, postgres, duckdb, ...")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--no-notes", action="store_true", help="hide NOTE findings")
    args = ap.parse_args(argv)
    try:
        Dialect.get_or_raise(args.dialect)
    except Exception:
        sys.stderr.write("Unknown dialect: %s\n" % args.dialect)
        return 2
    all_out, worst = {}, 0
    for p in args.paths:
        try:
            text = sys.stdin.read() if p == "-" else open(p, encoding="utf-8").read()
        except OSError as e:
            sys.stderr.write("Cannot read %s: %s\n" % (p, e))
            return 2
        res = check(text, args.dialect)
        if args.no_notes:
            res = [f for f in res if f["severity"] != "NOTE"]
        all_out[p] = res
        if any(f["severity"] == "ERROR" for f in res):
            worst = 1
    if args.json:
        print(json.dumps(all_out, indent=2))
    else:
        for p, res in all_out.items():
            if not res:
                print("%s: OK (no findings)" % p)
            for f in res:
                where = "stmt %d" % f["stmt"] if f["stmt"] else "file"
                if f["line"]:
                    where += ", line %d" % f["line"]
                print("%s [%s] %s (%s)\n    %s\n    fix: %s" % (p, f["severity"], f["rule"], where, f["message"], f["fix"]))
    return worst

if __name__ == "__main__":
    sys.exit(main())
