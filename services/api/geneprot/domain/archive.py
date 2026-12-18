"""Strict loader for the reviewed, read-only GeneProt archived demonstration."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ImmutableModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReportedCounts(ImmutableModel):
    input_records: int
    annotated_records: int
    scored_snvs: int
    unscored_insertions: int
    impact_high: int
    impact_moderate: int
    impact_low: int
    selected_genes: int
    go_linked_rows: int
    dgidb_matched_genes: int
    dgidb_interaction_records: int


class ArchivedManifest(ImmutableModel):
    schema_version: str
    archived_run_id: str
    sample_id: str
    display_name: str
    source_state: Literal["archived_demo"]
    scientific_profile: Literal["notebook-v2-archived"]
    provisional: Literal[True]
    source_notebook: str
    source_notebook_sha256: str
    input_header_assembly: str
    source_table_assembly_label: str
    embedding_shape: tuple[int, int]
    selection_cutoff: float
    reported_counts: ReportedCounts
    original_artifact_names: list[str]
    known_issues: list[str]


class ArchivedVariant(ImmutableModel):
    variant_id: str
    source_ordinal: int = Field(ge=1)
    chrom: str
    position: int = Field(gt=0)
    source_ref: str
    source_alt: str
    vcf_ref: str
    vcf_alt: str
    gene: str
    consequence: str | None
    impact: Literal["HIGH", "MODERATE", "LOW"] | None
    coding_change: str | None
    protein_change: str | None
    variant_type: Literal["snv", "insertion"]
    embedding_distance: float | None
    within_sample_percentile: float | None
    score_rank: int | None
    annotated: bool
    scored: bool
    gene_selected: bool
    go_linked: bool
    dgidb_matched: bool
    legacy_subset: bool
    unscored_reason: str | None

    @model_validator(mode="after")
    def score_fields_are_consistent(self) -> ArchivedVariant:
        score_fields = (self.embedding_distance, self.within_sample_percentile, self.score_rank)
        if self.scored and any(value is None for value in score_fields):
            raise ValueError("scored variants require distance, percentile, and rank")
        if not self.scored and any(value is not None for value in score_fields):
            raise ValueError("unscored variants cannot carry score fields")
        if self.scored and self.unscored_reason is not None:
            raise ValueError("scored variants cannot carry an unscored reason")
        if not self.scored and not self.unscored_reason:
            raise ValueError("unscored variants require an explicit reason")
        return self


class EnrichmentTerm(ImmutableModel):
    display_rank: int = Field(ge=1)
    library: Literal["GO_Biological_Process_2023", "GO_Molecular_Function_2023"]
    term: str
    go_id: str
    gene: str
    overlap_numerator: int
    overlap_denominator: int
    raw_p: float | None
    adjusted_p: float
    combined_score: float | None
    is_significant: bool


class DisplayedInteraction(ImmutableModel):
    gene: str
    embedding_distance: float
    drug_names: list[str]
    aggregated_interaction_type: str | None


class InteractionSummary(ImmutableModel):
    matched_genes: list[str]
    recorded_interaction_count: int
    displayed_results: list[DisplayedInteraction]
    raw_records_available: Literal[False]
    raw_records_unavailable_reason: str

    @property
    def displayed_drug_names(self) -> list[str]:
        return [name for result in self.displayed_results for name in result.drug_names]


class ArchivedFixture(ImmutableModel):
    manifest: ArchivedManifest
    variants: list[ArchivedVariant]
    enrichment_terms: list[EnrichmentTerm]
    interactions: InteractionSummary

    @property
    def sample_id(self) -> str:
        return self.manifest.sample_id

    @property
    def source_state(self) -> Literal["archived_demo"]:
        return self.manifest.source_state

    @property
    def scientific_profile(self) -> Literal["notebook-v2-archived"]:
        return self.manifest.scientific_profile

    @property
    def provisional(self) -> bool:
        return self.manifest.provisional

    @property
    def embedding_shape(self) -> tuple[int, int]:
        return self.manifest.embedding_shape

    @property
    def selection_cutoff(self) -> float:
        return self.manifest.selection_cutoff

    @property
    def known_issues(self) -> list[str]:
        return self.manifest.known_issues

    @property
    def original_artifact_names(self) -> list[str]:
        return self.manifest.original_artifact_names


def _fixture_root() -> Path:
    return Path(__file__).resolve().parents[4] / "fixtures" / "archived"


def archived_fixture_available() -> bool:
    """A source checkout may omit the local research archive."""
    return _fixture_root().is_dir()


def _load_json(path: Path) -> object:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def load_archived_fixture() -> ArchivedFixture:
    """Load and strictly validate the immutable archived fixture from reviewed JSON."""

    root = _fixture_root()
    return ArchivedFixture(
        manifest=ArchivedManifest.model_validate(_load_json(root / "manifest.json")),
        variants=[
            ArchivedVariant.model_validate(row) for row in _load_json(root / "variants.json")
        ],
        enrichment_terms=[
            EnrichmentTerm.model_validate(row) for row in _load_json(root / "enrichment.json")
        ],
        interactions=InteractionSummary.model_validate(
            _load_json(root / "interaction-summary.json")
        ),
    )
