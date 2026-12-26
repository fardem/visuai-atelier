"""The reAPI key and addresses, kept in the database `settings` table."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..db import Database
from ..services import KeyConfig, validate_key, validate_service_url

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


def save_reapi_config(db: Database, api_key: str | None, base_url: str, mcp_url: str,
                      also: Mapping[str, Any] | None = None) -> ReapiConfig:
    """`api_key` None keeps the stored key, "" removes it. `also`: further settings stored in the same transaction."""
    key = {} if api_key is None else {KEY_API_KEY: validate_key(api_key)}
    db.set_settings({**key, KEY_BASE_URL: validate_service_url(base_url), KEY_MCP_URL: validate_service_url(mcp_url),
                     **(also or {})})
    return load_reapi_config(db)
