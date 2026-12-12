#!/usr/bin/env python3
"""Scans the frontend for every API call and writes docs/FRONTEND_API_USAGE.md.
Compares against docs/openapi_paths.txt (your registered routes) and flags anything not registered.

    python tools/extract_api_usage.py
"""
import re, glob
from pathlib import Path
from collections import defaultdict
ROOT = Path(__file__).resolve().parent.parent
known = [l.strip() for l in (ROOT / "docs/openapi_paths.txt").read_text().splitlines() if l.strip()]
norm = lambda p: re.sub(r"\{[^}]*\}", "{}", p.split("?")[0].rstrip("/"))
known_re = [re.compile("^" + re.sub(r"\\\{[^}]*\\\}", "[^/]+", re.escape(p.rstrip("/"))) + "$") for p in known]
def is_known(path):
    p = re.sub(r"\{\}", "X", path.split("?")[0].rstrip("/"))
    return any(r.match(p) for r in known_re)
files = glob.glob(str(ROOT / "static/js/**/*.js"), recursive=True) + glob.glob(str(ROOT / "templates/**/*.html"), recursive=True)
CALL = re.compile(r"""\b(get|post|put|patch|del)\(\s*([`'"])(.+?)\2""", re.S)
FETCH = re.compile(r"""fetch\(\s*([`'"])(.+?)\1\s*(?:,\s*\{(.*?)\})?""", re.S)
M = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH", "del": "DELETE"}
usage = defaultdict(set)
for f in files:
    src = Path(f).read_text(encoding="utf-8", errors="ignore"); rel = str(Path(f).relative_to(ROOT))
    consts = dict(re.findall(r"const\s+(\w+)\s*=\s*['\"](/[^'\"]+)['\"]", src))
    def clean(p):
        for k, v in consts.items(): p = p.replace("${%s}" % k, v)
        p = re.sub(r"\$\{[^}]*\}", "{}", p)
        return p
    for m in CALL.finditer(src):
        path = clean(m.group(3))
        if path.startswith("/") and ("/api" in path or path.startswith("/application/")): usage[(M[m.group(1)], path.split("?")[0])].add(rel)
    for m in FETCH.finditer(src):
        path = clean(m.group(2)); opts = m.group(3) or ""
        meth = (re.search(r"method\s*:\s*['\"](\w+)['\"]", opts) or [None, "GET"])[1].upper()
        if path.startswith("/api") or path.startswith("/application/"): usage[(meth, path.split("?")[0])].add(rel)
# API list builder, e.g. [...].map(u=>get(u)) cannot be statically resolved
rows_ok, rows_new = [], []
for (meth, path), fs in sorted(usage.items(), key=lambda x: (x[0][1], x[0][0])):
    row = "| `%s` | `%s` | %s |" % (meth, path, ", ".join("`%s`" % f.replace("static/js/vardinal/", "").replace("templates/", "") for f in sorted(fs)))
    (rows_ok if is_known(path) else rows_new).append(row)
out = ["# Frontend API usage (generated)", "", "Run `python tools/extract_api_usage.py` to regenerate. Compared against `docs/openapi_paths.txt`.", "",
       "Dynamic calls built in loops (for example the integrity-check URLs in `opportunity.js`) are listed in `FRONTEND_API_CONTRACT.md` instead.", "",
       "## Not in your registered routes (%d): add these or change the frontend" % len(rows_new), "", "| Method | Path | Used in |", "|---|---|---|"] + rows_new + \
      ["", "## Registered routes the frontend calls (%d)" % len(rows_ok), "", "| Method | Path | Used in |", "|---|---|---|"] + rows_ok
(ROOT / "docs/FRONTEND_API_USAGE.md").write_text("\n".join(out) + "\n")
print("not registered:", len(rows_new), "registered:", len(rows_ok))
