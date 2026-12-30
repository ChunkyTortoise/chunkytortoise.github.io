# Consult ledger tally

Code behind the [cross-model review case study](../../case-studies/consult-ledger.html).

## What the ledger is

A private, append-only JSONL file. Every cross-model review writes rows to it: one row per reviewer call, one per
finding, plus correction rows (the owner's grade of a finding: real, false alarm or unclear) and check rows (whether a
claim held when checked against the files). The ledger stays private because its free-text fields name files, clients
and people. Only counts leave it.

## Commands

```bash
# counts-only summary (reads model_ids.json beside the script)
python demos/consult-ledger/tally.py LEDGER.jsonl -o demos/consult-ledger/summary.json

# fill the page's numbers and tables from the summary, in place
python demos/consult-ledger/render.py demos/consult-ledger/summary.json case-studies/consult-ledger.html

# local only: fail if private ledger text reached a public file
python demos/consult-ledger/leak_check.py LEDGER.jsonl case-studies/consult-ledger.html \
    demos/consult-ledger/README.md demos/consult-ledger/summary.json

# tests (synthetic rows only)
python -m pytest demos/consult-ledger -q
```

`tally.py --max-rows N` reads only the first N rows, to reproduce an earlier tally.

## Allowlist

`model_ids.json` is generated once from the seat registry (`tally.py --export-model-ids seats.json --extra ...`): seat
models, known ids, and a short explicit list of older ids that appear in the ledger. It is the only source of model
labels. Any model value not in it is written as `other`, so a stray token never becomes a public key. `tally.py` refuses
to write a summary if any key or string in it is not an enumerated label, a task type, a fixed field name or an ISO date.

## Leak check

`leak_check.py` reads the private ledger and each public file. It exits 1 if a file contains any consult id, row id,
finding location or that location's file name (common names such as `README.md` excepted), omitted path, run of eight
words from a `claim`, `note` or `check_evidence` field, or the whole of such a field when it is three to seven words.
Words are case-folded Unicode word runs, matched exactly: a paraphrase passes. It runs before each commit and
before the pull request body is posted. It is not run in CI, because CI has no copy of the ledger.

## Limits

- One grader, the owner, who often starts from the conducting session's own checks. Grades are not independent.
- A minority of findings are graded, chosen by the owner, so graded rows are not a random sample. The summary keeps the
  grade split in `meta` only, and the page shows no accuracy rate and no ranking.
- Model ids are dated snapshots. Models with fewer than ten calls are listed under the table, not in it.
- No cost figures: the ledger records which subscription paid, not a price per call.
- Dates are UTC. The committed summary is a snapshot from the build date.
