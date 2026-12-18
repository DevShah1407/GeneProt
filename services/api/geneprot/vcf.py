"""Bounded, provenance-preserving validation for prepared VCF uploads."""

from __future__ import annotations

import re
from collections.abc import Iterator
from io import BytesIO, StringIO
from typing import BinaryIO, TextIO

from pydantic import BaseModel, ConfigDict

_SAMPLE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
_ALLELE = re.compile(r"^[ACGTN]+$", re.IGNORECASE)
_CONTIGS = {str(number) for number in range(1, 23)} | {"X", "Y", "M", "MT"}
_MAX_LINE_BYTES = 1_000_000


class RejectedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    line_number: int
    code: str
    message: str
    chrom: str | None = None
    position: int | None = None
    ref: str | None = None
    alt: str | None = None


class VCFValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    accepted: bool
    code: str
    message: str
    configured_assembly: str
    detected_assembly: str | None = None
    record_count: int = 0
    sample_ids: list[str] = []
    rejected_records: list[RejectedRecord] = []


class _ReadFailure(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _canonical_assembly(value: str) -> str | None:
    normalized = value.lower().replace("_", "").replace("-", "")
    if "grch37" in normalized or "hg19" in normalized:
        return "GRCh37"
    if "grch38" in normalized or "hg38" in normalized:
        return "GRCh38"
    return None


def _source_stream(source: str | bytes | TextIO | BinaryIO) -> TextIO | BinaryIO:
    if isinstance(source, str):
        return StringIO(source)
    if isinstance(source, bytes):
        return BytesIO(source)
    return source


def _bounded_lines(
    source: str | bytes | TextIO | BinaryIO, *, max_bytes: int
) -> Iterator[tuple[int, str]]:
    stream = _source_stream(source)
    total = 0
    line_number = 0
    while True:
        remaining = max_bytes - total
        if remaining < 0:
            raise _ReadFailure("file_too_large", f"VCF exceeds {max_bytes} bytes")
        raw = stream.readline(min(remaining + 1, _MAX_LINE_BYTES + 1))
        if raw in (b"", ""):
            break
        line_number += 1
        if isinstance(raw, bytes):
            raw_bytes = raw
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError as error:
                raise _ReadFailure("invalid_encoding", "VCF must be UTF-8 text") from error
        else:
            line = raw
            raw_bytes = raw.encode("utf-8")
        total += len(raw_bytes)
        if total > max_bytes:
            raise _ReadFailure("file_too_large", f"VCF exceeds {max_bytes} bytes")
        if len(raw_bytes) > _MAX_LINE_BYTES:
            raise _ReadFailure("line_too_long", "VCF contains a line over 1 MB")
        yield line_number, line.rstrip("\r\n")


def _failure(
    *,
    code: str,
    message: str,
    configured_assembly: str,
    detected_assembly: str | None,
    record_count: int,
    sample_ids: list[str],
    rejected: RejectedRecord | None = None,
) -> VCFValidationResult:
    return VCFValidationResult(
        accepted=False,
        code=code,
        message=message,
        configured_assembly=configured_assembly,
        detected_assembly=detected_assembly,
        record_count=record_count,
        sample_ids=sample_ids,
        rejected_records=[] if rejected is None else [rejected],
    )


def validate_vcf(
    source: str | bytes | TextIO | BinaryIO,
    *,
    configured_assembly: str,
    max_records: int = 100_000,
    max_bytes: int = 25 * 1024 * 1024,
) -> VCFValidationResult:
    """Validate one prepared VCF without normalizing, relabelling, or liftover."""

    if max_records < 1 or max_bytes < 1:
        raise ValueError("validation limits must be positive")
    fileformat_seen = False
    header_columns: list[str] | None = None
    sample_ids: list[str] = []
    detected_assembly: str | None = None
    record_count = 0
    try:
        for line_number, line in _bounded_lines(source, max_bytes=max_bytes):
            if not line:
                continue
            if line.startswith("##"):
                if line.lower().startswith("##fileformat=vcf"):
                    fileformat_seen = True
                if line.lower().startswith(("##reference=", "##assembly=")):
                    detected_assembly = _canonical_assembly(line.split("=", 1)[1])
                continue
            if line.startswith("#CHROM"):
                header_columns = line.split("\t")
                if header_columns[:8] != [
                    "#CHROM",
                    "POS",
                    "ID",
                    "REF",
                    "ALT",
                    "QUAL",
                    "FILTER",
                    "INFO",
                ]:
                    return _failure(
                        code="malformed_header",
                        message="VCF column header must begin with the eight standard columns",
                        configured_assembly=configured_assembly,
                        detected_assembly=detected_assembly,
                        record_count=record_count,
                        sample_ids=sample_ids,
                    )
                if len(header_columns) == 9 or (
                    len(header_columns) > 9 and header_columns[8] != "FORMAT"
                ):
                    return _failure(
                        code="malformed_header",
                        message="Genotype columns require FORMAT followed by sample identifiers",
                        configured_assembly=configured_assembly,
                        detected_assembly=detected_assembly,
                        record_count=record_count,
                        sample_ids=sample_ids,
                    )
                sample_ids = header_columns[9:]
                unsafe_sample = next(
                    (sample for sample in sample_ids if not _SAMPLE_ID.fullmatch(sample)),
                    None,
                )
                if unsafe_sample is not None:
                    return _failure(
                        code="unsafe_sample_id",
                        message=(
                            "Sample identifiers may contain only letters, digits, "
                            "dot, dash, and underscore"
                        ),
                        configured_assembly=configured_assembly,
                        detected_assembly=detected_assembly,
                        record_count=record_count,
                        sample_ids=sample_ids,
                    )
                continue
            if line.startswith("#"):
                continue
            if header_columns is None:
                return _failure(
                    code="missing_header",
                    message="VCF records must follow a #CHROM column header",
                    configured_assembly=configured_assembly,
                    detected_assembly=detected_assembly,
                    record_count=record_count,
                    sample_ids=sample_ids,
                )
            fields = line.split("\t")
            record_count += 1
            if record_count > max_records:
                return _failure(
                    code="record_limit_exceeded",
                    message=f"VCF contains more than {max_records} records",
                    configured_assembly=configured_assembly,
                    detected_assembly=detected_assembly,
                    record_count=record_count,
                    sample_ids=sample_ids,
                )
            if len(fields) != len(header_columns):
                rejected = RejectedRecord(
                    line_number=line_number,
                    code="malformed_record",
                    message="Record column count does not match the VCF header",
                    chrom=fields[0] if fields else None,
                )
                return _failure(
                    code=rejected.code,
                    message=rejected.message,
                    configured_assembly=configured_assembly,
                    detected_assembly=detected_assembly,
                    record_count=record_count,
                    sample_ids=sample_ids,
                    rejected=rejected,
                )
            chrom, position_text, _identifier, ref, alt = fields[:5]
            try:
                position = int(position_text)
                if position < 1:
                    raise ValueError
            except ValueError:
                rejected = RejectedRecord(
                    line_number=line_number,
                    code="invalid_position",
                    message="VCF POS must be a positive integer",
                    chrom=chrom,
                )
                return _failure(
                    code=rejected.code,
                    message=rejected.message,
                    configured_assembly=configured_assembly,
                    detected_assembly=detected_assembly,
                    record_count=record_count,
                    sample_ids=sample_ids,
                    rejected=rejected,
                )
            canonical_contig = chrom.removeprefix("chr")
            if canonical_contig not in _CONTIGS:
                rejected = RejectedRecord(
                    line_number=line_number,
                    code="unsafe_contig",
                    message="Only standard human chromosome labels are accepted",
                    chrom=chrom,
                    position=position,
                    ref=ref,
                    alt=alt,
                )
                return _failure(
                    code=rejected.code,
                    message=rejected.message,
                    configured_assembly=configured_assembly,
                    detected_assembly=detected_assembly,
                    record_count=record_count,
                    sample_ids=sample_ids,
                    rejected=rejected,
                )
            alternate_alleles = alt.split(",")
            if not _ALLELE.fullmatch(ref) or not all(
                _ALLELE.fullmatch(allele) for allele in alternate_alleles
            ):
                rejected = RejectedRecord(
                    line_number=line_number,
                    code="unsupported_allele",
                    message="REF and ALT must be explicit A/C/G/T/N nucleotide strings",
                    chrom=chrom,
                    position=position,
                    ref=ref,
                    alt=alt,
                )
                return _failure(
                    code=rejected.code,
                    message=rejected.message,
                    configured_assembly=configured_assembly,
                    detected_assembly=detected_assembly,
                    record_count=record_count,
                    sample_ids=sample_ids,
                    rejected=rejected,
                )
    except _ReadFailure as error:
        return _failure(
            code=error.code,
            message=error.message,
            configured_assembly=configured_assembly,
            detected_assembly=detected_assembly,
            record_count=record_count,
            sample_ids=sample_ids,
        )

    if not fileformat_seen:
        return _failure(
            code="missing_fileformat",
            message="VCF must declare ##fileformat=VCF",
            configured_assembly=configured_assembly,
            detected_assembly=detected_assembly,
            record_count=record_count,
            sample_ids=sample_ids,
        )
    if header_columns is None:
        return _failure(
            code="missing_header",
            message="VCF is missing the #CHROM column header",
            configured_assembly=configured_assembly,
            detected_assembly=detected_assembly,
            record_count=record_count,
            sample_ids=sample_ids,
        )
    configured = _canonical_assembly(configured_assembly) or configured_assembly
    if detected_assembly is not None and detected_assembly != configured:
        return _failure(
            code="assembly_conflict",
            message=(
                f"VCF declares {detected_assembly}, but this profile requires {configured}. "
                "Provide a correctly built VCF or perform a validated liftover before upload."
            ),
            configured_assembly=configured,
            detected_assembly=detected_assembly,
            record_count=record_count,
            sample_ids=sample_ids,
        )
    if record_count == 0:
        return _failure(
            code="empty_vcf",
            message="VCF contains no variant records",
            configured_assembly=configured,
            detected_assembly=detected_assembly,
            record_count=0,
            sample_ids=sample_ids,
        )
    return VCFValidationResult(
        accepted=True,
        code="accepted",
        message="Prepared VCF passed bounded structural validation",
        configured_assembly=configured,
        detected_assembly=detected_assembly,
        record_count=record_count,
        sample_ids=sample_ids,
    )
