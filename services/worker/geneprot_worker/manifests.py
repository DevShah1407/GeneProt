"""Validated provenance manifests for direct scientific stage adapters."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from geneprot.scientific_profiles import (
    NOTEBOOK_PROFILE,
    PROFILE_VERSIONS,
    RESEARCH_PROFILE,
    ScientificProfile,
    VariantOrigin,
    input_provenance,
)

PIPELINE_PROFILE = "notebook-v2-compat"
PIPELINE_VERSION = "2.0.0"


class ManifestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class UpstreamArtifact(ManifestModel):
    id: str
    stage_key: str
    logical_name: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    path: str


class OutputArtifact(ManifestModel):
    logical_name: str
    filename: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)


class StageManifest(ManifestModel):
    schema_version: Literal["1.0"] = "1.0"
    pipeline_profile: ScientificProfile = PIPELINE_PROFILE
    pipeline_version: str = PIPELINE_VERSION
    input_provenance: str | None = None
    variant_origin: VariantOrigin | None = None
    reference_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    run_id: str
    stage_key: str
    input_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_artifact_hashes: list[str]
    output_artifact_hashes: list[str]
    upstream_artifacts: list[UpstreamArtifact]
    output_artifacts: list[OutputArtifact]
    reference_genome_build: str
    versions: dict[str, str]
    effective_parameters: dict[str, Any]
    selected_sample: str
    started_at: str
    completed_at: str
    execution_status: Literal["completed", "failed", "dependency_unavailable"]
    dependency_failures: list[str]
    compatibility_warnings: list[str]

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        stage_key: str,
        input_fingerprint: str,
        selected_sample: str,
        reference_genome_build: str,
        started_at: str,
        completed_at: str,
        status: Literal["completed", "failed", "dependency_unavailable"],
        upstream_artifacts: list[dict[str, Any]],
        output_files: list[tuple[str, Path]],
        versions: dict[str, str],
        parameters: dict[str, Any],
        dependency_failures: list[str] | None = None,
        pipeline_profile: ScientificProfile = NOTEBOOK_PROFILE,
        input_sha256: str | None = None,
        variant_origin: VariantOrigin | None = None,
        reference_sha256: str | None = None,
    ) -> StageManifest:
        upstream = [UpstreamArtifact.model_validate(item) for item in upstream_artifacts]
        outputs = []
        for logical_name, path in output_files:
            payload = path.read_bytes()
            outputs.append(
                OutputArtifact(
                    logical_name=logical_name,
                    filename=path.name,
                    sha256=hashlib.sha256(payload).hexdigest(),
                    size_bytes=len(payload),
                )
            )
        return cls(
            pipeline_profile=pipeline_profile,
            pipeline_version=PROFILE_VERSIONS[pipeline_profile],
            input_provenance=(
                input_provenance(input_sha256) if pipeline_profile != NOTEBOOK_PROFILE else None
            ),
            variant_origin=variant_origin if pipeline_profile == RESEARCH_PROFILE else None,
            reference_sha256=(reference_sha256 if pipeline_profile == RESEARCH_PROFILE else None),
            run_id=run_id,
            stage_key=stage_key,
            input_fingerprint=input_fingerprint,
            input_artifact_hashes=[item.sha256 for item in upstream],
            output_artifact_hashes=[item.sha256 for item in outputs],
            upstream_artifacts=upstream,
            output_artifacts=outputs,
            reference_genome_build=reference_genome_build,
            versions=versions,
            effective_parameters=parameters,
            selected_sample=selected_sample,
            started_at=started_at,
            completed_at=completed_at,
            execution_status=status,
            dependency_failures=dependency_failures or [],
            compatibility_warnings=(
                [
                    "Research GRCh38 profile corrects the notebook Carbon coordinate defect; "
                    "scores are not notebook-compatible.",
                    "Every VCF REF allele was checked against the run's GRCh38 FASTA; "
                    "no liftover was performed.",
                    "SigProfilerMatrixGenerator uses a pinned development commit.",
                    *(
                        [
                            "Germline mutation-context spectra are technical outputs, "
                            "not somatic signatures."
                        ]
                        if variant_origin == "germline_technical"
                        else [
                            "Somatic origin is user-declared and not independently authenticated."
                        ]
                    ),
                ]
                if pipeline_profile == RESEARCH_PROFILE
                else [
                    "Carbon coordinates preserve the notebook's extra zero-based "
                    "subtraction defect.",
                    "The notebook reference-build conflict is preserved: the VCF may declare "
                    "GRCh37 while GRCh38 resources are used.",
                    *(
                        [
                            f"Input provenance: {input_provenance(input_sha256)}.",
                            "SigProfilerMatrixGenerator development commit is not exact "
                            "notebook 1.3.6.",
                        ]
                        if pipeline_profile != NOTEBOOK_PROFILE
                        else []
                    ),
                ]
            ),
        )
