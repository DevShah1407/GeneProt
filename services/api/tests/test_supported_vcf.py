from __future__ import annotations

import gzip
import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import geneprot.supported_vcf as vcf
from geneprot.app import create_app
from geneprot.settings import Settings
from geneprot_worker.runner import _research_carbon_variants, _run_validate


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


def test_compressed_upload_is_checked_and_projected_by_worker(
    tmp_path: Path, grch38_fasta: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GENEPROT_REFERENCE_FASTA", str(grch38_fasta))
    settings = Settings(
        runtime_root=tmp_path,
        database_path=tmp_path / "test.sqlite3",
        artifact_root=tmp_path / "artifacts",
        upload_root=tmp_path / "uploads",
    )
    sites = (
        b"##fileformat=VCFv4.3\n##reference=GRCh38\n"
        b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        b"chr1\t42\t.\tA\tG\t.\tPASS\t.\n"
    )
    compressed = gzip.compress(sites, mtime=0)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/runs",
            headers={"Idempotency-Key": "compressed-fixture"},
            files={"file": ("fixture.vcf.gz", compressed)},
            data={
                "scientific_profile": "research-grch38-v1",
                "variant_origin": "germline_technical",
            },
        )
    assert response.status_code == 201, response.text
    run = response.json()
    uploaded = settings.upload_root / run["id"] / "input.vcf"
    assert uploaded.read_bytes() == compressed
    assert run["sampleId"] == "sites-only"
    _run_validate(
        {
            "upload_path": str(uploaded),
            "scientific_profile": run["scientificProfile"],
            "selected_sample": run["sampleId"],
            "input_sha256": hashlib.sha256(compressed).hexdigest(),
            "reference_sha256": run["referenceSha256"],
            "variant_origin": run["variantOrigin"],
        },
        tmp_path,
    )
    assert (tmp_path / "validated.vcf").read_bytes() == sites
    assert list(_research_carbon_variants(tmp_path / "validated.vcf")) == [
        ("chr1", 41, "A", "G"),
    ]


def test_primary_contig_cannot_fall_back_to_mitochondrial_reference(tmp_path: Path) -> None:
    fasta = tmp_path / "GRCh38.fa"
    fasta.write_text(">chrM\nA\n", encoding="ascii")
    Path(f"{fasta}.fai").write_text("chrM\t1\t6\t1\t2\n", encoding="ascii")
    reference = vcf.IndexedFasta(fasta)
    assert reference.sequence("MT", 1, 1) == "A"
    with pytest.raises(ValueError, match="no primary contig for chr1"):
        reference.sequence("chr1", 1, 1)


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


def test_compressed_upload_projects_all_records_past_old_limit(grch38_fasta: Path) -> None:
    body = "".join(f"1\t{i}\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\t0/1\n" for i in range(1, 81))
    result = vcf.validate_supported_vcf(
        gzip.compress(example_vcf(body=body)), selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.accepted
    assert result.selected_record_count == 80
    assert b"1\t80\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n" in result.projected_vcf


def test_gzip_is_bounded_after_decompression(grch38_fasta: Path) -> None:
    payload = gzip.compress(example_vcf() + b"\n" * 2048)
    result = vcf.validate_supported_vcf(
        payload, selected_sample="SAMPLE-B", fasta_path=grch38_fasta, max_bytes=1024
    )
    assert result.code == "file_too_large"


def test_truncated_gzip_returns_a_validation_error(grch38_fasta: Path) -> None:
    result = vcf.validate_supported_vcf(
        gzip.compress(example_vcf())[:-5], selected_sample="SAMPLE-B", fasta_path=grch38_fasta
    )
    assert result.code == "invalid_gzip"


def test_sites_only_with_hg38_alias_retains_sites_without_inventing_genotypes(
    grch38_fasta: Path,
) -> None:
    payload = (
        b"##fileformat=VCFv4.2\n##reference=hg38\n"
        b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        b"1\t10\t.\tA\tG\t.\tPASS\t.\n"
    )
    result = vcf.validate_supported_vcf(payload, selected_sample=None, fasta_path=grch38_fasta)
    assert result.accepted
    assert result.selected_sample == "sites-only"
    assert result.sample_ids == ()
    assert result.selected_record_count == 1
    assert result.projected_vcf == payload
