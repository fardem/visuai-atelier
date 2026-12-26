"""Projects are folders in BASE_DIR. The file system is the source of truth.

Names must work on Windows/SMB, so the folders stay visible in Explorer and
DaVinci. Names starting with `_ . @ #` are reserved for the app and for NAS
system folders (e.g. Synology `@eaDir`, `#recycle`) and are never projects.
"""

import errno
import logging
import os
import unicodedata
from collections.abc import Iterable
from pathlib import Path

from .config import WINDOWS_RESERVED, Settings
from .db import Database
from .errors import UserError

MAX_NAME_LENGTH = 64
INVALID_CHARS = frozenset('<>:"/\\|?*')
RESERVED_PREFIXES = ("_", ".", "@", "#")
DEFAULT_REFERENCES = "Referenzen"
DEFAULT_FOLDER_TEMPLATE = ("References", "Shots", "Assets", "Images")  # the first is replaced by the references folder
REFERENCES_SETTING = "ui.references_folder"
FOLDER_TEMPLATE_SETTING = "ui.folder_template"
logger = logging.getLogger("visuai_atelier.projects")
_left_out: set[str] = set()  # paths that read_folder has logged


class InvalidName(UserError):
    """A name that no project, folder or file can have; the key names the reason."""


class NotFound(LookupError):
    pass


class ShareMissing(OSError):
    """BASE_DIR cannot be read, or it lacks the marker file: the NAS is off or the share is not mounted."""


def validate_name(name: str) -> str:
    """Return name if it is a safe folder name, else raise InvalidName."""
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        raise InvalidName(f"name must be 1 to {MAX_NAME_LENGTH} characters", "projects.invalid.length", max=MAX_NAME_LENGTH)
    if any(char in INVALID_CHARS or ord(char) < 32 for char in name):
        raise InvalidName('name must not contain < > : " / \\ | ? * or control characters', "projects.invalid.characters")
    if name.startswith(RESERVED_PREFIXES) or name[0] == " ":
        raise InvalidName("name must not start with _ . @ # or a space", "projects.invalid.start")
    if name[-1] in ". ":
        raise InvalidName("name must not end with a dot or a space", "projects.invalid.end")
    if name.split(".")[0].upper() in WINDOWS_RESERVED:
        raise InvalidName("name is reserved on Windows", "projects.invalid.reserved")
    return name


def name_key(name: str) -> str:
    """Equal for two spellings of one file name: SMB ignores case, and macOS writes an umlaut as two characters."""
    return unicodedata.normalize("NFC", name).casefold()


def is_hidden_file(name: str) -> bool:
    """Files the app never shows. Cameras write _MG_1234.jpg, so RESERVED_PREFIXES apply to folders only."""
    return name.startswith(".") or name.casefold() in ("thumbs.db", "desktop.ini")


def standard_folders(settings: Settings) -> tuple[str, ...]:
    """The folders every project has, besides its references folder."""
    return (
        settings.folder_inbox,
        settings.folder_images,
        settings.folder_original,
        settings.folder_meta,
    )


def _is_valid(name: str) -> bool:
    try:
        validate_name(name)
    except InvalidName:
        return False
    return True


def _is_utf8(name: str) -> bool:
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def read_folder(path: str | Path) -> list[os.DirEntry[str]]:
    """The entries of a folder from one listing. It brings the type of each entry, so on a network share is_dir and
    is_file cost no further request; only links are followed.

    A name that is not UTF-8 is left out, as no address can hold it, and logged once.
    """
    entries = []
    with os.scandir(path) as listing:
        for entry in listing:
            if _is_utf8(entry.name):
                entries.append(entry)
            elif entry.path not in _left_out:
                _left_out.add(entry.path)
                logger.warning("%r is not listed: its name is not valid UTF-8", entry.path)
    return entries


def read_existing(path: str | Path) -> list[os.DirEntry[str]]:
    """read_folder, empty for a folder deleted since its parent was listed."""
    try:
        return read_folder(path)
    except (FileNotFoundError, NotADirectoryError):
        return []


def is_gone(error: OSError) -> bool:
    """Whether an entry was deleted since the listing, or is a link that leads to itself; else the share fails."""
    return isinstance(error, FileNotFoundError) or error.errno == errno.ELOOP


def folder_names(entries: Iterable[os.DirEntry[str]]) -> list[str]:
    """Names of the folders among the entries, also of links to folders."""
    names = []
    for entry in entries:
        try:
            if entry.is_dir():
                names.append(entry.name)
        except OSError as exc:
            if not is_gone(exc):
                raise
    return names


def check_share(settings: Settings) -> None:
    """Raise ShareMissing unless the share with the projects is there."""
    try:
        read_folder(settings.base_dir)
        marked = not settings.base_dir_marker or (settings.base_dir / settings.base_dir_marker).is_file()
    except OSError as exc:
        raise ShareMissing(f"{settings.base_dir} cannot be read: {exc.strerror or exc}") from exc
    if not marked:
        raise ShareMissing(f"{settings.base_dir} has no file {settings.base_dir_marker}: is the NAS share mounted?")


def list_projects(settings: Settings) -> list[str]:
    """All usable folders directly in BASE_DIR, sorted case-insensitively."""
    return sorted(filter(_is_valid, folder_names(read_folder(settings.base_dir))), key=str.casefold)


def projects_on_share(settings: Settings) -> list[str]:
    """list_projects; ShareMissing for an empty mount point, or if there is no project and no marker file is set."""
    projects = list_projects(settings)
    if not projects:
        check_share(settings)
        if not settings.base_dir_marker:
            raise ShareMissing(f"{settings.base_dir} holds no project: is the NAS share mounted?")
    return projects


