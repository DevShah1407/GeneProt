from pathlib import Path
from types import SimpleNamespace

import pytest

from geneprot.scientific_assets import require_local_file
from geneprot_worker.carbon_assets import cached_base_tokenizer_revision


def test_cloud_placeholder_is_reported_as_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    path = Path("GRCh38.fa")
    monkeypatch.setattr(
        Path,
        "stat",
        lambda *args, **kwargs: SimpleNamespace(
            st_mode=0o100644,
            st_flags=0x40000000,
            st_size=100,
        ),
    )
    with pytest.raises(OSError, match="GRCh38.fa is a cloud placeholder"):
        require_local_file(path)


def test_file_without_platform_flags_can_be_locally_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Path,
        "stat",
        lambda *args, **kwargs: SimpleNamespace(
            st_mode=0o100644,
            st_size=100,
        ),
    )
    require_local_file(Path("GRCh38.fa"))


def test_carbon_requires_transitive_tokenizer_snapshot(tmp_path: Path) -> None:
    repo = tmp_path / "models--Qwen--Qwen3-4B-Base"
    (repo / "refs").mkdir(parents=True)
    revision = "a" * 40
    (repo / "refs" / "main").write_text(revision)
    snapshot = repo / "snapshots" / revision
    snapshot.mkdir(parents=True)
    with pytest.raises(OSError, match="tokenizer.json is missing"):
        cached_base_tokenizer_revision(tmp_path)
    (snapshot / "tokenizer.json").write_text("fixture")
    (snapshot / "tokenizer_config.json").write_text("fixture")
    assert cached_base_tokenizer_revision(tmp_path) == revision
