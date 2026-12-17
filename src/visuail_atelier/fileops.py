"""File operations in project folders: never overwrite, compare names case-insensitively.

The NAS is also used from Windows over SMB, where `a.png` and `A.PNG` are the same file.
"""

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .config import Settings
from .db import Database
from .errors import UserError
from .gallery import is_image_name
from .inbox import free_meta_path
from .meta import write_meta
from .projects import RESERVED_PREFIXES, InvalidName, NotFound, project_dir, resolve_inside, validate_name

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
        try:
            temp.replace(target)
        except BaseException:
            target.unlink(missing_ok=True)  # drop the empty placeholder, keep temp for the caller
            raise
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


# --- move and rename images -------------------------------------------------------------


@dataclass
class MoveReport:
    moved: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # name taken in the target folder
    missing: list[str] = field(default_factory=list)  # gone, not an image, or not a plain name


@dataclass
class _Companion:
    """What the app knows about an image it generated: result row and/or meta file."""

    result_id: str | None
    meta: Path | None


def _is_plain_image(folder: Path, name: str) -> bool:
    if not name or "/" in name or "\\" in name or name.startswith(RESERVED_PREFIXES) or not is_image_name(name):
        return False
    path = folder / name
    return path.is_file() and not path.is_symlink()


def _meta_candidates(meta_dir: Path, stem: str) -> list[Path]:
    """Meta files named after an image stem: `stem.json` and the fallbacks `stem__….json`."""
    if not meta_dir.is_dir():
        return []
    found = [
        entry
        for entry in meta_dir.iterdir()
        if entry.is_file() and (entry.name == f"{stem}.json" or (entry.name.startswith(f"{stem}__")
                                                                   and entry.name.endswith(".json")))
    ]
    return sorted(found, key=lambda entry: (entry.name != f"{stem}.json", entry.name))


