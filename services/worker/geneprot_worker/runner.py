"""Subprocess entry point for one isolated GeneProt stage attempt."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import shutil
import subprocess
import time
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from geneprot.scientific_profiles import (
    RESEARCH_PROFILE,
    SIGPROFILER_PROFILE,
    input_provenance,
)
from geneprot.supported_vcf import IndexedFasta, validate_supported_vcf
from geneprot.vcf import validate_vcf
from geneprot_worker.adapters import (
    NOTEBOOK_CSV_FIELDS,
    carbon_score_records,
    group_dgidb_interactions,
    join_notebook_variants,
    notebook_variant_rows,
    package_version,
    parse_snpeff_vcf,
    run_snpeff,
    select_enrichment_genes,
    write_csv,
)
from geneprot_worker.carbon_assets import CARBON_BASE_TOKENIZER, cached_base_tokenizer_revision
from geneprot_worker.manifests import StageManifest
from geneprot_worker.sigprofiler_profile import configured_assets, verify_assets


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _stage_reference_build(context: dict[str, Any]) -> str:
    return (
        "GRCh38 (REF-validated; no liftover)"
        if context.get("scientific_profile") == RESEARCH_PROFILE
        else "GRCh38 (compatibility-conflicted)"
    )


def _json_file(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _upstream(context: dict[str, Any], logical_name: str) -> Path:
    for artifact in context["upstream_artifacts"]:
        if artifact["logical_name"] == logical_name:
            return Path(artifact["absolute_path"])
    raise RuntimeError(f"required upstream artifact is unavailable: {logical_name}")


def _public_upstream(context: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {key: value for key, value in artifact.items() if key not in {"absolute_path", "metadata"}}
        for artifact in context.get("upstream_artifacts", [])
    ]


def _declare(
    attempt_dir: Path,
    *,
    context: dict[str, Any],
    started_at: str,
    outputs: list[tuple[str, Path, str, bool]],
    versions: dict[str, str],
    parameters: dict[str, Any],
    reference_build: str,
) -> None:
    manifest = StageManifest.create(
        run_id=context["run_id"],
        stage_key=context["stage_key"],
        input_fingerprint=context["stage_fingerprint"],
        selected_sample=context["selected_sample"],
        reference_genome_build=reference_build,
        started_at=started_at,
        completed_at=_now(),
        status="completed",
        upstream_artifacts=_public_upstream(context),
        output_files=[(name, path) for name, path, _mime, _science in outputs],
        versions=versions,
        parameters=parameters,
        pipeline_profile=context["scientific_profile"],
        input_sha256=context.get("input_sha256"),
        variant_origin=context.get("variant_origin"),
        reference_sha256=context.get("reference_sha256"),
    )
    manifest_path = attempt_dir / "stage-manifest.json"
    _json_file(manifest_path, manifest.model_dump(mode="json", exclude_none=True))
    declarations = [
        {
            "logical_name": name,
            "filename": path.relative_to(attempt_dir).as_posix(),
            "mime_type": mime,
            "schema_version": "1.0",
            "metadata": {"scientific_output": scientific},
        }
        for name, path, mime, scientific in outputs
    ]
    declarations.append(
        {
            "logical_name": "stage-manifest",
            "filename": manifest_path.name,
            "mime_type": "application/json",
            "schema_version": "1.0",
            "metadata": {"scientific_output": False, "provenance": True},
        }
    )
    _json_file(attempt_dir / "artifacts.json", {"artifacts": declarations})


def _run_validate(context: dict[str, Any], attempt_dir: Path) -> tuple[list, dict, dict, str]:
    upload = Path(context["upload_path"])
    if not upload.is_file():
        raise RuntimeError("immutable run upload is missing")
    upload_bytes = upload.read_bytes()
    if (
        context.get("input_sha256")
        and hashlib.sha256(upload_bytes).hexdigest() != context["input_sha256"]
    ):
        raise RuntimeError("immutable run upload hash does not match the run record")
    validated = attempt_dir / "validated.vcf"
    if context["scientific_profile"] == RESEARCH_PROFILE:
        checked = validate_supported_vcf(
            upload_bytes,
            selected_sample=context["selected_sample"],
            fasta_path=Path(os.environ["GENEPROT_REFERENCE_FASTA"]),
        )
        if not checked.accepted:
            raise RuntimeError(f"run-scoped GRCh38 VCF validation failed: {checked.code}")
        if checked.reference_sha256 != context.get("reference_sha256"):
            raise RuntimeError("GRCh38 FASTA changed after run creation")
        validated.write_bytes(checked.projected_vcf)
        validation_payload = {
            "accepted": True,
            "code": checked.code,
            "message": checked.message,
            "record_count": checked.selected_record_count,
            "source_record_count": checked.source_record_count,
            "selected_record_count": checked.selected_record_count,
            "omitted_reference_count": checked.omitted_reference_count,
            "omitted_nocall_count": checked.omitted_nocall_count,
            "sample_ids": checked.sample_ids,
            "selected_sample": checked.selected_sample,
            "sites_only": not checked.sample_ids,
            "upload_encoding": "gzip" if upload_bytes.startswith(b"\x1f\x8b") else "plain",
            "input_sha256": context["input_sha256"],
            "projected_sha256": hashlib.sha256(checked.projected_vcf).hexdigest(),
            "reference_sha256": checked.reference_sha256,
            "reference_genome_build": "GRCh38",
            "variant_origin": context["variant_origin"],
            "immutable": True,
            "input_provenance": input_provenance(context.get("input_sha256")),
        }
        record_count = checked.selected_record_count
        detected_assembly = "GRCh38"
    else:
        shutil.copyfile(upload, validated)
        with validated.open("rb") as source:
            result = validate_vcf(
                source, configured_assembly=context["declared_assembly"] or "GRCh38"
            )
        if not result.accepted or (
            result.sample_ids and context["selected_sample"] not in result.sample_ids
        ):
            raise RuntimeError(f"run-scoped VCF validation failed: {result.code}")
        validation_payload = {
            **result.model_dump(mode="json"),
            "selected_sample": context["selected_sample"],
            "input_sha256": context["input_sha256"],
            "immutable": True,
            **(
                {"input_provenance": input_provenance(context.get("input_sha256"))}
                if context["scientific_profile"] == SIGPROFILER_PROFILE
                else {}
            ),
        }
        record_count = result.record_count
        detected_assembly = result.detected_assembly
    validation = attempt_dir / "validation.json"
    bundle = attempt_dir / "result-bundle.json"
    _json_file(validation, validation_payload)
    _json_file(
        bundle,
        {
            "schema_version": "1.0",
            "stage_key": "validate",
            "record_count": record_count,
            "detected_assembly": detected_assembly,
        },
    )
    return (
        [
            ("validated-vcf", validated, "text/vcf", False),
            ("validation-manifest", validation, "application/json", False),
            ("result-bundle", bundle, "application/json", False),
        ],
        {"geneprot": "0.2.0"},
        {
            "normalization": context["scientific_profile"] == RESEARCH_PROFILE,
            "liftover": False,
            **(
                {
                    "source_record_count": validation_payload["source_record_count"],
                    "selected_record_count": record_count,
                    "reference_sha256": validation_payload["reference_sha256"],
                }
                if context["scientific_profile"] == RESEARCH_PROFILE
                else {}
            ),
        },
        context.get("detected_assembly") or context.get("declared_assembly") or "unknown",
    )


def _run_mutation_context(
    context: dict[str, Any], attempt_dir: Path
) -> tuple[list, dict, dict, str]:
    if context.get("scientific_profile", "notebook-v2-compat") in {
        SIGPROFILER_PROFILE,
        RESEARCH_PROFILE,
    }:
        return _run_versioned_mutation_context(context, attempt_dir)
    from SigProfilerMatrixGenerator.scripts import (  # type: ignore[import-not-found]
        SigProfilerMatrixGeneratorFunc as matrix_generator,
    )

    input_dir = attempt_dir / "sigprofiler-input"
    input_dir.mkdir()
    shutil.copyfile(_upstream(context, "validated-vcf"), input_dir / "patient.vcf")
    output_dir = attempt_dir / "sigprofiler-output"
    matrix_generator.SigProfilerMatrixGeneratorFunc(
        "Mutation_Matrix_Construct",
        "GRCh38",
        str(input_dir),
        exome=True,
        plot=True,
        volume=os.environ["GENEPROT_SIGPROFILER_REFERENCE_ROOT"],
        output_directory=str(output_dir),
    )
    if not output_dir.is_dir() or not any(path.is_file() for path in output_dir.rglob("*")):
        raise RuntimeError("SigProfiler produced no output in its declared output directory")
    archive = Path(shutil.make_archive(str(attempt_dir / "mutation-context"), "zip", output_dir))
    return (
        [("mutation-context-archive", archive, "application/zip", True)],
        {
            "SigProfilerMatrixGenerator": package_version("SigProfilerMatrixGenerator"),
            "SigProfiler_GRCh38_reference": os.environ["GENEPROT_SIGPROFILER_REFERENCE_VERSION"],
        },
        {
            "project": "Mutation_Matrix_Construct",
            "reference_genome": "GRCh38",
            "exome": True,
            "plot": True,
            "volume": "configured local SigProfiler reference root",
            "output_directory": "run-scoped SigProfiler output",
        },
        "GRCh38",
    )


def _run_versioned_mutation_context(
    context: dict[str, Any], attempt_dir: Path
) -> tuple[list, dict, dict, str]:
    python, root = configured_assets()
    verified = verify_assets(python, root)
    input_dir = attempt_dir / "sigprofiler-input"
    input_dir.mkdir()
    shutil.copyfile(_upstream(context, "validated-vcf"), input_dir / "patient.vcf")
    output_dir = attempt_dir / "sigprofiler-output"
    script = (
        "import sys; from SigProfilerMatrixGenerator.scripts.reference_genome_manager "
        "import ReferenceGenomeManager; from SigProfilerMatrixGenerator.scripts import "
        "SigProfilerMatrixGeneratorFunc as m; "
        "assert ReferenceGenomeManager(sys.argv[1]).is_genome_installed('GRCh38'), "
        "'verified GRCh38 reference unavailable'; "
        "m.SigProfilerMatrixGeneratorFunc('Mutation_Matrix_Construct','GRCh38',sys.argv[2],"
        "exome=True,plot=True,volume=sys.argv[1],output_directory=sys.argv[3])"
    )
    process = subprocess.run(
        [str(python), "-c", script, str(root), str(input_dir), str(output_dir)],
        env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
        capture_output=True,
        text=True,
        check=False,
    )
    diagnostics = attempt_dir / "mutation-context-diagnostics.txt"
    diagnostic_parts = [f"exit_code={process.returncode}", process.stdout, process.stderr]
    for log in sorted((output_dir / "logs").glob("*")) if (output_dir / "logs").is_dir() else []:
        if log.is_file() and log.suffix in {".out", ".err"}:
            diagnostic_parts.append(f"\n[{log.name}]\n{log.read_text(errors='replace')}")
    diagnostics.write_text("\n".join(diagnostic_parts), encoding="utf-8")
    if process.returncode:
        raise RuntimeError(
            f"isolated SigProfiler execution failed ({process.returncode}): {process.stderr[-500:]}"
        )
    if not output_dir.is_dir():
        raise RuntimeError("isolated SigProfiler produced no output directory")
    matrix_files, plot_files = _validated_sigprofiler_outputs(output_dir)
    archive = Path(shutil.make_archive(str(attempt_dir / "mutation-context"), "zip", output_dir))
    if not zipfile.is_zipfile(archive):
        raise RuntimeError("isolated SigProfiler output archive is invalid")
    outputs: list[tuple[str, Path, str, bool]] = [
        ("mutation-context-archive", archive, "application/zip", True),
        ("mutation-context-diagnostics", diagnostics, "text/plain", True),
    ]
    for category, files, mime in (
        ("matrix", matrix_files, "text/plain"),
        ("plot", plot_files, "application/pdf"),
    ):
        for source in files:
            destination = attempt_dir / source.name
            shutil.copyfile(source, destination)
            outputs.append((f"mutation-{category}-{source.stem.lower()}", destination, mime, True))
    return (
        outputs,
        {
            "SigProfilerMatrixGenerator": str(verified["package_version"]),
            "SigProfilerMatrixGenerator_commit": str(verified["upstream_commit"]),
            "SigProfiler_GRCh38_reference": "corrected GRCh38 at pinned commit",
        },
        {
            "project": "Mutation_Matrix_Construct",
            "reference_genome": "GRCh38",
            "exome": True,
            "plot": True,
            "reference_checksum_verified": True,
            "reference_table": verified["reference_table"],
            "reference_chromosome_md5": verified["reference_chromosome_md5"],
            "matrix_count": len(matrix_files),
            "plot_count": len(plot_files),
            "input_provenance": input_provenance(context.get("input_sha256")),
        },
        (
            "GRCh38 (REF-validated; no liftover)"
            if context.get("scientific_profile") == RESEARCH_PROFILE
            else "GRCh38 (VCF build conflict preserved)"
        ),
    )


def _validated_sigprofiler_outputs(output_dir: Path) -> tuple[list[Path], list[Path]]:
    matrix_files = sorted(
        [
            *output_dir.glob("SBS/*.exome"),
            *output_dir.glob("DBS/*.exome"),
            *output_dir.glob("ID/*.exome"),
        ]
    )
    plot_files = sorted((output_dir / "plots").glob("*.pdf"))
    if not matrix_files or not plot_files:
        raise RuntimeError(
            "isolated SigProfiler omitted required matrices or plots "
            f"(matrices={len(matrix_files)}, plots={len(plot_files)})"
        )
    if any(
        path.stat().st_size == 0 or b"\t" not in path.read_bytes().splitlines()[0]
        for path in matrix_files
    ):
        raise RuntimeError("isolated SigProfiler produced an empty or malformed matrix")
    if any(
        path.stat().st_size == 0 or not path.read_bytes().startswith(b"%PDF") for path in plot_files
    ):
        raise RuntimeError("isolated SigProfiler produced an empty or malformed plot")
    return matrix_files, plot_files


def _run_snpeff(context: dict[str, Any], attempt_dir: Path) -> tuple[list, dict, dict, str]:
    output = attempt_dir / "patient.ann.vcf"
    details = run_snpeff(_upstream(context, "validated-vcf"), output)
    return (
        [("snpeff-annotated-vcf", output, "text/vcf", True)],
        {
            "SnpEff": os.environ["GENEPROT_SNPEFF_VERSION"],
            "SnpEff_database": details["database"],
        },
        {"database": details["database"], "java_max_heap": "4g", "no_log": True},
        f"{details['database']} (VCF declares {context.get('detected_assembly') or 'unknown'})",
    )


def _carbon_window(sequence: str, ref: str, alt: str, *, corrected: bool) -> tuple[str, str]:
    if corrected and sequence[30] != ref:
        raise ValueError("Carbon reference allele does not match GRCh38 window center")
    return "<dna>" + sequence, "<dna>" + sequence[:30] + alt + sequence[31:]


_CARBON_BATCH_SIZE = 32


def _research_carbon_variants(path: Path) -> Iterator[tuple[str, int, str, str]]:
    """Read the validated site's sequence fields with or without sample columns."""
    with path.open(encoding="utf-8") as source:
        for line in source:
            if line.startswith("#"):
                continue
            chrom, position, _id, ref, alt, _rest = line.rstrip("\n").split("\t", 5)
            yield chrom, int(position) - 1, ref, alt


