from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from geneprot.settings import Settings, load_local_env, local_env_file


def test_local_scientific_env_is_loaded_for_worker_checks(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GENEPROT_SNPEFF_DATA_DIR", raising=False)
    (tmp_path / ".env").write_text(
        "GENEPROT_SNPEFF_DATA_DIR=/mock/local/snpeff-data\n", encoding="utf-8"
    )
    load_local_env()
    assert os.environ["GENEPROT_SNPEFF_DATA_DIR"] == "/mock/local/snpeff-data"


def test_unvalidated_future_scientific_profile_cannot_start(monkeypatch) -> None:
    monkeypatch.setenv("GENEPROT_SCIENTIFIC_PROFILE", "corrected-unvalidated")
    with pytest.raises(ValidationError):
        Settings()


def test_research_env_does_not_read_default_env(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GENEPROT_ENV_FILE", ".env.research")
    monkeypatch.delenv("GENEPROT_DATABASE_PATH", raising=False)
    monkeypatch.delenv("GENEPROT_ARTIFACT_ROOT", raising=False)
    monkeypatch.delenv("GENEPROT_UPLOAD_ROOT", raising=False)
    (tmp_path / ".env").write_text("GENEPROT_ARTIFACT_ROOT=historical/artifacts\n")
    (tmp_path / ".env.research").write_text("GENEPROT_DATABASE_PATH=research/runs.sqlite3\n")
    load_local_env()
    monkeypatch.setenv("GENEPROT_UPLOAD_ROOT", "override/uploads")

    settings = Settings(_env_file=local_env_file())
    assert settings.database_path == Path("research/runs.sqlite3")
    assert settings.artifact_root == Path("runtime/artifacts")
    assert settings.upload_root == Path("override/uploads")
