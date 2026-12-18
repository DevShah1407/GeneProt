from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

import geneprot.supported_vcf as vcf


@pytest.fixture
def grch38_fasta(tmp_path: Path) -> Path:
    fasta = tmp_path / "GRCh38.fa"
    fasta.write_text(">1\n" + "A" * 100 + "\n", encoding="ascii")
    Path(f"{fasta}.fai").write_text("1\t100\t3\t100\t101\n", encoding="ascii")
    return fasta


def example_vcf(*, version: str = "4.2", body: str | None = None) -> bytes:
    records = body or (
        "chr1\t10\t.\tA\tG\t.\tPASS\t.\tGT:DP\t0/0:20\t0/1:18\n"
        "chr1\t20\t.\tA\tAT\t.\tPASS\t.\tGT:DP\t0/1:19\t0/0:22\n"
    )
    return (
        f"##fileformat=VCFv{version}\n"
        "##reference=GRCh38\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSAMPLE-A\tSAMPLE-B\n" + records
    ).encode()


@pytest.mark.parametrize("version", ["4.2", "4.3"])
def test_supported_vcf_projects_only_selected_alt_records(grch38_fasta: Path, version: str) -> None:
    result = vcf.validate_supported_vcf(
        example_vcf(version=version), selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )

    assert result.accepted is True
    assert result.sample_ids == ("SAMPLE-A", "SAMPLE-B")
    assert result.source_record_count == 2
    assert result.selected_record_count == 1
    assert result.omitted_reference_count == 1
    assert result.reference_sha256 == hashlib.sha256(grch38_fasta.read_bytes()).hexdigest()
    assert result.projected_vcf.count(b"\nchr1\t") == 1
    assert b"\tFORMAT\tSAMPLE-B\n" in result.projected_vcf
    assert b"chr1\t10\t.\tA\tG" in result.projected_vcf
    assert b"chr1\t20\t.\tA\tAT" not in result.projected_vcf


def test_supported_vcf_rejects_ref_mismatch_even_with_grch38_header(
    grch38_fasta: Path,
) -> None:
    body = "1\t10\t.\tC\tG\t.\tPASS\t.\tGT\t0/1\t0/1\n"
    result = vcf.validate_supported_vcf(
        example_vcf(body=body), selected_sample="SAMPLE-A", fasta_path=grch38_fasta
    )
    assert result.accepted is False
    assert result.code == "reference_mismatch"
    assert result.line_number == 4


def test_supported_vcf_rejects_unsupported_build(grch38_fasta: Path) -> None:
    payload = example_vcf().replace(b"##reference=GRCh38", b"##reference=GRCh37")
    result = vcf.validate_supported_vcf(
        payload, selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.code == "unsupported_build"


def test_supported_vcf_rejects_multiallelic_record(grch38_fasta: Path) -> None:
    body = "1\t10\t.\tA\tG,T\t.\tPASS\t.\tGT\t1/2\t0/1\n"
    result = vcf.validate_supported_vcf(
        example_vcf(body=body), selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.code == "multiallelic_unsupported"
    assert result.line_number == 4


def test_supported_vcf_rejects_complex_allele_disguised_as_indel(grch38_fasta: Path) -> None:
    body = "1\t10\t.\tAA\tATA\t.\tPASS\t.\tGT\t0/1\t0/1\n"
    result = vcf.validate_supported_vcf(
        example_vcf(body=body), selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.code == "unsupported_variant"


def test_supported_vcf_rejects_partial_no_call(grch38_fasta: Path) -> None:
    body = "1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\t0/.\n"
    result = vcf.validate_supported_vcf(
        example_vcf(body=body), selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.code == "partial_no_call"


def test_supported_vcf_requires_a_selected_alt(grch38_fasta: Path) -> None:
    body = "1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\t0/0\n"
    result = vcf.validate_supported_vcf(
        example_vcf(body=body), selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.code == "no_selected_variants"


def test_supported_vcf_rejects_unsupported_version(grch38_fasta: Path) -> None:
    result = vcf.validate_supported_vcf(
        example_vcf(version="4.1"), selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.code == "unsupported_vcf_version"


def test_supported_vcf_applies_distinct_record_and_byte_limits(grch38_fasta: Path) -> None:
    payload = example_vcf()
    record_limit = vcf.validate_supported_vcf(
        payload, selected_sample="SAMPLE-B", fasta_path=grch38_fasta, max_records=1
    )
    byte_limit = vcf.validate_supported_vcf(
        payload, selected_sample="SAMPLE-B", fasta_path=grch38_fasta, max_bytes=40
    )
    assert record_limit.code == "record_limit_exceeded"
    assert byte_limit.code == "file_too_large"


def test_supported_vcf_requires_explicit_sample_when_multiple_exist(grch38_fasta: Path) -> None:
    result = vcf.validate_supported_vcf(
        example_vcf(), selected_sample=None, fasta_path=grch38_fasta
    )
    assert result.code == "sample_selection_required"


def test_sample_named_format_is_selected_from_sample_columns(grch38_fasta: Path) -> None:
    payload = example_vcf().replace(b"SAMPLE-B\n", b"FORMAT\n")
    result = vcf.validate_supported_vcf(payload, selected_sample="FORMAT", fasta_path=grch38_fasta)
    assert result.accepted is True
    assert result.selected_record_count == 1
    assert b"\tFORMAT\nchr1\t10\t" in result.projected_vcf
