from __future__ import annotations

from io import BytesIO, StringIO

from geneprot.vcf import validate_vcf

VCF_HEADER = (
    "##fileformat=VCFv4.2\n"
    "##reference=GRCh38\n"
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSAMPLE-1\n"
)


def test_header_build_conflict_is_reported_without_relabeling() -> None:
    vcf = (
        "##fileformat=VCFv4.2\n"
        "##reference=GRCh37\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        "1\t10\t.\tA\tG\t.\tPASS\t.\n"
    )

    result = validate_vcf(vcf, configured_assembly="GRCh38")

    assert result.accepted is False
    assert result.code == "assembly_conflict"
    assert result.detected_assembly == "GRCh37"
    assert "liftover" in result.message.lower()


def test_zero_records_and_bad_alleles_are_distinct_errors() -> None:
    empty = validate_vcf(
        "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n",
        configured_assembly="GRCh38",
    )
    bad = validate_vcf(
        "##fileformat=VCFv4.2\n"
        "##reference=GRCh38\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        "1\t10\t.\tA\t<DEL>\t.\tPASS\t.\n",
        configured_assembly="GRCh38",
    )

    assert empty.code == "empty_vcf"
    assert bad.code == "unsupported_allele"
    assert bad.rejected_records[0].line_number == 4
    assert bad.rejected_records[0].chrom == "1"
    assert bad.rejected_records[0].position == 10


def test_valid_snv_and_insertion_stream_are_accepted() -> None:
    source = BytesIO(
        (
            VCF_HEADER
            + "chr1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
            + "2\t20\t.\tN\tNT\t.\tPASS\t.\tGT\t0/1\n"
        ).encode()
    )

    result = validate_vcf(source, configured_assembly="GRCh38")

    assert result.accepted is True
    assert result.code == "accepted"
    assert result.record_count == 2
    assert result.sample_ids == ["SAMPLE-1"]


def test_malformed_columns_and_unsafe_contigs_keep_rejection_provenance() -> None:
    malformed = validate_vcf(
        StringIO(VCF_HEADER + "1\t10\t.\tA\tG\n"),
        configured_assembly="GRCh38",
    )
    unsafe = validate_vcf(
        VCF_HEADER + "../../secret\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n",
        configured_assembly="GRCh38",
    )

    assert malformed.code == "malformed_record"
    assert malformed.rejected_records[0].line_number == 4
    assert unsafe.code == "unsafe_contig"
    assert unsafe.rejected_records[0].chrom == "../../secret"


def test_unsafe_sample_identifier_and_record_limit_are_rejected() -> None:
    unsafe_header = VCF_HEADER.replace("SAMPLE-1", "../sample")
    unsafe = validate_vcf(
        unsafe_header + "1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n",
        configured_assembly="GRCh38",
    )
    too_many = validate_vcf(
        VCF_HEADER
        + "1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
        + "1\t11\t.\tC\tT\t.\tPASS\t.\tGT\t0/1\n",
        configured_assembly="GRCh38",
        max_records=1,
    )

    assert unsafe.code == "unsafe_sample_id"
    assert too_many.code == "record_limit_exceeded"
    assert too_many.record_count == 2


def test_byte_limit_is_enforced_while_streaming() -> None:
    result = validate_vcf(
        VCF_HEADER + "1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n",
        configured_assembly="GRCh38",
        max_bytes=32,
    )

    assert result.accepted is False
    assert result.code == "file_too_large"
