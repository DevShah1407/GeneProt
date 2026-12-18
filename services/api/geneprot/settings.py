"""Environment-backed settings for the local GeneProt services."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from geneprot.scientific_profiles import ScientificProfile


def local_env_file() -> Path:
    return Path(os.getenv("GENEPROT_ENV_FILE", ".env")).expanduser().resolve()


def load_local_env() -> None:
    """Expose the local .env to resource gates and subprocesses without overriding the host."""

    load_dotenv(local_env_file(), override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GENEPROT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    runtime_root: Path = Path("runtime")
    database_path: Path = Path("runtime/geneprot.sqlite3")
    artifact_root: Path = Path("runtime/artifacts")
    upload_root: Path = Path("runtime/uploads")
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    public_origin: str = "http://127.0.0.1:3000"
    scientific_profile: ScientificProfile = "notebook-v2-compat"
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    max_vcf_records: int = Field(default=100_000, ge=1)

    def ensure_runtime_directories(self) -> None:
        for path in (self.runtime_root, self.artifact_root, self.upload_root):
            path.mkdir(parents=True, exist_ok=True)
