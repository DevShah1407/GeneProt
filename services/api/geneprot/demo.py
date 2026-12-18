"""A separate archived-demo upload identity, never a scientific run."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from geneprot.db import Database
from geneprot.vcf import VCFValidationResult

ARCHIVED_RUN_ID = "archived-tcga-cs-6668-01a"
NOTEBOOK_CAPTURE_SHA256 = "e0a3cbe228638ae19665f36470b87048b278371661963b2bead7d0a1f3b5db37"
NOTEBOOK_CAPTURE_SAMPLE = "TCGA-CS-6668-01A"
NOTEBOOK_CAPTURE_HEADER_SAMPLES = ("TCGA-CS-6668-01A", "TCGA-CS-6668-10A")
NOTEBOOK_CAPTURE_ASSEMBLY = "GRCh37"
NOTEBOOK_CAPTURE_RECORDS = 23


@dataclass(frozen=True)
class DemoSession:
    id: str
    input_sha256: str
    selected_sample: str | None
    header_samples: tuple[str, ...]
    header_assembly: str | None
    record_count: int
    identity_status: str

    def payload(self) -> dict[str, object]:
        return {
            "identityStatus": self.identity_status,
            "inputSha256": self.input_sha256,
            "selectedSample": self.selected_sample,
            "headerSamples": list(self.header_samples),
            "headerAssembly": self.header_assembly,
            "recordCount": self.record_count,
            "archivedRunId": ARCHIVED_RUN_ID,
            "identityBasis": (
                "complete VCF text captured in notebook cell 11; "
                "original file not independently authenticated"
                if self.identity_status == "notebook_capture_match"
                else "This upload does not match the notebook capture; "
                "archived results are not derived from it"
            ),
        }


def identify_demo_upload(payload: bytes, validation: VCFValidationResult) -> DemoSession:
    digest = hashlib.sha256(payload).hexdigest()
    samples = tuple(validation.sample_ids)
    selected = (
        NOTEBOOK_CAPTURE_SAMPLE
        if NOTEBOOK_CAPTURE_SAMPLE in samples
        else (samples[0] if samples else None)
    )
    matches_capture = (
        digest == NOTEBOOK_CAPTURE_SHA256
        and selected == NOTEBOOK_CAPTURE_SAMPLE
        and samples == NOTEBOOK_CAPTURE_HEADER_SAMPLES
        and validation.detected_assembly == NOTEBOOK_CAPTURE_ASSEMBLY
        and validation.record_count == NOTEBOOK_CAPTURE_RECORDS
    )
    return DemoSession(
        id=uuid4().hex,
        input_sha256=digest,
        selected_sample=selected,
        header_samples=samples,
        header_assembly=validation.detected_assembly,
        record_count=validation.record_count,
        identity_status="notebook_capture_match" if matches_capture else "unverified_preview",
    )


class DemoSessionStore:
    def __init__(self, database: Database) -> None:
        self.database = database

    def save(self, session: DemoSession) -> None:
        now = datetime.now(UTC)
        with self.database.transaction(immediate=True) as connection:
            connection.execute(
                "INSERT INTO demo_sessions "
                "(id, input_sha256, selected_sample, header_samples_json, header_assembly, "
                "record_count, identity_status, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session.id,
                    session.input_sha256,
                    session.selected_sample,
                    json.dumps(session.header_samples),
                    session.header_assembly,
                    session.record_count,
                    session.identity_status,
                    now.isoformat(),
                    (now + timedelta(days=1)).isoformat(),
                ),
            )

    def get(self, session_id: str) -> DemoSession | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM demo_sessions WHERE id = ? AND expires_at > ?",
                (session_id, datetime.now(UTC).isoformat()),
            ).fetchone()
        if row is None:
            return None
        return DemoSession(
            id=row["id"],
            input_sha256=row["input_sha256"],
            selected_sample=row["selected_sample"],
            header_samples=tuple(json.loads(row["header_samples_json"])),
            header_assembly=row["header_assembly"],
            record_count=int(row["record_count"]),
            identity_status=row["identity_status"],
        )
