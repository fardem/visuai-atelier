"""The reAPI key and addresses, kept in the database `settings` table.

`REAPI_*` from `.env` only fill entries missing from the table (import_reapi_from_env).
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..config import Settings
from ..db import Database
from ..errors import UserError
from ..services import KeyConfig, validate_key, validate_service_url

logger = logging.getLogger("visuai_atelier")

DEFAULT_BASE_URL = "https://api.reapi.ai/v1"
DEFAULT_MCP_URL = "https://api.reapi.ai/api/mcp"

KEY_API_KEY = "reapi.api_key"
KEY_BASE_URL = "reapi.base_url"
KEY_MCP_URL = "reapi.mcp_url"


@dataclass(frozen=True)
class ReapiConfig(KeyConfig):
    base_url: str
    mcp_url: str


def load_reapi_config(db: Database) -> ReapiConfig:
    return ReapiConfig(
        api_key=db.get_setting(KEY_API_KEY, ""),
        base_url=db.get_setting(KEY_BASE_URL, DEFAULT_BASE_URL),
        mcp_url=db.get_setting(KEY_MCP_URL, DEFAULT_MCP_URL),
    )


def import_reapi_from_env(db: Database, settings: Settings) -> list[str]:
    """Take over `REAPI_*` from `.env` for entries missing from the database."""
    taken: list[str] = []
    key = settings.reapi_api_key.get_secret_value() if settings.reapi_api_key else ""
    if "reapi_api_key" in settings.model_fields_set and key and db.get_setting(KEY_API_KEY) is None:
        try:
            db.set_setting(KEY_API_KEY, validate_key(key))
            taken.append("REAPI_API_KEY")
        except UserError:
            logger.warning("REAPI_API_KEY from .env has characters that a key cannot have; ignored")
    for field, db_key, name in (
        ("reapi_base_url", KEY_BASE_URL, "REAPI_BASE_URL"),
        ("reapi_mcp_url", KEY_MCP_URL, "REAPI_MCP_URL"),
    ):
        if field not in settings.model_fields_set or db.get_setting(db_key) is not None:
            continue
        try:
            value = validate_service_url(getattr(settings, field))
        except UserError:
            logger.warning("%s from .env is not a safe https address; ignored", name)
            continue
        db.set_setting(db_key, value)
        taken.append(name)
    if taken:
        logger.warning("reAPI settings taken over from .env (%s); delete them there", ", ".join(taken))
    return taken


def env_leftovers(settings: Settings) -> list[str]:
    """Names of the `REAPI_*` values set in `.env`."""
    names = {"reapi_api_key": "REAPI_API_KEY", "reapi_base_url": "REAPI_BASE_URL", "reapi_mcp_url": "REAPI_MCP_URL"}
    return [name for field, name in names.items() if field in settings.model_fields_set]


def save_reapi_config(db: Database, api_key: str | None, base_url: str, mcp_url: str,
                      also: Mapping[str, Any] | None = None) -> ReapiConfig:
    """`api_key` None keeps the stored key, "" removes it. `also`: further settings stored in the same transaction."""
    key = {} if api_key is None else {KEY_API_KEY: validate_key(api_key)}
    db.set_settings({**key, KEY_BASE_URL: validate_service_url(base_url), KEY_MCP_URL: validate_service_url(mcp_url),
                     **(also or {})})
    return load_reapi_config(db)
