"""Which service a new job goes to: active services, the default service and the preset per model group."""

from collections.abc import Collection

from .db import Database
from .models import services_with
from .models.catalog import GROUPS, CatalogModel
from .services import SERVICES

DEFAULT_SETTING = "service.default"
GROUPS_SETTING = "service.groups"
PRESET_GROUPS = {"gpt-image": "reapi"}  # until the user saves the card


def is_active(db: Database, service: str) -> bool:
    return db.get_setting(f"{service}.active", True) is not False


def set_active(db: Database, service: str, active: bool) -> None:
    db.set_setting(f"{service}.active", active)


def default_service(db: Database) -> str:
    saved = db.get_setting(DEFAULT_SETTING)
    return saved if saved in SERVICES else next(iter(SERVICES))


def group_services(db: Database) -> dict[str, str]:
    """Group key → preset service; "" where the default service applies."""
    saved = db.get_setting(GROUPS_SETTING)
    saved = saved if isinstance(saved, dict) else PRESET_GROUPS
    return {key: saved[key] if saved.get(key) in SERVICES else "" for key, _, _ in GROUPS}


def save_choice(db: Database, default: str, groups: dict[str, str]) -> None:
    db.set_setting(DEFAULT_SETTING, default)
    db.set_setting(GROUPS_SETTING, {key: service for key, service in groups.items() if service})


def preset_service(db: Database, model: CatalogModel) -> str:
    return group_services(db).get(model.group) or default_service(db)


def pick_service(db: Database, model: CatalogModel, usable: Collection[str], wanted: str = "") -> str:
    """`wanted` if the model can be sent there, else the preset service, else the other one.

    Without a usable service the answer is one that has the model, so that the form can still be shown.
    """
    offered = services_with(model.family, model.variant)
    preset = preset_service(db, model)
    order = [service for service in (wanted, preset, *offered) if service in offered]
    return next((service for service in order if service in usable), order[0])