def list_unusable_folders(settings: Settings) -> list[tuple[str, InvalidName]]:
    """Folders in BASE_DIR that look like projects but have names invalid on Windows/SMB, with the reason.

    Folders starting with _ . @ # are internal on purpose and not listed.
    """
    unusable: list[tuple[str, InvalidName]] = []
    for name in folder_names(read_folder(settings.base_dir)):
        if name.startswith(RESERVED_PREFIXES):
            continue
        try:
            validate_name(name)
        except InvalidName as exc:
            unusable.append((name, exc))
    return sorted(unusable, key=lambda item: item[0].casefold())


def project_dir(settings: Settings, name: str) -> Path:
    """Path of an existing project, else NotFound."""
    try:
        validate_name(name)
    except InvalidName as exc:
        raise NotFound(name) from exc
    path = settings.base_dir / name
    if not path.is_dir():
        raise NotFound(name)
    return path


def ensure_structure(settings: Settings, name: str) -> Path:
    """Create missing standard subfolders in an existing project folder."""
    path = project_dir(settings, name)
    for folder in standard_folders(settings):
        (path / folder).mkdir(exist_ok=True)
    return path


def create_project(settings: Settings, name: str, folders: Iterable[str] = (), references: str = "") -> Path:
    """A new project with the standard subfolders and the references folder, then `folders` (such as `Images/Scenes`).

    `references` is the name of the references folder; empty: FOLDER_REFERENCES."""
    validate_name(name)
    check_share(settings)  # an empty mount point would take the folder on the local disk
    path = settings.base_dir / name
    if any(name_key(entry.name) == name_key(name) for entry in settings.base_dir.iterdir()):
        raise FileExistsError(name)
    path.mkdir()
    ensure_structure(settings, name)
    (path / (references or settings.folder_references)).mkdir(exist_ok=True)
    for rel in folders:
        create_subfolder(path, rel)
    return path


def existing_spelling(project: Path, rel: str) -> str:
    """`rel` with each folder that has the name_key of an existing one written like that one."""
    path, parts = project, []
    for part in rel.split("/"):
        present = folder_names(read_existing(path))
        if part not in present:
            part = next((name for name in present if name_key(name) == name_key(part)), part)
        parts.append(part)
        path = path / part
    return "/".join(parts)


def create_subfolder(project: Path, rel: str) -> Path:
    """Create a nested folder such as `Shots/S01`; every segment is validated."""
    path = project
    for segment in rel.split("/"):
        path = path / validate_name(segment)
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_inside(root: Path, rel: str) -> Path:
    """Resolve rel below root; raise NotFound if it would leave root (also via symlinks) or holds a null character."""
    if "\0" in rel or Path(rel).is_absolute():
        raise NotFound(rel)
    base = root.resolve()
    candidate = (base / rel).resolve()
    if not candidate.is_relative_to(base):
        raise NotFound(rel)
    return candidate


def own_path(project: Path, rel: str) -> str:
    """The path in the project that `rel` leads to over links, "" for the project itself. NotFound if it leads outside."""
    own = resolve_inside(project, rel).relative_to(project.resolve()).as_posix()
    return "" if own == "." else own


def references_name(db: Database) -> str:
    """Name of the references folder in new projects, from the Settings page."""
    saved = db.get_setting(REFERENCES_SETTING)
    return saved if isinstance(saved, str) and _is_valid(saved) else DEFAULT_REFERENCES


def references_folder(db: Database, settings: Settings, project: Path) -> str:
    """The folder that takes uploaded references: the one named in the settings, else an existing FOLDER_REFERENCES."""
    name = references_name(db)
    present = {folder.casefold(): folder for folder in folder_names(read_folder(project))}
    return present.get(name.casefold()) or present.get(settings.folder_references.casefold()) or name


def folder_template(db: Database, settings: Settings) -> list[str]:
    """The folders that a new project gets when "Create folder template" is ticked: a leading `References`,
    FOLDER_REFERENCES or `Images` stands for the configured folder, and lines that fail parse_folder_template are left out."""
    saved = db.get_setting(FOLDER_TEMPLATE_SETTING)
    references = references_name(db)
    tops = {"references": references, settings.folder_references.casefold(): references,
            "images": settings.folder_images}
    usable: list[str] = []
    for rel in DEFAULT_FOLDER_TEMPLATE if saved is None else saved:
        top, slash, rest = rel.partition("/")
        try:
            usable += parse_folder_template(tops.get(top.casefold(), top) + slash + rest, settings, references)
        except UserError:
            continue
    return parse_folder_template("\n".join(usable), settings, references)


def parse_folder_template(text: str, settings: Settings, references: str) -> list[str]:
    """Folder paths in a project, one per line, not in the inbox; blank and repeated lines are dropped, and a folder
    keeps its first spelling (SMB ignores case). UserError names the first line that cannot be used."""
    spelling = {top.casefold(): top for top in (references, settings.folder_images)}
    paths: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        rel = line.strip().strip("/")
        if not rel:
            continue
        parts = rel.split("/")
        if parts[0].casefold() == settings.folder_inbox.casefold() or not all(_is_valid(part) for part in parts):
            raise UserError(f"folder template line {number} is not usable", "template.error.line", line=number,
                            path=line.strip())
        path = ""
        for part in parts:
            written = f"{path}/{part}" if path else part
            path = spelling.setdefault(written.casefold(), written)
        if path not in paths:
            paths.append(path)
    return paths
