"""Which service a new job goes to: active services and the assigned one per model group."""

from collections.abc import Collection

from .db import Database
from .models import services_with
from .models.catalog import GROUPS, CatalogModel
from .services import SERVICES

DEFAULT_SETTING = "service.default"  # from older databases, no longer written: the service of groups not in GROUPS_SETTING
GROUPS_SETTING = "service.groups"


def active_setting(service: str) -> str:
    return f"{service}.active"


def is_active(db: Database, service: str) -> bool:
    return db.get_setting(active_setting(service), True) is not False


def set_active(db: Database, service: str, active: bool) -> None:
    db.set_setting(active_setting(service), active)


def _fallback(db: Database) -> str:
    saved = db.get_setting(DEFAULT_SETTING)
    return saved if saved in SERVICES else next(iter(SERVICES))


def group_services(db: Database) -> dict[str, str]:
    """Model group → its assigned service, for every group."""
    saved, fallback = db.get_setting(GROUPS_SETTING), _fallback(db)
    saved = saved if isinstance(saved, dict) else {}
    return {key: saved[key] if saved.get(key) in SERVICES else fallback for key, _, _ in GROUPS}


def save_choice(db: Database, groups: dict[str, str]) -> None:
    """Assign the given groups; the others and unknown services stay as they are."""
    db.set_setting(GROUPS_SETTING, group_services(db)
                   | {key: service for key, service in groups.items() if service in SERVICES})


def assigned_service(db: Database, model: CatalogModel) -> str:
    return group_services(db).get(model.group) or _fallback(db)


def pick_service(db: Database, model: CatalogModel, usable: Collection[str], wanted: str = "") -> str:
    """`wanted` if the model can be sent there, else the assigned service, else the other one.

    Without a usable service the answer is one that has the model, so that the form can still be shown.
    """
    offered = services_with(model.family, model.variant)
    assigned = assigned_service(db, model)
    order = [service for service in (wanted, assigned, *offered) if service in offered]
    return next((service for service in order if service in usable), order[0])
