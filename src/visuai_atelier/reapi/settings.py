"""The reAPI key and addresses, kept in the database `settings` table.

`REAPI_*` from `.env` only fill entries the table does not have yet (import_reapi_from_env).
"""

import ipaddress
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from pydantic import SecretStr

from ..config import Settings
from ..db import Database
from ..errors import UserError

logger = logging.getLogger("visuai_atelier")

DEFAULT_BASE_URL = "https://api.reapi.ai/v1"
DEFAULT_MCP_URL = "https://api.reapi.ai/api/mcp"

KEY_API_KEY = "reapi.api_key"
KEY_BASE_URL = "reapi.base_url"
KEY_MCP_URL = "reapi.mcp_url"

URL_ERROR_KEY = "settings.reapi.error.url"
_NUMERIC_LABEL = re.compile(r"\d+|0x[0-9a-f]*")
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


@dataclass(frozen=True)
class ReapiConfig:
    api_key: str = field(repr=False)
    base_url: str
    mcp_url: str

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    @property
    def masked_key(self) -> str:
        if not self.api_key:
            return ""
        return "••••" + self.api_key[-4:] if len(self.api_key) >= 8 else "••••"

    def secret(self) -> SecretStr:
        return SecretStr(self.api_key)


def _url_error(url: str) -> UserError:
    return UserError(f"Invalid reAPI address: {url!r}", URL_ERROR_KEY)


def validate_reapi_url(url: str) -> str:
    """Return the trimmed address, or raise if it is not https or points into the own network."""
    cleaned = url.strip().rstrip("/")
    try:
        parts = urlsplit(cleaned)
        _ = parts.port  # raises ValueError for a broken port
    except ValueError:
        raise _url_error(url) from None
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme != "https" or not host or parts.username is not None or parts.password is not None:
        raise _url_error(url)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # A numeric or hex last label ("127.1", "0x7f.0.0.1") is an IPv4 short form the OS resolver
        # accepts; no real top-level domain looks like that.
        if (host == "localhost" or "." not in host or host.endswith(_LOCAL_SUFFIXES)
                or _NUMERIC_LABEL.fullmatch(host.rsplit(".", 1)[1])):
            raise _url_error(url) from None
    else:
        # is_global also leaves out carrier NAT (100.64.0.0/10, e.g. Tailscale); multicast counts as global
        if (not address.is_global or address.is_private or address.is_loopback or address.is_link_local
                or address.is_reserved or address.is_multicast or address.is_unspecified):
            raise _url_error(url)
    return cleaned


def load_reapi_config(db: Database) -> ReapiConfig:
    return ReapiConfig(
        api_key=db.get_setting(KEY_API_KEY, ""),
        base_url=db.get_setting(KEY_BASE_URL, DEFAULT_BASE_URL),
        mcp_url=db.get_setting(KEY_MCP_URL, DEFAULT_MCP_URL),
    )


def import_reapi_from_env(db: Database, settings: Settings) -> list[str]:
    """Take over `REAPI_*` from `.env` for entries the database does not have yet."""
    taken: list[str] = []
    key = settings.reapi_api_key.get_secret_value() if settings.reapi_api_key else ""
    if "reapi_api_key" in settings.model_fields_set and key and db.get_setting(KEY_API_KEY) is None:
        db.set_setting(KEY_API_KEY, key)
        taken.append("REAPI_API_KEY")
    for field, db_key, name in (
        ("reapi_base_url", KEY_BASE_URL, "REAPI_BASE_URL"),
        ("reapi_mcp_url", KEY_MCP_URL, "REAPI_MCP_URL"),
    ):
        if field not in settings.model_fields_set or db.get_setting(db_key) is not None:
            continue
        try:
            value = validate_reapi_url(getattr(settings, field))
        except UserError:
            logger.warning("%s from .env is not a safe https address; ignored", name)
            continue
        db.set_setting(db_key, value)
        taken.append(name)
    if taken:
        logger.warning("reAPI settings taken over from .env (%s); delete them there", ", ".join(taken))
    return taken


def env_leftovers(settings: Settings) -> list[str]:
    """Names of the `REAPI_*` values that are still set in `.env`."""
    names = {"reapi_api_key": "REAPI_API_KEY", "reapi_base_url": "REAPI_BASE_URL", "reapi_mcp_url": "REAPI_MCP_URL"}
    return [name for field, name in names.items() if field in settings.model_fields_set]


def save_reapi_config(db: Database, api_key: str | None, base_url: str, mcp_url: str) -> ReapiConfig:
    """`api_key` None keeps the stored key, "" removes it. Addresses are checked before anything is saved."""
    base_url = validate_reapi_url(base_url)
    mcp_url = validate_reapi_url(mcp_url)
    if api_key is not None:
        db.set_setting(KEY_API_KEY, api_key.strip())
    db.set_setting(KEY_BASE_URL, base_url)
    db.set_setting(KEY_MCP_URL, mcp_url)
    return load_reapi_config(db)
