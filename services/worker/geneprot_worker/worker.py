"""Lease-driven worker that isolates stages and registers canonical artifacts."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import shutil
import sys
import time
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from geneprot.repository import (
    ArtifactRegistration,
    ClaimRecord,
    LeaseConflict,
    RunRecord,
    RunRepository,
)
from geneprot.scientific_profiles import (
    PROFILE_VERSIONS,
    RESEARCH_PROFILE,
    SIGPROFILER_COMMIT,
    SIGPROFILER_PACKAGE_VERSION,
    SIGPROFILER_PROFILE,
)
from geneprot.settings import load_local_env
from geneprot_worker.manifests import StageManifest
from geneprot_worker.processes import (
    ManagedProcess,
    ProcessController,
    ProcessIdentity,
)
from geneprot_worker.stages import (
    DependencyReport,
    StageContext,
    StageRegistry,
    default_stage_registry,
)


def _external_service_unneeded(
    profile: str, stage_key: str, variants: list[dict[str, object]]
) -> bool:
    if profile != RESEARCH_PROFILE:
        return False
    if stage_key == "enrichment":
        return not any(
            row.get("gene") and row.get("embedding_distance") is not None for row in variants
        )
    if stage_key == "interactions":
        return not any(row.get("gene") and row.get("go_linked") for row in variants)
    return False


def _manifest_identity_matches_run(manifest: StageManifest, run: RunRecord) -> bool:
    if manifest.pipeline_profile != run.scientific_profile:
        return False
    if run.scientific_profile != RESEARCH_PROFILE:
        return True
    return (
        manifest.pipeline_version == PROFILE_VERSIONS[RESEARCH_PROFILE]
        and manifest.variant_origin == run.variant_origin
        and manifest.reference_sha256 == run.reference_sha256
    )


@dataclass(frozen=True)
class WorkerSettings:
    worker_id: str
    artifact_root: Path
    upload_root: Path | None = None
    lease_seconds: int = 30
    poll_seconds: float = 0.25
    term_grace_seconds: float = 5


class ClaimResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal[
        "idle",
        "completed",
        "reused",
        "cancelled",
        "failed",
        "dependency_unavailable",
    ]
    run_id: str | None = None
    stage_key: str | None = None
    attempt_id: str | None = None
    missing_dependencies: tuple[str, ...] = ()
    message: str = ""


class Worker:
    def __init__(
        self,
        repository: RunRepository,
        settings: WorkerSettings,
        *,
        registry: StageRegistry | None = None,
        process_controller: ProcessController | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.registry = registry or default_stage_registry()
        self._profiled_default_registry = registry is None
        self.process_controller = process_controller or ProcessController(
            term_grace_seconds=settings.term_grace_seconds,
            poll_seconds=min(settings.poll_seconds, 0.05),
        )
        self.artifact_root = settings.artifact_root.resolve()
        self.artifact_root.mkdir(parents=True, exist_ok=True)

    def run_once(self) -> ClaimResult:
        recoverable_attempt_ids: set[str] = set()
        for attempt in self.repository.list_expired_active_attempts():
            terminated = False
            recorded_identity = None
            if (
                attempt.process_pid is not None
                and attempt.process_group_id is not None
                and attempt.process_start_identity is not None
            ):
                recorded_identity = ProcessIdentity(
                    process_pid=attempt.process_pid,
                    process_group_id=attempt.process_group_id,
                    process_start_identity=attempt.process_start_identity,
                )
                terminated = self.process_controller.terminate_group(recorded_identity)
            process_is_absent = (
                recorded_identity is None
                or not self.process_controller.identity_matches(recorded_identity)
            )
            if self.repository.is_cancel_requested(attempt.run_id) and (
                terminated or process_is_absent
            ):
                self.repository.mark_attempt_cancelled(
                    attempt.id, attempt.lease_token, exit_code=None
                )
            if terminated or process_is_absent:
                recoverable_attempt_ids.add(attempt.id)
        self.repository.recover_expired_attempts(recoverable_attempt_ids=recoverable_attempt_ids)
        claim = self.repository.claim_next_stage(
            self.settings.worker_id, lease_seconds=self.settings.lease_seconds
        )
        if claim is None:
            return ClaimResult(status="idle", message="No eligible stage")
        run_profile = self.repository.get_run(claim.run_id).scientific_profile
        definition = (
            default_stage_registry(run_profile).get(claim.stage_key)
            if self._profiled_default_registry
            else self.registry.get(claim.stage_key)
        )
        if claim.stage_key in {"enrichment", "interactions"} and run_profile == RESEARCH_PROFILE:
            variants, _ = self.repository.list_variants(
                claim.run_id, page=1, page_size=100_000, subset="complete"
            )
            skip_external = _external_service_unneeded(run_profile, claim.stage_key, variants)
        else:
            skip_external = False
        dependencies = (
            DependencyReport.available() if skip_external else definition.dependency_check()
        )
        if not dependencies.is_available:
            registrations = self._dependency_failure_artifact(
                claim, dependencies.missing_dependencies
            )
            self.repository.mark_dependency_unavailable(
                claim.attempt_id,
                claim.lease_token,
                missing_dependencies=dependencies.missing_dependencies,
                artifacts=registrations,
            )
            return ClaimResult(
                status="dependency_unavailable",
                run_id=claim.run_id,
                stage_key=claim.stage_key,
                attempt_id=claim.attempt_id,
                missing_dependencies=dependencies.missing_dependencies,
                message="Required scientific dependencies are unavailable",
            )

        canonical = self._canonical_dir(claim)
        reusable = self._verified_canonical_artifacts(
            canonical, claim, required_artifacts=definition.required_artifacts
        )
        if reusable is not None:
            self.repository.complete_stage(
                claim.attempt_id,
                claim.lease_token,
                reusable,
                result_bundle=self._result_bundle(canonical, reusable),
            )
            return ClaimResult(
                status="reused",
                run_id=claim.run_id,
                stage_key=claim.stage_key,
                attempt_id=claim.attempt_id,
                message="Verified canonical artifacts reused",
            )

        attempt_dir = self.artifact_root / ".attempts" / claim.attempt_id
        attempt_dir.mkdir(parents=True, exist_ok=False)
        context_path = attempt_dir / ".stage-context.json"
        context_path.write_text(
            json.dumps(self._stage_context_payload(claim), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        context = StageContext(
            run_id=claim.run_id,
            stage_key=claim.stage_key,
            attempt_dir=attempt_dir,
            context_path=context_path,
        )
        managed: ManagedProcess | None = None
        try:
            managed = self.process_controller.spawn(
                definition.command(context),
                env=self._subprocess_environment(),
                gated=True,
                log_dir=attempt_dir,
            )
            identity = managed.identity
            self.repository.record_attempt_process(
                claim.attempt_id,
                claim.lease_token,
                process_pid=identity.process_pid,
                process_group_id=identity.process_group_id,
                process_start_identity=identity.process_start_identity,
            )
            managed.release()
            exit_code = self._wait_for_process(claim, managed)
            if self.repository.is_cancel_requested(claim.run_id):
                self.repository.mark_attempt_cancelled(
                    claim.attempt_id, claim.lease_token, exit_code=exit_code
                )
                shutil.rmtree(attempt_dir, ignore_errors=True)
                return ClaimResult(
                    status="cancelled",
                    run_id=claim.run_id,
                    stage_key=claim.stage_key,
                    attempt_id=claim.attempt_id,
                    message="Underlying process exited after cancellation",
                )
            if exit_code != 0:
                failure_artifacts = self._failure_artifacts(
                    claim,
                    attempt_dir,
                    failure_code="stage_process_failed",
                    message=f"Stage process exited with code {exit_code}",
                    exit_code=exit_code,
                )
                self.repository.mark_attempt_failed(
                    claim.attempt_id,
                    claim.lease_token,
                    failure_code="stage_process_failed",
                    message=f"Stage process exited with code {exit_code}",
                    exit_code=exit_code,
                    artifacts=failure_artifacts,
                )
                shutil.rmtree(attempt_dir, ignore_errors=True)
                return ClaimResult(
                    status="failed",
                    run_id=claim.run_id,
                    stage_key=claim.stage_key,
                    attempt_id=claim.attempt_id,
                    message=f"Stage process exited with code {exit_code}",
                )
            registrations = self._promote_attempt(
                attempt_dir, canonical, claim, required_artifacts=definition.required_artifacts
            )
            self.repository.complete_stage(
                claim.attempt_id,
                claim.lease_token,
                registrations,
                result_bundle=self._result_bundle(canonical, registrations),
            )
            return ClaimResult(
                status="completed",
                run_id=claim.run_id,
                stage_key=claim.stage_key,
                attempt_id=claim.attempt_id,
                message="Stage completed with canonical artifacts",
            )
        except Exception as error:
            if managed is not None and managed.popen.poll() is None:
                self.process_controller.terminate_managed(managed)
            if self.repository.is_cancel_requested(claim.run_id):
                with suppress(LeaseConflict):
                    self.repository.mark_attempt_cancelled(
                        claim.attempt_id, claim.lease_token, exit_code=None
                    )
                shutil.rmtree(attempt_dir, ignore_errors=True)
                return ClaimResult(
                    status="cancelled",
                    run_id=claim.run_id,
                    stage_key=claim.stage_key,
                    attempt_id=claim.attempt_id,
                    message="Process stopped after cancellation",
                )
            failure_artifacts = []
            with suppress(Exception):
                failure_artifacts = self._failure_artifacts(
                    claim,
                    attempt_dir,
                    failure_code="worker_error",
                    message=str(error),
                    exit_code=None,
                )
            shutil.rmtree(attempt_dir, ignore_errors=True)
            with suppress(LeaseConflict):
                self.repository.mark_attempt_failed(
                    claim.attempt_id,
                    claim.lease_token,
                    failure_code="worker_error",
                    message=str(error),
                    artifacts=failure_artifacts,
                )
            return ClaimResult(
                status="failed",
                run_id=claim.run_id,
                stage_key=claim.stage_key,
                attempt_id=claim.attempt_id,
                message=str(error),
            )

    def _failure_artifacts(
        self,
        claim: ClaimRecord,
        attempt_dir: Path,
        *,
        failure_code: str,
        message: str,
        exit_code: int | None,
    ) -> list[ArtifactRegistration]:
        """Retain bounded process diagnostics without publishing partial science."""

        failure_dir = self.artifact_root / ".attempts" / f"{claim.attempt_id}-failure"
        failure_dir.mkdir(parents=True, exist_ok=False)
        excerpts: list[str] = []
        for stream in ("stdout", "stderr"):
            source = attempt_dir / f"stage.{stream}.log"
            if source.is_file():
                with source.open("rb") as handle:
                    handle.seek(max(0, source.stat().st_size - 32_768))
                    excerpts.append(f"[{stream}]\n" + handle.read().decode("utf-8", "replace"))
        diagnostics = attempt_dir / "mutation-context-diagnostics.txt"
        if claim.stage_key == "mutation_context" and diagnostics.is_file():
            with diagnostics.open("rb") as handle:
                handle.seek(max(0, diagnostics.stat().st_size - 32_768))
                excerpts.append(
                    "[isolated SigProfiler diagnostics, last 32768 bytes]\n"
                    + handle.read().decode("utf-8", "replace")
                )
        log_path = failure_dir / "failure.log"
        log_path.write_text(
            f"{failure_code}: {message}\nexit_code={exit_code}\n" + "\n".join(excerpts),
            encoding="utf-8",
        )
        context = self._stage_context_payload(claim)
        upstream = [
            {
                key: value
                for key, value in artifact.items()
                if key not in {"absolute_path", "metadata"}
            }
            for artifact in context["upstream_artifacts"]
        ]
        now = datetime.now(UTC).isoformat(timespec="microseconds")
        manifest = StageManifest.create(
            run_id=claim.run_id,
            stage_key=claim.stage_key,
            input_fingerprint=claim.stage_fingerprint,
            selected_sample=str(context["selected_sample"]),
            reference_genome_build=str(
                context.get("detected_assembly") or context.get("declared_assembly") or "unknown"
            ),
            started_at=self.repository.get_attempt(claim.attempt_id).started_at,
            completed_at=now,
            status="failed",
            upstream_artifacts=upstream,
            output_files=[(f"failure-log-attempt-{claim.attempt_number}", log_path)],
            versions=self._declared_versions(claim.stage_key, str(context["scientific_profile"])),
            parameters={"adapter": claim.stage_key, "failure_code": failure_code},
            pipeline_profile=context["scientific_profile"],
            input_sha256=context.get("input_sha256"),
            variant_origin=context.get("variant_origin"),
            reference_sha256=context.get("reference_sha256"),
        )
        manifest_path = failure_dir / "stage-manifest.json"
        manifest_path.write_text(
            manifest.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8"
        )
        declarations = [
            (f"failure-log-attempt-{claim.attempt_number}", log_path, "text/plain"),
            (f"failure-manifest-attempt-{claim.attempt_number}", manifest_path, "application/json"),
        ]
        (failure_dir / "artifacts.json").write_text(
            json.dumps(
                {
                    "artifacts": [
                        {
                            "logical_name": name,
                            "filename": path.name,
                            "mime_type": mime,
                            "schema_version": "1.0",
                            "metadata": {
                                "scientific_output": False,
                                "provenance": True,
                                "execution_status": "failed",
                            },
                        }
                        for name, path, mime in declarations
                    ]
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        canonical = self._canonical_dir(claim).with_name(
            f"{claim.stage_fingerprint}.failed-attempt-{claim.attempt_number}"
        )
        return self._promote_attempt(failure_dir, canonical, claim)

    def _wait_for_process(self, claim: ClaimRecord, managed: ManagedProcess) -> int:
        heartbeat_interval = max(0.1, self.settings.lease_seconds / 3)
        last_heartbeat = time.monotonic()
        while managed.popen.poll() is None:
            if self.repository.is_cancel_requested(claim.run_id):
                return self.process_controller.terminate_managed(managed)
            if time.monotonic() - last_heartbeat >= heartbeat_interval:
                if not self.repository.heartbeat_attempt(
                    claim.attempt_id,
                    claim.lease_token,
                    lease_seconds=self.settings.lease_seconds,
                ):
                    return self.process_controller.terminate_managed(managed)
                last_heartbeat = time.monotonic()
            time.sleep(self.settings.poll_seconds)
        return managed.popen.wait()

    def _canonical_dir(self, claim: ClaimRecord) -> Path:
        return self.artifact_root / claim.run_id / claim.stage_key / claim.stage_fingerprint

    def _promote_attempt(
        self,
        attempt_dir: Path,
        canonical: Path,
        claim: ClaimRecord,
        *,
        required_artifacts: tuple[str, ...] = (),
    ) -> list[ArtifactRegistration]:
        declarations_path = attempt_dir / "artifacts.json"
        if not declarations_path.is_file():
            raise RuntimeError("stage did not declare artifacts.json")
        declarations = json.loads(declarations_path.read_text(encoding="utf-8"))
        artifacts: list[dict[str, object]] = []
        for declaration in declarations.get("artifacts", []):
            filename = str(declaration["filename"])
            source = self._safe_child(attempt_dir, filename)
            if not source.is_file():
                raise RuntimeError(f"declared artifact is missing: {filename}")
            payload = source.read_bytes()
            artifacts.append(
                {
                    **declaration,
                    "filename": filename,
                    "size_bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }
            )
        if not artifacts:
            raise RuntimeError("stage declared no artifacts")
        self._validate_required_artifacts(
            attempt_dir, claim, artifacts, required_artifacts=required_artifacts
        )
        (attempt_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "stage_fingerprint": claim.stage_fingerprint,
                    "artifacts": artifacts,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        declarations_path.unlink()
        context_path = attempt_dir / ".stage-context.json"
        if context_path.exists():
            context_path.unlink()
        canonical.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(attempt_dir, canonical)
        except OSError:
            reusable = self._verified_canonical_artifacts(
                canonical, claim, required_artifacts=required_artifacts
            )
            if reusable is None:
                raise
            shutil.rmtree(attempt_dir, ignore_errors=True)
            return reusable
        verified = self._verified_canonical_artifacts(
            canonical, claim, required_artifacts=required_artifacts
        )
        if verified is None:
            raise RuntimeError("promoted canonical artifact verification failed")
        return verified

    def _verified_canonical_artifacts(
        self, canonical: Path, claim: ClaimRecord, *, required_artifacts: tuple[str, ...] = ()
    ) -> list[ArtifactRegistration] | None:
        manifest_path = canonical / "manifest.json"
        if not manifest_path.is_file():
            return None
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("stage_fingerprint") != claim.stage_fingerprint:
                return None
            self._validate_required_artifacts(
                canonical, claim, manifest["artifacts"], required_artifacts=required_artifacts
            )
            registrations: list[ArtifactRegistration] = []
            for artifact in manifest["artifacts"]:
                filename = str(artifact["filename"])
                path = self._safe_child(canonical, filename)
                payload = path.read_bytes()
                if len(payload) != artifact["size_bytes"]:
                    return None
                if hashlib.sha256(payload).hexdigest() != artifact["sha256"]:
                    return None
                relative_path = path.relative_to(self.artifact_root).as_posix()
                registrations.append(
                    ArtifactRegistration(
                        logical_name=artifact["logical_name"],
                        relative_path=relative_path,
                        mime_type=artifact["mime_type"],
                        size_bytes=artifact["size_bytes"],
                        sha256=artifact["sha256"],
                        input_fingerprint=claim.stage_fingerprint,
                        schema_version=artifact.get("schema_version", "1.0"),
                        metadata=artifact.get("metadata", {}),
                    )
                )
            return registrations or None
        except (KeyError, OSError, TypeError, ValueError, RuntimeError, json.JSONDecodeError):
            return None

    def _validate_required_artifacts(
        self,
        root: Path,
        claim: ClaimRecord,
        artifacts: list[dict[str, object]],
        *,
        required_artifacts: tuple[str, ...],
    ) -> None:
        by_name = {str(item["logical_name"]): item for item in artifacts}
        if len(by_name) != len(artifacts) or not set(required_artifacts) <= by_name.keys():
            raise RuntimeError("required artifacts are missing or duplicated")
        if "stage-manifest" not in required_artifacts:
            return
        manifest_path = self._safe_child(root, str(by_name["stage-manifest"]["filename"]))
        manifest = StageManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.run_id != claim.run_id
            or manifest.stage_key != claim.stage_key
            or manifest.input_fingerprint != claim.stage_fingerprint
            or manifest.execution_status != "completed"
            or not _manifest_identity_matches_run(manifest, self.repository.get_run(claim.run_id))
        ):
            raise RuntimeError("stage manifest identity or execution status is invalid")
        declared = {name: item for name, item in by_name.items() if name != "stage-manifest"}
        outputs = {item.logical_name: item for item in manifest.output_artifacts}
        if len(outputs) != len(manifest.output_artifacts) or declared.keys() != outputs.keys():
            raise RuntimeError("stage manifest output contract does not match declared artifacts")
        if manifest.output_artifact_hashes != [item.sha256 for item in manifest.output_artifacts]:
            raise RuntimeError("stage manifest output hashes are inconsistent")
        for name, item in declared.items():
            output = outputs[name]
            if (
                output.filename != item["filename"]
                or output.sha256 != item["sha256"]
                or output.size_bytes != item["size_bytes"]
            ):
                raise RuntimeError("stage manifest output hashes do not match artifact bytes")

    def _stage_context_payload(self, claim: ClaimRecord) -> dict[str, object]:
        run = self.repository.get_run(claim.run_id)
        all_artifacts = self.repository.list_artifacts(claim.run_id)
        dependency_keys = set(
            self.repository.list_stage_dependencies(claim.run_id, claim.stage_key)
        )
        if claim.stage_key == "report":
            inputs = [artifact for artifact in all_artifacts if artifact.stage_key != "report"]
        else:
            inputs = [
                artifact for artifact in all_artifacts if artifact.stage_key in dependency_keys
            ]
        upstream = [
            {
                "id": artifact.id,
                "stage_key": artifact.stage_key,
                "logical_name": artifact.logical_name,
                "sha256": artifact.sha256,
                "metadata": artifact.metadata,
                "path": artifact.relative_path,
                "absolute_path": str(self.artifact_root / artifact.relative_path),
            }
            for artifact in inputs
        ]
        upload_root = (self.settings.upload_root or self.artifact_root.parent / "uploads").resolve()
        upload_path = upload_root / run.id / "input.vcf"
        if claim.stage_key == "validate" and run.input_sha256:
            upstream.append(
                {
                    "id": f"upload:{run.id}",
                    "stage_key": "upload",
                    "logical_name": "original-upload",
                    "sha256": run.input_sha256,
                    "path": f"{run.id}/input.vcf",
                    "absolute_path": str(upload_path),
                }
            )
        payload: dict[str, object] = {
            "run_id": run.id,
            "stage_key": claim.stage_key,
            "stage_fingerprint": claim.stage_fingerprint,
            "selected_sample": run.sample_id or "",
            "declared_assembly": run.declared_assembly,
            "detected_assembly": run.detected_assembly,
            "scientific_profile": run.scientific_profile,
            "variant_origin": run.variant_origin,
            "reference_sha256": run.reference_sha256,
            "input_sha256": run.input_sha256,
            "upload_path": str(upload_path),
            "upstream_artifacts": upstream,
        }
        if claim.stage_key in {"enrichment", "interactions", "report"}:
            variants, _ = self.repository.list_variants(
                run.id,
                page=1,
                page_size=100_000,
                subset="complete",
                sort="score_desc" if claim.stage_key == "enrichment" else "source",
            )
            payload["variants"] = variants
        if claim.stage_key in {"interactions", "report"}:
            payload["enrichment_terms"] = self.repository.list_enrichment_terms(run.id)
            payload["enrichment_gene_terms"] = self.repository.list_gene_pathways(run.id)
        if claim.stage_key == "report":
            payload["run"] = run.model_dump(mode="json")
            payload["stages"] = [
                stage.model_dump(mode="json") for stage in self.repository.list_stages(run.id)
            ]
            counts = self.repository.get_run_counts(run.id)
            validation = next(
                (
                    artifact
                    for artifact in all_artifacts
                    if artifact.logical_name == "validation-manifest"
                ),
                None,
            )
            if validation is not None and counts["input_records"] == 0:
                validation_path = self.artifact_root / validation.relative_path
                validation_payload = json.loads(validation_path.read_text(encoding="utf-8"))
                counts["input_records"] = int(validation_payload.get("record_count", 0))
            payload["counts"] = counts
            try:
                payload["interaction_summary"] = self.repository.get_interaction_summary(run.id)
            except KeyError:
                payload["interaction_summary"] = None
        return payload

    def _result_bundle(
        self, canonical: Path, registrations: list[ArtifactRegistration]
    ) -> dict[str, object] | None:
        registration = next(
            (item for item in registrations if item.logical_name == "result-bundle"), None
        )
        if registration is None:
            return None
        path = self.artifact_root / registration.relative_path
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _safe_child(root: Path, relative_name: str) -> Path:
        candidate = (root / relative_name).resolve()
        resolved_root = root.resolve()
        if candidate == resolved_root or resolved_root not in candidate.parents:
            raise RuntimeError("artifact path escapes its stage directory")
        return candidate

    def _dependency_failure_artifact(
        self, claim: ClaimRecord, missing_dependencies: tuple[str, ...]
    ) -> list[ArtifactRegistration]:
        attempt_dir = self.artifact_root / ".attempts" / claim.attempt_id
        attempt_dir.mkdir(parents=True, exist_ok=False)
        context = self._stage_context_payload(claim)
        upstream = [
            {
                key: value
                for key, value in artifact.items()
                if key not in {"absolute_path", "metadata"}
            }
            for artifact in context["upstream_artifacts"]
        ]
        now = datetime.now(UTC).isoformat(timespec="microseconds")
        manifest = StageManifest.create(
            run_id=claim.run_id,
            stage_key=claim.stage_key,
            input_fingerprint=claim.stage_fingerprint,
            selected_sample=str(context["selected_sample"]),
            reference_genome_build=str(
                context.get("detected_assembly") or context.get("declared_assembly") or "unknown"
            ),
            started_at=now,
            completed_at=now,
            status="dependency_unavailable",
            upstream_artifacts=upstream,
            output_files=[],
            versions=self._declared_versions(claim.stage_key, str(context["scientific_profile"])),
            parameters={"adapter": claim.stage_key},
            dependency_failures=list(missing_dependencies),
            pipeline_profile=context["scientific_profile"],
            input_sha256=context.get("input_sha256"),
            variant_origin=context.get("variant_origin"),
            reference_sha256=context.get("reference_sha256"),
        )
        manifest_path = attempt_dir / "stage-manifest.json"
        manifest_path.write_text(
            manifest.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8"
        )
        (attempt_dir / "artifacts.json").write_text(
            json.dumps(
                {
                    "artifacts": [
                        {
                            "logical_name": (f"dependency-manifest-attempt-{claim.attempt_number}"),
                            "filename": manifest_path.name,
                            "mime_type": "application/json",
                            "schema_version": "1.0",
                            "metadata": {
                                "scientific_output": False,
                                "provenance": True,
                                "execution_status": "dependency_unavailable",
                            },
                        }
                    ]
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        canonical = self._canonical_dir(claim).with_name(
            f"{claim.stage_fingerprint}.dependency-attempt-{claim.attempt_number}"
        )
        return self._promote_attempt(attempt_dir, canonical, claim)

    @staticmethod
    def _declared_versions(stage_key: str, profile: str = "notebook-v2-compat") -> dict[str, str]:
        versions = {"geneprot": "0.2.0", "python": sys.version.split()[0]}
        packages = {
            "mutation_context": (
                ()
                if profile in {SIGPROFILER_PROFILE, RESEARCH_PROFILE}
                else ("SigProfilerMatrixGenerator",)
            ),
            "carbon": ("torch", "transformers", "bionumpy", "numpy"),
            "enrichment": ("gseapy",),
        }.get(stage_key, ())
        for package in packages:
            try:
                versions[package] = importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:
                versions[package] = "not installed"
        declared = {
            "mutation_context": (
                {}
                if profile in {SIGPROFILER_PROFILE, RESEARCH_PROFILE}
                else {"SigProfiler reference": "GENEPROT_SIGPROFILER_REFERENCE_VERSION"}
            ),
            "snpeff": {
                "SnpEff": "GENEPROT_SNPEFF_VERSION",
                "SnpEff database": "GENEPROT_SNPEFF_DATABASE",
            },
            "carbon": {"Carbon model revision": "GENEPROT_CARBON_MODEL_REVISION"},
            "enrichment": {"Enrichr": "GENEPROT_ENABLE_LIVE_ENRICHR"},
            "interactions": {"DGIdb": "GENEPROT_ENABLE_LIVE_DGIDB"},
        }.get(stage_key, {})
        for label, environment_key in declared.items():
            versions[label] = os.getenv(environment_key) or "not configured"
        if stage_key == "mutation_context" and profile == SIGPROFILER_PROFILE:
            versions.update(
                {
                    "SigProfilerMatrixGenerator_expected": SIGPROFILER_PACKAGE_VERSION,
                    "SigProfilerMatrixGenerator_commit_expected": SIGPROFILER_COMMIT,
                    "SigProfiler_reference_expected": "corrected GRCh38; 25 hashes required",
                }
            )
        return versions

    @staticmethod
    def _subprocess_environment() -> dict[str, str]:
        environment = os.environ.copy()
        source_roots = {
            str(Path(__file__).resolve().parents[1]),
            str(Path(__import__("geneprot").__file__).resolve().parents[1]),
        }
        inherited = [entry for entry in sys.path if entry]
        existing = environment.get("PYTHONPATH", "").split(os.pathsep)
        environment["PYTHONPATH"] = os.pathsep.join(
            entry for entry in [*source_roots, *inherited, *existing] if entry
        )
        return environment

    def run_forever(self) -> None:
        while True:
            result = self.run_once()
            if result.status == "idle":
                time.sleep(self.settings.poll_seconds)


def main() -> None:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    arguments = parser.parse_args()
    runtime_root = Path(os.getenv("GENEPROT_RUNTIME_ROOT", "runtime"))
    repository = RunRepository(
        os.getenv("GENEPROT_DATABASE_PATH", str(runtime_root / "geneprot.sqlite3"))
    )
    worker = Worker(
        repository,
        WorkerSettings(
            worker_id=os.getenv("GENEPROT_WORKER_ID", "local-worker"),
            artifact_root=Path(
                os.getenv("GENEPROT_ARTIFACT_ROOT", str(runtime_root / "artifacts"))
            ),
            upload_root=Path(os.getenv("GENEPROT_UPLOAD_ROOT", str(runtime_root / "uploads"))),
            lease_seconds=int(os.getenv("GENEPROT_LEASE_SECONDS", "30")),
            poll_seconds=float(os.getenv("GENEPROT_WORKER_POLL_SECONDS", "1")),
            term_grace_seconds=float(os.getenv("GENEPROT_PROCESS_TERM_GRACE_SECONDS", "5")),
        ),
    )
    if arguments.once:
        result = worker.run_once()
        print(result.model_dump_json())
    else:
        worker.run_forever()


if __name__ == "__main__":
    main()