def _read_meta(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _find_companion(settings: Settings, db: Database, project_name: str, project: Path, rel: str) -> _Companion:
    """The result row (saved at rel in this project) and the meta file whose saved_path is rel."""
    with db.connect() as conn:
        found = conn.execute(
            """SELECT results.id, results.meta_path FROM results JOIN jobs ON jobs.id = results.job_id
               WHERE results.status = 'saved' AND results.saved_path = ? AND jobs.project = ?""",
            (rel, project_name),
        ).fetchone()
    if found is not None:
        meta = project / found["meta_path"]
        return _Companion(found["id"], meta if meta.is_file() else None)
    meta_dir = project / settings.folder_meta
    for candidate in _meta_candidates(meta_dir, PurePosixPath(rel).stem):
        data = _read_meta(candidate)
        if data is not None and data.get("saved_path") == rel:
            return _Companion(None, candidate)
    return _Companion(None, None)


def _rename_case_safe(source: Path, target: Path) -> None:
    """Rename, also when only the letter case changes (needs a step on case-insensitive SMB).

    FileExistsError, with source back in place, if target is another file.
    """
    step = source.with_name(f".rename-{uuid.uuid4().hex}")
    source.replace(step)
    try:
        with open(target, "xb"):
            pass  # reserved: on SMB the old name is free now, so only another file blocks it
    except BaseException:
        step.replace(source)
        raise
    try:
        step.replace(target)
    except BaseException:
        target.unlink(missing_ok=True)
        step.replace(source)
        raise


def _follow_within(settings: Settings, db: Database, project: Path, companion: _Companion,
                   old_rel: str, new_rel: str) -> None:
    """Same project: saved_path follows; the meta file is named after the new image name."""
    meta_rel = None
    if companion.meta is not None:
        data = _read_meta(companion.meta) or {}
        data["saved_path"] = new_rel
        old_stem, new_stem = PurePosixPath(old_rel).stem, PurePosixPath(new_rel).stem
        target = companion.meta
        if new_stem != old_stem:
            plain = companion.meta.with_name(f"{new_stem}.json")
            if plain.name.casefold() == companion.meta.name.casefold():
                target = plain
            else:
                target = free_meta_path(companion.meta.parent, new_stem, companion.meta.stem)
        write_meta(companion.meta, data)
        if target != companion.meta:
            if target.name.casefold() == companion.meta.name.casefold():
                _rename_case_safe(companion.meta, target)
            else:
                companion.meta.replace(target)
        meta_rel = target.relative_to(project).as_posix()
    if companion.result_id is not None:
        with db.connect() as conn:
            if meta_rel is None:
                conn.execute("UPDATE results SET saved_path = ? WHERE id = ?", (new_rel, companion.result_id))
            else:
                conn.execute("UPDATE results SET saved_path = ?, meta_path = ? WHERE id = ?",
                             (new_rel, meta_rel, companion.result_id))


def _follow_across(settings: Settings, db: Database, companion: _Companion, source_name: str, old_rel: str,
                   target_name: str, target_project: Path, new_rel: str) -> None:
    """Other project: the meta file is copied there; history and costs stay in the source project."""
    if companion.meta is not None:
        data = _read_meta(companion.meta) or {}
        copy = {key: value for key, value in data.items() if key != "moved_to"}
        copy["saved_path"] = new_rel
        copy["moved_from"] = f"{source_name}/{old_rel}"
        meta_dir = target_project / settings.folder_meta
        meta_dir.mkdir(exist_ok=True)
        write_meta(free_meta_path(meta_dir, PurePosixPath(new_rel).stem, companion.meta.stem), copy)
        data.pop("saved_path", None)
        data["moved_to"] = f"{target_name}/{new_rel}"
        write_meta(companion.meta, data)
    if companion.result_id is not None:
        with db.connect() as conn:
            conn.execute("UPDATE results SET status = 'moved', saved_path = NULL WHERE id = ?",
                         (companion.result_id,))


def move_images(settings: Settings, db: Database, project_name: str, rel: str, names: list[str],
                target_project: str, target_rel: str) -> MoveReport:
    """Move images from one gallery folder to another, also into another project. Never overwrites."""
    project = project_dir(settings, project_name).resolve()
    source = managed_folder(settings, project, rel)
    target_root = project_dir(settings, target_project).resolve()
    target = managed_folder(settings, target_root, target_rel)
    if not names:
        raise UserError("no images selected", "error.nothing_selected")
    if source == target:
        raise UserError("source and target are the same folder", "error.same_folder")
    report = MoveReport()
    taken = {entry.name.casefold() for entry in target.iterdir()}
    for name in dict.fromkeys(names):
        if not _is_plain_image(source, name):
            report.missing.append(name)
            continue
        if name.casefold() in taken:
            report.skipped.append(name)
            continue
        dest = target / name
        old_rel = (source / name).relative_to(project).as_posix()
        new_rel = dest.relative_to(target_root).as_posix()
        companion = _find_companion(settings, db, project_name, project, old_rel)
        try:
            with open(dest, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            report.skipped.append(name)
            continue
        try:
            (source / name).replace(dest)
        except FileNotFoundError:
            dest.unlink(missing_ok=True)
            report.missing.append(name)
            continue
        except BaseException:
            dest.unlink(missing_ok=True)  # drop the empty placeholder
            raise
        taken.add(name.casefold())
        if target_root == project:
            _follow_within(settings, db, project, companion, old_rel, new_rel)
        else:
            _follow_across(settings, db, companion, project_name, old_rel, target_project, target_root, new_rel)
        report.moved.append(name)
    return report


def rename_image(settings: Settings, db: Database, project_name: str, rel: str, name: str, new_stem: str) -> str:
    """Rename an image in a gallery folder, keeping its extension; returns the new file name."""
    project = project_dir(settings, project_name).resolve()
    folder = managed_folder(settings, project, rel)
    if not _is_plain_image(folder, name):
        raise NotFound(name)
    extension = name.rsplit(".", 1)[1]
    new_name = f"{new_stem}.{extension}"
    try:
        validate_name(new_stem)
        validate_name(new_name)
    except InvalidName as exc:
        raise UserError(str(exc), "error.file_name") from exc
    if new_name == name:
        return name
    if any(entry.name.casefold() == new_name.casefold() and entry.name != name for entry in folder.iterdir()):
        raise UserError("a file with this name exists", "error.name_exists", name=new_name)
    source, dest = folder / name, folder / new_name
    old_rel = source.relative_to(project).as_posix()
    new_rel = dest.relative_to(project).as_posix()
    companion = _find_companion(settings, db, project_name, project, old_rel)
    if new_name.casefold() == name.casefold():
        try:
            _rename_case_safe(source, dest)
        except FileExistsError:
            raise UserError("a file with this name exists", "error.name_exists", name=new_name) from None
    else:
        try:
            with open(dest, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            raise UserError("a file with this name exists", "error.name_exists", name=new_name) from None
        try:
            source.replace(dest)
        except FileNotFoundError:
            dest.unlink(missing_ok=True)
            raise NotFound(name) from None
        except BaseException:
            dest.unlink(missing_ok=True)  # drop the empty placeholder
            raise
    _follow_within(settings, db, project, companion, old_rel, new_rel)
    return new_name
