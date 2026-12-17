"""Application settings, read from environment variables and `.env`.

Domain, paths and keys have no defaults here: they must come from the
environment. Values with defaults follow docs/concept.md.
"""

import os
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Required: where things live and how the app is reached.
    base_dir: Path
    data_dir: Path
    public_base_url: str

    # reAPI (needed from build phase 2 on). URLs default to reAPI's documented endpoints.
    reapi_api_key: SecretStr | None = None
    reapi_base_url: str = "https://api.reapi.ai/v1"
    reapi_mcp_url: str = "https://api.reapi.ai/api/mcp"

    # Public hand-over folder for reference images.
    webtemp_ttl_minutes: int = Field(default=60, ge=1, le=1440)
    webtemp_dirname: str = "_webtemp"
    webtemp_delete_on_complete: bool = True
    handover_backend: Literal["webtemp", "imgbb", "r2"] = "webtemp"

    # Folder names inside each project.
    folder_inbox: str = "Eingang"
    folder_references: str = "Referenzen"
    folder_images: str = "Bilder"
    folder_original: str = "_original"
    folder_meta: str = "_meta"

    default_language: Literal["en", "de", "tr"] = "en"

    @field_validator("base_dir", "data_dir")
    @classmethod
    def _writable_directory(cls, value: Path) -> Path:
        if not value.is_dir():
            raise ValueError(f"directory does not exist: {value}")
        if not os.access(value, os.W_OK):
            raise ValueError(f"directory is not writable: {value}")
        return value

    @field_validator("webtemp_dirname")
    @classmethod
    def _hidden_folder_name(cls, value: str) -> str:
        # One folder directly in BASE_DIR, hidden from the project list. The purge
        # job deletes inside it, so it must never be BASE_DIR or a project.
        if (
            value in {".", ".."}
            or not value.startswith(("_", "."))
            or value[-1] in ". "
            or any(char in '<>:"/\\|?*' or ord(char) < 32 for char in value)
        ):
            raise ValueError("must be a single folder name that starts with _ or .")
        return value

    @field_validator("public_base_url", "reapi_base_url", "reapi_mcp_url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("https://", "http://")):
            raise ValueError("must start with https:// or http://")
        return value

    @property
    def webtemp_dir(self) -> Path:
        return self.base_dir / self.webtemp_dirname


def load_settings() -> Settings:
    """Load settings from the environment and `.env`."""
    return Settings()
