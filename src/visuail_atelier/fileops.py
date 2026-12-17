"""File operations in project folders: never overwrite, compare names case-insensitively.

The NAS is also used from Windows over SMB, where `a.png` and `A.PNG` are the same file.
"""

from pathlib import Path

from .config import Settings
from .errors import UserError
from .projects import RESERVED_PREFIXES, InvalidName, NotFound, resolve_inside, validate_name

NAME_ATTEMPTS = 100


def free_name(folder: Path, stem: str, extension: str) -> Path:
    """First of `stem.ext`, `stem-2.ext`, `stem-3.ext` … not taken in folder in any letter case."""
    taken = {entry.name.casefold() for entry in folder.iterdir()}
    candidate, number = f"{stem}.{extension}", 1
    while candidate.casefold() in taken:
        number += 1
        candidate = f"{stem}-{number}.{extension}"
    return folder / candidate


def place_without_overwrite(temp: Path, folder: Path, stem: str, extension: str) -> Path:
    """Move temp to the next free name; the name is reserved atomically, so nothing is overwritten."""
    for _ in range(NAME_ATTEMPTS):
        target = free_name(folder, stem, extension)
        try:
            with open(target, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            continue
        temp.replace(target)
        return target
    raise OSError(f"no free name for {stem}.{extension}")


# --- folders the gallery may change -----------------------------------------------------

MAX_TARGET_FOLDERS = 500


def _hidden(part: str) -> bool:
    return part.startswith(RESERVED_PREFIXES)


def _is_inbox(settings: Settings, parts: tuple[str, ...]) -> bool:
    return bool(parts) and parts[0].casefold() == settings.folder_inbox.casefold()


def managed_folder(settings: Settings, project: Path, rel: str) -> Path:
    """Resolved folder `rel` in project ("" is the top level) that the gallery may change.

    NotFound if it is missing, outside the project or hidden; UserError if it is the Inbox.
    """
    if "\\" in rel or Path(rel).is_absolute():
        raise NotFound(rel)
    parts = tuple(rel.split("/")) if rel else ()
    if any(not part or _hidden(part) for part in parts):
        raise NotFound(rel)
    readonly = UserError("the Inbox is changed on the Inbox page", "error.folder_readonly")
    if _is_inbox(settings, parts):  # any spelling: on SMB `inbox` is the Inbox
        raise readonly
    root = project.resolve()
    folder = resolve_inside(root, rel)
    resolved_parts = folder.relative_to(root).parts
    if any(_hidden(part) for part in resolved_parts) or not folder.is_dir():
        raise NotFound(rel)
    if _is_inbox(settings, resolved_parts):  # reached through a link
        raise readonly
    return folder


def create_folder(settings: Settings, project: Path, rel: str, name: str) -> str:
    """Create folder `name` in `rel`; returns the new folder's path relative to the project."""
    folder = managed_folder(settings, project, rel)
    try:
        validate_name(name)
    except InvalidName as exc:
        raise UserError(str(exc), "folders.error.invalid_name") from exc
    exists = UserError("a folder or file with this name exists", "error.folder_exists", name=name)
    if any(entry.name.casefold() == name.casefold() for entry in folder.iterdir()):
        raise exists
    try:
        (folder / name).mkdir()
    except FileExistsError:
        raise exists from None
    return f"{rel}/{name}" if rel else name


def target_folders(settings: Settings, project: Path) -> list[str]:
    """"" for the top level, then every visible folder depth-first, sorted per level; no Inbox."""
    found = [""]

    def walk(folder: Path, rel: str) -> None:
        entries = sorted(
            (entry for entry in folder.iterdir() if entry.is_dir() and not entry.is_symlink()),
            key=lambda entry: entry.name.casefold(),
        )
        for entry in entries:
            if len(found) >= MAX_TARGET_FOLDERS:
                return
            child = f"{rel}/{entry.name}" if rel else entry.name
            if _hidden(entry.name) or (not rel and _is_inbox(settings, (entry.name,))):
                continue
            found.append(child)
            walk(entry, child)

    walk(project, "")
    return found[:MAX_TARGET_FOLDERS]
