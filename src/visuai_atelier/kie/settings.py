"""The kie.ai key and address, kept in the database `settings` table."""

from dataclasses import dataclass

from ..db import Database
from ..services import KeyConfig, validate_service_url

DEFAULT_BASE_URL = "https://api.kie.ai"

KEY_API_KEY = "kie.api_key"
KEY_BASE_URL = "kie.base_url"


@dataclass(frozen=True)
class KieConfig(KeyConfig):
    base_url: str


def load_kie_config(db: Database) -> KieConfig:
    return KieConfig(api_key=db.get_setting(KEY_API_KEY, ""), base_url=db.get_setting(KEY_BASE_URL, DEFAULT_BASE_URL))


def save_kie_config(db: Database, api_key: str | None, base_url: str) -> KieConfig:
    """`api_key` None keeps the stored key, "" removes it. The address is checked before anything is saved."""
    base_url = validate_service_url(base_url)
    if api_key is not None:
        db.set_setting(KEY_API_KEY, api_key.strip())
    db.set_setting(KEY_BASE_URL, base_url)
    return load_kie_config(db)
