#!/usr/bin/env python3
"""Validate SKILL.md: frontmatter, size, no em/en dashes, referenced files exist."""
import os, re, sys
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "ai-sql-validator")
errs = []
txt = open(os.path.join(root, "SKILL.md"), encoding="utf-8").read()
m = re.match(r"---\n(.*?)\n---\n", txt, re.S)
if not m: errs.append("no frontmatter")
else:
    fm = dict(l.split(": ", 1) for l in m.group(1).splitlines() if ": " in l)
    if not re.fullmatch(r"[a-z0-9-]{1,64}", fm.get("name", "")): errs.append("bad name")
    d = fm.get("description", "")
    if not (20 <= len(d) <= 1024) or "<" in d: errs.append("bad description length/chars (%d)" % len(d))
if txt.count("\n") > 500: errs.append("SKILL.md over 500 lines")
for f in ["SKILL.md"] + ["references/" + x for x in os.listdir(os.path.join(root, "references"))] + ["scripts/" + x for x in os.listdir(os.path.join(root, "scripts")) if x.endswith(".py")]:
    t = open(os.path.join(root, f), encoding="utf-8").read()
    if "—" in t or "–" in t: errs.append("em/en dash in " + f)
for ref in set(re.findall(r"(?:references|scripts)/[\w.]+", txt)):
    if not os.path.exists(os.path.join(root, ref)): errs.append("missing " + ref)
print("lines:", txt.count("\n"), "| errors:", errs or "none"); sys.exit(1 if errs else 0)
