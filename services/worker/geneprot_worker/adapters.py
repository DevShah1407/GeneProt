"""Notebook-v2-compatible scientific adapters and pure transformations.

External libraries are imported only inside their owning adapter. Merely installing a
package is not sufficient for readiness; the stage registry also checks configured assets.
"""

from __future__ import annotations

import csv
import json
import math
import os
import subprocess
from collections import defaultdict
from collections.abc import Iterable
from importlib import metadata
from pathlib import Path
from typing import Any


def package_version(distribution: str) -> str:
    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return "unavailable"


def _variant_type(ref: str, alt: str) -> str:
    if len(ref) == len(alt) == 1:
        return "SNV"
    if len(alt) > len(ref):
        return "insertion"
    if len(ref) > len(alt):
        return "deletion"
    return "complex"


def parse_snpeff_vcf(path: Path) -> list[dict[str, Any]]:
    """Parse SnpEff ANN fields with the exact selection policy used in notebook cell 24."""

    rows: list[dict[str, Any]] = []
    ordinal = 0
    with path.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip() or line.startswith(("[", "#")):
                continue
            ordinal += 1
            fields = line.rstrip("\n").split("\t")
            if len(fields) < 8:
                continue
            chrom, position, _identifier, ref, alt, *_rest, info = fields[:8]
            primary_alt = alt.split(",", 1)[0].upper()
            annotations: list[list[str]] = []
            for item in info.split(";"):
                if item.startswith("ANN="):
                    annotations = [entry.split("|") for entry in item[4:].split(",")]
                    break
            chosen = next(
                (entry for entry in annotations if entry and entry[0].upper() == primary_alt),
                annotations[0] if annotations else [],
            )

            def value(index: int, selected: list[str] = chosen) -> str:
                return selected[index].strip() if len(selected) > index else ""

            rows.append(
                {
                    "source_ordinal": ordinal,
                    "chrom": chrom.replace("chr", ""),
                    "position": int(position),
                    "source_ref": ref,
                    "source_alt": alt,
                    "vcf_ref": ref.upper(),
                    "vcf_alt": primary_alt,
                    "gene": value(3) or value(4) or None,
                    "consequence": value(1) or None,
                    "impact": value(2) or None,
                    "coding_change": value(9) or None,
                    "protein_change": value(10) or None,
                    "variant_type": _variant_type(ref, primary_alt),
                    "annotated": bool(chosen),
                }
            )
    return rows


def carbon_score_records(
    variants: Iterable[dict[str, Any]], delta_embeddings: Iterable[Iterable[float]]
) -> list[dict[str, Any]]:
    """Create score records from an N-by-1024 delta matrix.

    Input positions are BioNumPy zero-based positions. Output positions add one exactly as
    notebook cell 24 does. Only SNVs consume an embedding row.
    """

    eligible = [row for row in variants if len(str(row["ref"])) == 1 and len(str(row["alt"])) == 1]
    embeddings = [list(map(float, embedding)) for embedding in delta_embeddings]
    if len(eligible) != len(embeddings) or any(len(row) != 1024 for row in embeddings):
        raise ValueError("Carbon output must be N-by-1024 for eligible scored SNVs")
    records = []
    for variant, embedding in zip(eligible, embeddings, strict=True):
        records.append(
            {
                "chrom": str(variant["chrom"]).removeprefix("chr"),
                "position": int(variant["position"]) + 1,
                "ref": str(variant["ref"]).upper(),
                "alt": str(variant["alt"]).upper(),
                "score": round(math.sqrt(sum(value * value for value in embedding)), 4),
                "embedding_dimensions": 1024,
            }
        )
    return records


def _average_percentile_ranks(values: list[float]) -> list[float]:
    ordered = sorted(enumerate(values), key=lambda item: item[1])
    result = [0.0] * len(values)
    cursor = 0
    while cursor < len(ordered):
        end = cursor + 1
        while end < len(ordered) and ordered[end][1] == ordered[cursor][1]:
            end += 1
        average_rank = ((cursor + 1) + end) / 2
        percentile = round(average_rank / len(values), 4)
        for index in range(cursor, end):
            result[ordered[index][0]] = percentile
        cursor = end
    return result


def join_notebook_variants(
    annotations: list[dict[str, Any]],
    scores: list[dict[str, Any]],
    *,
    sample_id: str,
) -> list[dict[str, Any]]:
    """Notebook cell 25 left join, including first duplicate score retention."""

    score_by_key: dict[tuple[str, int, str, str], float] = {}
    for row in scores:
        key = (
            str(row["chrom"]).removeprefix("chr"),
            int(row["position"]),
            str(row["ref"]).upper(),
            str(row["alt"]).upper(),
        )
        score_by_key.setdefault(key, float(row["score"]))
    rows: list[dict[str, Any]] = []
    scored_indexes: list[int] = []
    scored_values: list[float] = []
    for annotation in annotations:
        key = (
            str(annotation["chrom"]).removeprefix("chr"),
            int(annotation["position"]),
            str(annotation["vcf_ref"]).upper(),
            str(annotation["vcf_alt"]).upper(),
        )
        score = score_by_key.get(key)
        ordinal = int(annotation["source_ordinal"])
        row = {
            **annotation,
            "variant_id": f"{key[0]}:{key[1]}:{key[2]}:{key[3]}:{ordinal}",
            "embedding_distance": score,
            "within_sample_percentile": None,
            "score_rank": None,
            "scored": score is not None,
            "gene_selected": False,
            "go_linked": False,
            "dgidb_matched": False,
            "legacy_subset": False,
            "unscored_reason": None if score is not None else "No eligible Carbon SNV score",
            "patient_id": sample_id,
        }
        rows.append(row)
        if score is not None:
            scored_indexes.append(len(rows) - 1)
            scored_values.append(score)
    for index, percentile in zip(
        scored_indexes, _average_percentile_ranks(scored_values), strict=True
    ):
        rows[index]["within_sample_percentile"] = percentile
    sorted_scored = sorted(
        scored_indexes,
        key=lambda index: (-float(rows[index]["embedding_distance"]), rows[index]["position"]),
    )
    for rank, index in enumerate(sorted_scored, start=1):
        rows[index]["score_rank"] = rank
    return sorted(
        rows,
        key=lambda row: (
            row["embedding_distance"] is None,
            -(row["embedding_distance"] or 0.0),
            row["position"],
        ),
    )


