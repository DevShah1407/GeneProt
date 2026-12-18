"""Narrow, reference-checked GRCh38 VCF contract for research-grch38-v1."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

_SAMPLE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
_BASES = re.compile(r"^[ACGT]+$", re.IGNORECASE)
_CONTIGS = {str(number) for number in range(1, 23)} | {"X", "Y", "M", "MT"}
MAX_SUPPORTED_BYTES = 1024 * 1024
MAX_SUPPORTED_RECORDS = 64
MAX_SUPPORTED_SAMPLES = 8


@dataclass(frozen=True)
class SupportedVCFResult:
    accepted: bool
    code: str
    message: str
    line_number: int | None = None
    sample_ids: tuple[str, ...] = ()
    selected_sample: str | None = None
    source_record_count: int = 0
    selected_record_count: int = 0
    omitted_reference_count: int = 0
    omitted_nocall_count: int = 0
    projected_vcf: bytes = b""
    reference_sha256: str | None = None


class _IndexedFasta:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.index: dict[str, tuple[int, int, int, int]] = {}
        with Path(f"{path}.fai").open(encoding="utf-8") as source:
            for line in source:
                fields = line.rstrip("\n").split("\t")
                if len(fields) >= 5:
                    self.index[fields[0]] = tuple(map(int, fields[1:5]))  # type: ignore[assignment]

    def sequence(self, chrom: str, pos: int, length: int) -> str:
        alias = chrom.removeprefix("chr")
        choices = (chrom, alias, f"chr{alias}", "MT" if alias == "M" else "M")
        entry = next((self.index[name] for name in choices if name in self.index), None)
        if entry is None:
            raise ValueError(f"GRCh38 FASTA has no primary contig for {chrom}")
        contig_length, offset, line_bases, line_width = entry
        if pos < 1 or pos + length - 1 > contig_length or line_bases <= 0:
            raise ValueError(f"{chrom}:{pos} falls outside the GRCh38 FASTA contig")
        pieces: list[bytes] = []
        with self.path.open("rb") as source:
            cursor = pos - 1
            remaining = length
            while remaining:
                take = min(remaining, line_bases - cursor % line_bases)
                source.seek(offset + (cursor // line_bases) * line_width + cursor % line_bases)
                pieces.append(source.read(take))
                cursor += take
                remaining -= take
        return b"".join(pieces).decode("ascii").upper()


def _rejected(
    code: str,
    message: str,
    *,
    line_number: int | None = None,
    sample_ids: tuple[str, ...] = (),
    selected_sample: str | None = None,
    source_record_count: int = 0,
) -> SupportedVCFResult:
    return SupportedVCFResult(
        accepted=False,
        code=code,
        message=message,
        line_number=line_number,
        sample_ids=sample_ids,
        selected_sample=selected_sample,
        source_record_count=source_record_count,
    )


def _genotype_state(gt: str) -> str:
    if gt in {".", "./.", ".|."}:
        return "nocall"
    alleles = re.split(r"[/|]", gt)
    if len(alleles) not in {1, 2} or any(allele == "." for allele in alleles):
        return "partial_no_call"
    if any(allele not in {"0", "1"} for allele in alleles):
        return "unsupported_genotype"
    return "alt" if "1" in alleles else "reference"


def validate_supported_vcf(
    source: bytes,
    *,
    selected_sample: str | None,
    fasta_path: Path,
    max_records: int = MAX_SUPPORTED_RECORDS,
    max_bytes: int = MAX_SUPPORTED_BYTES,
) -> SupportedVCFResult:
    """Validate and project carried alleles; never infer a build from a header alone."""

    if len(source) > max_bytes:
        return _rejected("file_too_large", f"VCF exceeds {max_bytes} bytes")
    try:
        lines = source.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return _rejected("invalid_encoding", "VCF must be UTF-8 text")
    if not lines or lines[0] not in {"##fileformat=VCFv4.2", "##fileformat=VCFv4.3"}:
        return _rejected("unsupported_vcf_version", "Use a plain-text VCFv4.2 or VCFv4.3 file")
    if any(len(line.encode("utf-8")) > max_bytes for line in lines):
        return _rejected("line_too_long", "A VCF line exceeds the upload limit")
    column_index = next((i for i, line in enumerate(lines) if line.startswith("#CHROM")), None)
    if column_index is None:
        return _rejected("missing_header", "VCF is missing its #CHROM column header")
    if any(not line.startswith("##") for line in lines[1:column_index]):
        return _rejected("malformed_header", "VCF metadata must precede the #CHROM header")
    references = [
        line.split("=", 1)[1]
        for line in lines[:column_index]
        if line.lower().startswith(("##reference=", "##assembly="))
    ]
    if not references or any("grch38" not in value.lower() for value in references):
        return _rejected(
            "unsupported_build",
            "This research profile requires a GRCh38 reference header and matching REF alleles; "
            "changing a header is not liftover",
        )
    header = lines[column_index].split("\t")
    if header[:9] != ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO", "FORMAT"]:
        return _rejected("malformed_header", "VCF requires nine standard columns through FORMAT")
    sample_ids = tuple(header[9:])
    if not 1 <= len(sample_ids) <= MAX_SUPPORTED_SAMPLES:
        return _rejected("sample_count_unsupported", "VCF must contain 1-8 sample columns")
    if len(set(sample_ids)) != len(sample_ids) or any(
        _SAMPLE.fullmatch(sample) is None for sample in sample_ids
    ):
        return _rejected("invalid_sample_ids", "VCF sample identifiers must be unique and safe")
    if selected_sample is None:
        if len(sample_ids) != 1:
            return _rejected(
                "sample_selection_required",
                "Choose one sample from the VCF header",
                sample_ids=sample_ids,
            )
        selected_sample = sample_ids[0]
    if selected_sample not in sample_ids:
        return _rejected(
            "sample_not_in_vcf",
            "Selected sample is absent from the VCF header",
            sample_ids=sample_ids,
        )
    try:
        reference = _IndexedFasta(fasta_path)
    except (OSError, UnicodeError, ValueError):
        return _rejected(
            "reference_unavailable", "The indexed local GRCh38 FASTA is unavailable or invalid"
        )
    projected = [*lines[:column_index], "\t".join([*header[:9], selected_sample])]
    selected_index = 9 + sample_ids.index(selected_sample)
    source_count = retained = omitted_reference = omitted_nocall = 0
    for line_index, line in enumerate(lines[column_index + 1 :], start=column_index + 2):
        if not line:
            continue
        source_count += 1
        if source_count > max_records:
            return _rejected(
                "record_limit_exceeded",
                f"VCF contains more than {max_records} records",
                line_number=line_index,
                sample_ids=sample_ids,
                selected_sample=selected_sample,
                source_record_count=source_count,
            )
        fields = line.split("\t")
        if len(fields) != len(header):
            return _rejected(
                "malformed_record",
                "Record column count differs from header",
                line_number=line_index,
            )
        chrom, pos_text, _id, ref, alt, _qual, filter_value, _info, format_text = fields[:9]
        if chrom.removeprefix("chr") not in _CONTIGS:
            return _rejected(
                "unsupported_contig", f"Unsupported contig: {chrom}", line_number=line_index
            )
        try:
            pos = int(pos_text)
            if pos < 1:
                raise ValueError
        except ValueError:
            return _rejected(
                "invalid_position", "POS must be a positive integer", line_number=line_index
            )
        if "," in alt:
            return _rejected(
                "multiallelic_unsupported",
                "Split multiallelic sites before upload",
                line_number=line_index,
            )
        if not _BASES.fullmatch(ref) or not _BASES.fullmatch(alt) or max(len(ref), len(alt)) > 50:
            return _rejected(
                "unsupported_allele",
                "REF and ALT must be A/C/G/T strings of at most 50 bases",
                line_number=line_index,
            )
        if (
            ref.upper() == alt.upper()
            or (len(ref) == len(alt) and len(ref) != 1)
            or (
                len(ref) != len(alt)
                and (min(len(ref), len(alt)) != 1 or ref[0].upper() != alt[0].upper())
            )
        ):
            return _rejected(
                "unsupported_variant",
                "Only biallelic SNVs or left-anchored simple indels are supported",
                line_number=line_index,
            )
        if filter_value != "PASS":
            return _rejected(
                "non_pass_record",
                "Every supported record must have FILTER=PASS",
                line_number=line_index,
            )
        try:
            observed_ref = reference.sequence(chrom, pos, len(ref))
        except (OSError, ValueError, UnicodeError) as error:
            return _rejected("reference_lookup_failed", str(error), line_number=line_index)
        if observed_ref != ref.upper():
            return _rejected(
                "reference_mismatch",
                f"{chrom}:{pos} REF={ref.upper()} differs from installed GRCh38 FASTA "
                f"({observed_ref}); changing a header is not liftover",
                line_number=line_index,
            )
        formats = format_text.split(":")
        if "GT" not in formats:
            return _rejected(
                "missing_genotype", "Every record requires FORMAT/GT", line_number=line_index
            )
        values = fields[selected_index].split(":")
        gt_index = formats.index("GT")
        if gt_index >= len(values):
            return _rejected("missing_genotype", "Selected sample lacks GT", line_number=line_index)
        state = _genotype_state(values[gt_index])
        if state in {"partial_no_call", "unsupported_genotype"}:
            return _rejected(
                state, f"Unsupported selected GT: {values[gt_index]}", line_number=line_index
            )
        if state == "reference":
            omitted_reference += 1
            continue
        if state == "nocall":
            omitted_nocall += 1
            continue
        fields[3], fields[4] = ref.upper(), alt.upper()
        projected.append("\t".join([*fields[:9], fields[selected_index]]))
        retained += 1
    if source_count == 0:
        return _rejected("empty_vcf", "VCF contains no variant records")
    if retained == 0:
        return _rejected(
            "no_selected_variants",
            "Selected sample carries no ALT alleles in this VCF",
            sample_ids=sample_ids,
            selected_sample=selected_sample,
            source_record_count=source_count,
        )
    digest = hashlib.sha256()
    with fasta_path.open("rb") as reference_file:
        for chunk in iter(lambda: reference_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return SupportedVCFResult(
        accepted=True,
        code="accepted",
        message="Selected GRCh38 VCF passed the research input contract",
        sample_ids=sample_ids,
        selected_sample=selected_sample,
        source_record_count=source_count,
        selected_record_count=retained,
        omitted_reference_count=omitted_reference,
        omitted_nocall_count=omitted_nocall,
        projected_vcf=("\n".join([*projected, ""])).encode("utf-8"),
        reference_sha256=digest.hexdigest(),
    )
