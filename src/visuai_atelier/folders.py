"""One order for the top folders of a project, set on the Settings page and used by every page that lists folders."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .config import Settings
from .db import Database
from .fileops import is_inbox
from .gallery import list_folder, natural_key
from .projects import (InvalidName, NotFound, folder_template, list_projects, name_key, project_dir, references_name,
                       validate_name)
from .storage import file_folders, saved_storage, storage_test

ORDER_SETTING = "ui.folder_order"
LIBRARY_FOLDERS_SETTING = "ui.library_folders"


@dataclass(frozen=True)
class FolderOrder:
    """Top folders by rank, those without a rank after them by name. Names compare by projects.name_key."""

    ranks: Mapping[str, int]
    aliases: Mapping[str, str]  # the references folder of older projects ranks like the current one

    def same(self, name: str) -> str:
        """Equal for two names that share a row on the Settings page."""
        return self.aliases.get(name_key(name), name_key(name))

    def key(self, name: str) -> tuple[int, Any]:
        return self.ranks.get(self.same(name), len(self.ranks)), natural_key(name)


def _names(db: Database, key: str) -> list[str]:
    saved = db.get_setting(key)
    return [name for name in saved if isinstance(name, str)] if isinstance(saved, list) else []


def folder_order(db: Database, settings: Settings) -> FolderOrder:
    """The saved order. Until one is saved: the ticked Library folders, then references, Shots, Assets and images."""
    references = references_name(db)
    aliases = {name_key(settings.folder_references): name_key(references)}
    names = _names(db, ORDER_SETTING) or [*_names(db, LIBRARY_FOLDERS_SETTING), references, "Shots", "Assets",
                                          settings.folder_images]
    ranks: dict[str, int] = {}
    for name in names:
        ranks.setdefault(aliases.get(name_key(name), name_key(name)), len(ranks))
    return FolderOrder(ranks, aliases)


def chosen_folders(db: Database) -> list[str]:
    """The folders ticked for the Library; [] for all."""
    return _names(db, LIBRARY_FOLDERS_SETTING)


def clean_folder_names(names: list[str], inbox: str) -> list[str]:
    """The folder names in their order, without repeats, the inbox and names a folder cannot have."""
    usable: dict[str, str] = {}
    for name in names:
        try:
            valid = name_key(validate_name(name)) != name_key(inbox)
        except InvalidName:
            valid = False
        if valid:
            usable.setdefault(name_key(name), name)
    return list(usable.values())


@dataclass(frozen=True)
class FolderRow:
    """A row of the folder order card."""

    name: str
    ticked: bool  # for the Library
    kinds: frozenset[str] | None  # what it takes as a storage folder; None if it cannot be one


def folder_rows(db: Database, settings: Settings) -> list[FolderRow]:
    """The top folders of the template and of all projects, and names that are ticked or a storage folder but in no
    project, so that they can be unticked."""
    order = folder_order(db, settings)
    chosen = chosen_folders(db)
    names = [references_name(db), settings.folder_images]
    names += [path.partition("/")[0] for path in folder_template(db, settings)]
    for project in list_projects(settings):
        try:
            names += list_folder(project_dir(settings, project), "").subfolders
        except NotFound:
            continue
    rows: dict[str, str] = {}
    for name in [*names, *chosen, *saved_storage(db, settings)]:
        if not is_inbox(settings, name):
            rows.setdefault(order.same(name), name)
    ticked = {order.same(name) for name in chosen}
    storage, possible = file_folders(db, settings), storage_test(db, settings)
    return [FolderRow(name, order.same(name) in ticked,
                      (storage.kinds_of(name) or frozenset()) if possible(name) else None)
            for name in sorted(rows.values(), key=order.key)]