def _run_carbon(context: dict[str, Any], attempt_dir: Path) -> tuple[list, dict, dict, str]:
    tokenizer_revision = cached_base_tokenizer_revision()
    # The upstream tokenizer itself loads Qwen without passing local_files_only.
    os.environ["HF_HUB_OFFLINE"] = "1"

    import numpy as np  # type: ignore[import-not-found]
    import torch  # type: ignore[import-not-found]
    from transformers import (  # type: ignore[import-not-found]
        AutoModelForCausalLM,
        AutoTokenizer,
    )

    model_path = os.environ["GENEPROT_CARBON_MODEL_PATH"]
    corrected = context.get("scientific_profile") == RESEARCH_PROFILE
    variants_path = _upstream(context, "validated-vcf")
    fasta_path = Path(os.environ["GENEPROT_REFERENCE_FASTA"])
    indexed_reference = IndexedFasta(fasta_path) if corrected else None
    if corrected:
        sites = _research_carbon_variants(variants_path)
        legacy_reference = None
    else:
        import bionumpy as bnp  # type: ignore[import-not-found]

        legacy_reference = bnp.open_indexed(str(fasta_path))
        variants = bnp.open(str(variants_path), buffer_type=bnp.io.VCFBuffer).read()
        sites = (
            (
                str(variant.chromosome),
                int(variant.position),
                str(variant.ref_seq).strip().upper(),
                str(variant.alt_seq).strip().upper(),
            )
            for variant in variants
        )
    eligible: list[dict[str, Any]] = []
    reference_sequences: list[str] = []
    alternate_sequences: list[str] = []
    flank = 30
    for chromosome, zero_based_position, ref, alt in sites:
        if len(ref) != 1 or len(alt) != 1:
            continue
        position = zero_based_position if corrected else zero_based_position - 1
        start, end = max(0, position - flank), position + 1 + flank
        if indexed_reference is not None:
            contig_length = indexed_reference.contig_length(chromosome)
            if position < flank or end > contig_length:
                continue
            sequence = indexed_reference.sequence(chromosome, start + 1, end - start)
        else:
            contig = legacy_reference[chromosome.removeprefix("chr")]
            sequence = contig[start:end].to_string().upper()
            if len(sequence) != 2 * flank + 1:
                continue
        ref_window, alt_window = _carbon_window(sequence, ref, alt, corrected=corrected)
        reference_sequences.append(ref_window)
        alternate_sequences.append(alt_window)
        eligible.append(
            {
                "chrom": chromosome,
                "position": zero_based_position,
                "ref": ref,
                "alt": alt,
            }
        )
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device == "cuda" else torch.float32
    tokenizer = AutoTokenizer.from_pretrained(
        model_path, trust_remote_code=True, local_files_only=True
    )
    model = AutoModelForCausalLM.from_pretrained(
        model_path, trust_remote_code=True, local_files_only=True, torch_dtype=dtype
    ).to(device)
    model.eval()

    def embed(sequences: list[str]):
        tokens = tokenizer(
            sequences,
            return_tensors="pt",
            padding=True,
            add_special_tokens=False,
        ).to(device)
        with torch.inference_mode():
            output = model(**tokens, output_hidden_states=True)
        return output.hidden_states[-1][:, 1:, :].mean(dim=1)

    if corrected:
        delta_array = np.empty((len(eligible), 1024), dtype=np.float32)
        for start in range(0, len(eligible), _CARBON_BATCH_SIZE):
            stop = start + _CARBON_BATCH_SIZE
            alternate = embed(alternate_sequences[start:stop])
            reference = embed(reference_sequences[start:stop])
            delta = (alternate - reference).float().cpu().numpy()
            if delta.shape != delta_array[start:stop].shape:
                raise RuntimeError(f"Carbon produced {tuple(delta.shape)}, expected N-by-1024")
            delta_array[start:stop] = delta
    elif eligible:
        delta_array = (embed(alternate_sequences) - embed(reference_sequences)).cpu().numpy()
    else:
        delta_array = np.empty((0, 1024), dtype=float)
    if delta_array.ndim != 2 or delta_array.shape[1] != 1024:
        raise RuntimeError(f"Carbon produced {tuple(delta_array.shape)}, expected N-by-1024")
    scores_path = attempt_dir / "carbon-scores.json"
    embeddings_path = attempt_dir / "carbon-delta-embeddings.npy"
    _json_file(scores_path, carbon_score_records(eligible, delta_array))
    np.save(embeddings_path, delta_array)
    return (
        [
            ("carbon-scores", scores_path, "application/json", True),
            ("carbon-delta-embeddings", embeddings_path, "application/octet-stream", True),
        ],
        {
            "Carbon-500M": "HuggingFaceBio/Carbon-500M",
            "Carbon-500M_revision": os.environ["GENEPROT_CARBON_MODEL_REVISION"],
            CARBON_BASE_TOKENIZER: tokenizer_revision,
            "torch": package_version("torch"),
            "transformers": package_version("transformers"),
            "bionumpy": package_version("bionumpy"),
            "numpy": package_version("numpy"),
        },
        {
            "k": 31,
            "flank": 30,
            "prefix": "<dna>",
            "pooling": "unmasked mean of final hidden state excluding token 0",
            "delta": "alternate minus reference",
            "distance": "L2",
            "eligible_snv_count": len(eligible),
            "embedding_shape": [len(eligible), 1024],
            "coordinate_defect_preserved": not corrected,
            "reference_contig_alias": (
                "validated_indexed_GRCh38_contig_aliases"
                if corrected
                else "strip_chr_prefix_for_Ensembl_FASTA_lookup"
            ),
            **({"inference_batch_size": _CARBON_BATCH_SIZE} if corrected else {}),
            **({"vcf_reader": "validated site columns"} if corrected else {}),
        },
        (
            "GRCh38 (REF-validated; no liftover)"
            if context.get("scientific_profile") == RESEARCH_PROFILE
            else "GRCh38 (compatibility-conflicted)"
        ),
    )


