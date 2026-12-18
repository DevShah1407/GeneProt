"""Printable application report generation, separate from archived notebook output."""

from __future__ import annotations

from html import escape

from geneprot.repository import RunRecord, RunRepository


def build_report_html(repository: RunRepository, run: RunRecord) -> str:
    counts = repository.get_run_counts(run.id)
    limitations = "".join(f"<li>{escape(issue)}</li>" for issue in run.known_issues)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="robots" content="noindex,nofollow">
<title>GeneProt report · {escape(run.display_name)}</title>
<style>
body{{font:15px/1.55 system-ui;max-width:920px;margin:48px auto;color:#252b29}}
h1{{font-size:48px;color:#174b46}}
.warning{{border:1px solid #a96420;padding:16px}}
table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #aaa;padding:10px;text-align:left}}
@media print{{body{{margin:18mm}}}}
</style>
</head>
<body><p>New GeneProt application report · source state: {escape(run.source_state)}</p>
<h1>{escape(run.display_name)}</h1>
<p class="warning"><strong>Provisional research output.</strong>
This is not a diagnostic or treatment system.</p>
<h2>Evidence lineage</h2>
<table>
<tr><th>Input records</th><th>Scored SNVs</th><th>Selected genes</th>
<th>GO-linked rows</th><th>Matched genes</th></tr>
<tr><td>{counts["input_records"]}</td><td>{counts["scored_snvs"]}</td>
<td>{counts["selected_genes"]}</td><td>{counts["go_linked_rows"]}</td>
<td>{counts["dgidb_matched_genes"]}</td></tr>
</table>
<h2>Provenance</h2>
<p>Scientific profile: {escape(run.scientific_profile)}.
Original archived calculations are not modified by this report.</p>
<h2>Recorded limitations</h2><ul>{limitations}</ul></body></html>"""
