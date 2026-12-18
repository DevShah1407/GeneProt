"""Transactional persistence for GeneProt runs, leases, and artifact identity."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from geneprot.db import Database
from geneprot.domain.archive import archived_fixture_available, load_archived_fixture
from geneprot.scientific_profiles import ScientificProfile, VariantOrigin, known_issues

STAGE_KEYS = (
    "validate",
    "mutation_context",
    "snpeff",
    "carbon",
    "join",
    "enrichment",
    "interactions",
    "report",
)
STAGE_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "validate": (),
    "mutation_context": ("validate",),
    "snpeff": ("validate",),
    "carbon": ("validate",),
    "join": ("snpeff", "carbon"),
    "enrichment": ("join",),
    "interactions": ("enrichment",),
    "report": (),  # Special barrier: every other requested stage must be terminal.
}
NEGATIVE_STAGE_STATUSES = {
    "failed",
    "cancelled",
    "dependency_unavailable",
    "not_applicable",
}
TERMINAL_STAGE_STATUSES = {"completed", *NEGATIVE_STAGE_STATUSES}
NOTEBOOK_V2_COMPAT_WARNINGS = [
    "Carbon coordinate defect preserved: the notebook applies an extra zero-based subtraction.",
    "The notebook reference-build conflict is preserved; no liftover or correction is applied.",
]
TERMINAL_RUN_STATUSES = {
    "completed",
    "partial",
    "failed",
    "cancelled",
    "dependency_unavailable",
}


class RepositoryError(RuntimeError):
    """Base class for persistence-contract failures."""


class IdempotencyConflict(RepositoryError):
    """An idempotency key was reused for a different request fingerprint."""


class LeaseConflict(RepositoryError):
    """An attempt lease no longer belongs to the caller."""


class ArtifactConflict(RepositoryError):
    """A canonical artifact key resolved to different content."""


class FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LiveRunRequest(FrozenModel):
    sample_id: str = Field(min_length=1, max_length=120)
    display_name: str = Field(default="Prepared VCF", min_length=1, max_length=160)
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    declared_assembly: str | None = "GRCh38"
    scientific_profile: ScientificProfile = "notebook-v2-compat"
    variant_origin: VariantOrigin = "unspecified"
    reference_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    engine_version: str = "geneprot-0.2.0"


class RunRecord(FrozenModel):
    id: str
    source_state: Literal["archived_demo", "live_run", "test_fixture"]
    status: str
    sample_id: str | None
    display_name: str
    declared_assembly: str | None
    detected_assembly: str | None
    scientific_profile: str
    variant_origin: str
    reference_sha256: str | None
    idempotency_key: str | None
    input_sha256: str | None
    config_sha256: str | None
    engine_version: str
    cancel_requested_at: str | None
    created_at: str
    updated_at: str
    completed_at: str | None
    known_issues: list[str]
    dependency_snapshot: dict[str, Any]
    validated_record_count: int | None
    read_only: bool


class StageRecord(FrozenModel):
    run_id: str
    stage_key: str
    ordinal: int
    status: str
    attempt_count: int
    max_attempts: int
    input_fingerprint: str
    failure_code: str | None
    message: str
    started_at: str | None
    completed_at: str | None


class ClaimRecord(FrozenModel):
    attempt_id: str
    run_id: str
    stage_key: str
    attempt_number: int
    stage_fingerprint: str
    lease_owner: str
    lease_token: str
    lease_expires_at: str


class ArtifactRegistration(FrozenModel):
    logical_name: str = Field(min_length=1)
    relative_path: str = Field(min_length=1)
    mime_type: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_version: str = "1.0"
    metadata: dict[str, Any] = Field(default_factory=dict)


class ArtifactRecord(ArtifactRegistration):
    id: str
    run_id: str
    stage_key: str
    source_state: str
    created_at: str


class AttemptRecord(FrozenModel):
    id: str
    run_id: str
    stage_key: str
    attempt_number: int
    status: str
    lease_owner: str
    lease_token: str
    lease_expires_at: str
    heartbeat_at: str
    process_pid: int | None
    process_group_id: int | None
    process_start_identity: str | None
    exit_code: int | None
    error_summary: str | None
    started_at: str
    ended_at: str | None


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class RunRepository:
    def __init__(
        self,
        database_path: str | Path,
        *,
        clock: Callable[[], datetime] = _utc_now,
        seed_archive: bool = True,
    ) -> None:
        self.database = Database(database_path)
        self.clock = clock
        if seed_archive and archived_fixture_available():
            self.seed_archived_fixture()

    def _now(self) -> str:
        return _timestamp(self.clock())

    @staticmethod
    def _stage_fingerprint(request: LiveRunRequest, stage_key: str) -> str:
        material = ":".join(
            (
                request.input_sha256,
                request.config_sha256,
                request.scientific_profile,
                request.engine_version,
                stage_key,
            )
        )
        return hashlib.sha256(material.encode()).hexdigest()

    @staticmethod
    def _next_event_sequence(connection: sqlite3.Connection, run_id: str) -> int:
        row = connection.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 AS sequence FROM stage_events WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return int(row["sequence"])

    def _event(
        self,
        connection: sqlite3.Connection,
        *,
        run_id: str,
        stage_key: str | None,
        severity: str,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        connection.execute(
            "INSERT INTO stage_events "
            "(id, run_id, stage_key, sequence, severity, code, message, details_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uuid4().hex,
                run_id,
                stage_key,
                self._next_event_sequence(connection, run_id),
                severity,
                code,
                message,
                _json(details or {}),
                self._now(),
            ),
        )

    def create_or_get_run(
        self,
        request: LiveRunRequest,
        idempotency_key: str,
        *,
        stage_keys: Sequence[str] = STAGE_KEYS,
        defer_enqueue: bool = False,
    ) -> RunRecord:
        if not idempotency_key.strip():
            raise ValueError("idempotency_key is required")
        if not stage_keys:
            raise ValueError("at least one stage is required")
        if len(set(stage_keys)) != len(stage_keys):
            raise ValueError("stage keys must be unique")

        with self.database.transaction(immediate=True) as connection:
            existing = connection.execute(
                "SELECT * FROM runs WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing is not None:
                fingerprint = (
                    existing["input_sha256"],
                    existing["config_sha256"],
                    existing["scientific_profile"],
                )
                requested = (
                    request.input_sha256,
                    request.config_sha256,
                    request.scientific_profile,
                )
                if fingerprint != requested:
                    raise IdempotencyConflict(
                        "idempotency key already belongs to a different input or configuration"
                    )
                return self._run_from_row(existing)

            run_id = uuid4().hex
            now = self._now()
            connection.execute(
                "INSERT INTO runs "
                "(id, source_state, status, sample_id, display_name, declared_assembly, "
                "scientific_profile, variant_origin, reference_sha256, "
                "idempotency_key, input_sha256, config_sha256, "
                "engine_version, created_at, updated_at, known_issues_json) "
                "VALUES (?, 'live_run', 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    request.sample_id,
                    request.display_name,
                    request.declared_assembly,
                    request.scientific_profile,
                    request.variant_origin,
                    request.reference_sha256,
                    idempotency_key,
                    request.input_sha256,
                    request.config_sha256,
                    request.engine_version,
                    now,
                    now,
                    _json(known_issues(request.scientific_profile, request.input_sha256)),
                ),
            )
            for ordinal, stage_key in enumerate(stage_keys):
                connection.execute(
                    "INSERT INTO run_stages "
                    "(run_id, stage_key, ordinal, status, input_fingerprint, message, "
                    "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        stage_key,
                        ordinal,
                        "pending",
                        self._stage_fingerprint(request, stage_key),
                        "Waiting for stage dependencies",
                        now,
                        now,
                    ),
                )
            included = set(stage_keys)
            for stage_key in stage_keys:
                for upstream in STAGE_DEPENDENCIES.get(stage_key, ()):
                    if upstream in included:
                        connection.execute(
                            "INSERT INTO stage_dependencies "
                            "(run_id, stage_key, upstream_stage_key) VALUES (?, ?, ?)",
                            (run_id, stage_key, upstream),
                        )
            if not defer_enqueue:
                self._advance_graph(connection, run_id, now)
            self._event(
                connection,
                run_id=run_id,
                stage_key=None,
                severity="info",
                code="run_created",
                message="Live run created from a prepared VCF.",
            )
            row = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._run_from_row(row)

    def publish_uploaded_run(self, run_id: str) -> RunRecord:
        """Release an upload-backed run only after its immutable VCF is on disk."""

        with self.database.transaction(immediate=True) as connection:
            row = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            if row["source_state"] != "live_run":
                raise RepositoryError("archived runs cannot publish uploads")
            if row["cancel_requested_at"] is not None:
                raise RepositoryError("cancelled upload cannot be published")
            validation = connection.execute(
                "SELECT status FROM run_stages WHERE run_id = ? AND stage_key = 'validate'",
                (run_id,),
            ).fetchone()
            if validation is None:
                raise RepositoryError("upload-backed run has no validation stage")
            if validation["status"] == "pending":
                self._advance_graph(connection, run_id, self._now())
            updated = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._run_from_row(updated)

    def create_live_run(
        self,
        *,
        sample_id: str,
        input_sha256: str,
        config_sha256: str,
        idempotency_key: str,
        display_name: str = "Prepared VCF",
        stage_keys: Sequence[str] = STAGE_KEYS,
    ) -> RunRecord:
        request = LiveRunRequest(
            sample_id=sample_id,
            display_name=display_name,
            input_sha256=input_sha256,
            config_sha256=config_sha256,
        )
        return self.create_or_get_run(request, idempotency_key, stage_keys=stage_keys)

    def claim_next_stage(self, worker_id: str, *, lease_seconds: int) -> ClaimRecord | None:
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")
        now_dt = self.clock()
        now = _timestamp(now_dt)
        expires = _timestamp(now_dt + timedelta(seconds=lease_seconds))
        with self.database.transaction(immediate=True) as connection:
            row = connection.execute(
                "SELECT s.*, r.created_at AS run_created_at "
                "FROM run_stages s JOIN runs r ON r.id = s.run_id "
                "WHERE s.status = 'queued' AND r.source_state = 'live_run' "
                "AND r.cancel_requested_at IS NULL "
                "AND r.status IN ('queued', 'running') "
                "AND s.attempt_count < s.max_attempts "
                "AND NOT EXISTS (SELECT 1 FROM stage_attempts active "
                "WHERE active.run_id = s.run_id "
                "AND active.status IN ('claimed', 'running', 'cancelling')) "
                "ORDER BY r.created_at, s.ordinal LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            attempt_number = int(row["attempt_count"]) + 1
            attempt_id = uuid4().hex
            lease_token = secrets.token_urlsafe(24)
            connection.execute(
                "INSERT INTO stage_attempts "
                "(id, run_id, stage_key, attempt_number, status, lease_owner, lease_token, "
                "lease_expires_at, heartbeat_at, started_at) "
                "VALUES (?, ?, ?, ?, 'claimed', ?, ?, ?, ?, ?)",
                (
                    attempt_id,
                    row["run_id"],
                    row["stage_key"],
                    attempt_number,
                    worker_id,
                    lease_token,
                    expires,
                    now,
                    now,
                ),
            )
            connection.execute(
                "UPDATE run_stages SET status = 'claimed', attempt_count = ?, "
                "message = 'Claimed by worker', updated_at = ?, "
                "started_at = COALESCE(started_at, ?) WHERE id = ?",
                (attempt_number, now, now, row["id"]),
            )
            connection.execute(
                "UPDATE runs SET status = 'running', updated_at = ? WHERE id = ?",
                (now, row["run_id"]),
            )
            self._event(
                connection,
                run_id=row["run_id"],
                stage_key=row["stage_key"],
                severity="info",
                code="stage_claimed",
                message=f"Stage claimed by {worker_id}.",
                details={"attempt": attempt_number},
            )
            return ClaimRecord(
                attempt_id=attempt_id,
                run_id=row["run_id"],
                stage_key=row["stage_key"],
                attempt_number=attempt_number,
                stage_fingerprint=row["input_fingerprint"],
                lease_owner=worker_id,
                lease_token=lease_token,
                lease_expires_at=expires,
            )

    def heartbeat_attempt(self, attempt_id: str, lease_token: str, *, lease_seconds: int) -> bool:
        now_dt = self.clock()
        cursor = None
        with self.database.transaction(immediate=True) as connection:
            cursor = connection.execute(
                "UPDATE stage_attempts SET heartbeat_at = ?, lease_expires_at = ? "
                "WHERE id = ? AND lease_token = ? "
                "AND status IN ('claimed', 'running', 'cancelling')",
                (
                    _timestamp(now_dt),
                    _timestamp(now_dt + timedelta(seconds=lease_seconds)),
                    attempt_id,
                    lease_token,
                ),
            )
        return cursor.rowcount == 1

    def record_attempt_process(
        self,
        attempt_id: str,
        lease_token: str,
        *,
        process_pid: int,
        process_group_id: int,
        process_start_identity: str,
    ) -> AttemptRecord:
        now = self._now()
        with self.database.transaction(immediate=True) as connection:
            cursor = connection.execute(
                "UPDATE stage_attempts SET status = 'running', process_pid = ?, "
                "process_group_id = ?, process_start_identity = ?, heartbeat_at = ? "
                "WHERE id = ? AND lease_token = ? AND status = 'claimed'",
                (
                    process_pid,
                    process_group_id,
                    process_start_identity,
                    now,
                    attempt_id,
                    lease_token,
                ),
            )
            if cursor.rowcount != 1:
                raise LeaseConflict("attempt was not claimable by this lease")
            row = connection.execute(
                "SELECT * FROM stage_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
            connection.execute(
                "UPDATE run_stages SET status = 'running', message = 'Analysis process running', "
                "updated_at = ? WHERE run_id = ? AND stage_key = ?",
                (now, row["run_id"], row["stage_key"]),
            )
            return self._attempt_from_row(row)

    def is_cancel_requested(self, run_id: str) -> bool:
        connection = self.database.connect()
        try:
            row = connection.execute(
                "SELECT cancel_requested_at FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            return row["cancel_requested_at"] is not None
        finally:
            connection.close()

    def mark_attempt_cancelled(
        self, attempt_id: str, lease_token: str, *, exit_code: int | None
    ) -> None:
        now = self._now()
        with self.database.transaction(immediate=True) as connection:
            attempt = connection.execute(
                "SELECT * FROM stage_attempts WHERE id = ? AND lease_token = ?",
                (attempt_id, lease_token),
            ).fetchone()
            if attempt is None:
                raise LeaseConflict("attempt lease does not match")
            stage = connection.execute(
                "SELECT status, attempt_count FROM run_stages WHERE run_id = ? AND stage_key = ?",
                (attempt["run_id"], attempt["stage_key"]),
            ).fetchone()
            if (
                attempt["status"] != "cancelling"
                or stage["status"] != "cancelling"
                or attempt["attempt_number"] != stage["attempt_count"]
            ):
                raise LeaseConflict("attempt is no longer the active cancellation")
            connection.execute(
                "UPDATE stage_attempts SET status = 'cancelled', exit_code = ?, ended_at = ? "
                "WHERE id = ?",
                (exit_code, now, attempt_id),
            )
            connection.execute(
                "UPDATE run_stages SET status = 'cancelled', message = 'Process stopped', "
                "updated_at = ?, completed_at = ? WHERE run_id = ? AND stage_key = ?",
                (now, now, attempt["run_id"], attempt["stage_key"]),
            )
            connection.execute(
                "UPDATE run_stages SET status = 'cancelled', "
                "message = 'Cancelled before execution', updated_at = ?, completed_at = ? "
                "WHERE run_id = ? AND status IN ('pending', 'queued')",
                (now, now, attempt["run_id"]),
            )
            connection.execute(
                "UPDATE runs SET status = 'cancelled', updated_at = ?, completed_at = ? "
                "WHERE id = ?",
                (now, now, attempt["run_id"]),
            )
            self._event(
                connection,
                run_id=attempt["run_id"],
                stage_key=attempt["stage_key"],
                severity="warning",
                code="process_cancelled",
                message="Underlying stage process exited after cancellation.",
                details={"exit_code": exit_code},
            )

    def mark_attempt_failed(
        self,
        attempt_id: str,
        lease_token: str,
        *,
        failure_code: str,
        message: str,
        exit_code: int | None = None,
        artifacts: Iterable[ArtifactRegistration] = (),
    ) -> None:
        self._mark_attempt_terminal(
            attempt_id,
            lease_token,
            attempt_status="failed",
            stage_status="failed",
            run_status="failed",
            failure_code=failure_code,
            message=message,
            exit_code=exit_code,
            artifacts=artifacts,
        )

    def mark_dependency_unavailable(
        self,
        attempt_id: str,
        lease_token: str,
        *,
        missing_dependencies: Sequence[str],
        artifacts: Iterable[ArtifactRegistration] = (),
    ) -> None:
        message = "Missing dependencies: " + ", ".join(missing_dependencies)
        self._mark_attempt_terminal(
            attempt_id,
            lease_token,
            attempt_status="dependency_unavailable",
            stage_status="dependency_unavailable",
            run_status="dependency_unavailable",
            failure_code="dependency_unavailable",
            message=message,
            exit_code=None,
            artifacts=artifacts,
        )

    def _mark_attempt_terminal(
        self,
        attempt_id: str,
        lease_token: str,
        *,
        attempt_status: str,
        stage_status: str,
        run_status: str,
        failure_code: str,
        message: str,
        exit_code: int | None,
        artifacts: Iterable[ArtifactRegistration] = (),
    ) -> None:
        now = self._now()
        with self.database.transaction(immediate=True) as connection:
            attempt = connection.execute(
                "SELECT a.*, s.input_fingerprint, r.source_state "
                "FROM stage_attempts a "
                "JOIN run_stages s ON s.run_id = a.run_id AND s.stage_key = a.stage_key "
                "JOIN runs r ON r.id = a.run_id "
                "WHERE a.id = ? AND a.lease_token = ?",
                (attempt_id, lease_token),
            ).fetchone()
            if attempt is None:
                raise LeaseConflict("attempt lease does not match")
            stage = connection.execute(
                "SELECT status, attempt_count FROM run_stages WHERE run_id = ? AND stage_key = ?",
                (attempt["run_id"], attempt["stage_key"]),
            ).fetchone()
            if (
                attempt["status"] not in {"claimed", "running"}
                or stage["status"] not in {"claimed", "running"}
                or attempt["attempt_number"] != stage["attempt_count"]
                or attempt["lease_expires_at"] < now
            ):
                raise LeaseConflict("attempt is no longer active")
            self._register_artifacts(connection, attempt, artifacts, now)
            connection.execute(
                "UPDATE stage_attempts SET status = ?, exit_code = ?, error_summary = ?, "
                "ended_at = ? WHERE id = ?",
                (attempt_status, exit_code, message, now, attempt_id),
            )
            connection.execute(
                "UPDATE run_stages SET status = ?, failure_code = ?, message = ?, "
                "updated_at = ?, completed_at = ? WHERE run_id = ? AND stage_key = ?",
                (
                    stage_status,
                    failure_code,
                    message,
                    now,
                    now,
                    attempt["run_id"],
                    attempt["stage_key"],
                ),
            )
            self._advance_graph(connection, attempt["run_id"], now, fallback_status=run_status)
            self._event(
                connection,
                run_id=attempt["run_id"],
                stage_key=attempt["stage_key"],
                severity="error" if run_status == "failed" else "warning",
                code=failure_code,
                message=message,
            )

    def complete_stage(
        self,
        attempt_id: str,
        lease_token: str,
        artifacts: Iterable[ArtifactRegistration] = (),
        result_bundle: dict[str, Any] | None = None,
    ) -> StageRecord:
        with self.database.transaction(immediate=True) as connection:
            attempt = connection.execute(
                "SELECT a.*, s.input_fingerprint, s.ordinal, r.source_state, "
                "r.cancel_requested_at FROM stage_attempts a "
                "JOIN run_stages s ON s.run_id = a.run_id AND s.stage_key = a.stage_key "
                "JOIN runs r ON r.id = a.run_id WHERE a.id = ?",
                (attempt_id,),
            ).fetchone()
            if attempt is None or attempt["lease_token"] != lease_token:
                raise LeaseConflict("attempt lease does not match")
            if attempt["status"] == "completed":
                return self.get_stage(attempt["run_id"], attempt["stage_key"])
            if attempt["status"] not in {"claimed", "running"}:
                raise LeaseConflict(f"attempt cannot complete from {attempt['status']}")

            now = self._now()
            stage = connection.execute(
                "SELECT status, attempt_count FROM run_stages WHERE run_id = ? AND stage_key = ?",
                (attempt["run_id"], attempt["stage_key"]),
            ).fetchone()
            if (
                stage["status"] not in {"claimed", "running"}
                or attempt["attempt_number"] != stage["attempt_count"]
                or attempt["lease_expires_at"] < now
                or attempt["cancel_requested_at"] is not None
            ):
                raise LeaseConflict("attempt is no longer active")
            self._register_artifacts(connection, attempt, artifacts, now)

            if result_bundle is not None:
                self._ingest_result_bundle(
                    connection,
                    run_id=attempt["run_id"],
                    stage_key=attempt["stage_key"],
                    bundle=result_bundle,
                )

            connection.execute(
                "UPDATE stage_attempts SET status = 'completed', ended_at = ? WHERE id = ?",
                (now, attempt_id),
            )
            connection.execute(
                "UPDATE run_stages SET status = 'completed', message = 'Stage completed', "
                "updated_at = ?, completed_at = ? WHERE run_id = ? AND stage_key = ?",
                (now, now, attempt["run_id"], attempt["stage_key"]),
            )
            if attempt["cancel_requested_at"] is not None:
                connection.execute(
                    "UPDATE run_stages SET status = 'cancelled', "
                    "message = 'Cancelled before claim', "
                    "updated_at = ?, completed_at = ? "
                    "WHERE run_id = ? AND status IN ('pending', 'queued')",
                    (now, now, attempt["run_id"]),
                )
                connection.execute(
                    "UPDATE runs SET status = 'cancelled', updated_at = ?, completed_at = ? "
                    "WHERE id = ?",
                    (now, now, attempt["run_id"]),
                )
            else:
                self._advance_graph(connection, attempt["run_id"], now)
            self._event(
                connection,
                run_id=attempt["run_id"],
                stage_key=attempt["stage_key"],
                severity="info",
                code="stage_completed",
                message="Stage completed with canonical artifacts registered.",
            )
            stage_row = connection.execute(
                "SELECT * FROM run_stages WHERE run_id = ? AND stage_key = ?",
                (attempt["run_id"], attempt["stage_key"]),
            ).fetchone()
            return self._stage_from_row(stage_row)

    @staticmethod
    def _register_artifacts(
        connection: sqlite3.Connection,
        attempt: sqlite3.Row,
        artifacts: Iterable[ArtifactRegistration],
        now: str,
    ) -> None:
        for artifact in artifacts:
            if artifact.input_fingerprint != attempt["input_fingerprint"]:
                raise ArtifactConflict("artifact fingerprint does not match its stage")
            existing = connection.execute(
                "SELECT * FROM artifacts WHERE run_id = ? AND stage_key = ? "
                "AND logical_name = ? AND input_fingerprint = ?",
                (
                    attempt["run_id"],
                    attempt["stage_key"],
                    artifact.logical_name,
                    artifact.input_fingerprint,
                ),
            ).fetchone()
            if existing is not None:
                identity = (
                    existing["sha256"],
                    existing["size_bytes"],
                    existing["relative_path"],
                )
                proposed = (artifact.sha256, artifact.size_bytes, artifact.relative_path)
                if identity != proposed:
                    raise ArtifactConflict(
                        "canonical artifact key already contains different content"
                    )
                continue
            connection.execute(
                "INSERT INTO artifacts "
                "(id, run_id, stage_key, logical_name, relative_path, mime_type, "
                "size_bytes, sha256, source_state, schema_version, input_fingerprint, "
                "metadata_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid4().hex,
                    attempt["run_id"],
                    attempt["stage_key"],
                    artifact.logical_name,
                    artifact.relative_path,
                    artifact.mime_type,
                    artifact.size_bytes,
                    artifact.sha256,
                    attempt["source_state"],
                    artifact.schema_version,
                    artifact.input_fingerprint,
                    _json(artifact.metadata),
                    now,
                ),
            )

    def _advance_graph(
        self,
        connection: sqlite3.Connection,
        run_id: str,
        now: str,
        *,
        fallback_status: str = "partial",
    ) -> None:
        rows = connection.execute(
            "SELECT * FROM run_stages WHERE run_id = ? ORDER BY ordinal", (run_id,)
        ).fetchall()
        by_key = {row["stage_key"]: row for row in rows}
        changed = True
        while changed:
            changed = False
            for stage_key, row in list(by_key.items()):
                if row["status"] != "pending":
                    continue
                if stage_key == "report":
                    other = [item for key, item in by_key.items() if key != "report"]
                    if other and not all(
                        item["status"] in TERMINAL_STAGE_STATUSES for item in other
                    ):
                        continue
                    status, message = "queued", "Ready to assemble available evidence"
                else:
                    dependencies = connection.execute(
                        "SELECT upstream_stage_key FROM stage_dependencies "
                        "WHERE run_id = ? AND stage_key = ?",
                        (run_id, stage_key),
                    ).fetchall()
                    dependency_rows = [by_key[item["upstream_stage_key"]] for item in dependencies]
                    if any(item["status"] in NEGATIVE_STAGE_STATUSES for item in dependency_rows):
                        status, message = (
                            "not_applicable",
                            "Required upstream stage did not complete",
                        )
                    elif all(item["status"] == "completed" for item in dependency_rows):
                        status, message = "queued", "Ready to claim"
                    else:
                        continue
                connection.execute(
                    "UPDATE run_stages SET status = ?, message = ?, updated_at = ?, "
                    "completed_at = CASE WHEN ? = 'not_applicable' THEN ? ELSE completed_at END "
                    "WHERE id = ?",
                    (status, message, now, status, now, row["id"]),
                )
                by_key[stage_key] = connection.execute(
                    "SELECT * FROM run_stages WHERE id = ?", (row["id"],)
                ).fetchone()
                changed = True

        statuses = [row["status"] for row in by_key.values()]
        active = {"claimed", "running", "cancelling"}
        if any(status in active for status in statuses):
            run_status, completed_at = "running", None
        elif any(status in {"queued", "pending"} for status in statuses):
            run_status, completed_at = "queued", None
        elif all(status == "completed" for status in statuses):
            run_status, completed_at = "completed", now
        elif "report" in by_key and by_key["report"]["status"] == "completed":
            run_status, completed_at = "partial", now
        else:
            run_status, completed_at = fallback_status, now
        connection.execute(
            "UPDATE runs SET status = ?, updated_at = ?, completed_at = ? WHERE id = ?",
            (run_status, now, completed_at, run_id),
        )

    def _ingest_result_bundle(
        self,
        connection: sqlite3.Connection,
        *,
        run_id: str,
        stage_key: str,
        bundle: dict[str, Any],
    ) -> None:
        if bundle.get("schema_version") != "1.0" or bundle.get("stage_key") != stage_key:
            raise ArtifactConflict("result bundle schema or stage does not match completion")
        if stage_key == "validate":
            connection.execute(
                "UPDATE runs SET detected_assembly = ?, validated_record_count = ? WHERE id = ?",
                (
                    bundle.get("detected_assembly"),
                    int(bundle["record_count"]),
                    run_id,
                ),
            )
        elif stage_key == "join":
            connection.execute("DELETE FROM variant_records WHERE run_id = ?", (run_id,))
            for row in bundle.get("variants", []):
                connection.execute(
                    "INSERT INTO variant_records "
                    "(run_id, variant_id, source_ordinal, chrom, position, source_ref, "
                    "source_alt, vcf_ref, vcf_alt, gene, consequence, impact, coding_change, "
                    "protein_change, variant_type, embedding_distance, within_sample_percentile, "
                    "score_rank, annotated, scored, gene_selected, go_linked, dgidb_matched, "
                    "legacy_subset, unscored_reason) VALUES "
                    "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        row["variant_id"],
                        row["source_ordinal"],
                        row["chrom"],
                        row["position"],
                        row["source_ref"],
                        row["source_alt"],
                        row["vcf_ref"],
                        row["vcf_alt"],
                        row.get("gene"),
                        row.get("consequence"),
                        row.get("impact"),
                        row.get("coding_change"),
                        row.get("protein_change"),
                        row["variant_type"],
                        row.get("embedding_distance"),
                        row.get("within_sample_percentile"),
                        row.get("score_rank"),
                        int(bool(row.get("annotated"))),
                        int(bool(row.get("scored"))),
                        int(bool(row.get("gene_selected"))),
                        int(bool(row.get("go_linked"))),
                        int(bool(row.get("dgidb_matched"))),
                        int(bool(row.get("legacy_subset"))),
                        row.get("unscored_reason"),
                    ),
                )
        elif stage_key == "enrichment":
            connection.execute("DELETE FROM enrichment_terms WHERE run_id = ?", (run_id,))
            connection.execute("DELETE FROM enrichment_term_genes WHERE run_id = ?", (run_id,))
            connection.execute("DELETE FROM gene_pathways WHERE run_id = ?", (run_id,))
            for row in bundle.get("terms", []):
                connection.execute(
                    "INSERT INTO enrichment_terms VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        row["display_rank"],
                        row["library"],
                        row["term"],
                        row.get("go_id", ""),
                        row["gene"],
                        row["overlap_numerator"],
                        row["overlap_denominator"],
                        row.get("raw_p"),
                        row["adjusted_p"],
                        row.get("combined_score"),
                        int(bool(row["is_significant"])),
                    ),
                )
                for term_order, gene in enumerate(row.get("genes", [row["gene"]])):
                    if gene:
                        connection.execute(
                            "INSERT INTO enrichment_term_genes "
                            "(run_id, display_rank, gene, term_order) VALUES (?, ?, ?, ?)",
                            (run_id, row["display_rank"], gene, term_order),
                        )
            for gene, terms in bundle.get("gene_pathways", {}).items():
                for term_order, term in enumerate(terms[:3]):
                    connection.execute(
                        "INSERT INTO gene_pathways (run_id, gene, term_order, term) "
                        "VALUES (?, ?, ?, ?)",
                        (run_id, gene, term_order, term),
                    )
            selected = set(bundle.get("selected_genes", []))
            linked = set(bundle.get("go_linked_genes", []))
            connection.execute(
                "UPDATE variant_records SET gene_selected = CASE WHEN gene IN "
                "(SELECT value FROM json_each(?)) THEN 1 ELSE 0 END, "
                "go_linked = CASE WHEN gene IN (SELECT value FROM json_each(?)) "
                "THEN 1 ELSE 0 END WHERE run_id = ?",
                (_json(sorted(selected)), _json(sorted(linked)), run_id),
            )
        elif stage_key == "interactions":
            connection.execute("DELETE FROM interaction_records WHERE run_id = ?", (run_id,))
            for row in bundle.get("records", []):
                connection.execute(
                    "INSERT INTO interaction_records "
                    "(id, run_id, gene, drug_name, interaction_score, interaction_types_json, "
                    "sources_json, unavailable_fields_json, source_state) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, '[]', 'live_run')",
                    (
                        uuid4().hex,
                        run_id,
                        row["gene"],
                        row["drug_name"],
                        row.get("interaction_score"),
                        _json(row.get("interaction_types", [])),
                        _json(row.get("sources", [])),
                    ),
                )
            summary = bundle["summary"]
            connection.execute(
                "INSERT OR REPLACE INTO interaction_summaries VALUES (?, ?, ?, ?, 1, NULL)",
                (
                    run_id,
                    _json(summary["matched_genes"]),
                    summary["recorded_interaction_count"],
                    _json(summary["displayed_results"]),
                ),
            )
            connection.execute(
                "UPDATE variant_records SET dgidb_matched = CASE WHEN gene IN "
                "(SELECT value FROM json_each(?)) THEN 1 ELSE 0 END WHERE run_id = ?",
                (_json(summary["matched_genes"]), run_id),
            )

    def request_cancel(self, run_id: str) -> bool:
        with self.database.transaction(immediate=True) as connection:
            run = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if run is None:
                raise KeyError(run_id)
            if run["read_only"]:
                raise RepositoryError("archived runs are read-only")
            if run["status"] in TERMINAL_RUN_STATUSES:
                return False
            now = self._now()
            connection.execute(
                "UPDATE runs SET cancel_requested_at = COALESCE(cancel_requested_at, ?), "
                "updated_at = ? WHERE id = ?",
                (now, now, run_id),
            )
            connection.execute(
                "UPDATE run_stages SET status = 'cancelling', "
                "message = 'Cancellation requested; stopping process', updated_at = ? "
                "WHERE run_id = ? AND status IN ('claimed', 'running')",
                (now, run_id),
            )
            connection.execute(
                "UPDATE stage_attempts SET status = 'cancelling' "
                "WHERE run_id = ? AND status IN ('claimed', 'running')",
                (run_id,),
            )
            active = connection.execute(
                "SELECT 1 FROM stage_attempts WHERE run_id = ? AND status = 'cancelling' LIMIT 1",
                (run_id,),
            ).fetchone()
            if active is None:
                connection.execute(
                    "UPDATE run_stages SET status = 'cancelled', "
                    "message = 'Cancelled before process launch', updated_at = ?, completed_at = ? "
                    "WHERE run_id = ? AND status IN ('pending', 'queued')",
                    (now, now, run_id),
                )
                connection.execute(
                    "UPDATE runs SET status = 'cancelled', updated_at = ?, completed_at = ? "
                    "WHERE id = ?",
                    (now, now, run_id),
                )
            self._event(
                connection,
                run_id=run_id,
                stage_key=None,
                severity="warning",
                code="cancel_requested",
                message="Cancellation requested; terminal status awaits process exit.",
            )
            return run["cancel_requested_at"] is None

    def retry_run(self, run_id: str) -> RunRecord:
        with self.database.transaction(immediate=True) as connection:
            run = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if run is None:
                raise KeyError(run_id)
            if run["read_only"]:
                raise RepositoryError("archived runs cannot be retried")
            if run["status"] not in {
                "queued",
                "running",
                "failed",
                "partial",
                "dependency_unavailable",
            }:
                raise RepositoryError(f"run in status {run['status']} is not retryable")
            stage = connection.execute(
                "SELECT * FROM run_stages WHERE run_id = ? "
                "AND status IN ('failed', 'interrupted', 'dependency_unavailable') "
                "ORDER BY ordinal LIMIT 1",
                (run_id,),
            ).fetchone()
            if stage is None or int(stage["attempt_count"]) >= int(stage["max_attempts"]):
                raise RepositoryError("no stage is eligible for retry")
            active = connection.execute(
                "SELECT 1 FROM run_stages WHERE run_id = ? "
                "AND status IN ('claimed', 'running', 'cancelling') LIMIT 1",
                (run_id,),
            ).fetchone()
            if active is not None:
                raise RepositoryError("cannot retry while another stage process is active")
            now = self._now()
            connection.execute(
                "UPDATE run_stages SET status = 'queued', failure_code = NULL, "
                "message = 'Retry requested', updated_at = ?, completed_at = NULL "
                "WHERE id = ?",
                (now, stage["id"]),
            )
            connection.execute(
                "WITH RECURSIVE descendants(stage_key) AS ("
                "SELECT stage_key FROM stage_dependencies "
                "WHERE run_id = ? AND upstream_stage_key = ? "
                "UNION SELECT d.stage_key FROM stage_dependencies d "
                "JOIN descendants x ON d.upstream_stage_key = x.stage_key "
                "WHERE d.run_id = ?) "
                "UPDATE run_stages SET status = 'pending', failure_code = NULL, "
                "message = 'Waiting for upstream retry', updated_at = ?, completed_at = NULL "
                "WHERE run_id = ? AND stage_key IN (SELECT stage_key FROM descendants) "
                "AND status IN ('not_applicable', 'queued')",
                (run_id, stage["stage_key"], run_id, now, run_id),
            )
            if stage["stage_key"] != "report":
                report = connection.execute(
                    "SELECT input_fingerprint FROM run_stages "
                    "WHERE run_id = ? AND stage_key = 'report'",
                    (run_id,),
                ).fetchone()
                if report is not None:
                    new_fingerprint = hashlib.sha256(
                        f"{report['input_fingerprint']}:{stage['stage_key']}:"
                        f"{stage['attempt_count']}".encode()
                    ).hexdigest()
                    connection.execute(
                        "UPDATE run_stages SET status = 'pending', failure_code = NULL, "
                        "message = 'Waiting for revised evidence', input_fingerprint = ?, "
                        "updated_at = ?, completed_at = NULL "
                        "WHERE run_id = ? AND stage_key = 'report'",
                        (new_fingerprint, now, run_id),
                    )
            connection.execute(
                "UPDATE runs SET status = 'queued', cancel_requested_at = NULL, "
                "updated_at = ?, completed_at = NULL WHERE id = ?",
                (now, run_id),
            )
            self._event(
                connection,
                run_id=run_id,
                stage_key=stage["stage_key"],
                severity="info",
                code="retry_requested",
                message="Eligible stage requeued with its original fingerprint.",
            )
            updated = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._run_from_row(updated)

    def set_detected_assembly(self, run_id: str, detected_assembly: str | None) -> None:
        with self.database.transaction(immediate=True) as connection:
            connection.execute(
                "UPDATE runs SET detected_assembly = ?, updated_at = ? "
                "WHERE id = ? AND detected_assembly IS NOT ?",
                (detected_assembly, self._now(), run_id, detected_assembly),
            )

    def recover_expired_attempts(
        self, *, recoverable_attempt_ids: set[str] | None = None
    ) -> list[str]:
        now = self._now()
        recovered: list[str] = []
        with self.database.transaction(immediate=True) as connection:
            attempts = connection.execute(
                "SELECT a.*, r.cancel_requested_at, s.max_attempts, s.status AS stage_status "
                "FROM stage_attempts a JOIN runs r ON r.id = a.run_id "
                "JOIN run_stages s ON s.run_id = a.run_id AND s.stage_key = a.stage_key "
                "WHERE a.status IN ('claimed', 'running', 'cancelling') "
                "AND a.lease_expires_at < ? ORDER BY a.started_at",
                (now,),
            ).fetchall()
            for attempt in attempts:
                if (
                    recoverable_attempt_ids is not None
                    and attempt["id"] not in recoverable_attempt_ids
                ):
                    continue
                if attempt["cancel_requested_at"] is not None:
                    connection.execute(
                        "UPDATE run_stages SET status = 'cancelling', "
                        "message = 'Cancellation pending process verification', updated_at = ? "
                        "WHERE run_id = ? AND stage_key = ?",
                        (now, attempt["run_id"], attempt["stage_key"]),
                    )
                    continue
                connection.execute(
                    "UPDATE stage_attempts SET status = 'interrupted', ended_at = ?, "
                    "error_summary = 'Worker lease expired' WHERE id = ?",
                    (now, attempt["id"]),
                )
                if attempt["stage_status"] == "completed":
                    continue
                if int(attempt["attempt_number"]) < int(attempt["max_attempts"]):
                    connection.execute(
                        "UPDATE run_stages SET status = 'queued', "
                        "message = 'Interrupted attempt recovered; ready to retry', updated_at = ? "
                        "WHERE run_id = ? AND stage_key = ?",
                        (now, attempt["run_id"], attempt["stage_key"]),
                    )
                    connection.execute(
                        "UPDATE runs SET status = 'queued', updated_at = ? WHERE id = ?",
                        (now, attempt["run_id"]),
                    )
                    recovered.append(attempt["id"])
                else:
                    connection.execute(
                        "UPDATE run_stages SET status = 'failed', "
                        "failure_code = 'retry_exhausted', "
                        "message = 'Interrupted attempt exhausted retry policy', updated_at = ? "
                        "WHERE run_id = ? AND stage_key = ?",
                        (now, attempt["run_id"], attempt["stage_key"]),
                    )
                    connection.execute(
                        "UPDATE runs SET status = 'failed', updated_at = ?, completed_at = ? "
                        "WHERE id = ?",
                        (now, now, attempt["run_id"]),
                    )
                    self._advance_graph(
                        connection, attempt["run_id"], now, fallback_status="failed"
                    )
                self._event(
                    connection,
                    run_id=attempt["run_id"],
                    stage_key=attempt["stage_key"],
                    severity="warning",
                    code="attempt_interrupted",
                    message="Expired worker lease was recovered safely.",
                    details={"attempt_id": attempt["id"]},
                )
        return recovered

    def get_run(self, run_id: str) -> RunRecord:
        connection = self.database.connect()
        try:
            row = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            return self._run_from_row(row)
        finally:
            connection.close()

    def find_run_by_idempotency_key(self, idempotency_key: str) -> RunRecord | None:
        connection = self.database.connect()
        try:
            row = connection.execute(
                "SELECT * FROM runs WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            return None if row is None else self._run_from_row(row)
        finally:
            connection.close()

    def get_stage(self, run_id: str, stage_key: str) -> StageRecord:
        connection = self.database.connect()
        try:
            row = connection.execute(
                "SELECT * FROM run_stages WHERE run_id = ? AND stage_key = ?",
                (run_id, stage_key),
            ).fetchone()
            if row is None:
                raise KeyError((run_id, stage_key))
            return self._stage_from_row(row)
        finally:
            connection.close()

    def list_stages(self, run_id: str) -> list[StageRecord]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT * FROM run_stages WHERE run_id = ? ORDER BY ordinal", (run_id,)
            ).fetchall()
            return [self._stage_from_row(row) for row in rows]
        finally:
            connection.close()

    def list_stage_dependencies(self, run_id: str, stage_key: str) -> list[str]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT upstream_stage_key FROM stage_dependencies "
                "WHERE run_id = ? AND stage_key = ? ORDER BY upstream_stage_key",
                (run_id, stage_key),
            ).fetchall()
            return [row["upstream_stage_key"] for row in rows]
        finally:
            connection.close()

    def get_active_attempt(self, run_id: str) -> AttemptRecord | None:
        connection = self.database.connect()
        try:
            row = connection.execute(
                "SELECT * FROM stage_attempts WHERE run_id = ? "
                "AND status IN ('claimed', 'running', 'cancelling') "
                "ORDER BY started_at DESC LIMIT 1",
                (run_id,),
            ).fetchone()
            return None if row is None else self._attempt_from_row(row)
        finally:
            connection.close()

    def list_expired_active_attempts(self) -> list[AttemptRecord]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT * FROM stage_attempts "
                "WHERE status IN ('claimed', 'running', 'cancelling') "
                "AND lease_expires_at < ? ORDER BY started_at",
                (self._now(),),
            ).fetchall()
            return [self._attempt_from_row(row) for row in rows]
        finally:
            connection.close()

    def get_attempt(self, attempt_id: str) -> AttemptRecord:
        connection = self.database.connect()
        try:
            row = connection.execute(
                "SELECT * FROM stage_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
            if row is None:
                raise KeyError(attempt_id)
            return self._attempt_from_row(row)
        finally:
            connection.close()

    def list_artifacts(self, run_id: str) -> list[ArtifactRecord]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT * FROM artifacts WHERE run_id = ? ORDER BY created_at, logical_name",
                (run_id,),
            ).fetchall()
            return [
                ArtifactRecord(
                    id=row["id"],
                    run_id=row["run_id"],
                    stage_key=row["stage_key"],
                    logical_name=row["logical_name"],
                    relative_path=row["relative_path"],
                    mime_type=row["mime_type"],
                    size_bytes=row["size_bytes"],
                    sha256=row["sha256"],
                    source_state=row["source_state"],
                    schema_version=row["schema_version"],
                    input_fingerprint=row["input_fingerprint"],
                    metadata=json.loads(row["metadata_json"]),
                    created_at=row["created_at"],
                )
                for row in rows
            ]
        finally:
            connection.close()

    def get_artifact(self, run_id: str, artifact_id: str) -> ArtifactRecord:
        artifacts = [
            artifact for artifact in self.list_artifacts(run_id) if artifact.id == artifact_id
        ]
        if not artifacts:
            raise KeyError((run_id, artifact_id))
        return artifacts[0]

    def get_run_counts(self, run_id: str) -> dict[str, int]:
        run = self.get_run(run_id)
        if run.source_state == "archived_demo":
            counts = load_archived_fixture().manifest.reported_counts
            return {
                "input_records": counts.input_records,
                "annotated_records": counts.annotated_records,
                "scored_snvs": counts.scored_snvs,
                "unscored_insertions": counts.unscored_insertions,
                "selected_genes": counts.selected_genes,
                "go_linked_rows": counts.go_linked_rows,
                "dgidb_matched_genes": counts.dgidb_matched_genes,
                "dgidb_interaction_records": counts.dgidb_interaction_records,
            }
        connection = self.database.connect()
        try:
            row = connection.execute(
                "SELECT COUNT(*) AS input_records, SUM(annotated) AS annotated_records, "
                "SUM(scored) AS scored_snvs, "
                "SUM(CASE WHEN variant_type = 'insertion' AND scored = 0 THEN 1 ELSE 0 END) "
                "AS unscored_insertions, "
                "COUNT(DISTINCT CASE WHEN gene_selected = 1 THEN gene END) AS selected_genes, "
                "SUM(go_linked) AS go_linked_rows, "
                "COUNT(DISTINCT CASE WHEN dgidb_matched = 1 THEN gene END) "
                "AS dgidb_matched_genes "
                "FROM variant_records WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            summary = connection.execute(
                "SELECT recorded_interaction_count FROM interaction_summaries WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return {
                "input_records": int(row["input_records"] or run.validated_record_count or 0),
                "annotated_records": int(row["annotated_records"] or 0),
                "scored_snvs": int(row["scored_snvs"] or 0),
                "unscored_insertions": int(row["unscored_insertions"] or 0),
                "selected_genes": int(row["selected_genes"] or 0),
                "go_linked_rows": int(row["go_linked_rows"] or 0),
                "dgidb_matched_genes": int(row["dgidb_matched_genes"] or 0),
                "dgidb_interaction_records": int(
                    summary["recorded_interaction_count"] if summary else 0
                ),
            }
        finally:
            connection.close()

    def list_variants(
        self,
        run_id: str,
        *,
        page: int,
        page_size: int,
        query: str | None = None,
        impact: str | None = None,
        stage: str | None = None,
        subset: str = "complete",
        sort: str = "score_desc",
    ) -> tuple[list[dict[str, Any]], int]:
        clauses = ["run_id = ?"]
        values: list[Any] = [run_id]
        if query:
            clauses.append(
                "(gene LIKE ? ESCAPE '\\' OR protein_change LIKE ? ESCAPE '\\' "
                "OR (chrom || ':' || position) LIKE ? ESCAPE '\\')"
            )
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            values.extend([pattern, pattern, pattern])
        if impact:
            clauses.append("impact = ?")
            values.append(impact)
        stage_columns = {
            "annotated": "annotated",
            "scored": "scored",
            "selected": "gene_selected",
            "go_linked": "go_linked",
            "dgidb_matched": "dgidb_matched",
        }
        if stage:
            if stage not in stage_columns:
                raise ValueError("unsupported stage filter")
            clauses.append(f"{stage_columns[stage]} = 1")
        if subset == "legacy":
            clauses.append("legacy_subset = 1")
        elif subset != "complete":
            raise ValueError("unsupported subset")
        order_by = {
            "score_desc": "embedding_distance IS NULL, embedding_distance DESC, source_ordinal",
            "score_asc": "embedding_distance IS NULL, embedding_distance ASC, source_ordinal",
            "source": "source_ordinal",
            "gene": "gene COLLATE NOCASE, source_ordinal",
            "position": "chrom COLLATE NOCASE, position, source_ordinal",
        }.get(sort)
        if order_by is None:
            raise ValueError("unsupported sort")
        where = " AND ".join(clauses)
        connection = self.database.connect()
        try:
            count_row = connection.execute(
                f"SELECT COUNT(*) AS count FROM variant_records WHERE {where}", values
            ).fetchone()
            rows = connection.execute(
                f"SELECT * FROM variant_records WHERE {where} ORDER BY {order_by} LIMIT ? OFFSET ?",
                (*values, page_size, (page - 1) * page_size),
            ).fetchall()
            return [dict(row) for row in rows], int(count_row["count"])
        finally:
            connection.close()

    def list_enrichment_terms(self, run_id: str) -> list[dict[str, Any]]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT * FROM enrichment_terms WHERE run_id = ? ORDER BY display_rank",
                (run_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def list_enrichment_gene_terms(self, run_id: str) -> list[dict[str, Any]]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT g.gene, t.term, t.display_rank FROM enrichment_term_genes g "
                "JOIN enrichment_terms t ON t.run_id = g.run_id "
                "AND t.display_rank = g.display_rank WHERE g.run_id = ? "
                "AND t.is_significant = 1 ORDER BY t.display_rank, g.term_order",
                (run_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def list_gene_pathways(self, run_id: str) -> list[dict[str, Any]]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT gene, term, term_order FROM gene_pathways "
                "WHERE run_id = ? ORDER BY gene, term_order",
                (run_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def list_events(self, run_id: str) -> list[dict[str, Any]]:
        connection = self.database.connect()
        try:
            rows = connection.execute(
                "SELECT * FROM stage_events WHERE run_id = ? ORDER BY sequence", (run_id,)
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def count_runs(self, *, source_state: str | None = None) -> int:
        return self._count("runs", source_state=source_state)

    def count_variants(self, run_id: str) -> int:
        return self._count("variant_records", run_id=run_id)

    def count_enrichment_terms(self, run_id: str) -> int:
        return self._count("enrichment_terms", run_id=run_id)

    def count_interaction_records(self, run_id: str) -> int:
        return self._count("interaction_records", run_id=run_id)

    def _count(self, table: str, **filters: str) -> int:
        allowed = {
            "runs",
            "variant_records",
            "enrichment_terms",
            "interaction_records",
        }
        if table not in allowed:
            raise ValueError("unsupported count table")
        clauses = [f"{key} = ?" for key in filters]
        sql = f"SELECT COUNT(*) AS count FROM {table}"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        connection = self.database.connect()
        try:
            row = connection.execute(sql, tuple(filters.values())).fetchone()
            return int(row["count"])
        finally:
            connection.close()

    def get_interaction_summary(self, run_id: str) -> dict[str, Any]:
        connection = self.database.connect()
        try:
            row = connection.execute(
                "SELECT * FROM interaction_summaries WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            return {
                "matched_genes": json.loads(row["matched_genes_json"]),
                "recorded_interaction_count": row["recorded_interaction_count"],
                "displayed_results": json.loads(row["displayed_results_json"]),
                "raw_records_available": bool(row["raw_records_available"]),
                "raw_records_unavailable_reason": row["raw_records_unavailable_reason"],
            }
        finally:
            connection.close()

    def seed_archived_fixture(self) -> None:
        fixture = load_archived_fixture()
        manifest = fixture.manifest
        with self.database.transaction(immediate=True) as connection:
            exists = connection.execute(
                "SELECT 1 FROM runs WHERE id = ?", (manifest.archived_run_id,)
            ).fetchone()
            if exists is not None:
                return
            now = self._now()
            connection.execute(
                "INSERT INTO runs "
                "(id, source_state, status, sample_id, display_name, declared_assembly, "
                "detected_assembly, scientific_profile, engine_version, created_at, "
                "updated_at, completed_at, known_issues_json, dependency_snapshot_json, read_only) "
                "VALUES (?, 'archived_demo', 'completed', ?, ?, ?, ?, ?, 'archived-notebook', "
                "?, ?, ?, ?, '{}', 1)",
                (
                    manifest.archived_run_id,
                    manifest.sample_id,
                    manifest.display_name,
                    manifest.input_header_assembly,
                    manifest.source_table_assembly_label,
                    manifest.scientific_profile,
                    now,
                    now,
                    now,
                    _json(manifest.known_issues),
                ),
            )
            for ordinal, stage_key in enumerate(STAGE_KEYS):
                fingerprint = hashlib.sha256(
                    f"{manifest.source_notebook_sha256}:{stage_key}".encode()
                ).hexdigest()
                connection.execute(
                    "INSERT INTO run_stages "
                    "(run_id, stage_key, ordinal, status, input_fingerprint, message, "
                    "created_at, updated_at, completed_at) "
                    "VALUES (?, ?, ?, 'completed', ?, 'Archived notebook output', ?, ?, ?)",
                    (
                        manifest.archived_run_id,
                        stage_key,
                        ordinal,
                        fingerprint,
                        now,
                        now,
                        now,
                    ),
                )
            for variant in fixture.variants:
                data = variant.model_dump()
                connection.execute(
                    "INSERT INTO variant_records "
                    "(run_id, variant_id, source_ordinal, chrom, position, source_ref, "
                    "source_alt, vcf_ref, vcf_alt, gene, consequence, impact, coding_change, "
                    "protein_change, variant_type, embedding_distance, within_sample_percentile, "
                    "score_rank, annotated, scored, gene_selected, go_linked, dgidb_matched, "
                    "legacy_subset, unscored_reason) VALUES "
                    "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        manifest.archived_run_id,
                        data["variant_id"],
                        data["source_ordinal"],
                        data["chrom"],
                        data["position"],
                        data["source_ref"],
                        data["source_alt"],
                        data["vcf_ref"],
                        data["vcf_alt"],
                        data["gene"],
                        data["consequence"],
                        data["impact"],
                        data["coding_change"],
                        data["protein_change"],
                        data["variant_type"],
                        data["embedding_distance"],
                        data["within_sample_percentile"],
                        data["score_rank"],
                        int(data["annotated"]),
                        int(data["scored"]),
                        int(data["gene_selected"]),
                        int(data["go_linked"]),
                        int(data["dgidb_matched"]),
                        int(data["legacy_subset"]),
                        data["unscored_reason"],
                    ),
                )
            for term in fixture.enrichment_terms:
                data = term.model_dump()
                connection.execute(
                    "INSERT INTO enrichment_terms VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        manifest.archived_run_id,
                        data["display_rank"],
                        data["library"],
                        data["term"],
                        data["go_id"],
                        data["gene"],
                        data["overlap_numerator"],
                        data["overlap_denominator"],
                        data["raw_p"],
                        data["adjusted_p"],
                        data["combined_score"],
                        int(data["is_significant"]),
                    ),
                )
                connection.execute(
                    "INSERT INTO enrichment_term_genes "
                    "(run_id, display_rank, gene, term_order) VALUES (?, ?, ?, 0)",
                    (manifest.archived_run_id, data["display_rank"], data["gene"]),
                )
            summary = fixture.interactions
            connection.execute(
                "INSERT INTO interaction_summaries VALUES (?, ?, ?, ?, 0, ?)",
                (
                    manifest.archived_run_id,
                    _json(summary.matched_genes),
                    summary.recorded_interaction_count,
                    _json([item.model_dump() for item in summary.displayed_results]),
                    summary.raw_records_unavailable_reason,
                ),
            )
            self._event(
                connection,
                run_id=manifest.archived_run_id,
                stage_key=None,
                severity="warning",
                code="archived_fixture_seeded",
                message="Read-only provisional archived demonstration loaded.",
            )

    @staticmethod
    def _run_from_row(row: sqlite3.Row) -> RunRecord:
        return RunRecord(
            id=row["id"],
            source_state=row["source_state"],
            status=row["status"],
            sample_id=row["sample_id"],
            display_name=row["display_name"],
            declared_assembly=row["declared_assembly"],
            detected_assembly=row["detected_assembly"],
            scientific_profile=row["scientific_profile"],
            variant_origin=row["variant_origin"],
            reference_sha256=row["reference_sha256"],
            idempotency_key=row["idempotency_key"],
            input_sha256=row["input_sha256"],
            config_sha256=row["config_sha256"],
            engine_version=row["engine_version"],
            cancel_requested_at=row["cancel_requested_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
            known_issues=json.loads(row["known_issues_json"]),
            dependency_snapshot=json.loads(row["dependency_snapshot_json"]),
            validated_record_count=row["validated_record_count"],
            read_only=bool(row["read_only"]),
        )

    @staticmethod
    def _stage_from_row(row: sqlite3.Row) -> StageRecord:
        return StageRecord(
            run_id=row["run_id"],
            stage_key=row["stage_key"],
            ordinal=row["ordinal"],
            status=row["status"],
            attempt_count=row["attempt_count"],
            max_attempts=row["max_attempts"],
            input_fingerprint=row["input_fingerprint"],
            failure_code=row["failure_code"],
            message=row["message"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )

    @staticmethod
    def _attempt_from_row(row: sqlite3.Row) -> AttemptRecord:
        return AttemptRecord(
            id=row["id"],
            run_id=row["run_id"],
            stage_key=row["stage_key"],
            attempt_number=row["attempt_number"],
            status=row["status"],
            lease_owner=row["lease_owner"],
            lease_token=row["lease_token"],
            lease_expires_at=row["lease_expires_at"],
            heartbeat_at=row["heartbeat_at"],
            process_pid=row["process_pid"],
            process_group_id=row["process_group_id"],
            process_start_identity=row["process_start_identity"],
            exit_code=row["exit_code"],
            error_summary=row["error_summary"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
        )
