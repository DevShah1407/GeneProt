from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from geneprot.repository import RunRepository
from geneprot_worker.manifests import StageManifest
from geneprot_worker.processes import ProcessController, process_exists
from geneprot_worker.stages import DependencyReport, StageDefinition, StageRegistry
from geneprot_worker.worker import (
    Worker,
    WorkerSettings,
    _external_service_unneeded,
    _manifest_identity_matches_run,
)


@pytest.fixture
def repository(tmp_path: Path) -> RunRepository:
    return RunRepository(tmp_path / "worker.sqlite3", seed_archive=False)


def settings(tmp_path: Path) -> WorkerSettings:
    return WorkerSettings(
        worker_id="worker-test",
        artifact_root=tmp_path / "artifacts",
        upload_root=tmp_path / "uploads",
        lease_seconds=5,
        poll_seconds=0.01,
        term_grace_seconds=0.2,
    )


def test_research_empty_inputs_do_not_require_external_services() -> None:
    empty_gene = [{"gene": None, "embedding_distance": 1.0, "go_linked": False}]
    selected_gene = [{"gene": "TP53", "embedding_distance": 1.0, "go_linked": False}]
    linked_gene = [{"gene": "TP53", "embedding_distance": 1.0, "go_linked": True}]
    assert _external_service_unneeded("research-grch38-v1", "enrichment", empty_gene)
    assert _external_service_unneeded("research-grch38-v1", "interactions", selected_gene)
    assert not _external_service_unneeded("research-grch38-v1", "enrichment", selected_gene)
    assert not _external_service_unneeded("research-grch38-v1", "interactions", linked_gene)
    assert not _external_service_unneeded("notebook-v2-compat", "enrichment", empty_gene)


def test_research_manifest_rejects_wrong_reference_origin_or_profile_version(
    tmp_path: Path,
) -> None:
    output = tmp_path / "output.txt"
    output.write_text("MOCK")
    manifest = StageManifest.create(
        run_id="mock-run",
        stage_key="join",
        input_fingerprint="a" * 64,
        selected_sample="MOCK",
        reference_genome_build="GRCh38 (REF-validated; no liftover)",
        started_at="2026-09-27T00:00:00+00:00",
        completed_at="2026-09-27T00:00:01+00:00",
        status="completed",
        upstream_artifacts=[],
        output_files=[("mock-output", output)],
        versions={"geneprot": "MOCK"},
        parameters={},
        pipeline_profile="research-grch38-v1",
        variant_origin="germline_technical",
        reference_sha256="b" * 64,
    )
    run = SimpleNamespace(
        scientific_profile="research-grch38-v1",
        variant_origin="germline_technical",
        reference_sha256="b" * 64,
    )
    assert _manifest_identity_matches_run(manifest, run)
    assert not _manifest_identity_matches_run(
        manifest.model_copy(update={"reference_sha256": "c" * 64}), run
    )
    assert not _manifest_identity_matches_run(
        manifest.model_copy(update={"variant_origin": "somatic_unverified"}), run
    )
    assert not _manifest_identity_matches_run(
        manifest.model_copy(update={"pipeline_version": "0.0.0"}), run
    )


def test_validate_stage_runs_in_a_subprocess_and_registers_artifact(
    repository: RunRepository, tmp_path: Path
) -> None:
    run = repository.create_live_run(
        sample_id="VALIDATE-1",
        input_sha256="a" * 64,
        config_sha256="b" * 64,
        idempotency_key="validate-stage",
        stage_keys=("validate",),
    )
    upload = settings(tmp_path).upload_root / run.id / "input.vcf"
    upload.parent.mkdir(parents=True)
    payload = (
        b"##fileformat=VCFv4.2\n##reference=GRCh38\n"
        b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tVALIDATE-1\n"
        b"1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
    )
    upload.write_bytes(payload)
    with repository.database.transaction() as connection:
        connection.execute(
            "UPDATE runs SET input_sha256 = ? WHERE id = ?",
            (hashlib.sha256(payload).hexdigest(), run.id),
        )
    worker = Worker(repository, settings(tmp_path))

    result = worker.run_once()

    assert result.status == "completed"
    assert result.stage_key == "validate"
    assert repository.get_run(run.id).status == "completed"
    artifacts = repository.list_artifacts(run.id)
    assert [artifact.logical_name for artifact in artifacts] == [
        "result-bundle",
        "stage-manifest",
        "validated-vcf",
        "validation-manifest",
    ]
    artifact = next(item for item in artifacts if item.logical_name == "validated-vcf")
    artifact_path = settings(tmp_path).artifact_root / artifact.relative_path
    assert artifact_path.is_file()
    assert hashlib.sha256(artifact_path.read_bytes()).hexdigest() == artifact.sha256


