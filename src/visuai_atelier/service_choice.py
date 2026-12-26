"""Which service a new job goes to: active services and the assigned one per model group."""

from collections.abc import Collection

from .db import Database
from .models import services_with
from .models.catalog import GROUPS, CatalogModel, all_models
from .services import SERVICES

DEFAULT_SETTING = "service.default"  # from older databases, no longer written: the service of groups not in GROUPS_SETTING
GROUPS_SETTING = "service.groups"
# Group → preselected service, for groups without an entry in GROUPS_SETTING; goes before DEFAULT_SETTING
PRESELECTED = {"muse-image": "reapi", "muse-video": "reapi", "vidu": "kie", "grok": "kie", "gemini-omni": "beatapi",
               "kling-video": "beatapi", "happywan": "beatapi", "veo": "beatapi"}
OLDER_GROUPS = ("kling-video", "happywan", "veo")  # DEFAULT_SETTING goes first: it assigned them before


def active_setting(service: str) -> str:
    return f"{service}.active"


def is_active(db: Database, service: str) -> bool:
    return db.get_setting(active_setting(service), True) is not False


def set_active(db: Database, service: str, active: bool) -> None:
    db.set_setting(active_setting(service), active)


def _fallback(db: Database) -> str:
    saved = db.get_setting(DEFAULT_SETTING)
    return saved if saved in SERVICES else next(iter(SERVICES))


def services_by_group() -> dict[str, list[str]]:
    """Model group → the services that have at least one of its models."""
    offered: dict[str, set[str]] = {key: set() for key, _, _ in GROUPS}
    for model in all_models():
        if model.group in offered:
            offered[model.group].update(services_with(model.family, model.variant))
    return {key: [service for service in SERVICES if service in found] for key, found in offered.items()}


def group_services(db: Database) -> dict[str, str]:
    """Model group → its assigned service, for every group."""
    saved, default = db.get_setting(GROUPS_SETTING), db.get_setting(DEFAULT_SETTING)
    saved = saved if isinstance(saved, dict) else {}
    return {key: next(service for service in (saved.get(key), default if key in OLDER_GROUPS else None,
                                              PRESELECTED.get(key), default, *offered) if service in offered)
            for key, offered in services_by_group().items()}


def save_choice(db: Database, groups: dict[str, str]) -> None:
    """Assign the given groups; the others stay as they are, and so does one named with a service that lacks it."""
    offered = services_by_group()
    db.set_setting(GROUPS_SETTING, group_services(db)
                   | {key: service for key, service in groups.items() if service in offered.get(key, ())})


def assigned_service(db: Database, model: CatalogModel) -> str:
    return group_services(db).get(model.group) or _fallback(db)


def pick_service(db: Database, model: CatalogModel, usable: Collection[str], wanted: str = "") -> str:
    """`wanted` if the model can be sent there, else the assigned service, else the first that takes it.

    Without a usable service the answer is one that has the model, so that the form can still be shown.
    """
    offered = services_with(model.family, model.variant)
    assigned = assigned_service(db, model)
    order = [service for service in (wanted, assigned, *offered) if service in offered]
    return next((service for service in order if service in usable), order[0])
