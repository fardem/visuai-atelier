"""Storage folders: top folders that hold any kind of file, set on the Settings page by name for all projects."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .config import Settings
from .db import Database
from .gallery import KINDS, file_kind, is_media_name
from .projects import InvalidName, name_key, references_name, validate_name

STORAGE_SETTING = "ui.storage_folders"


@dataclass(frozen=True)
class FileFolders:
    """The kinds of files each storage folder takes. A folder without kinds is a gallery folder."""

    kinds: Mapping[str, frozenset[str]]  # by projects.name_key of the top folder

    def kinds_of(self, rel: str) -> frozenset[str] | None:
        """The kinds the folder `rel` or its top folder takes; None for a gallery folder."""
        return self.kinds.get(name_key(rel.partition("/")[0]))

    def shows(self, rel: str, name: str) -> bool:
        """Whether a file in the folder `rel` is listed. A storage folder also lists kinds that it does not take."""
        return self.kinds_of(rel) is not None or is_media_name(name)

    def accepts(self, rel: str, name: str) -> bool:
        """Whether the app may put a file of this name into the folder `rel`."""
        kinds = self.kinds_of(rel)
        if kinds is None:
            return is_media_name(name)
        return "other" in kinds or file_kind(name) in kinds


def storage_test(db: Database, settings: Settings) -> Callable[[str], bool]:
    """Tells whether a top folder of this name can be a storage folder. The folders the app fills itself cannot:
    uploaded references and saved frames always need a place."""
    own = {name_key(folder) for folder in (
        references_name(db), settings.folder_references, settings.folder_images, settings.folder_inbox,
        settings.folder_original, settings.folder_meta, settings.folder_trash)}

    def possible(name: str) -> bool:
        try:
            return name_key(validate_name(name)) not in own
        except InvalidName:
            return False

    return possible


def saved_storage(db: Database, settings: Settings) -> dict[str, frozenset[str]]:
    """Name and kinds of the storage folders in the settings, without unknown kinds and folders that cannot be one."""
    saved = db.get_setting(STORAGE_SETTING)
    possible = storage_test(db, settings)
    found: dict[str, frozenset[str]] = {}
    for name, chosen in saved.items() if isinstance(saved, dict) else ():
        kinds = frozenset(kind for kind in KINDS if isinstance(chosen, list) and kind in chosen)
        if kinds and possible(name):
            found[name] = kinds
    return found


def ticked_storage(db: Database, settings: Settings, names: list[str], ticked: list[str]) -> dict[str, list[str]]:
    """The setting for ticks such as `Extras/audio`, for the folders among `names` that can be a storage folder."""
    possible = storage_test(db, settings)
    chosen = {name: [kind for kind in KINDS if f"{name}/{kind}" in ticked] for name in names if possible(name)}
    return {name: kinds for name, kinds in chosen.items() if kinds}


def file_folders(db: Database, settings: Settings) -> FileFolders:
    return FileFolders({name_key(name): kinds for name, kinds in saved_storage(db, settings).items()})