def test_failed_process_registers_bounded_non_scientific_manifest_and_log(
    repository: RunRepository, tmp_path: Path
) -> None:
    run = repository.create_live_run(
        sample_id="FAILURE-1",
        input_sha256="a" * 64,
        config_sha256="b" * 64,
        idempotency_key="failed-process-provenance",
        stage_keys=("mutation_context",),
    )
    registry = StageRegistry(
        [
            StageDefinition(
                "mutation_context",
                DependencyReport.available,
                command_builder=lambda context: [
                    sys.executable,
                    "-c",
                    "import pathlib, sys; "
                    "pathlib.Path(sys.argv[1]).write_text('MOCK inner SigProfiler diagnosis'); "
                    "print('MOCK stderr diagnosis', file=sys.stderr); sys.exit(7)",
                    str(context.attempt_dir / "mutation-context-diagnostics.txt"),
                ],
            )
        ]
    )

    result = Worker(repository, settings(tmp_path), registry=registry).run_once()

    assert result.status == "failed"
    assert repository.get_stage(run.id, "mutation_context").status == "failed"
    artifacts = repository.list_artifacts(run.id)
    assert {item.logical_name for item in artifacts} == {
        "failure-log-attempt-1",
        "failure-manifest-attempt-1",
    }
    assert all(item.metadata["scientific_output"] is False for item in artifacts)
    log = next(item for item in artifacts if item.logical_name.startswith("failure-log"))
    manifest_artifact = next(
        item for item in artifacts if item.logical_name.startswith("failure-manifest")
    )
    assert (
        "MOCK stderr diagnosis"
        in (settings(tmp_path).artifact_root / log.relative_path).read_text()
    )
    assert (
        "MOCK inner SigProfiler diagnosis"
        in (settings(tmp_path).artifact_root / log.relative_path).read_text()
    )
    manifest = StageManifest.model_validate_json(
        (settings(tmp_path).artifact_root / manifest_artifact.relative_path).read_text()
    )
    assert manifest.execution_status == "failed"
    assert manifest.output_artifact_hashes == [log.sha256]


