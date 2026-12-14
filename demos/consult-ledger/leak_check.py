#!/usr/bin/env python3
"""Local-only leak check: fail if any private ledger text shows up in a public file.

Reads the private ledger and each public file given. Exits 1 if a file contains
a consult id, a row id, a location, or any run of 8 words from a row's claim,
note or check_evidence field. Exits 0 when every file is clean. Run it before
commit and before opening a PR, on the page, the README, summary.json and the PR body.

  python leak_check.py LEDGER.jsonl FILE [FILE ...]
"""

import html
import json
import re
import sys
from pathlib import Path

RUN = 8
ID_FIELDS = ("consult_id", "row_id", "corrects", "checks")
TEXT_FIELDS = ("claim", "note", "check_evidence")
WORD = re.compile(r"[a-z0-9']+")


def words(text):
    return WORD.findall(text.lower())


def runs(tokens):
    return {" ".join(tokens[i:i + RUN]) for i in range(len(tokens) - RUN + 1)}


def visible_text(raw):
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


def private_strings(ledger_path):
    ids, locations, text_runs = set(), set(), set()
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
            for f in TEXT_FIELDS:
                if isinstance(row.get(f), str):
                    text_runs |= runs(words(row[f]))
    return ids, locations, text_runs


def check_file(path, ids, locations, text_runs):
    raw = Path(path).read_text(encoding="utf-8")
    hits = []
    for s in ids:
        if s in raw:
            hits.append(("id", s))
    for s in locations:
        if s in raw:
            hits.append(("location", s))
    for chunk in (raw, visible_text(raw)):
        for r in runs(words(chunk)) & text_runs:
            hits.append(("8-word run", r))
    return sorted(set(hits))


def main(argv):
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    ids, locations, text_runs = private_strings(argv[0])
    failed = False
    for path in argv[1:]:
        hits = check_file(path, ids, locations, text_runs)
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
