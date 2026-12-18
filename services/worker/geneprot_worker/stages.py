"""Honest stage registry for the notebook-v2-compat worker profile."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from geneprot.scientific_assets import require_local_file
from geneprot.scientific_profiles import NOTEBOOK_PROFILE, RESEARCH_PROFILE, SIGPROFILER_PROFILE
from geneprot_worker.carbon_assets import cached_base_tokenizer_revision
from geneprot_worker.sigprofiler_profile import configured_assets, verify_assets


@dataclass(frozen=True)
class DependencyReport:
    is_available: bool
    missing_dependencies: tuple[str, ...] = ()

    @classmethod
    def available(cls) -> DependencyReport:
        return cls(True, ())

    @classmethod
    def missing(cls, *dependencies: str) -> DependencyReport:
        return cls(False, tuple(dependencies))


@dataclass(frozen=True)
class StageContext:
    run_id: str
    stage_key: str
    attempt_dir: Path
    context_path: Path


CommandBuilder = Callable[[StageContext], list[str]]
DependencyCheck = Callable[[], DependencyReport]


@dataclass(frozen=True)
class StageDefinition:
    key: str
    dependency_check: DependencyCheck
    command_builder: CommandBuilder | None = None
    required_artifacts: tuple[str, ...] = ()

    def command(self, context: StageContext) -> list[str]:
        if self.command_builder is not None:
            return self.command_builder(context)
        return [
            sys.executable,
            "-m",
            "geneprot_worker.runner",
            "--run-id",
            context.run_id,
            "--stage",
            context.stage_key,
            "--attempt-dir",
            str(context.attempt_dir),
            "--context",
            str(context.context_path),
        ]


class StageRegistry:
    def __init__(self, definitions: Iterable[StageDefinition]) -> None:
        self._definitions = {definition.key: definition for definition in definitions}

    def get(self, stage_key: str) -> StageDefinition:
        try:
            return self._definitions[stage_key]
        except KeyError as error:
            raise KeyError(f"unknown worker stage: {stage_key}") from error


def _module_missing(module: str, label: str, missing: list[str]) -> None:
    if importlib.util.find_spec(module) is None:
        missing.append(label)


def _path_missing(environment_key: str, label: str, missing: list[str], *, kind: str) -> None:
    configured = os.getenv(environment_key)
    if not configured:
        missing.append(f"{label} ({environment_key} is unset)")
    elif not (Path(configured).is_file() if kind == "file" else Path(configured).is_dir()):
        missing.append(f"{label} ({environment_key} must point to an existing {kind})")


def _indexed_fasta_missing(missing: list[str]) -> None:
    configured = os.getenv("GENEPROT_REFERENCE_FASTA")
    _path_missing("GENEPROT_REFERENCE_FASTA", "GRCh38 FASTA", missing, kind="file")
    if configured and Path(configured).is_file():
        index = Path(f"{configured}.fai")
        if not index.is_file():
            missing.append("GRCh38 FASTA index (.fai) is missing")
        else:
            for path in (Path(configured), index):
                try:
                    require_local_file(path)
                except OSError as error:
                    missing.append(error.strerror or str(error))


@lru_cache(maxsize=8)
def _verified_sigprofiler_reference(
    root: str, chromosome_signature: tuple[tuple[str, int, int, int, int], ...]
) -> bool:
    # The signature invalidates the cache when a chromosome is replaced or edited.
    from SigProfilerMatrixGenerator.scripts.reference_genome_manager import (
        ReferenceGenomeManager,
    )

    return bool(ReferenceGenomeManager(root).is_genome_installed("GRCh38"))


def _mutation_context_dependencies() -> DependencyReport:
    missing: list[str] = []
    _module_missing("SigProfilerMatrixGenerator", "SigProfilerMatrixGenerator", missing)
    _path_missing(
        "GENEPROT_SIGPROFILER_REFERENCE_ROOT",
        "SigProfiler GRCh38 reference data",
        missing,
        kind="directory",
    )
    root = os.getenv("GENEPROT_SIGPROFILER_REFERENCE_ROOT")
    if root and Path(root).is_dir():
        # SigProfiler resolves `volume` to its chromosome root, then stores
        # verified reference files under its `tsb` subdirectory.
        chromosomes = Path(root) / "tsb" / "GRCh38"
        expected = [*(str(index) for index in range(1, 23)), "X", "Y", "MT"]
        chromosome_files_present = chromosomes.is_dir() and all(
            (chromosomes / f"{chromosome}.txt").is_file()
            and (chromosomes / f"{chromosome}.txt").stat().st_size > 0
            for chromosome in expected
        )
        if not chromosome_files_present:
            missing.append("SigProfiler GRCh38 chromosome files are missing")
        elif importlib.util.find_spec("SigProfilerMatrixGenerator") is not None:
            signature = []
            for chromosome in expected:
                path = chromosomes / f"{chromosome}.txt"
                stat = path.stat()
                signature.append(
                    (path.name, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                )
            if not _verified_sigprofiler_reference(str(Path(root).resolve()), tuple(signature)):
                missing.append("SigProfiler GRCh38 chromosome checksums do not match")
    if not os.getenv("GENEPROT_SIGPROFILER_REFERENCE_VERSION"):
        missing.append(
            "SigProfiler reference version (GENEPROT_SIGPROFILER_REFERENCE_VERSION is unset)"
        )
    return DependencyReport.missing(*missing) if missing else DependencyReport.available()


def _versioned_mutation_context_dependencies() -> DependencyReport:
    python, root = configured_assets()
    try:
        verify_assets(python, root)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as error:
        return DependencyReport.missing(
            f"pinned SigProfiler commit/reference verification failed: {error}"
        )
    return DependencyReport.available()


def _snpeff_dependencies() -> DependencyReport:
    missing: list[str] = []
    java = shutil.which("java")
    if java is None:
        missing.append("Java runtime")
    else:
        try:
            if subprocess.run(
                [java, "-version"], capture_output=True, timeout=5, check=False
            ).returncode:
                missing.append("working Java runtime")
        except (OSError, subprocess.TimeoutExpired):
            missing.append("working Java runtime")
    _path_missing("GENEPROT_SNPEFF_JAR", "SnpEff JAR", missing, kind="file")
    database = os.getenv("GENEPROT_SNPEFF_DATABASE")
    if not database:
        missing.append("SnpEff database name (GENEPROT_SNPEFF_DATABASE is unset)")
    _path_missing("GENEPROT_SNPEFF_DATA_DIR", "SnpEff database root", missing, kind="directory")
    data_dir = os.getenv("GENEPROT_SNPEFF_DATA_DIR")
    if database and data_dir and Path(data_dir).is_dir():
        predictor = Path(data_dir) / database / "snpEffectPredictor.bin"
        if not predictor.is_file():
            missing.append("SnpEff snpEffectPredictor.bin database asset is missing")
    if not os.getenv("GENEPROT_SNPEFF_VERSION"):
        missing.append("SnpEff version (GENEPROT_SNPEFF_VERSION is unset)")
    return DependencyReport.missing(*missing) if missing else DependencyReport.available()


def _carbon_dependencies() -> DependencyReport:
    missing: list[str] = []
    for module, label in (
        ("torch", "PyTorch"),
        ("transformers", "Transformers"),
        ("bionumpy", "BioNumPy"),
        ("numpy", "NumPy"),
    ):
        _module_missing(module, label, missing)
    _indexed_fasta_missing(missing)
    _path_missing("GENEPROT_CARBON_MODEL_PATH", "Carbon-500M model", missing, kind="directory")
    model_path = os.getenv("GENEPROT_CARBON_MODEL_PATH")
    if model_path and Path(model_path).is_dir():
        model = Path(model_path)
        if not (model / "config.json").is_file():
            missing.append("Carbon model config.json is missing")
        if not any(
            (model / name).is_file() for name in ("tokenizer.json", "tokenizer_config.json")
        ):
            missing.append("Carbon model tokenizer files are missing")
        if not any(
            (model / name).is_file()
            for name in (
                "model.safetensors",
                "model.safetensors.index.json",
                "pytorch_model.bin",
                "pytorch_model.bin.index.json",
            )
        ):
            missing.append("Carbon model weights are missing")
        for path in sorted(model.iterdir()):
            if path.is_file() and path.suffix in {".json", ".py", ".safetensors", ".bin"}:
                try:
                    require_local_file(path)
                except OSError as error:
                    missing.append(error.strerror or str(error))
    if not os.getenv("GENEPROT_CARBON_MODEL_REVISION"):
        missing.append("Carbon model revision (GENEPROT_CARBON_MODEL_REVISION is unset)")
    try:
        cached_base_tokenizer_revision()
    except OSError as error:
        missing.append(str(error))
    return DependencyReport.missing(*missing) if missing else DependencyReport.available()


def _python_dependency(module: str, label: str) -> DependencyCheck:
    def check() -> DependencyReport:
        if importlib.util.find_spec(module) is None:
            return DependencyReport.missing(label)
        return DependencyReport.available()

    return check


def _dgidb_dependencies() -> DependencyReport:
    if os.getenv("GENEPROT_ENABLE_LIVE_DGIDB") != "1":
        return DependencyReport.missing(
            "DGIdb live-query access (GENEPROT_ENABLE_LIVE_DGIDB is not enabled)"
        )
    return DependencyReport.available()


def _enrichment_dependencies() -> DependencyReport:
    missing: list[str] = []
    _module_missing("gseapy", "GSEApy", missing)
    if os.getenv("GENEPROT_ENABLE_LIVE_ENRICHR") != "1":
        missing.append("Enrichr network access (GENEPROT_ENABLE_LIVE_ENRICHR is not enabled)")
    return DependencyReport.missing(*missing) if missing else DependencyReport.available()


def default_stage_registry(profile: str = NOTEBOOK_PROFILE) -> StageRegistry:
    if profile not in {NOTEBOOK_PROFILE, SIGPROFILER_PROFILE, RESEARCH_PROFILE}:
        raise ValueError(f"unknown scientific profile: {profile}")
    return StageRegistry(
        [
            StageDefinition(
                "validate",
                DependencyReport.available,
                required_artifacts=(
                    "validated-vcf",
                    "validation-manifest",
                    "result-bundle",
                    "stage-manifest",
                ),
            ),
            StageDefinition(
                "mutation_context",
                _mutation_context_dependencies
                if profile == NOTEBOOK_PROFILE
                else _versioned_mutation_context_dependencies,
                required_artifacts=("mutation-context-archive", "stage-manifest"),
            ),
            StageDefinition(
                "snpeff",
                _snpeff_dependencies,
                required_artifacts=("snpeff-annotated-vcf", "stage-manifest"),
            ),
            StageDefinition(
                "carbon",
                _carbon_dependencies,
                required_artifacts=("carbon-scores", "carbon-delta-embeddings", "stage-manifest"),
            ),
            StageDefinition(
                "join",
                DependencyReport.available,
                required_artifacts=("result-bundle", "notebook-variants-csv", "stage-manifest"),
            ),
            StageDefinition(
                "enrichment",
                _enrichment_dependencies,
                required_artifacts=("result-bundle", "notebook-go-csv", "stage-manifest"),
            ),
            StageDefinition(
                "interactions",
                _dgidb_dependencies,
                required_artifacts=("result-bundle", "notebook-integrated-csv", "stage-manifest"),
            ),
            StageDefinition(
                "report",
                DependencyReport.available,
                required_artifacts=(
                    "notebook-compatible-report-json",
                    "notebook-compatible-report-html",
                    "stage-manifest",
                ),
            ),
        ]
    )
