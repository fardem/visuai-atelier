"""Application settings, read from environment variables and `.env`.

Domain, paths and keys have no defaults here: they must come from the
environment. Values with defaults follow docs/concept.md.
"""

import os
import re
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Required: where things live and how the app is reached.
    base_dir: Path
    data_dir: Path
    public_base_url: str

    # reAPI: the key and addresses now live in the database (reapi/settings.py). REAPI_* here is only
    # read once, to take over values from an older installation; delete them from .env afterwards.
    reapi_api_key: SecretStr | None = None
    reapi_base_url: str = "https://api.reapi.ai/v1"
    reapi_mcp_url: str = "https://api.reapi.ai/api/mcp"

    # Public hand-over folder for reference images.
    webtemp_ttl_minutes: int = Field(default=60, ge=1, le=1440)
    webtemp_dirname: str = "_webtemp"
    webtemp_delete_on_complete: bool = True
    handover_backend: Literal["webtemp", "imgbb", "r2"] = "webtemp"

    # Folder names inside each project.
    folder_inbox: str = "Inbox"
    folder_references: str = "References"
    folder_images: str = "Images"
    folder_original: str = "_original"
    folder_meta: str = "_meta"
    # Deleted gallery images go into day folders here (hidden, never shown in the gallery)
    # and are removed for good after trash_days days.
    folder_trash: str = "_trash"
    trash_days: int = Field(default=30, ge=1, le=3650)

    default_language: Literal["en", "de", "tr"] = "en"

    # File in BASE_DIR that marks the real share. Without it the app does not start,
    # so an unmounted NAS never ends up with projects on the local disk. Empty = off.
    base_dir_marker: str = ".visuai-atelier"

    # Housekeeping: days to keep the public access log and unused thumbnails,
    # and how many thumbnails may be rendered at the same time.
    access_log_days: int = Field(default=30, ge=1, le=3650)
    thumb_cache_days: int = Field(default=30, ge=1, le=3650)
    thumbnail_workers: int = Field(default=2, ge=1, le=16)

    # Largest reference upload per request (all files together), in MB.
    upload_max_mb: int = Field(default=200, ge=1, le=4096)

    # Permission mask for new files and folders, octal like the shell's umask (002: the group may
    # write too, as with Samba). Empty: keep the container's default (022).
    umask: int | None = None

    @field_validator("base_dir", "data_dir")
    @classmethod
    def _writable_directory(cls, value: Path) -> Path:
        if not value.is_dir():
            raise ValueError(f"directory does not exist: {value}")
        if not os.access(value, os.W_OK):
            raise ValueError(f"directory is not writable: {value}")
        return value

    @field_validator("umask", mode="before")
    @classmethod
    def _octal_umask(cls, value: object) -> int | None:
        if value is None or value == "":
            return None
        if isinstance(value, int) and 0 <= value <= 0o777:
            return value
        text = str(value).strip()
        if not re.fullmatch(r"[0-7]{1,4}", text) or int(text, 8) > 0o777:
            raise ValueError("must be an octal mask such as 002 or 022")
        return int(text, 8)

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

    @field_validator("folder_inbox", "folder_references", "folder_images", "folder_original", "folder_meta",
                     "folder_trash", "base_dir_marker")
    @classmethod
    def _single_name(cls, value: str, info) -> str:
        # One file or folder name, valid on Windows/SMB too; leading _ or . (hidden) is fine.
        if info.field_name == "base_dir_marker" and value == "":
            return value
        if (
            not value
            or value in {".", ".."}
            or value[0] == " "
            or value[-1] in ". "
            or any(char in '<>:"/\\|?*' or ord(char) < 32 for char in value)
            or value.split(".")[0].upper() in WINDOWS_RESERVED
        ):
            raise ValueError("must be a single folder name, valid on Windows (no / \\ : * ? \" < > |, no trailing dot)")
        return value

    @field_validator("folder_trash")
    @classmethod
    def _hidden_trash(cls, value: str) -> str:
        # A visible trash would show in the gallery, and images could be deleted into it from itself.
        if not value.startswith(("_", ".")):
            raise ValueError("must start with _ or . (a hidden folder)")
        return value

    @model_validator(mode="after")
    def _folders_differ_and_share_is_mounted(self) -> "Settings":
        names = [self.folder_inbox, self.folder_references, self.folder_images, self.folder_original, self.folder_meta,
                 self.folder_trash]
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError("FOLDER_* names must differ from each other")
        if self.base_dir_marker and not (self.base_dir / self.base_dir_marker).is_file():
            raise ValueError(
                f"{self.base_dir} has no file {self.base_dir_marker}: is the NAS share mounted? "
                f"On first setup create the empty file {self.base_dir_marker} in the top folder of the share "
                "(or set BASE_DIR_MARKER= to turn this check off)"
            )
        return self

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
