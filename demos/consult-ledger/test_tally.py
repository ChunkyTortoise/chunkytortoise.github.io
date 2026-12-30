"""Tests for tally.py. Synthetic rows only: no text from the real ledger."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("tally", HERE / "tally.py")
tally = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tally)

MODEL_IDS = {
    "seats": {"sol": "gpt-6.1-sol", "gemini": "gemini-4-neon-high"},
    "ids": {
        "gpt-6.1-sol": "Sol 6.1",
        "gpt-6-astra": "Astra 6",
        "gemini-4-neon-high": "Neon 4 (high)",
        "gemini-4-hydrogen-high": "Hydrogen 4 (high)",
    },
}

LEAK = {
    "claim": "LEAK-MARKER claim text",
    "note": "LEAK-MARKER note",
    "check_evidence": "LEAK-MARKER evidence",
    "location": "LEAK-MARKER/path.py:1",
}


def consult(cid, seat="sol", model="gpt-6.1-sol", verdict="approve", ts="2026-12-01T00:00:00Z", **kw):
    row = {"kind": "consult", "consult_id": f"LEAK-MARKER-{cid}", "row_id": f"LEAK-MARKER-{cid}#c",
           "seat": seat, "model": model, "verdict": verdict, "ts": ts, "task_type": "diff",
           "rung": "second-opinion", "wall_seconds": 10, **LEAK}
    row.update(kw)
    return row


def finding(cid, n, seat="sol", model="gpt-6.1-sol", ts="2026-12-01T00:00:00Z", severity="high", **kw):
    row = {"kind": "finding", "consult_id": f"LEAK-MARKER-{cid}", "row_id": f"LEAK-MARKER-{cid}#F{n}",
           "seat": seat, "model": model, "verdict": "needs-attention", "severity": severity, "ts": ts,
           "task_type": "plan", "rung": "second-opinion", "wall_seconds": 20, **LEAK}
    row.update(kw)
    return row


def correction(cid, n, outcome, ts):
    return {"kind": "correction", "consult_id": f"LEAK-MARKER-{cid}", "row_id": f"LEAK-MARKER-{cid}#R{ts}",
            "corrects": f"LEAK-MARKER-{cid}#F{n}", "outcome": outcome, "ts": ts, "seat": "sol",
            "model": "gpt-6.1-sol", **LEAK}


def check(cid, n, result, ts="2026-12-02T00:00:00Z"):
    return {"kind": "check", "consult_id": f"LEAK-MARKER-{cid}", "row_id": f"LEAK-MARKER-{cid}#K{n}",
            "checks": f"LEAK-MARKER-{cid}#F{n}", "check": result, "ts": ts, **LEAK}


def test_counts_calls_and_findings_per_seat():
    rows = [finding("a", 1), finding("a", 2), finding("b", 1)]
    s = tally.build_summary(rows, MODEL_IDS)
    assert s["by_model"]["gpt-6.1-sol"]["calls"] == 2
    assert s["by_model"]["gpt-6.1-sol"]["findings"] == 3
    assert s["meta"]["consults"] == 2
    assert s["meta"]["findings"] == 3


def test_codex_folds_into_sol():
    rows = [finding("a", 1, seat="codex", model=None), finding("b", 1)]
    s = tally.build_summary(rows, MODEL_IDS)
    assert s["by_model"]["gpt-6.1-sol"]["calls"] == 2
    assert "other" not in s["by_model"]


def test_neon_and_hydrogen_fold_by_model_id():
    rows = [
        finding("a", 1, seat="gemini", model="gemini-4-neon-high"),
        finding("b", 1, seat="neon", model="gemini-4-neon-high"),
        finding("c", 1, seat="gemini", model="gemini-4-hydrogen-high"),
    ]
    s = tally.build_summary(rows, MODEL_IDS)
    assert set(s["by_model"]) == {"gemini-4-neon-high", "gemini-4-hydrogen-high"}
    assert s["by_model"]["gemini-4-neon-high"]["calls"] == 2
    assert s["by_model"]["gemini-4-neon-high"]["label"] == "Neon 4 (high)"
    assert s["by_model"]["gemini-4-hydrogen-high"]["calls"] == 1


def test_unlisted_lowercase_token_is_other():
    s = tally.build_summary([finding("a", 1, model="private-client-123")], MODEL_IDS)
    assert "private-client-123" not in json.dumps(s)
    assert s["by_model"]["other"]["calls"] == 1


def test_row_has_table_fields():
    rows = [consult("a", verdict="skip"), finding("b", 1)]
    s = tally.build_summary(rows, MODEL_IDS)
    for row in s["by_model"].values():
        for field in ("graded", "checked", "failed", "wall_s_p90", "wall_s_median", "usage_limit_skips"):
            assert field in row
    assert s["by_model"]["gpt-6.1-sol"]["failed"] == 1


def test_usage_limit_skip_counted():
    rows = [consult("a", verdict="skip", claim="You've hit your usage limit."), consult("b", verdict="skip")]
    m = tally.build_summary(rows, MODEL_IDS)["by_model"]["gpt-6.1-sol"]
    assert (m["skip"], m["usage_limit_skips"], m["failed"], m["ok"]) == (2, 1, 2, 0)


def test_gate_counts_check_rung():
    rows = [consult("a", rung="check"), consult("b", rung="check", verdict="skip", retry_after=60), consult("c")]
    g = tally.build_summary(rows, MODEL_IDS)["gate"]
    assert g == {"fires": 2, "skips": 1, "usage_limit_skips": 1}


def test_latest_correction_decides_grade():
    rows = [finding("a", 1), correction("a", 1, "real", "2026-12-02T00:00:00Z"),
            correction("a", 1, "false-alarm", "2026-12-03T00:00:00Z")]
    s = tally.build_summary(rows, MODEL_IDS)
    assert s["meta"]["false_alarm"] == 1
    assert s["meta"]["real"] == 0
    assert s["meta"]["graded"] == 1
    assert s["by_model"]["gpt-6.1-sol"]["graded"] == 1


def test_orphan_correction_is_counted_not_applied():
    rows = [finding("a", 1), correction("zz", 9, "real", "2026-12-02T00:00:00Z")]
    s = tally.build_summary(rows, MODEL_IDS)
    assert s["meta"]["orphan_corrections"] == 1
    assert s["meta"]["graded"] == 0


def test_checked_counts_true_and_false_only():
    rows = [finding("a", 1), finding("a", 2), finding("a", 3),
            check("a", 1, "checked-true"), check("a", 2, "checked-false"), check("a", 3, "could-not-check")]
    s = tally.build_summary(rows, MODEL_IDS)
    assert s["by_model"]["gpt-6.1-sol"]["checked"] == 2
    assert (s["meta"]["checked_true"], s["meta"]["checked_false"], s["meta"]["could_not_check"]) == (1, 1, 1)


def test_free_text_labels_become_other():
    rows = [finding("a", 1, model="SECRET SENTENCE 123", task_type="SECRET SENTENCE 123",
                    rung="SECRET SENTENCE 123", seat="SECRET SENTENCE 123"),
            consult("b", verdict="SECRET SENTENCE 123")]
    s = tally.build_summary(rows, MODEL_IDS)
    assert "SECRET" not in json.dumps(s)
    assert "other/other" in s["by_model_task"]


def test_no_row_text_leaks():
    rows = [consult("a"), finding("a", 1), correction("a", 1, "real", "2026-12-02T00:00:00Z"),
            check("a", 1, "checked-true")]
    assert "LEAK-MARKER" not in json.dumps(tally.build_summary(rows, MODEL_IDS))


def test_all_strings_in_output_are_allowlisted():
    rows = [consult("a"), finding("a", 1), finding("b", 1, model="weird-id"),
            finding("c", 1, seat="gemini", model="gemini-4-neon-high", task_type="decision")]
    s = tally.build_summary(rows, MODEL_IDS)
    assert tally.allowlist_violations(s, MODEL_IDS) == []
    assert tally.allowlist_violations({"x": "private-client-123"}, MODEL_IDS) == ["x", "private-client-123"]


def test_cli_skips_bad_json_line(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text(json.dumps(finding("a", 1)) + "\n{not json\n" + json.dumps(finding("b", 1)) + "\n")
    ids = tmp_path / "model_ids.json"
    ids.write_text(json.dumps(MODEL_IDS))
    out = tmp_path / "summary.json"
    proc = subprocess.run([sys.executable, str(HERE / "tally.py"), str(ledger), "-o", str(out),
                           "--model-ids", str(ids)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    s = json.loads(out.read_text())
    assert s["meta"]["unparseable"] == 1
    assert s["meta"]["findings"] == 2


def test_cli_max_rows(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text("".join(json.dumps(finding(c, 1)) + "\n" for c in "abc"))
    ids = tmp_path / "model_ids.json"
    ids.write_text(json.dumps(MODEL_IDS))
    out = tmp_path / "summary.json"
    subprocess.run([sys.executable, str(HERE / "tally.py"), str(ledger), "-o", str(out), "--model-ids", str(ids),
                    "--max-rows", "2"], check=True)
    assert json.loads(out.read_text())["meta"]["rows"] == 2


def test_empty_ledger():
    s = tally.build_summary([], MODEL_IDS)
    assert s["by_model"] == {}
    assert s["by_model_task"] == {}
    assert s["meta"]["findings"] == 0
    assert s["meta"]["first_ts"] is None
    assert s["gate"] == {"fires": 0, "skips": 0, "usage_limit_skips": 0}


def test_export_model_ids(tmp_path):
    seats = tmp_path / "seats.json"
    seats.write_text(json.dumps({"seats": {"sol": {"model": "gpt-6.1-sol"}, "fable": {"model": "claude-fable-5-2"}},
                                 "knownIds": {"gemini-4-carbon-medium": "active-non-seat"}}))
    out = tmp_path / "ids.json"
    subprocess.run([sys.executable, str(HERE / "tally.py"), "--export-model-ids", str(seats), "-o", str(out),
                    "--extra", "grok-4.7-high"], check=True)
    ids = json.loads(out.read_text())
    assert ids["seats"] == {"sol": "gpt-6.1-sol", "fable": "claude-fable-5-2"}
    assert ids["ids"] == {"gpt-6.1-sol": "Sol 6.1", "claude-fable-5-2": "Fable 5.2",
                          "gemini-4-carbon-medium": "Carbon 4 (medium)", "grok-4.7-high": "Grok 4.7 (high)"}


@pytest.mark.parametrize("field,value", [
    ("verdict", ["approve"]),
    ("consult_id", {"a": 1}),
    ("row_id", ["x"]),
    ("severity", ["high"]),
    ("task_type", ["plan"]),
    ("rung", {"check": 1}),
    ("seat", ["sol"]),
    ("model", ["gpt-6.1-sol"]),
])
def test_unhashable_field_values_do_not_crash(field, value):
    rows = [finding("a", 1, **{field: value}), finding("b", 1)]
    s = tally.build_summary(rows, MODEL_IDS)
    assert s["meta"]["findings"] == 2
    assert tally.allowlist_violations(s, MODEL_IDS) == []


@pytest.mark.parametrize("field", ["corrects", "checks", "check", "outcome"])
def test_unhashable_correction_and_check_values_do_not_crash(field):
    bad_corr = correction("a", 1, "real", "2026-12-03T00:00:00Z")
    bad_check = check("a", 1, "checked-true")
    (bad_corr if field in ("corrects", "outcome") else bad_check)[field] = ["x"]
    s = tally.build_summary([finding("a", 1), bad_corr, bad_check], MODEL_IDS)
    assert s["meta"]["findings"] == 1
    assert tally.allowlist_violations(s, MODEL_IDS) == []


@pytest.mark.parametrize("wall", [float("inf"), float("-inf"), float("nan"), True, "12"])
def test_non_finite_or_bool_wall_is_ignored(wall):
    rows = [finding("a", 1, wall_seconds=wall), finding("b", 1, wall_seconds=30)]
    s = tally.build_summary(rows, MODEL_IDS)
    assert s["by_model"]["gpt-6.1-sol"]["wall_s_median"] == 30
