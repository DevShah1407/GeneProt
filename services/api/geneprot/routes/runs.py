"""Run creation, lifecycle, events, dependencies, and artifact delivery."""

from __future__ import annotations

import hashlib
import json
import os
import re
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from geneprot.repository import (
    IdempotencyConflict,
    LiveRunRequest,
    RepositoryError,
    RunRecord,
    RunRepository,
)
from geneprot.scientific_profiles import (
    PROFILE_VERSIONS,
    RESEARCH_PROFILE,
    SIGPROFILER_COMMIT,
    SIGPROFILER_PROFILE,
    ScientificProfile,
    VariantOrigin,
)
from geneprot.settings import Settings
from geneprot.supported_vcf import (
    MAX_SUPPORTED_BYTES,
    MAX_SUPPORTED_RECORDS,
    validate_supported_vcf,
)
from geneprot.vcf import validate_vcf
from geneprot_worker.stages import default_stage_registry

router = APIRouter(prefix="/api")
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def _repository(request: Request) -> RunRepository:
    return request.app.state.repository


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _camel_counts(counts: dict[str, int]) -> dict[str, int]:
    return {
        "inputRecords": counts["input_records"],
        "annotatedRecords": counts["annotated_records"],
        "scoredSnvs": counts["scored_snvs"],
        "unscoredInsertions": counts["unscored_insertions"],
        "selectedGenes": counts["selected_genes"],
        "goLinkedRows": counts["go_linked_rows"],
        "dgidbMatchedGenes": counts["dgidb_matched_genes"],
        "dgidbInteractionRecords": counts["dgidb_interaction_records"],
    }


def run_payload(repository: RunRepository, run: RunRecord) -> dict[str, Any]:
    stages = repository.list_stages(run.id)
    artifacts = repository.list_artifacts(run.id)
    return {
        "id": run.id,
        "sourceState": run.source_state,
        "status": run.status,
        "sampleId": run.sample_id,
        "displayName": run.display_name,
        "declaredAssembly": run.declared_assembly,
        "detectedAssembly": run.detected_assembly,
        "scientificProfile": run.scientific_profile,
        "variantOrigin": run.variant_origin,
        "referenceSha256": run.reference_sha256,
        "provisional": True,
        "cancelRequestedAt": run.cancel_requested_at,
        "createdAt": run.created_at,
        "updatedAt": run.updated_at,
        "completedAt": run.completed_at,
        "knownIssues": run.known_issues,
        "counts": _camel_counts(repository.get_run_counts(run.id)),
        "stages": [
            {
                "key": stage.stage_key,
                "status": stage.status,
                "attemptCount": stage.attempt_count,
                "message": stage.message,
                "failureCode": stage.failure_code,
                "startedAt": stage.started_at,
                "completedAt": stage.completed_at,
            }
            for stage in stages
        ],
        "artifacts": [
            {
                "id": artifact.id,
                "stageKey": artifact.stage_key,
                "logicalName": artifact.logical_name,
                "mimeType": artifact.mime_type,
                "sizeBytes": artifact.size_bytes,
                "sha256": artifact.sha256,
                "sourceState": artifact.source_state,
                "downloadUrl": f"/api/runs/{run.id}/artifacts/{artifact.id}",
            }
            for artifact in artifacts
        ],
    }


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "geneprot-api"}


@router.get("/dependencies")
def dependency_inventory(
    request: Request, scientific_profile: ScientificProfile | None = None
) -> dict[str, Any]:
    selected_profile = scientific_profile or _settings(request).scientific_profile
    registry = default_stage_registry(selected_profile)
    stages: dict[str, Any] = {}
    for key in (
        "validate",
        "mutation_context",
        "snpeff",
        "carbon",
        "join",
        "enrichment",
        "interactions",
        "report",
    ):
        report = registry.get(key).dependency_check()
        stages[key] = {
            "available": report.is_available,
            "missing": list(report.missing_dependencies),
        }
    return {
        "scientificProfile": selected_profile,
        "stages": stages,
        "archivedFallbackEnabled": False,
    }


