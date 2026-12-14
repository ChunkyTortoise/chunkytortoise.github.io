#!/usr/bin/env python3
"""Local-only leak check: fail if any private ledger text shows up in a public file.

Reads the private ledger and each public file given. Exits 1 if a file contains
a consult id, a row id, a location or its file name, an omitted path, any run of
8 words from a row's claim, note or check_evidence field, or the whole of such a
field when it is 3 to 7 words long. Words are case-folded Unicode word runs.
Exits 0 when every file is clean. Run it before
commit and before opening a PR, on the page, the README, summary.json and the PR body.

  python leak_check.py LEDGER.jsonl FILE [FILE ...]
"""

import html
import json
import re
import sys
from pathlib import Path

RUN = 8
SHORT_MIN = 3
ID_FIELDS = ("consult_id", "row_id", "corrects", "checks")
TEXT_FIELDS = ("claim", "note", "check_evidence")
WORD = re.compile(r"[\w']+")
# File names too common to flag on their own; the full location is still checked.
GENERIC_NAMES = {"readme.md", "agents.md", "claude.md", "index.html", "__init__.py", "package.json",
                 "settings.json", "seats.json", "setup.py", "main.py", "app.py", "config.py"}


def words(text):
    return WORD.findall(text.casefold())


def runs(tokens, n=RUN):
    return {" ".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)}


def basename(location):
    """File name of a location such as dir/file.py:12, or None if it has no extension."""
    name = re.split(r"[/\\]", location.split(":")[0].strip())[-1]
    return name if "." in name.strip(".") and name.lower() not in GENERIC_NAMES else None


def visible_text(raw):
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


def private_strings(ledger_path):
    ids, locations, text_runs, short = set(), set(), set(), set()
    with open(ledger_path, encoding="utf-8") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            for f in ID_FIELDS:
                if isinstance(row.get(f), str) and row[f]:
                    ids.add(row[f])
            if isinstance(row.get("location"), str) and row["location"].strip():
                locations.add(row["location"].strip())
                name = basename(row["location"])
                if name:
                    locations.add(name)
            omitted = row.get("omitted_paths")
            for p in omitted if isinstance(omitted, list) else []:
                if isinstance(p, str) and p.strip():
                    locations.add(p.strip())
            for f in TEXT_FIELDS:
                if isinstance(row.get(f), str):
                    tokens = words(row[f])
                    if SHORT_MIN <= len(tokens) < RUN:
                        short.add(" ".join(tokens))
                    text_runs |= runs(tokens)
    return ids, locations, text_runs, short


def check_file(path, ids, locations, text_runs, short=frozenset()):
    raw = Path(path).read_text(encoding="utf-8")
    hits = []
    for s in ids:
        if s in raw:
            hits.append(("id", s))
    for s in locations:
        if s in raw:
            hits.append(("location", s))
    for chunk in (raw, visible_text(raw)):
        tokens = words(chunk)
        for r in runs(tokens) & text_runs:
            hits.append(("8-word run", r))
        if short:
            grams = set()
            for n in range(SHORT_MIN, RUN):
                grams |= runs(tokens, n)
            for r in grams & short:
                hits.append(("short field", r))
    return sorted(set(hits))


def main(argv):
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    ids, locations, text_runs, short = private_strings(argv[0])
    failed = False
    for path in argv[1:]:
        hits = check_file(path, ids, locations, text_runs, short)
        if hits:
            failed = True
            print(f"LEAK {path}: {len(hits)} hit(s)")
            for kind, s in hits[:20]:
                print(f"  {kind}: {s}")
        else:
            print(f"clean {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
