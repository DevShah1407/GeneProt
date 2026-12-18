"""Offline assets required by the pinned Carbon tokenizer."""

from __future__ import annotations

import os
import re
from pathlib import Path

from geneprot.scientific_assets import require_local_file

CARBON_BASE_TOKENIZER = "Qwen/Qwen3-4B-Base"


def cached_base_tokenizer_revision(cache_root: Path | None = None) -> str:
    if cache_root is None:
        cache_home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        huggingface_home = Path(os.environ.get("HF_HOME") or cache_home / "huggingface")
        cache_root = Path(
            os.environ.get("TRANSFORMERS_CACHE")
            or os.environ.get("HF_HUB_CACHE")
            or os.environ.get("HUGGINGFACE_HUB_CACHE")
            or huggingface_home / "hub"
        ).expanduser()
    repo = cache_root / "models--Qwen--Qwen3-4B-Base"
    reference = repo / "refs" / "main"
    try:
        require_local_file(reference)
        revision = reference.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise OSError("cached revision is invalid")
        for filename in ("tokenizer.json", "tokenizer_config.json"):
            require_local_file(repo / "snapshots" / revision / filename)
    except FileNotFoundError as error:
        filename = Path(error.filename or reference).name
        raise OSError(f"{CARBON_BASE_TOKENIZER} cache: {filename} is missing") from error
    except (OSError, UnicodeError) as error:
        raise OSError(f"{CARBON_BASE_TOKENIZER} cache: {error.strerror or str(error)}") from error
    return revision
