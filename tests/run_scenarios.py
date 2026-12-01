#!/usr/bin/env python3
"""Run the persona scenarios against check_sql.py.

Each scenario file starts with:
    -- dialect: <dialect>
    -- expect: RULE_A,RULE_B     (or: clean)
Pass rule: the set of ERROR and WARN rules found must equal the expected set
(so a surprise warning on clean SQL is a failure), and every expected NOTE must
be present. NOTEs that were not expected are listed but do not fail the run.
"""
import glob
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "ai-sql-validator", "scripts"))
import check_sql  # noqa: E402

NOTE_RULES = {"MERGE_SOURCE_UNIQUENESS", "DIVISION_BY_ZERO"}


def load(path):
    text = open(path, encoding="utf-8").read()
    dialect = expect = None
    for line in text.splitlines()[:3]:
        if line.startswith("-- dialect:"):
            dialect = line.split(":", 1)[1].strip()
        if line.startswith("-- expect:"):
            expect = line.split(":", 1)[1].strip()
    return text, dialect, expect


def main():
    files = sorted(glob.glob(os.path.join(HERE, "scenarios", "*", "*.sql")))
    stats = {}
    failures = []
    slowest = (0, "")
    for f in files:
        persona = os.path.basename(os.path.dirname(f))
        text, dialect, expect = load(f)
        t0 = time.time()
        found = check_sql.check(text, dialect)
        dt = time.time() - t0
        if dt > slowest[0]:
            slowest = (dt, os.path.relpath(f, HERE))
        want = set() if expect == "clean" else set(x.strip() for x in expect.split(","))
        got_hard = {x["rule"] for x in found if x["severity"] in ("ERROR", "WARN")}
        got_notes = {x["rule"] for x in found if x["severity"] == "NOTE"}
        want_hard = {w for w in want if w not in NOTE_RULES}
        want_notes = {w for w in want if w in NOTE_RULES}
        ok = got_hard == want_hard and want_notes <= got_notes
        s = stats.setdefault(persona, [0, 0, 0, 0])  # total, passed, clean total, clean false alarms
        s[0] += 1
        s[1] += 1 if ok else 0
        if expect == "clean":
            s[2] += 1
            s[3] += 1 if got_hard else 0
        rel = os.path.relpath(f, HERE)
        if not ok:
            failures.append((rel, want_hard | want_notes, got_hard | got_notes))
        print("%-4s %-52s %s" % ("PASS" if ok else "FAIL", rel, ("" if ok else "want=%s got=%s" % (sorted(want), sorted(got_hard | got_notes)))))
    print()
    tot = [0, 0, 0, 0]
    for p, s in stats.items():
        print("%-11s %2d/%2d scenarios pass | clean SQL false alarms: %d of %d" % (p, s[1], s[0], s[3], s[2]))
        tot = [a + b for a, b in zip(tot, s)]
    print("%-11s %2d/%2d scenarios pass | clean SQL false alarms: %d of %d" % ("TOTAL", tot[1], tot[0], tot[3], tot[2]))
    print("slowest scenario: %.3fs (%s)" % slowest)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
