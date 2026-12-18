"""Source-labelled CSV exports for normalized GeneProt results."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from io import StringIO
from typing import Any, Literal

from geneprot.repository import RunRecord, RunRepository

VARIANT_COLUMNS = (
    "chrom",
    "pos",
    "ref",
    "alt",
    "gene",
    "consequence",
    "impact",
    "hgvs_c",
    "hgvs_p",
    "delta_l2_score",
    "patient_id",
    "patient_disruption_percentile",
)
GO_COLUMNS = (*VARIANT_COLUMNS, "enriched_go_terms")
INTEGRATED_COLUMNS = (*GO_COLUMNS, "drugs", "interaction_types", "sources")

_ARCHIVED_NAMES = {
    "variants": "TCGA-CS-6668-01A_makeup.csv",
    "enrichment": "TCGA-CS-6668-01A_with_GO.csv",
    "integrated": "TCGA-CS-6668-01A_complete_makeup_GO_drugs.csv",
}


@dataclass(frozen=True)
class ExportFile:
    filename: str
    content: bytes


def safe_export_stem(value: str | None) -> str:
    candidate = re.sub(r"[^A-Za-z0-9._-]+", "-", value or "")
    candidate = re.sub(r"[-_.]{2,}", "-", candidate).strip(".-_")
    return candidate[:80] or "geneprot-run"


def _filename(run: RunRecord, kind: str) -> str:
    if run.source_state == "archived_demo":
        return _ARCHIVED_NAMES[kind]
    suffix = {"variants": "makeup", "enrichment": "with_GO", "integrated": "integrated"}[kind]
    return f"{safe_export_stem(run.sample_id or run.id)}_{suffix}.csv"


def _number(value: float | None, digits: int = 4) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def _base_row(row: dict[str, Any], run: RunRecord) -> dict[str, Any]:
    return {
        "chrom": row["chrom"],
        "pos": row["position"],
        "ref": row["vcf_ref"],
        "alt": row["vcf_alt"],
        "gene": row["gene"] or "",
        "consequence": row["consequence"] or "",
        "impact": row["impact"] or "",
        "hgvs_c": row["coding_change"] or "",
        "hgvs_p": row["protein_change"] or "",
        "delta_l2_score": _number(row["embedding_distance"]),
        "patient_id": run.sample_id or "",
        "patient_disruption_percentile": _number(row["within_sample_percentile"]),
    }


def _go_terms(repository: RunRepository, run: RunRecord) -> dict[str, str]:
    by_gene: dict[str, list[str]] = {}
    terms = (
        repository.list_enrichment_gene_terms(run.id)
        if run.source_state == "archived_demo"
        else repository.list_gene_pathways(run.id)
    )
    for term in terms:
        values = by_gene.setdefault(term["gene"], [])
        if term["term"] not in values and len(values) < 3:
            values.append(term["term"])
    return {gene: "; ".join(terms) for gene, terms in by_gene.items()}


def _interaction_fields(repository: RunRepository, run_id: str) -> dict[str, dict[str, str]]:
    try:
        summary = repository.get_interaction_summary(run_id)
    except KeyError:
        return {}
    archived = repository.get_run(run_id).source_state == "archived_demo"
    return {
        item["gene"]: {
            "drugs": "; ".join(item["drug_names"]),
            "interaction_types": item["aggregated_interaction_type"] or "",
            "sources": (
                "DGIdb (archived display summary)"
                if archived
                else "; ".join(item.get("sources", []))
            ),
        }
        for item in summary["displayed_results"]
    }


def build_csv_export(
    repository: RunRepository,
    run: RunRecord,
    kind: Literal["variants", "enrichment", "integrated"],
) -> ExportFile:
    variants: list[dict[str, Any]] = []
    page = 1
    while True:
        batch, total = repository.list_variants(
            run.id, page=page, page_size=100, subset="complete", sort="source"
        )
        variants.extend(batch)
        if len(variants) >= total:
            break
        page += 1
    terms = _go_terms(repository, run)
    interactions = _interaction_fields(repository, run.id)
    columns = {
        "variants": VARIANT_COLUMNS,
        "enrichment": GO_COLUMNS,
        "integrated": INTEGRATED_COLUMNS,
    }[kind]
    rows: list[dict[str, Any]] = []
    for variant in variants:
        if kind in {"enrichment", "integrated"} and not variant["go_linked"]:
            continue
        row = _base_row(variant, run)
        if kind in {"enrichment", "integrated"}:
            row["enriched_go_terms"] = terms.get(variant["gene"], "")
        if kind == "integrated":
            row.update(
                interactions.get(
                    variant["gene"],
                    {"drugs": "", "interaction_types": "", "sources": ""},
                )
            )
        rows.append(row)
    if kind == "integrated" and run.source_state == "live_run":
        rows.sort(
            key=lambda row: (
                not bool(row["drugs"]),
                -float(row["delta_l2_score"]) if row["delta_l2_score"] else float("inf"),
            )
        )
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return ExportFile(filename=_filename(run, kind), content=output.getvalue().encode())
