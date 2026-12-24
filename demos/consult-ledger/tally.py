#!/usr/bin/env python3
"""Counts-only tally of a private consult ledger (JSONL).

Reads ledger rows and writes a summary of counts keyed by model id. Every string
in the output is an enumerated label: a model id or display label from
model_ids.json, a task type, a fixed field name, or an ISO date. No free text
from any ledger row is written out.

  python tally.py LEDGER.jsonl -o summary.json [--max-rows N] [--model-ids model_ids.json]
  python tally.py --export-model-ids seats.json -o model_ids.json [--extra ID ...]
"""

import argparse
import collections
import json
import math
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OTHER = "other"
TASKS = ("decision", "plan", "diff", "research")
RUNGS = ("second-opinion", "council", "check")
GRADES = ("real", "false-alarm", "unclear")
OK_VERDICTS = {"approve", "needs-attention"}
GATE_RUNG = "check"
VENDOR_PREFIXES = {"gpt", "claude", "gemini"}
EFFORTS = {"low", "medium", "high", "xhigh"}
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

MODEL_FIELDS = (
    "label", "calls", "ok", "failed", "skip", "incomplete", "usage_limit_skips", "findings",
    "high_critical", "graded", "checked", "wall_s_median", "wall_s_p90",
)
TASK_FIELDS = ("calls", "findings")
META_FIELDS = (
    "rows", "unparseable", "orphan_corrections", "orphan_checks", "first_ts", "last_ts", "consults",
    "findings", "graded", "real", "false_alarm", "unclear", "checked", "checked_true", "checked_false",
    "could_not_check",
)
GATE_FIELDS = ("fires", "skips", "usage_limit_skips")
FIELDS = set(MODEL_FIELDS) | set(TASK_FIELDS) | set(META_FIELDS) | set(GATE_FIELDS) | {
    "meta", "by_model", "by_model_task", "gate",
}


KEY_FIELDS = ("consult_id", "row_id", "corrects", "checks")
LABEL_FIELDS = ("kind", "verdict", "severity", "task_type", "rung", "seat", "model", "outcome", "check")


def _clean(raw):
    """Copy of a row whose join keys are str or None and whose label fields are str or None.

    A key that is not a string is turned into a stable string so rows still group; a label
    that is not a string becomes None (it then counts as missing or other).
    """
    row = dict(raw)
    for f in KEY_FIELDS:
        v = row.get(f)
        if v is not None and not isinstance(v, str):
            row[f] = json.dumps(v, sort_keys=True, default=str)
    for f in LABEL_FIELDS:
        if not isinstance(row.get(f), str):
            row[f] = None
    return row