@router.post("/runs")
async def create_run(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File(description="VCF")],
    sample_id: Annotated[str | None, Form()] = None,
    declared_assembly: Annotated[str, Form()] = "GRCh38",
    scientific_profile: Annotated[ScientificProfile | None, Form()] = None,
    variant_origin: Annotated[VariantOrigin | None, Form()] = None,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")] = "",
) -> dict[str, Any]:
    if not _IDEMPOTENCY_KEY.fullmatch(idempotency_key):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_idempotency_key",
                "message": "A safe idempotency key is required",
            },
        )
    settings = _settings(request)
    selected_profile = scientific_profile or settings.scientific_profile
    research = selected_profile == RESEARCH_PROFILE
    if research and variant_origin not in {"somatic_unverified", "germline_technical"}:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "origin_required",
                "message": "Choose somatic or germline technical use",
            },
        )
    if research and declared_assembly != "GRCh38":
        raise HTTPException(
            status_code=422,
            detail={"code": "unsupported_build", "message": "Research analysis requires GRCh38"},
        )
    if research and not (file.filename or "").lower().endswith((".vcf", ".vcf.gz", ".vcf.bgz")):
        raise HTTPException(
            status_code=422,
            detail={"code": "unsupported_file_type", "message": "Upload .vcf, .vcf.gz or .vcf.bgz"},
        )
    upload_limit = (
        min(settings.max_upload_bytes, MAX_SUPPORTED_BYTES)
        if research
        else settings.max_upload_bytes
    )
    content = await file.read(upload_limit + 1)
    if len(content) > upload_limit:
        raise HTTPException(
            status_code=413,
            detail={"code": "file_too_large", "message": f"VCF exceeds {upload_limit} bytes"},
        )
    reference_sha256 = None
    if research:
        checked = await run_in_threadpool(
            validate_supported_vcf,
            content,
            selected_sample=sample_id,
            fasta_path=Path(os.getenv("GENEPROT_REFERENCE_FASTA", "")),
            max_records=min(settings.max_vcf_records, MAX_SUPPORTED_RECORDS),
            max_bytes=upload_limit,
        )
        if not checked.accepted:
            raise HTTPException(
                status_code=503 if checked.code == "reference_unavailable" else 422,
                detail={
                    "code": checked.code,
                    "message": checked.message,
                    "lineNumber": checked.line_number,
                    "sampleIds": checked.sample_ids,
                },
            )
        selected_sample = checked.selected_sample or ""
        detected_assembly = "GRCh38"
        reference_sha256 = checked.reference_sha256
    else:
        validation = validate_vcf(
            BytesIO(content),
            configured_assembly=declared_assembly,
            max_records=settings.max_vcf_records,
            max_bytes=settings.max_upload_bytes,
        )
        if not validation.accepted:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": validation.code,
                    "message": validation.message,
                    "detectedAssembly": validation.detected_assembly,
                    "rejectedRecords": [
                        item.model_dump(mode="json") for item in validation.rejected_records
                    ],
                },
            )
        if len(validation.sample_ids) != 1:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "single_sample_required",
                    "message": "Live notebook-compatible analysis requires exactly one VCF sample",
                },
            )
        selected_sample = sample_id or validation.sample_ids[0]
        if selected_sample != validation.sample_ids[0]:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "sample_not_in_vcf",
                    "message": "Selected sample identifier is not present in the VCF header",
                },
            )
        detected_assembly = validation.detected_assembly
    repository = _repository(request)
    existed = repository.find_run_by_idempotency_key(idempotency_key) is not None
    input_sha256 = hashlib.sha256(content).hexdigest()
    config_sha256 = hashlib.sha256(
        json.dumps(
            {
                "declared_assembly": declared_assembly,
                "selected_sample": selected_sample,
                "variant_origin": variant_origin if research else "unspecified",
                "reference_sha256": reference_sha256,
                "scientific_profile": selected_profile,
                "pipeline_version": PROFILE_VERSIONS[selected_profile],
                "sigprofiler_reference_version": (
                    SIGPROFILER_COMMIT
                    if selected_profile in {SIGPROFILER_PROFILE, RESEARCH_PROFILE}
                    else os.getenv("GENEPROT_SIGPROFILER_REFERENCE_VERSION")
                ),
                "snpeff_database": os.getenv("GENEPROT_SNPEFF_DATABASE"),
                "snpeff_version": os.getenv("GENEPROT_SNPEFF_VERSION"),
                "carbon_model_revision": os.getenv("GENEPROT_CARBON_MODEL_REVISION"),
                "enrichr_enabled": os.getenv("GENEPROT_ENABLE_LIVE_ENRICHR") == "1",
                "dgidb_enabled": os.getenv("GENEPROT_ENABLE_LIVE_DGIDB") == "1",
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    try:
        run = repository.create_or_get_run(
            LiveRunRequest(
                sample_id=selected_sample,
                display_name=(
                    f"Research VCF · {selected_sample}"
                    if research
                    else f"Prepared VCF · {selected_sample}"
                ),
                input_sha256=input_sha256,
                config_sha256=config_sha256,
                declared_assembly=declared_assembly,
                scientific_profile=selected_profile,
                variant_origin=variant_origin or "unspecified",
                reference_sha256=reference_sha256,
            ),
            idempotency_key,
            defer_enqueue=True,
        )
    except IdempotencyConflict as error:
        raise HTTPException(
            status_code=409,
            detail={"code": "idempotency_conflict", "message": str(error)},
        ) from error
    upload_dir = settings.upload_root / run.id
    upload_dir.mkdir(parents=True, exist_ok=True)
    upload_path = upload_dir / "input.vcf"
    if not upload_path.exists():
        temporary = upload_dir / f"input.{uuid4().hex}.tmp"
        temporary.write_bytes(content)
        os.replace(temporary, upload_path)
    if hashlib.sha256(upload_path.read_bytes()).hexdigest() != input_sha256:
        raise HTTPException(
            status_code=409,
            detail={"code": "upload_conflict", "message": "Stored VCF differs from this upload"},
        )
    repository.set_detected_assembly(run.id, detected_assembly)
    repository.publish_uploaded_run(run.id)
    response.status_code = 200 if existed else 201
    return run_payload(repository, repository.get_run(run.id))


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    try:
        run = _repository(request).get_run(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"}) from error
    return run_payload(_repository(request), run)


@router.post("/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: str, request: Request) -> dict[str, Any]:
    repository = _repository(request)
    try:
        repository.request_cancel(run_id)
        run = repository.get_run(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"}) from error
    except RepositoryError as error:
        raise HTTPException(
            status_code=409, detail={"code": "cancel_not_allowed", "message": str(error)}
        ) from error
    active = repository.get_active_attempt(run_id)
    state = "stopping_process" if active is not None else "cancelled_without_active_process"
    return {"id": run_id, "state": state, "status": run.status}


@router.post("/runs/{run_id}/retry", status_code=202)
def retry_run(run_id: str, request: Request) -> dict[str, Any]:
    repository = _repository(request)
    try:
        run = repository.retry_run(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"}) from error
    except RepositoryError as error:
        raise HTTPException(
            status_code=409, detail={"code": "retry_not_allowed", "message": str(error)}
        ) from error
    return run_payload(repository, run)


@router.get("/runs/{run_id}/events")
def get_events(run_id: str, request: Request) -> dict[str, Any]:
    repository = _repository(request)
    try:
        repository.get_run(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"}) from error
    items = []
    for event in repository.list_events(run_id):
        items.append(
            {
                "sequence": event["sequence"],
                "stageKey": event["stage_key"],
                "severity": event["severity"],
                "code": event["code"],
                "message": event["message"],
                "details": json.loads(event["details_json"]),
                "createdAt": event["created_at"],
            }
        )
    return {"items": items}


@router.get("/runs/{run_id}/artifacts/{artifact_id}")
def download_artifact(run_id: str, artifact_id: str, request: Request) -> FileResponse:
    repository = _repository(request)
    try:
        artifact = repository.get_artifact(run_id, artifact_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "artifact_not_found"}) from error
    root = _settings(request).artifact_root.resolve()
    path = (root / artifact.relative_path).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail={"code": "artifact_unavailable"})
    return FileResponse(
        path,
        media_type=artifact.mime_type,
        filename=Path(artifact.relative_path).name,
    )
