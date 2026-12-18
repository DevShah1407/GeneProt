"""Paginated scientific result views with explicit zero/null semantics."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request

from geneprot.repository import RunRepository

router = APIRouter(prefix="/api")


def _repository(request: Request) -> RunRepository:
    return request.app.state.repository


def _require_completed_stage(repository: RunRepository, run_id: str, stage_key: str):
    try:
        run = repository.get_run(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"}) from error
    if run.source_state == "live_run":
        stage = repository.get_stage(run_id, stage_key)
        if stage.status != "completed":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "results_unavailable",
                    "stage": stage_key,
                    "status": stage.status,
                },
            )
    return run


def _variant_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "variantId": row["variant_id"],
        "sourceOrdinal": row["source_ordinal"],
        "chrom": row["chrom"],
        "position": row["position"],
        "ref": row["vcf_ref"],
        "alt": row["vcf_alt"],
        "sourceRef": row["source_ref"],
        "sourceAlt": row["source_alt"],
        "gene": row["gene"],
        "consequence": row["consequence"],
        "impact": row["impact"],
        "codingChange": row["coding_change"],
        "proteinChange": row["protein_change"],
        "variantType": row["variant_type"],
        "embeddingDistance": row["embedding_distance"],
        "withinSamplePercentile": row["within_sample_percentile"],
        "scoreRank": row["score_rank"],
        "annotated": bool(row["annotated"]),
        "scored": bool(row["scored"]),
        "geneSelected": bool(row["gene_selected"]),
        "goLinked": bool(row["go_linked"]),
        "dgidbMatched": bool(row["dgidb_matched"]),
        "legacySubset": bool(row["legacy_subset"]),
        "unscoredReason": row["unscored_reason"],
    }


@router.get("/runs/{run_id}/variants")
def get_variants(
    run_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None, max_length=120),
    impact: Literal["HIGH", "MODERATE", "LOW", "MODIFIER"] | None = None,
    stage: Literal["annotated", "scored", "selected", "go_linked", "dgidb_matched"] | None = None,
    subset: Literal["complete", "legacy"] = "complete",
    sort: Literal["score_desc", "score_asc", "source", "gene", "position"] = "score_desc",
) -> dict[str, Any]:
    repository = _repository(request)
    _require_completed_stage(repository, run_id, "join")
    rows, total = repository.list_variants(
        run_id,
        page=page,
        page_size=page_size,
        query=q,
        impact=impact,
        stage=stage,
        subset=subset,
        sort=sort,
    )
    return {
        "items": [_variant_payload(row) for row in rows],
        "page": page,
        "pageSize": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
        "subset": subset,
    }


@router.get("/runs/{run_id}/enrichment")
def get_enrichment(run_id: str, request: Request) -> dict[str, Any]:
    repository = _repository(request)
    run = _require_completed_stage(repository, run_id, "enrichment")
    items = []
    for row in repository.list_enrichment_terms(run_id):
        items.append(
            {
                "displayRank": row["display_rank"],
                "library": row["library"],
                "term": row["term"],
                "goId": row["go_id"],
                "gene": row["gene"],
                "overlap": f"{row['overlap_numerator']}/{row['overlap_denominator']}",
                "rawP": row["raw_p"],
                "adjustedP": row["adjusted_p"],
                "combinedScore": row["combined_score"],
                "isSignificant": bool(row["is_significant"]),
            }
        )
    return {"sourceState": run.source_state, "provisional": True, "items": items}


@router.get("/runs/{run_id}/interactions")
def get_interactions(run_id: str, request: Request) -> dict[str, Any]:
    repository = _repository(request)
    try:
        run = _require_completed_stage(repository, run_id, "interactions")
        summary = repository.get_interaction_summary(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "results_not_found"}) from error
    displayed = [
        {
            "gene": item["gene"],
            "embeddingDistance": item["embedding_distance"],
            "drugNames": item["drug_names"],
            "aggregatedInteractionType": item["aggregated_interaction_type"],
        }
        for item in summary["displayed_results"]
    ]
    return {
        "sourceState": run.source_state,
        "provisional": True,
        "matchedGenes": summary["matched_genes"],
        "recordedInteractionCount": summary["recorded_interaction_count"],
        "displayedResults": displayed,
        "rawRecordsAvailable": summary["raw_records_available"],
        "rawRecordsUnavailableReason": summary["raw_records_unavailable_reason"],
    }
