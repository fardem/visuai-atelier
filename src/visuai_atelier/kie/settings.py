"""The kie.ai key and address, kept in the database `settings` table."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..db import Database
from ..services import KeyConfig, validate_key, validate_service_url

DEFAULT_BASE_URL = "https://api.kie.ai"

KEY_API_KEY = "kie.api_key"
KEY_BASE_URL = "kie.base_url"
KEY_PRICES = "kie.prices"  # key in prices.LISTED → credits, taken over from kie.ai's list by service_check.py


@dataclass(frozen=True)
class KieConfig(KeyConfig):
    base_url: str
    # Read for each estimate: a check can change the prices at any time.
    prices: Callable[[], Mapping[str, float]] = field(default=dict, repr=False, compare=False)


def load_kie_config(db: Database) -> KieConfig:
    return KieConfig(api_key=db.get_setting(KEY_API_KEY, ""), base_url=db.get_setting(KEY_BASE_URL, DEFAULT_BASE_URL),
                     prices=lambda: db.get_setting(KEY_PRICES, {}))


def save_kie_config(db: Database, api_key: str | None, base_url: str,
                    also: Mapping[str, Any] | None = None) -> KieConfig:
    """`api_key` None keeps the stored key, "" removes it. `also`: further settings stored in the same transaction."""
    key = {} if api_key is None else {KEY_API_KEY: validate_key(api_key)}
    db.set_settings({**key, KEY_BASE_URL: validate_service_url(base_url), **(also or {})})
    return load_kie_config(db)