def _linear_quantile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("cannot calculate a quantile without scored genes")
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def select_enrichment_genes(
    variants: list[dict[str, Any]],
) -> tuple[list[str], float]:
    maxima: dict[str, float] = {}
    for row in variants:
        gene = str(row.get("gene") or "").strip()
        score = row.get("embedding_distance")
        if gene and score is not None:
            maxima[gene] = max(maxima.get(gene, -math.inf), float(score))
    cutoff = _linear_quantile(list(maxima.values()), 0.70)
    selected = [
        gene
        for gene in sorted(maxima, key=lambda gene: (-maxima[gene], gene))
        if maxima[gene] >= cutoff
    ]
    return selected, round(cutoff, 10)


def group_dgidb_interactions(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_gene: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        normalized = dict(record)
        normalized["drug_name"] = str(record["drug_name"]).upper()
        by_gene[str(record["gene"])].append(normalized)
    output = []
    for gene in sorted(by_gene):
        group = by_gene[gene]
        drugs = sorted({row["drug_name"] for row in group})[:5]
        types = sorted(
            {
                item.strip()
                for row in group
                for item in str(row.get("interaction_type") or "").split(";")
                if item.strip()
            }
        )
        sources = sorted(
            {
                item.strip()
                for row in group
                for item in str(row.get("source") or "").split(";")
                if item.strip()
            }
        )
        output.append(
            {
                "gene": gene,
                "drug_names": drugs,
                "aggregated_interaction_type": "; ".join(types),
                "sources": sources,
            }
        )
    return output


NOTEBOOK_CSV_FIELDS = [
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
]


def write_csv(
    path: Path, rows: list[dict[str, Any]], *, empty_fields: list[str] | None = None
) -> None:
    fieldnames = list(rows[0]) if rows else (empty_fields or [])
    with path.open("w", newline="", encoding="utf-8") as destination:
        if fieldnames:
            writer = csv.DictWriter(destination, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def notebook_variant_rows(rows: list[dict[str, Any]], sample_id: str) -> list[dict[str, Any]]:
    """Project persisted application rows back to the notebook CSV schema."""

    return [
        {
            "chrom": row["chrom"],
            "pos": row["position"],
            "ref": row["vcf_ref"],
            "alt": row["vcf_alt"],
            "gene": row.get("gene") or "",
            "consequence": row.get("consequence") or "",
            "impact": row.get("impact") or "",
            "hgvs_c": row.get("coding_change") or "",
            "hgvs_p": row.get("protein_change") or "",
            "delta_l2_score": ""
            if row.get("embedding_distance") is None
            else f"{float(row['embedding_distance']):.4f}",
            "patient_id": sample_id,
            "patient_disruption_percentile": ""
            if row.get("within_sample_percentile") is None
            else f"{float(row['within_sample_percentile']):.4f}",
        }
        for row in rows
    ]


def run_snpeff(input_vcf: Path, output_vcf: Path) -> dict[str, str]:
    jar = Path(os.environ["GENEPROT_SNPEFF_JAR"]).resolve()
    database = os.environ.get("GENEPROT_SNPEFF_DATABASE", "GRCh38.mane.1.0.ensembl")
    command = [
        "java",
        "-Xmx4g",
        "-Xlog:disable",
        "-jar",
        str(jar),
        "-noLog",
        "-dataDir",
        str(Path(os.environ["GENEPROT_SNPEFF_DATA_DIR"]).resolve()),
        database,
        str(input_vcf.resolve()),
    ]
    with output_vcf.open("wb") as destination:
        completed = subprocess.run(
            command,
            stdout=destination,
            stderr=subprocess.PIPE,
            cwd=output_vcf.parent,
            check=False,
        )
    diagnostic = completed.stderr.decode(errors="replace")[-1000:]
    if completed.returncode:
        raise RuntimeError(f"SnpEff exited with {completed.returncode}: {diagnostic}")

    with input_vcf.open("rb") as source, output_vcf.open("rb") as annotated:
        expected = sum(bool(line.strip()) and not line.startswith(b"#") for line in source)
        has_header = False
        observed = 0
        for line in annotated:
            if line.startswith(b"#CHROM\t"):
                has_header = True
            elif line.strip() and not line.startswith(b"#"):
                observed += 1
    if not has_header or observed != expected:
        raise RuntimeError(
            f"SnpEff expected {expected} VCF records and a #CHROM header, "
            f"received {observed} records (header present: {has_header}). {diagnostic}"
        )
    return {"database": database, "command": " ".join([*command[:-1], "<validated-vcf>"])}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
