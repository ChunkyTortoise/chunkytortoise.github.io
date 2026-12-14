"""Tests for render.py and leak_check.py. Synthetic data only."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


render_mod = load("render")
tally = load("tally")


def model_row(label, calls, findings=10, graded=2, checked=1):
    return {"label": label, "calls": calls, "ok": calls, "failed": 0, "skip": 0, "incomplete": 0,
            "usage_limit_skips": 0, "findings": findings, "high_critical": 1, "graded": graded,
            "checked": checked, "wall_s_median": 30, "wall_s_p90": 90}


SUMMARY = {
    "meta": {"consults": 1234, "findings": 200, "graded": 50, "zero": 0},
    "by_model": {
        "big-model": model_row("Big", 40, findings=0, graded=0, checked=0),
        "mid-model": model_row("Mid", 12),
        "tiny-model": model_row("Tiny", 3),
    },
    "by_model_task": {"big-model/diff": {"calls": 30, "findings": 5}, "tiny-model/plan": {"calls": 3, "findings": 1}},
    "gate": {"fires": 20, "skips": 4, "usage_limit_skips": 3},
}

PAGE = """<p><span data-ledger="meta.consults">?</span> consults,
<span data-ledger-rate="meta.graded|meta.findings">?</span> graded,
<span data-ledger-rate="meta.graded|meta.zero">?</span>.</p>
<!-- ledger:table:models:start --><!-- ledger:table:models:end -->
<!-- ledger:table:tasks:start --><!-- ledger:table:tasks:end -->
<!-- ledger:table:gate:start --><!-- ledger:table:gate:end -->
"""


def test_span_filled_from_path():
    out = render_mod.render(PAGE, SUMMARY)
    assert '<span data-ledger="meta.consults">1,234</span>' in out
    assert '<span data-ledger-rate="meta.graded|meta.findings">25%</span>' in out


def test_rate_zero_denominator_renders_na():
    out = render_mod.render(PAGE, SUMMARY)
    assert '<span data-ledger-rate="meta.graded|meta.zero">n/a</span>' in out
    # a model with 0 findings: share graded is n/a, never 0% or a crash
    models = out.split("ledger:table:models:start")[1].split("ledger:table:models:end")[0]
    big = models.split("big-model")[1].split("</tr>")[0]
    assert "n/a" in big and "0%" not in big


def test_unknown_path_raises():
    with pytest.raises(KeyError):
        render_mod.render('<span data-ledger="meta.consultz">?</span>', SUMMARY)
    with pytest.raises(KeyError):
        render_mod.render('<span data-ledger-rate="meta.graded|meta.nope">?</span>', SUMMARY)
    with pytest.raises(KeyError):
        render_mod.render("<!-- ledger:table:bogus:start --><!-- ledger:table:bogus:end -->", SUMMARY)


def test_models_under_10_calls_are_footnoted_not_in_table():
    out = render_mod.render(PAGE, SUMMARY)
    models = out.split("ledger:table:models:start")[1].split("ledger:table:models:end")[0]
    table, foot = models.split("</table>")
    assert "big-model" in table and "mid-model" in table
    assert "tiny-model" not in table
    assert "tiny-model" in foot
    tasks = out.split("ledger:table:tasks:start")[1].split("ledger:table:tasks:end")[0]
    assert "tiny-model" not in tasks


def test_no_rate_or_rank_columns():
    out = render_mod.render(PAGE, SUMMARY)
    models = out.split("ledger:table:models:start")[1].split("</table>")[0]
    header = models.split("</thead>")[0].lower()
    for banned in ("real", "false", "rank", "accuracy", "precision"):
        assert banned not in header
    assert models.index("big-model") < models.index("mid-model")  # ordered by calls


def test_render_is_idempotent():
    once = render_mod.render(PAGE, SUMMARY)
    assert render_mod.render(once, SUMMARY) == once


def test_committed_page_matches_summary():
    page = (ROOT / "case-studies" / "consult-ledger.html").read_text(encoding="utf-8")
    summary = json.loads((HERE / "summary.json").read_text(encoding="utf-8"))
    assert render_mod.render(page, summary) == page


def test_summary_json_strings_allowlisted():
    summary = json.loads((HERE / "summary.json").read_text(encoding="utf-8"))
    model_ids = json.loads((HERE / "model_ids.json").read_text(encoding="utf-8"))
    assert tally.allowlist_violations(summary, model_ids) == []


def _leak(tmp_path, page_text):
    ledger = tmp_path / "ledger.jsonl"
    rows = [
        {"kind": "consult", "consult_id": "2026-01-01T00:00:00Z-99999", "row_id": "2026-01-01T00:00:00Z-99999#c",
         "claim": "short"},
        {"kind": "finding", "consult_id": "2026-01-01T00:00:00Z-99999", "row_id": "2026-01-01T00:00:00Z-99999#F7",
         "claim": "the quarterly invoice for the harbor bakery was paid twice in march",
         "location": "clients/harbor/notes.md:12"},
    ]
    ledger.write_text("".join(json.dumps(r) + "\n" for r in rows))
    page = tmp_path / "page.html"
    page.write_text(page_text)
    return subprocess.run([sys.executable, str(HERE / "leak_check.py"), str(ledger), str(page)],
                          capture_output=True, text=True)


@pytest.mark.parametrize("planted", [
    "consult 2026-01-01T00:00:00Z-99999 ran",
    "see row 2026-01-01T00:00:00Z-99999#F7",
    "<p>The Quarterly invoice for the <b>harbor bakery</b> was paid twice, OK.</p>",
    "file clients/harbor/notes.md:12",
])
def test_leak_check_flags_planted_strings(tmp_path, planted):
    assert _leak(tmp_path, f"<p>clean intro</p>{planted}").returncode == 1


def test_leak_check_passes_clean_page(tmp_path):
    proc = _leak(tmp_path, "<p>The invoice was paid. A bakery opened in march.</p>")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def _leak_rows(tmp_path, rows, page_text):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text("".join(json.dumps(r) + "\n" for r in rows))
    page = tmp_path / "page.html"
    page.write_text(page_text)
    return subprocess.run([sys.executable, str(HERE / "leak_check.py"), str(ledger), str(page)],
                          capture_output=True, text=True)


@pytest.mark.parametrize("row,planted", [
    ({"claim": "harbor bakery double billing"}, "<p>Found: Harbor Bakery double-billing.</p>"),
    ({"note": "zürich ledger überzahlt"}, "<p>the Zürich ledger überzahlt again</p>"),
    ({"claim": "die rechnung für die bäckerei wurde im märz doppelt bezahlt worden"},
     "<p>die Rechnung für die Bäckerei wurde im März doppelt bezahlt</p>"),
    ({"omitted_paths": ["clients/harbor/secret-ledger.md"]}, "<p>skipped clients/harbor/secret-ledger.md</p>"),
    ({"location": "clients/harbor/invoice_reconcile.py:40"}, "<p>see invoice_reconcile.py</p>"),
])
def test_leak_check_catches_review_gaps(tmp_path, row, planted):
    base = {"kind": "finding", "consult_id": "2026-01-01T00:00:00Z-1", "row_id": "2026-01-01T00:00:00Z-1#F1"}
    proc = _leak_rows(tmp_path, [{**base, **row}], f"<p>clean intro</p>{planted}")
    assert proc.returncode == 1, proc.stdout


def test_leak_check_ignores_two_word_fields(tmp_path):
    base = {"kind": "finding", "consult_id": "2026-01-01T00:00:00Z-1", "row_id": "2026-01-01T00:00:00Z-1#F1"}
    proc = _leak_rows(tmp_path, [{**base, "claim": "tests pass"}], "<p>All tests pass.</p>")
    assert proc.returncode == 0, proc.stdout
