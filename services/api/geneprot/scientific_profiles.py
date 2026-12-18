"""Immutable identities and warnings for selectable scientific execution profiles."""

from __future__ import annotations

from typing import Literal

ScientificProfile = Literal[
    "notebook-v2-compat", "sigprofiler-grch38-edccbea6b", "research-grch38-v1"
]
VariantOrigin = Literal["unspecified", "somatic_unverified", "germline_technical"]
NOTEBOOK_PROFILE = "notebook-v2-compat"
SIGPROFILER_PROFILE = "sigprofiler-grch38-edccbea6b"
RESEARCH_PROFILE = "research-grch38-v1"
PROFILE_VERSIONS = {
    NOTEBOOK_PROFILE: "2.0.0",
    SIGPROFILER_PROFILE: "1.1.0",
    RESEARCH_PROFILE: "1.1.1",
}
SIGPROFILER_COMMIT = "edccbea6b35a97da8890139e41281ecefb411536"
SIGPROFILER_PACKAGE_VERSION = "1.3.8.dev13+gedccbea6b"
PREPARED_VCF_SHA256 = "336887cbbfdb97beefaaf299752ec7e9e3d56b8c3852476710402201f66aa76d"
NOTEBOOK_PROJECTION_LABEL = "exact projection of notebook-captured VCF text"

COMPATIBILITY_WARNINGS = [
    "Carbon coordinate defect preserved: the notebook applies an extra zero-based subtraction.",
    "The notebook reference-build conflict is preserved; no liftover or correction is applied.",
]


def input_provenance(input_sha256: str | None) -> str:
    if input_sha256 == PREPARED_VCF_SHA256:
        return NOTEBOOK_PROJECTION_LABEL
    return "user-supplied VCF; original source identity not independently authenticated"


def known_issues(profile: str, input_sha256: str | None) -> list[str]:
    if profile == NOTEBOOK_PROFILE:
        return list(COMPATIBILITY_WARNINGS)
    if profile == RESEARCH_PROFILE:
        return [
            "Research GRCh38 profile corrects the notebook Carbon coordinate defect; "
            "its scores are not directly comparable with notebook-v2-compat.",
            "Uploaded REF alleles are checked against the pinned GRCh38 FASTA; "
            "no liftover is performed.",
            "Mutation context uses SigProfilerMatrixGenerator development commit "
            f"{SIGPROFILER_COMMIT}; germline spectra are technical outputs, "
            "not somatic signatures.",
            "Successful execution does not establish clinical validity or predictive accuracy.",
        ]
    if profile != SIGPROFILER_PROFILE:
        raise ValueError(f"unknown scientific profile: {profile}")
    issues = [
        *COMPATIBILITY_WARNINGS,
        f"Input provenance: {input_provenance(input_sha256)}.",
        "Mutation context uses SigProfilerMatrixGenerator development commit "
        f"{SIGPROFILER_COMMIT}, not the notebook's 1.3.6 release.",
        "The notebook retained no raw mutation-context matrices for exact historical comparison.",
    ]
    if input_sha256 == PREPARED_VCF_SHA256:
        issues.append(
            "Three Carbon scores differ from the archive in the last displayed decimal; "
            "live scores have not been adjusted."
        )
    return issues