def test_relative_artifact_root_registers_promoted_artifact(
    repository: RunRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    run = repository.create_live_run(
        sample_id="RELATIVE-ROOT",
        input_sha256="9" * 64,
        config_sha256="8" * 64,
        idempotency_key="relative-artifact-root",
        stage_keys=("validate",),
    )
    relative_settings = WorkerSettings(
        worker_id="worker-relative",
        artifact_root=Path("runtime/artifacts"),
        upload_root=Path("runtime/uploads"),
        lease_seconds=5,
        poll_seconds=0.01,
        term_grace_seconds=0.2,
    )
    upload = relative_settings.upload_root / run.id / "input.vcf"
    upload.parent.mkdir(parents=True)
    payload = (
        b"##fileformat=VCFv4.2\n##reference=GRCh38\n"
        b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tRELATIVE-ROOT\n"
        b"1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
    )
    upload.write_bytes(payload)
    with repository.database.transaction() as connection:
        connection.execute(
            "UPDATE runs SET input_sha256 = ? WHERE id = ?",
            (hashlib.sha256(payload).hexdigest(), run.id),
        )

    result = Worker(repository, relative_settings).run_once()

    assert result.status == "completed"
    artifact = repository.list_artifacts(run.id)[0]
    assert (relative_settings.artifact_root / artifact.relative_path).is_file()


def test_verified_canonical_artifact_skips_duplicate_computation(
    repository: RunRepository, tmp_path: Path
) -> None:
    run = repository.create_live_run(
        sample_id="REUSE-1",
        input_sha256="c" * 64,
        config_sha256="d" * 64,
        idempotency_key="reuse-stage",
        stage_keys=("validate",),
    )
    stage = repository.get_stage(run.id, "validate")
    artifact_root = settings(tmp_path).artifact_root
    canonical = artifact_root / run.id / "validate" / stage.input_fingerprint
    canonical.mkdir(parents=True)
    payload = canonical / "validation-stage.json"
    payload.write_text('{"source":"live_run","status":"validated"}\n', encoding="utf-8")
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    (canonical / "manifest.json").write_text(
        json.dumps(
            {
                "stage_fingerprint": stage.input_fingerprint,
                "artifacts": [
                    {
                        "logical_name": "validation-stage",
                        "filename": "validation-stage.json",
                        "mime_type": "application/json",
                        "size_bytes": payload.stat().st_size,
                        "sha256": digest,
                        "schema_version": "1.0",
                        "metadata": {"scientific_output": False},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    launch_marker = tmp_path / "launched"
    registry = StageRegistry(
        [
            StageDefinition(
                key="validate",
                dependency_check=lambda: DependencyReport.available(),
                command_builder=lambda _context: [
                    "sh",
                    "-c",
                    f"touch {launch_marker}",
                ],
            )
        ]
    )
    worker = Worker(repository, settings(tmp_path), registry=registry)

    result = worker.run_once()

    assert result.status == "reused"
    assert not launch_marker.exists()
    assert repository.get_run(run.id).status == "completed"
    assert len(repository.list_artifacts(run.id)) == 1


def test_worker_rejects_stage_missing_required_artifact(
    repository: RunRepository, tmp_path: Path
) -> None:
    repository.create_live_run(
        sample_id="REQUIRED-1",
        input_sha256="4" * 64,
        config_sha256="5" * 64,
        idempotency_key="required-artifacts",
        stage_keys=("validate",),
    )
    claim = repository.claim_next_stage("worker-test", lease_seconds=30)
    assert claim is not None
    worker = Worker(repository, settings(tmp_path))
    attempt = settings(tmp_path).artifact_root / ".attempts" / claim.attempt_id
    attempt.mkdir(parents=True)
    (attempt / "validated.vcf").write_text("MOCK", encoding="utf-8")
    (attempt / "artifacts.json").write_text(
        json.dumps(
            {
                "artifacts": [
                    {
                        "logical_name": "validated-vcf",
                        "filename": "validated.vcf",
                        "mime_type": "text/vcf",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="required artifacts"):
        worker._promote_attempt(
            attempt,
            worker._canonical_dir(claim),
            claim,
            required_artifacts=("validated-vcf", "validation-manifest"),
        )


def test_missing_heavy_dependency_is_explicit_and_never_uses_archived_data(
    repository: RunRepository, tmp_path: Path
) -> None:
    run = repository.create_live_run(
        sample_id="CARBON-1",
        input_sha256="e" * 64,
        config_sha256="f" * 64,
        idempotency_key="missing-carbon",
        stage_keys=("carbon",),
    )
    registry = StageRegistry(
        [
            StageDefinition(
                key="carbon",
                dependency_check=lambda: DependencyReport.missing(
                    "Carbon-500M model path", "indexed GRCh38 FASTA", "bionumpy"
                ),
            )
        ]
    )
    worker = Worker(repository, settings(tmp_path), registry=registry)

    result = worker.run_once()

    assert result.status == "dependency_unavailable"
    assert result.missing_dependencies == (
        "Carbon-500M model path",
        "indexed GRCh38 FASTA",
        "bionumpy",
    )
    assert repository.get_run(run.id).status == "dependency_unavailable"
    artifacts = repository.list_artifacts(run.id)
    assert [item.logical_name for item in artifacts] == ["dependency-manifest-attempt-1"]
    assert artifacts[0].metadata["scientific_output"] is False


def test_restart_terminates_verified_orphan_before_requeue(tmp_path: Path) -> None:
    class Clock:
        current = datetime(2026, 9, 22, 8, 0, tzinfo=UTC)

        def __call__(self) -> datetime:
            return self.current

        def advance(self, seconds: int) -> None:
            self.current += timedelta(seconds=seconds)

    clock = Clock()
    repository = RunRepository(tmp_path / "recovery.sqlite3", clock=clock, seed_archive=False)
    run = repository.create_live_run(
        sample_id="RECOVER-1",
        input_sha256="1" * 64,
        config_sha256="2" * 64,
        idempotency_key="recover-orphan",
        stage_keys=("carbon",),
    )
    claim = repository.claim_next_stage("crashed-worker", lease_seconds=1)
    assert claim is not None
    controller = ProcessController(term_grace_seconds=0.1, poll_seconds=0.01)
    managed = controller.spawn([sys.executable, "-c", "import time; time.sleep(60)"])
    repository.record_attempt_process(
        claim.attempt_id,
        claim.lease_token,
        process_pid=managed.identity.process_pid,
        process_group_id=managed.identity.process_group_id,
        process_start_identity=managed.identity.process_start_identity,
    )
    clock.advance(2)
    registry = StageRegistry(
        [
            StageDefinition(
                key="carbon",
                dependency_check=lambda: DependencyReport.missing("Carbon model"),
            )
        ]
    )
    worker = Worker(
        repository,
        settings(tmp_path),
        registry=registry,
        process_controller=controller,
    )
    try:
        result = worker.run_once()
        managed.popen.wait(timeout=2)
    finally:
        if managed.popen.poll() is None:
            controller.terminate_managed(managed)

    assert result.status == "dependency_unavailable"
    assert not process_exists(managed.identity.process_pid)
    assert repository.get_attempt(claim.attempt_id).status == "interrupted"
    assert repository.get_stage(run.id, "carbon").attempt_count == 2


def test_restart_finalizes_cancel_after_verified_orphan_termination(tmp_path: Path) -> None:
    class Clock:
        current = datetime(2026, 9, 22, 9, 0, tzinfo=UTC)

        def __call__(self) -> datetime:
            return self.current

        def advance(self, seconds: int) -> None:
            self.current += timedelta(seconds=seconds)

    clock = Clock()
    repository = RunRepository(
        tmp_path / "cancel-recovery.sqlite3", clock=clock, seed_archive=False
    )
    run = repository.create_live_run(
        sample_id="RECOVER-CANCEL-1",
        input_sha256="3" * 64,
        config_sha256="4" * 64,
        idempotency_key="recover-cancelled-orphan",
        stage_keys=("carbon",),
    )
    claim = repository.claim_next_stage("crashed-worker", lease_seconds=1)
    assert claim is not None
    controller = ProcessController(term_grace_seconds=0.1, poll_seconds=0.01)
    managed = controller.spawn([sys.executable, "-c", "import time; time.sleep(60)"])
    repository.record_attempt_process(
        claim.attempt_id,
        claim.lease_token,
        process_pid=managed.identity.process_pid,
        process_group_id=managed.identity.process_group_id,
        process_start_identity=managed.identity.process_start_identity,
    )
    repository.request_cancel(run.id)
    clock.advance(2)
    worker = Worker(
        repository,
        settings(tmp_path),
        registry=StageRegistry(
            [
                StageDefinition(
                    key="carbon",
                    dependency_check=lambda: DependencyReport.missing("Carbon model"),
                )
            ]
        ),
        process_controller=controller,
    )

    try:
        result = worker.run_once()
        managed.popen.wait(timeout=2)
    finally:
        if managed.popen.poll() is None:
            controller.terminate_managed(managed)

    assert result.status == "idle"
    assert not process_exists(managed.identity.process_pid)
    assert repository.get_attempt(claim.attempt_id).status == "cancelled"
    assert repository.get_stage(run.id, "carbon").status == "cancelled"
    assert repository.get_run(run.id).status == "cancelled"


def test_default_adapters_are_implemented_but_assets_remain_explicit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from geneprot_worker.stages import default_stage_registry

    for key in (
        "GENEPROT_SIGPROFILER_REFERENCE_ROOT",
        "GENEPROT_SNPEFF_JAR",
        "GENEPROT_CARBON_MODEL_PATH",
        "GENEPROT_ENABLE_LIVE_ENRICHR",
        "GENEPROT_ENABLE_LIVE_DGIDB",
    ):
        monkeypatch.delenv(key, raising=False)
    registry = default_stage_registry()

    assert registry.get("join").dependency_check().is_available is True
    for stage_key in (
        "mutation_context",
        "snpeff",
        "carbon",
        "enrichment",
        "interactions",
    ):
        report = registry.get(stage_key).dependency_check()
        assert report.is_available is False
        assert report.missing_dependencies
        assert not any("adapter is not provisioned" in item for item in report.missing_dependencies)


def test_restart_finalizes_cancel_when_recorded_process_is_already_absent(
    tmp_path: Path,
) -> None:
    class Clock:
        current = datetime(2026, 9, 22, 10, 0, tzinfo=UTC)

        def __call__(self) -> datetime:
            return self.current

        def advance(self, seconds: int) -> None:
            self.current += timedelta(seconds=seconds)

    clock = Clock()
    repository = RunRepository(tmp_path / "absent-process.sqlite3", clock=clock, seed_archive=False)
    run = repository.create_live_run(
        sample_id="ABSENT-CANCEL-1",
        input_sha256="5" * 64,
        config_sha256="6" * 64,
        idempotency_key="absent-cancelled-orphan",
        stage_keys=("carbon",),
    )
    claim = repository.claim_next_stage("crashed-worker", lease_seconds=1)
    assert claim is not None
    repository.record_attempt_process(
        claim.attempt_id,
        claim.lease_token,
        process_pid=999_999_999,
        process_group_id=999_999_999,
        process_start_identity="missing-process",
    )
    repository.request_cancel(run.id)
    clock.advance(2)

    result = Worker(repository, settings(tmp_path)).run_once()

    assert result.status == "idle"
    assert repository.get_attempt(claim.attempt_id).status == "cancelled"
    assert repository.get_run(run.id).status == "cancelled"