def _wall(value):
    """A wall time in seconds, or None when it is not a finite real number (bools excluded)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def label_for(model_id):
    """Display label from a model id: gpt-6.1-sol-high -> 'Sol 6.1 (high)'."""
    tokens = model_id.split("-")
    if tokens[0] in VENDOR_PREFIXES and len(tokens) > 1:
        tokens = tokens[1:]
    effort = tokens.pop() if len(tokens) > 1 and tokens[-1] in EFFORTS else None
    words = [t.capitalize() for t in tokens if not re.fullmatch(r"[0-9.]+", t)]
    version = ".".join(t for t in tokens if re.fullmatch(r"[0-9.]+", t))
    label = " ".join(words + ([version] if version else []))
    return f"{label} ({effort})" if effort else label


def export_model_ids(seats_doc, extra=()):
    seats = {name: spec["model"] for name, spec in seats_doc.get("seats", {}).items()}
    ids = {}
    for model_id in list(seats.values()) + list(seats_doc.get("knownIds", {})) + list(extra):
        ids.setdefault(model_id, label_for(model_id))
    return {"seats": seats, "ids": ids}


def _kind(row):
    return row.get("kind") or ("finding" if row.get("severity") else "consult")


def _model(row, model_ids):
    model = row.get("model")
    if isinstance(model, str) and model in model_ids["ids"]:
        return model
    if not model and row.get("seat") in ("codex", "sol") and "sol" in model_ids.get("seats", {}):
        return model_ids["seats"]["sol"]
    return OTHER


def _task(row):
    task = row.get("task_type")
    return task if task in TASKS else OTHER


def _date(ts):
    return ts[:10] if isinstance(ts, str) and ISO_DATE.match(ts[:10]) else None


def _usage_limited(rows):
    return any("usage limit" in str(r.get("claim") or "").lower() or r.get("retry_after") for r in rows)


def _call_status(rows):
    """ok, skip or incomplete for one call (one consult id), as the audit tally counts it."""
    verdicts = {r.get("verdict") for r in rows}
    if any(r["_kind"] == "finding" for r in rows) or verdicts & OK_VERDICTS:
        return "ok"
    if "incomplete" in verdicts:
        return "incomplete"
    if "skip" in verdicts:
        return "skip"
    return "ok"  # override or another non-failure consult row


def _walls(calls):
    walls = []
    for rows in calls.values():
        values = [w for w in (_wall(r.get("wall_seconds")) for r in rows) if w is not None]
        if values:
            walls.append(max(values))
    walls.sort()
    if not walls:
        return None, None
    return round(statistics.median(walls)), round(walls[int(0.9 * (len(walls) - 1))])


def build_summary(rows, model_ids, unparseable=0):
    base = {}
    corrections = collections.defaultdict(list)
    checks = collections.defaultdict(list)
    dates = []
    n_rows = 0
    for i, raw in enumerate(rows):
        n_rows += 1
        row = _clean(raw)
        row["_kind"] = kind = _kind(row)
        date = _date(row.get("ts"))
        if date:
            dates.append(date)
        if kind == "correction":
            corrections[row.get("corrects")].append(row)
        elif kind == "check":
            checks[row.get("checks")].append(row)
        elif kind in ("consult", "finding"):
            base[row.get("row_id") or f"#row{i}"] = row

    orphan_corrections = sum(len(v) for k, v in corrections.items() if k not in base)
    orphan_checks = sum(len(v) for k, v in checks.items() if k not in base)
    for row_id, row in base.items():
        outcome = row.get("outcome")
        for c in sorted(corrections.get(row_id, []), key=lambda x: str(x.get("ts", ""))):
            outcome = c.get("outcome")
        row["_outcome"] = outcome if outcome in GRADES else None
        result = None
        for c in sorted(checks.get(row_id, []), key=lambda x: str(x.get("ts", ""))):
            result = c.get("check")
        row["_check"] = result
        row["_model"] = _model(row, model_ids)
        row["_task"] = _task(row)

    findings = [r for r in base.values() if r["_kind"] == "finding"]
    grades = collections.Counter(r["_outcome"] for r in findings)
    check_results = collections.Counter(r["_check"] for r in findings)

    def group_calls(rows_):
        calls = collections.OrderedDict()
        for r in rows_:
            calls.setdefault(r.get("consult_id"), []).append(r)
        return calls

    by_model = {}
    groups = collections.defaultdict(list)
    for r in base.values():
        groups[r["_model"]].append(r)
    for model, rows_ in groups.items():
        calls = group_calls(rows_)
        status = collections.Counter()
        limited = 0
        for call_rows in calls.values():
            s = _call_status(call_rows)
            status[s] += 1
            if s == "skip" and _usage_limited(call_rows):
                limited += 1
        model_findings = [r for r in rows_ if r["_kind"] == "finding"]
        median, p90 = _walls(calls)
        by_model[model] = {
            "label": model_ids["ids"].get(model, OTHER),
            "calls": len(calls),
            "ok": status["ok"],
            "failed": status["skip"] + status["incomplete"],
            "skip": status["skip"],
            "incomplete": status["incomplete"],
            "usage_limit_skips": limited,
            "findings": len(model_findings),
            "high_critical": sum(1 for r in model_findings if r.get("severity") in ("high", "critical")),
            "graded": sum(1 for r in model_findings if r["_outcome"]),
            "checked": sum(1 for r in model_findings if r["_check"] in ("checked-true", "checked-false")),
            "wall_s_median": median,
            "wall_s_p90": p90,
        }
    by_model = dict(sorted(by_model.items(), key=lambda kv: (-kv[1]["calls"], kv[0])))

    task_groups = collections.defaultdict(list)
    for r in base.values():
        task_groups[f"{r['_model']}/{r['_task']}"].append(r)
    by_model_task = {
        key: {"calls": len(group_calls(rows_)), "findings": sum(1 for r in rows_ if r["_kind"] == "finding")}
        for key, rows_ in task_groups.items()
    }
    by_model_task = dict(sorted(by_model_task.items(), key=lambda kv: (-kv[1]["calls"], kv[0])))

    gate_calls = group_calls(r for r in base.values() if r.get("rung") == GATE_RUNG)
    gate = {"fires": len(gate_calls), "skips": 0, "usage_limit_skips": 0}
    for call_rows in gate_calls.values():
        if _call_status(call_rows) == "skip":
            gate["skips"] += 1
            if _usage_limited(call_rows):
                gate["usage_limit_skips"] += 1

    meta = {
        "rows": n_rows,
        "unparseable": unparseable,
        "orphan_corrections": orphan_corrections,
        "orphan_checks": orphan_checks,
        "first_ts": min(dates) if dates else None,
        "last_ts": max(dates) if dates else None,
        "consults": len({r.get("consult_id") for r in base.values()}),
        "findings": len(findings),
        "graded": sum(grades[g] for g in GRADES),
        "real": grades["real"],
        "false_alarm": grades["false-alarm"],
        "unclear": grades["unclear"],
        "checked": check_results["checked-true"] + check_results["checked-false"],
        "checked_true": check_results["checked-true"],
        "checked_false": check_results["checked-false"],
        "could_not_check": check_results["could-not-check"],
    }
    return {"meta": meta, "by_model": by_model, "by_model_task": by_model_task, "gate": gate}


def allowlist_violations(obj, model_ids):
    """Every dict key and string value that is not an enumerated label."""
    names = set(model_ids["ids"]) | {OTHER}
    allowed = FIELDS | names | set(model_ids["ids"].values()) | set(TASKS) | set(RUNGS)
    pairs = {f"{m}/{t}" for m in names for t in TASKS + (OTHER,)}
    bad = []

    def ok(s):
        return s in allowed or s in pairs or bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", s))

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if not ok(k):
                    bad.append(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and not ok(x):
            bad.append(x)

    walk(obj)
    return bad


def read_ledger(path, max_rows=None):
    rows, bad = [], 0
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            if max_rows is not None and len(rows) + bad >= max_rows:
                break
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            if isinstance(row, dict):
                rows.append(row)
            else:
                bad += 1
    return rows, bad


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ledger", nargs="?")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--model-ids", default=str(HERE / "model_ids.json"))
    p.add_argument("--max-rows", type=int)
    p.add_argument("--export-model-ids", metavar="SEATS_JSON")
    p.add_argument("--extra", nargs="*", default=[], help="extra model ids to enumerate on export")
    args = p.parse_args(argv)

    if args.export_model_ids:
        doc = json.loads(Path(args.export_model_ids).read_text(encoding="utf-8"))
        out = export_model_ids(doc, args.extra)
    else:
        if not args.ledger:
            p.error("ledger path required")
        model_ids = json.loads(Path(args.model_ids).read_text(encoding="utf-8"))
        rows, bad = read_ledger(args.ledger, args.max_rows)
        out = build_summary(rows, model_ids, unparseable=bad)
        leaks = allowlist_violations(out, model_ids)
        if leaks:
            print(f"refusing to write: {len(leaks)} non-allowlisted strings", file=sys.stderr)
            return 1
    Path(args.output).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
