#!/usr/bin/env python3
"""Fill a page's ledger numbers and tables from summary.json.

  <span data-ledger="meta.consults">...</span>                 -> value at that path
  <span data-ledger-rate="meta.graded|meta.findings">...</span> -> whole percent, or n/a on a 0 denominator
  <!-- ledger:table:NAME:start --> ... <!-- ledger:table:NAME:end -->, NAME in models, tasks, gate

An unknown path or table name raises KeyError, so a typo fails the build instead of rendering blank.

  python render.py summary.json ../../case-studies/consult-ledger.html   (rewrites the page in place)
"""

import html
import json
import re
import sys
from pathlib import Path

MIN_CALLS = 10
TASKS = ("decision", "plan", "diff", "research")

SPAN = re.compile(r'(<span data-ledger="([^"]+)"[^>]*>)(.*?)(</span>)', re.S)
RATE = re.compile(r'(<span data-ledger-rate="([^"|]+)\|([^"]+)"[^>]*>)(.*?)(</span>)', re.S)
TABLE = re.compile(r"(<!-- ledger:table:([a-z]+):start -->)(.*?)(<!-- ledger:table:\2:end -->)", re.S)


def lookup(summary, path):
    node = summary
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(path)
        node = node[part]
    return node


def fmt(value):
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        raise TypeError("boolean is not a ledger number")
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.1f}"
    return html.escape(str(value))


def rate(num, den):
    if not den:
        return "n/a"
    return f"{round(100 * num / den)}%"


def _ranked(summary):
    rows = [(mid, row) for mid, row in summary["by_model"].items()]
    rows.sort(key=lambda kv: (-kv[1]["calls"], kv[0]))
    big = [(m, r) for m, r in rows if r["calls"] >= MIN_CALLS]
    small = [(m, r) for m, r in rows if r["calls"] < MIN_CALLS]
    return big, small


def _model_cell(mid, row):
    return f'{html.escape(row["label"])}<br><code>{html.escape(mid)}</code>'


def table_models(summary):
    big, small = _ranked(summary)
    head = ("<tr><th>Model</th><th>Reviewer calls</th><th>Failed calls</th><th>Usage-limit skips</th>"
            "<th>Wall s, median</th><th>Wall s, p90</th><th>Findings</th><th>Share graded</th>"
            "<th>Share checked</th></tr>")
    body = "".join(
        f"<tr><td>{_model_cell(m, r)}</td><td>{fmt(r['calls'])}</td><td>{fmt(r['failed'])}</td>"
        f"<td>{fmt(r['usage_limit_skips'])}</td><td>{fmt(r['wall_s_median'])}</td><td>{fmt(r['wall_s_p90'])}</td>"
        f"<td>{fmt(r['findings'])}</td><td>{rate(r['graded'], r['findings'])}</td>"
        f"<td>{rate(r['checked'], r['findings'])}</td></tr>"
        for m, r in big
    )
    out = (f'\n<div class="table-scroll"><table class="results-table"><thead>{head}</thead>'
           f"<tbody>{body}</tbody></table></div>\n")
    if small:
        items = ", ".join(
            f"<code>{html.escape(m)}</code> ({fmt(r['calls'])} calls, {fmt(r['findings'])} findings)" for m, r in small
        )
        out += f'<p class="text-sm muted">Under {MIN_CALLS} calls, not tabled: {items}.</p>\n'
    return out


def table_tasks(summary):
    big, _ = _ranked(summary)
    head = "<tr><th>Model</th>" + "".join(f"<th>{t}</th>" for t in TASKS) + "</tr>"
    rows = []
    for m, r in big:
        cells = []
        for t in TASKS:
            cell = summary["by_model_task"].get(f"{m}/{t}")
            cells.append(f"<td>{fmt(cell['calls'])} / {fmt(cell['findings'])}</td>" if cell else "<td>0 / 0</td>")
        rows.append(f"<tr><td>{_model_cell(m, r)}</td>{''.join(cells)}</tr>")
    return (f'\n<div class="table-scroll"><table class="results-table"><thead>{head}</thead>'
            f"<tbody>{''.join(rows)}</tbody></table></div>\n"
            '<p class="text-sm muted">Each cell is reviewer calls / findings.</p>\n')


def table_gate(summary):
    g = summary["gate"]
    rows = [
        ("Times the gate ran", fmt(g["fires"])),
        ("Runs that ended without a review (skip)", fmt(g["skips"])),
        ("Of those, skipped on the usage limit", fmt(g["usage_limit_skips"])),
        ("Share of runs without a review", rate(g["skips"], g["fires"])),
    ]
    body = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows)
    return (f'\n<div class="table-scroll"><table class="results-table"><thead><tr><th>Gate</th><th>Count</th></tr>'
            f"</thead><tbody>{body}</tbody></table></div>\n")


TABLES = {"models": table_models, "tasks": table_tasks, "gate": table_gate}


def render(page_html, summary):
    def span(m):
        return f"{m.group(1)}{fmt(lookup(summary, m.group(2)))}{m.group(4)}"

    def rate_span(m):
        return f"{m.group(1)}{rate(lookup(summary, m.group(2)), lookup(summary, m.group(3)))}{m.group(5)}"

    def table(m):
        name = m.group(2)
        if name not in TABLES:
            raise KeyError(f"table {name}")
        return f"{m.group(1)}{TABLES[name](summary)}{m.group(4)}"

    out = SPAN.sub(span, page_html)
    out = RATE.sub(rate_span, out)
    out = TABLE.sub(table, out)
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    summary = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    page = Path(argv[1])
    page.write_text(render(page.read_text(encoding="utf-8"), summary), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
