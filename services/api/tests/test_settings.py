from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from geneprot.settings import Settings, load_local_env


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