def _research_annotations(annotations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Do not promote an intergenic nearest-locus label into a selected gene."""

    return [
        {
            **row,
            "gene": None if row.get("consequence") == "intergenic_region" else row.get("gene"),
        }
        for row in annotations
    ]


def _run_join(context: dict[str, Any], attempt_dir: Path) -> tuple[list, dict, dict, str]:
    annotations = parse_snpeff_vcf(_upstream(context, "snpeff-annotated-vcf"))
    if context.get("scientific_profile") == RESEARCH_PROFILE:
        annotations = _research_annotations(annotations)
    scores = json.loads(_upstream(context, "carbon-scores").read_text(encoding="utf-8"))
    rows = join_notebook_variants(annotations, scores, sample_id=context["selected_sample"])
    bundle = attempt_dir / "result-bundle.json"
    csv_path = attempt_dir / f"{context['selected_sample']}_makeup.csv"
    _json_file(bundle, {"schema_version": "1.0", "stage_key": "join", "variants": rows})
    write_csv(csv_path, notebook_variant_rows(rows, context["selected_sample"]))
    return (
        [
            ("result-bundle", bundle, "application/json", True),
            ("notebook-variants-csv", csv_path, "text/csv", True),
        ],
        {"geneprot": "0.2.0", "pandas_semantics": "compatibility implementation"},
        {
            "join": "left",
            "duplicate_scores": "keep first",
            "percentile_rank": "average pct rounded 4 decimals",
            "missing_score": None,
            "intergenic_locus_is_gene": context.get("scientific_profile") != RESEARCH_PROFILE,
        },
        _stage_reference_build(context),
    )


def _run_enrichment(context: dict[str, Any], attempt_dir: Path) -> tuple[list, dict, dict, str]:
    variants = context["variants"]
    research = context.get("scientific_profile") == RESEARCH_PROFILE
    scored_genes = [
        row for row in variants if row.get("gene") and row.get("embedding_distance") is not None
    ]
    selected_genes, cutoff = (
        ([], None) if research and not scored_genes else select_enrichment_genes(variants)
    )
    libraries = ["GO_Biological_Process_2023", "GO_Molecular_Function_2023", "KEGG_2021_Human"]
    records = []
    if selected_genes:
        import gseapy  # type: ignore[import-not-found]

        result = gseapy.enrichr(
            gene_list=selected_genes, gene_sets=libraries, organism="human", outdir=None
        ).results
        records = result.to_dict(orient="records")
    records.sort(key=lambda row: float(row["Adjusted P-value"]))
    terms, gene_terms = [], {}
    for rank, row in enumerate(records[:15], start=1):
        adjusted = float(row["Adjusted P-value"])
        genes = [value.strip() for value in str(row.get("Genes", "")).split(";") if value.strip()]
        term_text = str(row["Term"])
        go_id = term_text.rsplit("(", 1)[-1].rstrip(")") if "(" in term_text else ""
        overlap = str(row.get("Overlap", "0/0")).split("/", 1)
        terms.append(
            {
                "display_rank": rank,
                "library": str(row.get("Gene_set", "")),
                "term": term_text,
                "go_id": go_id,
                "gene": genes[0] if genes else "",
                "genes": genes,
                "overlap_numerator": int(overlap[0]),
                "overlap_denominator": int(overlap[1]),
                "raw_p": float(row["P-value"]),
                "adjusted_p": adjusted,
                "combined_score": float(row["Combined Score"]),
                "is_significant": adjusted < 0.05,
            }
        )
    for row in records:
        if float(row["Adjusted P-value"]) >= 0.05:
            continue
        term_text = str(row["Term"])
        genes = [value.strip() for value in str(row.get("Genes", "")).split(";") if value.strip()]
        for gene in genes:
            values = gene_terms.setdefault(gene, [])
            if term_text not in values and len(values) < 3:
                values.append(term_text)
    linked = list(gene_terms)
    bundle = attempt_dir / "result-bundle.json"
    csv_path = attempt_dir / f"{context['selected_sample']}_with_GO.csv"
    _json_file(
        bundle,
        {
            "schema_version": "1.0",
            "stage_key": "enrichment",
            "terms": terms,
            "selected_genes": selected_genes,
            "go_linked_genes": linked,
            "gene_pathways": gene_terms,
            "cutoff": cutoff,
        },
    )
    go_rows = notebook_variant_rows(
        [row for row in variants if row.get("gene") in linked],
        context["selected_sample"],
    )
    for row in go_rows:
        row["enriched_go_terms"] = "; ".join(gene_terms.get(row["gene"], []))
    write_csv(
        csv_path,
        go_rows,
        empty_fields=[*NOTEBOOK_CSV_FIELDS, "enriched_go_terms"] if research else None,
    )
    return (
        [
            ("result-bundle", bundle, "application/json", True),
            ("notebook-go-csv", csv_path, "text/csv", True),
        ],
        {
            "gseapy": package_version("gseapy") if selected_genes else "not used",
            "Enrichr": "live service" if selected_genes else "not queried (no selected genes)",
        },
        {
            "quantile": 0.70,
            "quantile_interpolation": "linear",
            "inclusive_cutoff": True,
            "libraries": libraries,
            "organism": "human",
            "adjusted_p_threshold": 0.05,
            "display_limit": 15,
            "service_queried": bool(selected_genes),
        },
        _stage_reference_build(context),
    )


def _run_interactions(context: dict[str, Any], attempt_dir: Path) -> tuple[list, dict, dict, str]:
    import httpx

    genes = sorted({row["gene"] for row in context["variants"] if row.get("go_linked")})
    endpoint = os.environ.get("GENEPROT_DGIDB_BASE_URL", "https://dgidb.org/api/graphql")
    query = (
        "query GenesInteractions($names: [String!]!) { genes(names: $names) { "
        "nodes { name interactions { drug { name approved } interactionScore "
        "interactionTypes { type } sources { sourceDbName } } } } }"
    )
    records = []
    seen_records: set[tuple[Any, ...]] = set()
    for offset in range(0, len(genes), 50):
        response = httpx.post(
            endpoint,
            json={"query": query, "variables": {"names": genes[offset : offset + 50]}},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("errors"):
            raise RuntimeError(f"DGIdb GraphQL error: {payload['errors']}")
        for gene_node in payload["data"]["genes"]["nodes"]:
            for interaction in gene_node.get("interactions", []):
                drug = interaction.get("drug") or {}
                if not drug.get("name"):
                    continue
                types = sorted({item["type"] for item in interaction.get("interactionTypes", [])})
                sources = sorted({item["sourceDbName"] for item in interaction.get("sources", [])})
                record = {
                    "gene": gene_node["name"],
                    "drug_name": str(drug["name"]).upper(),
                    "interaction_score": interaction.get("interactionScore"),
                    "interaction_type": "; ".join(types),
                    "interaction_types": types,
                    "source": "; ".join(sources),
                    "sources": sources,
                    "approved": drug.get("approved"),
                }
                identity = (
                    record["gene"],
                    record["drug_name"],
                    record["interaction_score"],
                    record["interaction_type"],
                    record["source"],
                )
                if identity not in seen_records:
                    seen_records.add(identity)
                    records.append(record)
    displayed = group_dgidb_interactions(records)
    score_by_gene: dict[str, float] = {}
    for variant in context["variants"]:
        gene, score = variant.get("gene"), variant.get("embedding_distance")
        if gene and score is not None:
            score_by_gene[gene] = max(score_by_gene.get(gene, -float("inf")), float(score))
    for item in displayed:
        item["embedding_distance"] = score_by_gene.get(item["gene"])
    matched = sorted({row["gene"] for row in records})
    bundle = attempt_dir / "result-bundle.json"
    integrated = attempt_dir / f"{context['selected_sample']}_complete_makeup_GO_drugs.csv"
    _json_file(
        bundle,
        {
            "schema_version": "1.0",
            "stage_key": "interactions",
            "records": records,
            "summary": {
                "matched_genes": matched,
                "recorded_interaction_count": len(records),
                "displayed_results": displayed,
            },
        },
    )
    pathways: dict[str, list[str]] = {}
    for term in context.get("enrichment_gene_terms", []):
        values = pathways.setdefault(term["gene"], [])
        if term["term"] not in values and len(values) < 3:
            values.append(term["term"])
    displayed_by_gene = {item["gene"]: item for item in displayed}
    integrated_rows = notebook_variant_rows(
        [row for row in context["variants"] if row.get("go_linked")],
        context["selected_sample"],
    )
    for row in integrated_rows:
        item = displayed_by_gene.get(row["gene"], {})
        row["enriched_go_terms"] = "; ".join(pathways.get(row["gene"], []))
        row["drugs"] = "; ".join(item.get("drug_names", []))
        row["interaction_types"] = item.get("aggregated_interaction_type", "")
        row["sources"] = "; ".join(item.get("sources", []))
    integrated_rows.sort(
        key=lambda row: (
            not bool(row["drugs"]),
            -float(row["delta_l2_score"]) if row["delta_l2_score"] else float("inf"),
        )
    )
    write_csv(
        integrated,
        integrated_rows,
        empty_fields=[
            *NOTEBOOK_CSV_FIELDS,
            "enriched_go_terms",
            "drugs",
            "interaction_types",
            "sources",
        ]
        if context.get("scientific_profile") == RESEARCH_PROFILE
        else None,
    )
    return (
        [
            ("result-bundle", bundle, "application/json", True),
            ("notebook-integrated-csv", integrated, "text/csv", True),
        ],
        {
            "DGIdb": "live GraphQL API" if genes else "not queried (no GO-linked genes)",
            "httpx": package_version("httpx"),
        },
        {
            "batch_size": 50,
            "timeout_seconds": 20,
            "displayed_drugs_per_gene": 5,
            "service_queried": bool(genes),
        },
        _stage_reference_build(context),
    )


def _run_report(context: dict[str, Any], attempt_dir: Path) -> tuple[list, dict, dict, str]:
    run, stages, counts = context["run"], context["stages"], context["counts"]
    stage_status = {item["stage_key"]: item["status"] for item in stages}
    unavailable = [
        item for item in stages if item["status"] != "completed" and item["stage_key"] != "report"
    ]
    status = "partial" if unavailable else "complete"
    report_json = attempt_dir / "geneprot-live-report.json"
    report_html = attempt_dir / "geneprot-live-report.html"
    mutation_evidence = [
        {key: artifact[key] for key in ("id", "logical_name", "sha256", "stage_key")}
        for artifact in context.get("upstream_artifacts", [])
        if artifact["stage_key"] == "mutation_context"
        and stage_status.get("mutation_context") == "completed"
        and not artifact["logical_name"].startswith("failure-")
        and artifact.get("metadata", {}).get("execution_status") != "failed"
    ]
    profile = context.get("scientific_profile", "notebook-v2-compat")
    if profile == RESEARCH_PROFILE:
        warnings = [
            "Research profile corrects the notebook Carbon coordinate defect; "
            "scores are not notebook-compatible.",
            "Every selected REF allele was checked against the run's GRCh38 FASTA; "
            "no liftover was performed.",
            "Mutation context uses a pinned SigProfilerMatrixGenerator development commit.",
            "Successful software execution is not clinical or predictive validation.",
            (
                "Germline mutation-context spectra are technical outputs, not somatic signatures."
                if context.get("variant_origin") == "germline_technical"
                else "Somatic origin is user-declared and not independently authenticated."
            ),
        ]
    else:
        warnings = [
            "Carbon coordinates preserve the notebook's extra zero-based subtraction defect.",
            "The notebook reference-build conflict is preserved; no liftover or correction "
            "was applied.",
        ]
    if profile == SIGPROFILER_PROFILE:
        warnings.extend(
            [
                f"Input provenance: {input_provenance(context.get('input_sha256'))}.",
                "Mutation context used pinned SigProfilerMatrixGenerator development commit "
                "edccbea6b35a97da8890139e41281ecefb411536, not notebook 1.3.6.",
                "The notebook retained no raw mutation-context matrices for exact comparison.",
            ]
        )
        if (
            input_provenance(context.get("input_sha256"))
            == "exact projection of notebook-captured VCF text"
        ):
            warnings.append(
                "Three Carbon last-decimal score differences remain unexplained; "
                "live scores are retained."
            )
    brief: dict[str, Any]
    if stage_status.get("enrichment") != "completed":
        brief = {
            "available": False,
            "reason": "GO-linked input required by notebook cell 44 is unavailable",
        }
    else:
        linked = [row for row in context.get("variants", []) if row.get("go_linked")]
        scored = sorted(
            (row for row in linked if row.get("embedding_distance") is not None),
            key=lambda row: -float(row["embedding_distance"]),
        )
        interactions_ready = stage_status.get("interactions") == "completed"
        summary = context.get("interaction_summary") or {}
        drugs_by_gene = {
            item["gene"]: item.get("drug_names", [])
            for item in summary.get("displayed_results", [])
        }
        brief = {
            "available": True,
            "patient_id": run.get("sample_id"),
            "total_filtered_variants": len(linked),
            "cumulative_latent_burden": round(
                sum(float(row["embedding_distance"]) for row in scored), 4
            ),
            # Cell 44 labels this a gene count but computes a variant-row count.
            "druggable_rows_labelled_genes": (
                sum(bool(drugs_by_gene.get(row.get("gene"))) for row in linked)
                if interactions_ready
                else None
            ),
            "top_disruptors": [
                {
                    "gene": row.get("gene"),
                    "protein_change": row.get("protein_change"),
                    "impact": row.get("impact"),
                    "delta_l2_score": float(row["embedding_distance"]),
                    "drugs": drugs_by_gene.get(row.get("gene"), []) if interactions_ready else None,
                }
                for row in scored[:3]
            ],
        }
    _json_file(
        report_json,
        {
            "schema_version": "1.0",
            "source_state": "live_run",
            "scientific_profile": profile,
            "variant_origin": context.get("variant_origin"),
            "reference_sha256": context.get("reference_sha256"),
            **(
                {"input_provenance": input_provenance(context.get("input_sha256"))}
                if profile in {SIGPROFILER_PROFILE, RESEARCH_PROFILE}
                else {}
            ),
            "report_status": status,
            "provisional": True,
            "counts": counts,
            "stages": stages,
            "compatibility_warnings": warnings,
            "missing_evidence": unavailable,
            "notebook_brief": brief,
            **(
                {"mutation_context_artifacts": mutation_evidence}
                if profile in {SIGPROFILER_PROFILE, RESEARCH_PROFILE}
                else {}
            ),
        },
    )
    warning_items = "".join(f"<li>{html.escape(value)}</li>" for value in warnings)
    missing_items = (
        "".join(
            "<li><strong>"
            f"{html.escape(item['stage_key'])}</strong>: {html.escape(item['status'])} — "
            f"{html.escape(item['message'])}</li>"
            for item in unavailable
        )
        or "<li>None</li>"
    )
    if brief["available"]:
        druggable = brief["druggable_rows_labelled_genes"]
        druggable_label = str(druggable) if druggable is not None else "Unavailable"
        top_items = "".join(
            "<li>"
            f"{html.escape(str(item['gene'] or 'Unknown'))} "
            f"({html.escape(str(item['protein_change'] or 'N/A'))}, "
            f"SnpEff: {html.escape(str(item['impact'] or 'N/A'))}) "
            f"| L2: {item['delta_l2_score']:.4f}</li>"
            for item in brief["top_disruptors"]
        )
        brief_heading = (
            "Research patient brief"
            if profile == RESEARCH_PROFILE
            else "Notebook-compatible patient brief"
        )
        brief_html = (
            f"<h2>{brief_heading}</h2>"
            f"<p>Filtered variants: {brief['total_filtered_variants']} · "
            f"Cumulative latent disruption burden: {brief['cumulative_latent_burden']:.4f} "
            f"L2 units · Druggable variant rows (not unique genes): {druggable_label}</p>"
            f"<h3>Top structural / latent disruptors</h3><ol>{top_items}</ol>"
        )
    else:
        brief_heading = (
            "Research patient brief unavailable"
            if profile == RESEARCH_PROFILE
            else "Notebook-compatible patient brief unavailable"
        )
        brief_html = f"<h2>{brief_heading}</h2><p>{html.escape(brief['reason'])}</p>"
    mutation_links = ""
    if profile in {SIGPROFILER_PROFILE, RESEARCH_PROFILE}:
        featured = [
            item
            for item in mutation_evidence
            if item["logical_name"] in {"mutation-context-archive", "mutation-context-diagnostics"}
            or "sbs384" in item["logical_name"]
            or "sbs_384" in item["logical_name"]
        ]
        links = "".join(
            f'<li><a href="/api/runs/{html.escape(context["run_id"])}/artifacts/'
            f'{html.escape(item["id"])}">{html.escape(item["logical_name"])}</a> '
            f"SHA-256 {html.escape(item['sha256'])}</li>"
            for item in featured
        )
        mutation_links = (
            f"<h2>Run-scoped mutation-context evidence</h2><p>"
            f"{len(mutation_evidence)} registered artifacts under the pinned development "
            f"commit; no raw historical notebook matrices exist for exact comparison.</p>"
            f"<ul>{links}</ul>"
        )
    profile_footer = (
        f"Profile: {profile}. Input: {input_provenance(context.get('input_sha256'))}. "
        "This report is not diagnostic or treatment guidance."
    )
    warning_heading = (
        "Scientific limitations"
        if profile == RESEARCH_PROFILE
        else "Notebook compatibility warning"
    )
    document = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="robots" content="noindex,nofollow"><title>GeneProt live report</title>'
        "<style>body{font:15px/1.55 system-ui;max-width:920px;margin:48px auto;"
        "color:#252b29}h1{color:#174b46}.warning{border:2px solid #a96420;"
        "background:#fff8ec;padding:16px}table{border-collapse:collapse;width:100%}"
        "td,th{border:1px solid #aaa;padding:10px;text-align:left}</style></head><body>"
        f"<p>Live GeneProt report · {html.escape(status)} · provisional</p>"
        f"<h1>{html.escape(run['display_name'])}</h1>"
        '<section class="warning"><strong>'
        f"{warning_heading}"
        "</strong><ul>"
        f"{warning_items}</ul></section><h2>Evidence lineage</h2><table><tr>"
        "<th>Input</th><th>Scored SNVs</th><th>Selected genes</th>"
        "<th>GO-linked</th><th>DGIdb genes</th></tr><tr>"
        f"<td>{counts['input_records']}</td><td>{counts['scored_snvs']}</td>"
        f"<td>{counts['selected_genes']}</td><td>{counts['go_linked_rows']}</td>"
        f"<td>{counts['dgidb_matched_genes']}</td></tr></table>"
        f"{brief_html}"
        f"{mutation_links}"
        f"<h2>Unavailable or incomplete evidence</h2><ul>{missing_items}</ul>"
        f"<p>{html.escape(profile_footer)}</p></body></html>"
    )
    report_html.write_text(document, encoding="utf-8")
    return (
        [
            ("notebook-compatible-report-json", report_json, "application/json", False),
            ("notebook-compatible-report-html", report_html, "text/html", False),
        ],
        {"geneprot": "0.2.0"},
        {"assemble_available_evidence": True, "partial": bool(unavailable)},
        "GRCh38 (REF-validated; no liftover)"
        if profile == RESEARCH_PROFILE
        else "GRCh38 (compatibility-conflicted)",
    )


RUNNERS = {
    "validate": _run_validate,
    "mutation_context": _run_mutation_context,
    "snpeff": _run_snpeff,
    "carbon": _run_carbon,
    "join": _run_join,
    "enrichment": _run_enrichment,
    "interactions": _run_interactions,
    "report": _run_report,
}


def run_stage(run_id: str, stage: str, attempt_dir: Path, context_path: Path) -> int:
    if stage == "validate":
        time.sleep(float(os.getenv("GENEPROT_VALIDATE_DELAY_SECONDS", "0")))
    context = json.loads(context_path.read_text(encoding="utf-8"))
    if context["run_id"] != run_id or context["stage_key"] != stage:
        raise RuntimeError("stage context does not match command")
    started_at = _now()
    outputs, versions, parameters, reference_build = RUNNERS[stage](context, attempt_dir)
    _declare(
        attempt_dir,
        context=context,
        started_at=started_at,
        outputs=outputs,
        versions=versions,
        parameters=parameters,
        reference_build=reference_build,
    )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--stage", required=True, choices=sorted(RUNNERS))
    parser.add_argument("--attempt-dir", required=True, type=Path)
    parser.add_argument("--context", required=True, type=Path)
    arguments = parser.parse_args()
    raise SystemExit(
        run_stage(arguments.run_id, arguments.stage, arguments.attempt_dir, arguments.context)
    )


if __name__ == "__main__":
    main()
